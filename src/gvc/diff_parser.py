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
_BINARY = re.compile(r"^Binary files .+ differ$")

# Lines in a file's header which are safe to not show to the user
_IGNORED_HEADER_PREFIXES = (
    "index ", "similarity index ", "dissimilarity index ", "--- ", "+++ ",
)

_UNRECOGNIZED_PATH = "(unrecognized git output)"


def parse(diff_bytes: bytes) -> list[FileDiff]:
    """
    Parse unified diff bytes into a list of FileDiff objects.

    Security: The diff may be written by an attacker who wants to hide changes
    from a reviewer. Therefore any line which is not understood must be
    reported in FileDiff.unrecognized_lines. Never skip such a line silently.
    See doc/SECURITY_MODEL.md.
    """
    text = diff_bytes.decode("utf-8", errors="replace")
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()

    file_diffs: list[FileDiff] = []
    current: FileDiff | None = None
    current_hunk: Hunk | None = None
    old_lineno = 0
    new_lineno = 0

    for line in lines:
        # Ignore the \r of a CRLF line ending
        line = line.removesuffix("\r")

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
            current.unrecognized_lines.append(line)
            file_diffs.append(current)
            current_hunk = None
            continue

        # Output that is not part of any file diff
        if current is None:
            current = _new_unrecognized_section()
            file_diffs.append(current)
        if current.status == "unrecognized":
            current.unrecognized_lines.append(line)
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
                current.unrecognized_lines.append(line)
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
            ))
            new_lineno += 1
        elif line.startswith("-"):
            current_hunk.lines.append(LineDiff(
                kind="removed",
                old_lineno=old_lineno,
                new_lineno=None,
                text=line[1:],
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
            current.unrecognized_lines.append(line)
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
    # Locate path inside quotes, if still quoted
    (old_quote, old_rest) = ('"', old[1:]) if old.startswith('"') else ("", old)
    (new_quote, new_rest) = ('"', new[1:]) if new.startswith('"') else ("", new)
    if (
        _PATH_PREFIX.match(old_rest) and
        _PATH_PREFIX.match(new_rest) and
        # If equal then is a directory with a 1-letter name, not a prefix
        old_rest[0] != new_rest[0]
    ):
        return (old_quote + old_rest[2:], new_quote + new_rest[2:])
    return (old, new)


def _unquote_path(path: str) -> str:
    """
    Decode a path that git may have quoted, such as "caf\\303\\251.py".

    A path containing unprintable characters is left quoted,
    because such characters could disguise the path.
    """
    if not (len(path) >= 2 and path.startswith('"') and path.endswith('"')):
        return path

    def unescape(m: re.Match[bytes]) -> bytes:
        code = m.group(1)
        if len(code) == 3:
            return bytes([int(code, 8) & 0xFF])
        return _ESCAPED_CHARS.get(code, m.group(0))
    try:
        unquoted = _ESCAPE.sub(unescape, path[1:-1].encode("utf-8")).decode("utf-8")
    except UnicodeDecodeError:
        return path
    return unquoted if unquoted.isprintable() else path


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
