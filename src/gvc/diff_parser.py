"""Parse unified diff output from ``git diff`` into structured data."""

from dataclasses import dataclass, field
import re
from typing import Literal


# ------------------------------------------------------------------------------
# Parse Diff

_DIFF_HEADER = re.compile(r"^diff --git (.+)$")
_COMBINED_DIFF_HEADER = re.compile(r"^diff --(?:cc|combined) (.+)$")
_RENAME_OR_COPY = re.compile(r"^(rename|copy) (from|to) (.+)$")
_FILE_MODE = re.compile(r"^(old mode|new mode|new file mode|deleted file mode) (\d+)$")
_HUNK_HEADER = re.compile(r"^(@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@.*)$", re.DOTALL)
_INDEX = re.compile(r"^index ([0-9a-f]+)\.\.([0-9a-f]+)(?: \d+)?$")
_BINARY = re.compile(r"^Binary files .+ differ$")

# Lines in a file's header which are safe to not show to the user
_IGNORED_HEADER_PREFIXES = (
    "similarity index ", "dissimilarity index ", "--- ", "+++ ",
)

# Full IDs that git uses for a file which is empty or doesn't exist
_EMPTY_CONTENT_IDS = frozenset([
    # Doesn't exist (SHA-1, SHA-256)
    "0" * 40,
    "0" * 64,

    # Empty (SHA-1, SHA-256)
    "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391",
    "473a0f4c3be8a93681a267e3b1e9a7dcda1185436fe141f7749120a303721813",
])

_UNRECOGNIZED_PATH = "(unrecognized git output)"


def parse(diff_bytes: bytes) -> list[FileDiff]:
    """
    Parse unified diff bytes into a list of FileDiff objects.

    Security: The diff may be written by an attacker who wants to hide changes
    from a reviewer. Therefore any line which is not understood must be
    reported in FileDiff.unrecognized_lines. Never skip such a line silently.
    See doc/SECURITY_MODEL.md.
    """
    # NOTE: Preserves the value of any invalid bytes, as surrogate characters.
    #       The renderer must label them because they are not encodable.
    text = diff_bytes.decode("utf-8", errors="surrogateescape")
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()

    file_diffs: list[FileDiff] = []
    current: FileDiff | None = None
    current_hunk: Hunk | None = None
    old_lineno = 0
    new_lineno = 0

    for raw_line in lines:
        # Separate the \r of a CRLF line ending
        line = raw_line.removesuffix("\r")
        has_cr = line != raw_line

        # New file diff header
        m = _DIFF_HEADER.match(line)
        if m:
            (old_path, new_path) = _parse_header_paths(m.group(1))
            current = FileDiff(status="modified", old_path=old_path, new_path=new_path)
            file_diffs.append(current)
            current_hunk = None
            continue

        # New combined diff header (from a merge). Its format is not understood.
        m = _COMBINED_DIFF_HEADER.match(line)
        if m:
            path = _unquote_path(m.group(1))
            current = FileDiff(status="unrecognized", old_path=path, new_path=path)
            current.unrecognized_lines.append(raw_line)
            file_diffs.append(current)
            current_hunk = None
            continue

        # Output that is not part of any file diff
        if current is None:
            current = _new_unrecognized_section()
            file_diffs.append(current)
        if current.status == "unrecognized":
            current.unrecognized_lines.append(raw_line)
            continue

        # Hunk header
        m = _HUNK_HEADER.match(line)
        if m:
            current_hunk = Hunk(header=m.group(1))
            current.hunks.append(current_hunk)
            old_lineno = int(m.group(2))
            new_lineno = int(m.group(4))
            continue

        # Extended header lines, between diff header and first hunk
        if current_hunk is None:
            if not _parse_extended_header(line, current):
                current.unrecognized_lines.append(raw_line)
            continue

        # Content lines
        if line.startswith("+"):
            content = line[1:]
            trailing = len(content) != len(content.rstrip(" \t"))
            current_hunk.lines.append(LineDiff(
                kind="added",
                old_lineno=None,
                new_lineno=new_lineno,
                text=content,
                trailing_ws=trailing,
                has_cr=has_cr,
            ))
            new_lineno += 1
        elif line.startswith("-"):
            current_hunk.lines.append(LineDiff(
                kind="removed",
                old_lineno=old_lineno,
                new_lineno=None,
                text=line[1:],
                has_cr=has_cr,
            ))
            old_lineno += 1
        elif line.startswith(" ") or line == "":
            # NOTE: A blank context line lacks its leading space
            #       when diff.suppressBlankEmpty=true
            current_hunk.lines.append(LineDiff(
                kind="context",
                old_lineno=old_lineno,
                new_lineno=new_lineno,
                text=line[1:],
                has_cr=has_cr,
            ))
            old_lineno += 1
            new_lineno += 1
        elif line.startswith("\\ "):
            # No newline at end of file marker
            current_hunk.lines.append(LineDiff(
                kind="noeol", old_lineno=None, new_lineno=None, text=line
            ))
        else:
            # The hunk ended without a new diff header,
            # so what follows doesn't belong to the current file
            current = _new_unrecognized_section()
            current.unrecognized_lines.append(raw_line)
            file_diffs.append(current)
            current_hunk = None

    return file_diffs


def _new_unrecognized_section() -> FileDiff:
    return FileDiff(
        status="unrecognized",
        old_path=_UNRECOGNIZED_PATH,
        new_path=_UNRECOGNIZED_PATH,
    )


def _parse_extended_header(line: str, file_diff: FileDiff) -> bool:
    """
    Update file_diff from a line located between its diff header and first hunk.
    Return False if the line was not recognized.
    """
    m = _RENAME_OR_COPY.match(line)
    if m:
        file_diff.status = "renamed" if m.group(1) == "rename" else "copied"
        if m.group(2) == "from":
            file_diff.old_path = _unquote_path(m.group(3))
        else:
            file_diff.new_path = _unquote_path(m.group(3))
        return True

    m = _FILE_MODE.match(line)
    if m:
        (kind, mode) = m.groups()
        if kind in ("old mode", "deleted file mode"):
            file_diff.old_mode = mode
        else:
            file_diff.new_mode = mode
        if kind == "new file mode":
            file_diff.status = "added"
        elif kind == "deleted file mode":
            file_diff.status = "deleted"
        return True

    if _BINARY.match(line):
        file_diff.status = "binary"
        return True

    if line.startswith("index "):
        # Detect whether content changed
        # NOTE: Do NOT use "similarity index 100%" to detect unchanged content
        #       because Git reports that even for some changes, such as
        #       reordered lines.
        # NOTE: Adding or deleting an empty file does not change any content.
        #       If unsure whether file is empty, assume that content did change.
        m = _INDEX.match(line)
        file_diff.content_changed = (
            m is None or not _EMPTY_CONTENT_IDS.issuperset(m.groups())
        )
        return True

    return line.startswith(_IGNORED_HEADER_PREFIXES)


# ------------------------------------------------------------------------------
# Parse Paths

_QUOTED = r'"(?:[^"\\]|\\.)*"'
_QUOTED_PATH_PAIR = re.compile(rf"^({_QUOTED}|.+) ({_QUOTED})$|^({_QUOTED}) (.+)$")
_ESCAPE = re.compile(rb'\\([0-7]{3}|.)')
_ESCAPED_CHARS = {
    b"a": b"\a", b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r",
    b"t": b"\t", b"v": b"\v", b'"': b'"', b"\\": b"\\",
}
_PATH_PREFIX = re.compile(r"^[a-z]/")


def _parse_header_paths(paths: str) -> tuple[str, str]:
    """
    Parse the "a/<old> b/<new>" part of a "diff --git" line.

    Unquoted paths may contain spaces, making the line ambiguous in general.
    However the old and new paths are always equal, except in a rename or copy,
    in which case later "rename" or "copy" lines give the exact paths.
    """
    m = _QUOTED_PATH_PAIR.match(paths)
    if m:
        old = m.group(1) or m.group(3)
        new = m.group(2) or m.group(4)
    else:
        middle = len(paths) // 2
        if paths[middle] == " " and len(paths) % 2 == 1:
            (old, new) = (paths[:middle], paths[middle + 1:])
        else:
            # Paths have different lengths. Must be a rename, a copy,
            # or use custom prefixes. Show something reasonable.
            (old, _, new) = paths.partition(" ")
    return _strip_prefixes(_unquote_path(old), _unquote_path(new))


def _strip_prefixes(old: str, new: str) -> tuple[str, str]:
    """
    Strip git's path prefixes, which are normally a/ and b/, but are swapped
    by -R, are other letters if diff.mnemonicPrefix=true, and may be absent.
    """
    if (
        _PATH_PREFIX.match(old) and
        _PATH_PREFIX.match(new) and
        # If equal then is a directory with a 1-letter name, not a prefix
        old[0] != new[0]
    ):
        return (old[2:], new[2:])
    return (old, new)


def _unquote_path(path: str) -> str:
    """
    Decode a path that git may have quoted, such as "caf\\303\\251.py".
    """
    if not (len(path) >= 2 and path.startswith('"') and path.endswith('"')):
        return path

    def unescape(m: re.Match[bytes]) -> bytes:
        code = m.group(1)
        if len(code) == 3:
            return bytes([int(code, 8) & 0xFF])
        return _ESCAPED_CHARS.get(code, m.group(0))
    quoted_bytes = path[1:-1].encode("utf-8", errors="surrogateescape")
    return _ESCAPE.sub(unescape, quoted_bytes).decode("utf-8", errors="surrogateescape")


# ------------------------------------------------------------------------------
# Data Types

LineKind = Literal["context", "added", "removed", "noeol"]


@dataclass
class LineDiff:
    kind: LineKind
    old_lineno: int | None  # None for added lines and hunk headers
    new_lineno: int | None  # None for removed lines and hunk headers
    text: str  # raw content, leading +/-/space stripped for content lines
    trailing_ws: bool = False  # True only for added lines with trailing whitespace
    has_cr: bool = False  # True if line ended with \r, which is not part of text


@dataclass
class Hunk:
    header: str  # raw "@@ -l,s +l,s @@ ..." line
    lines: list[LineDiff] = field(default_factory=list)


@dataclass
class FileDiff:
    status: Literal[
        "added", "deleted", "modified", "renamed", "copied", "binary", "unrecognized"
    ]
    old_path: str
    new_path: str
    hunks: list[Hunk] = field(default_factory=list)
    old_mode: str | None = None  # only if reported by git
    new_mode: str | None = None  # only if reported by git
    # True if git reported that content differs, even if it output no hunks,
    # such as when only whitespace changed and the -w option was used
    content_changed: bool = False
    # Lines that gvc doesn't understand, which must be shown to the user
    unrecognized_lines: list[str] = field(default_factory=list)

    @property
    def added_count(self) -> int:
        return self._count_lines("added")

    @property
    def removed_count(self) -> int:
        return self._count_lines("removed")

    def _count_lines(self, kind: LineKind) -> int:
        return sum(line.kind == kind for hunk in self.hunks for line in hunk.lines)


# ------------------------------------------------------------------------------
# Large Diffs

# Large diff thresholds
_LARGE_DIFF_BYTE_COUNT = 1_000_576   # 1 MB
_LARGE_DIFF_LINE_COUNT = 10_000


@dataclass(frozen=True)
class LargeDiffInfo:
    byte_count: int
    line_count: int

    @staticmethod
    def try_parse(diff_bytes: bytes) -> LargeDiffInfo | None:
        byte_count = len(diff_bytes)
        line_count = diff_bytes.count(b"\n")
        if byte_count > _LARGE_DIFF_BYTE_COUNT or line_count > _LARGE_DIFF_LINE_COUNT:
            return LargeDiffInfo(byte_count=byte_count, line_count=line_count)
        return None


# ------------------------------------------------------------------------------
