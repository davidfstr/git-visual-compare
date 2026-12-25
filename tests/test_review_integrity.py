"""
Tests that everything `git diff` reports is visible in gvc, attributed to the
correct file, even if a malicious contributor controls the content being diffed.

See doc/SECURITY_MODEL.md.
"""

from collections.abc import Iterator
from gvc.cli import GIT_DIFF_COMMAND
from gvc.diff_parser import FileDiff, parse
from gvc.renderer import _render_file, FileStats, render
from html import unescape
from pathlib import Path
import pytest
import random
import re
import subprocess
import unicodedata


_HEADER = (
    b"diff --git a/a.js b/a.js\n"
    b"index 9766475..639b6e8 100644\n"
    b"--- a/a.js\n"
    b"+++ b/a.js\n"
    b"@@ -1 +1,2 @@\n"
    b" ok\n"
)


# === Test: Line Separators ===

@pytest.mark.parametrize("separator", [
    "\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029",
])
def test_given_line_contains_exotic_line_separator_then_text_after_it_is_not_hidden(separator: str) -> None:
    (file_diff,) = parse(_HEADER + f"+// harmless{separator}evil()\n".encode())
    assert _lines(file_diff) == [("context", "ok"), ("added", f"// harmless{separator}evil()")]


def test_given_line_contains_exotic_line_separator_then_cannot_forge_file_header() -> None:
    separator = "\u2028"
    (file_diff,) = parse(_HEADER + f"+x{separator}diff --git a/fake b/fake\n+evil()\n".encode())
    assert file_diff.new_path == "a.js"
    assert _lines(file_diff)[-1] == ("added", "evil()")


def test_given_crlf_line_endings_then_carriage_return_is_not_part_of_line() -> None:
    (file_diff,) = parse(_HEADER + b"+new\r\n")
    assert _lines(file_diff)[-1] == ("added", "new")


def test_given_blank_context_line_without_leading_space_then_line_numbers_remain_correct() -> None:
    # NOTE: Emitted by git when diff.suppressBlankEmpty=true
    (file_diff,) = parse(_HEADER + b"\n+new\n")
    assert _lines(file_diff) == [("context", "ok"), ("context", ""), ("added", "new")]
    assert file_diff.hunks[0].lines[-1].new_lineno == 3


# === Test: Paths ===

@pytest.mark.parametrize(("name", "expected_path"), [
    ("plain.py", "plain.py"),
    ("café.py", "café.py"),
    ('quo"te.py', 'quo"te.py'),
    ("back\\slash.py", "back\\slash.py"),
    ("x b/x", "x b/x"),
    ("new\nline.py", "new\nline.py"),
    ("bidi\u202eyp.exe", "bidi\u202eyp.exe"),
])
def test_given_unusual_filename_then_changes_are_attributed_to_it(
    repo: Path, name: str, expected_path: str
) -> None:
    path = repo / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("evil()\n")
    (repo / "a.txt").write_text("changed\n")
    _git(repo, "add", "--all")

    file_diffs = _diff(repo, "--cached")
    assert {fd.new_path: _lines(fd) for fd in file_diffs} == {
        "a.txt": [("removed", "original"), ("added", "changed")],
        expected_path: [("added", "evil()")],
    }


def test_given_renamed_file_with_unusual_name_then_both_paths_are_shown(repo: Path) -> None:
    (repo / "a.txt").rename(repo / "é b.txt")
    _git(repo, "add", "--all")
    (file_diff,) = _diff(repo, "--cached")
    assert (file_diff.status, file_diff.old_path, file_diff.new_path) == ("renamed", "a.txt", "é b.txt")


def test_given_copied_file_then_both_paths_are_shown(repo: Path) -> None:
    (repo / "b.txt").write_text("original\n")
    # NOTE: --find-copies only considers files that were also modified as the source of a copy.
    #       --find-copies-harder (not used here) removes that limitation.
    (repo / "a.txt").write_text("changed\n")
    _git(repo, "add", "--all")
    # NOTE: gvc does NOT currently pass --find-copies by default,
    #       as it does for --find-renames, so the user must specify it explicitly
    (_, file_diff) = _diff(repo, "--cached", "--find-copies")
    assert (file_diff.status, file_diff.old_path, file_diff.new_path) == ("copied", "a.txt", "b.txt")
    assert "a.txt → b.txt" in render([file_diff])


@pytest.mark.parametrize("config", [
    "diff.noprefix=true", "diff.mnemonicPrefix=true", "color.ui=always",
])
def test_given_git_config_alters_diff_format_then_changes_are_still_shown(repo: Path, config: str) -> None:
    _git(repo, "config", *config.split("="))
    (repo / "a.txt").write_text("changed\n")
    (file_diff,) = _diff(repo)
    assert file_diff.new_path == "a.txt"
    assert _lines(file_diff) == [("removed", "original"), ("added", "changed")]


@pytest.mark.parametrize("arg", ["-R", "--no-prefix"])
def test_given_option_alters_path_prefixes_then_changes_are_still_shown(repo: Path, arg: str) -> None:
    (repo / "a.txt").write_text("changed\n")
    (file_diff,) = _diff(repo, arg)
    assert file_diff.new_path == "a.txt"
    assert len(_lines(file_diff)) == 2


@pytest.mark.parametrize("quote_path", ["true", "false"])
def test_given_filename_contains_hidden_character_then_character_is_labeled(repo: Path, quote_path: str) -> None:
    _git(repo, "config", "core.quotePath", quote_path)
    (repo / "a\u202eb\u3164c.py").write_text("x\n")
    _git(repo, "add", "--all")
    html = render(_diff(repo, "--cached"))
    assert "a[U+202E]b[U+3164]c.py" in _visible_text(html)
    assert 'title="a[U+202E]b[U+3164]c.py"' in html
    assert "\u202e" not in html


# === Test: Hidden Characters ===

@pytest.mark.parametrize(("char", "label"), [
    (b"\0", "NUL"),
    (b"\x1b", "ESC"),
    (b"\x7f", "DEL"),
    ("\x9b".encode(), "U+009B"),
    ("\u00a0".encode(), "U+00A0"),  # no-break space
    ("\u00ad".encode(), "U+00AD"),  # soft hyphen
    ("\u034f".encode(), "U+034F"),  # combining grapheme joiner
    ("\u200b".encode(), "U+200B"),  # zero width space
    ("\u200d".encode(), "U+200D"),  # zero width joiner
    ("\u202e".encode(), "U+202E"),  # right-to-left override
    ("\u2028".encode(), "U+2028"),  # line separator
    ("\u2800".encode(), "U+2800"),  # blank braille pattern
    ("\u3164".encode(), "U+3164"),  # Hangul filler
    ("\ufe0f".encode(), "U+FE0F"),  # variation selector
    ("\ufeff".encode(), "U+FEFF"),  # byte order mark
    ("\U000e0041".encode(), "U+E0041"),  # tag character
    (b"\r", "CR"),
    (b"\xe9", "0xE9"),  # invalid UTF-8
])
def test_given_line_contains_hidden_character_then_character_is_labeled(char: bytes, label: str) -> None:
    html = render(parse(_HEADER + b"+a" + char + b"b\n"))
    assert f"+a[{label}]b" in _visible_text(html)
    html.encode("utf-8")  # contains no surrogates


def test_given_hunk_header_or_unrecognized_line_contains_hidden_character_then_character_is_labeled() -> None:
    html = render(parse(_HEADER.replace(b"+1,2 @@", "+1,2 @@ f\u202e()".encode()) + "?\u200b\n".encode()))
    assert "@@ f[U+202E]()" in _visible_text(html)
    assert "?[U+200B]" in _visible_text(html)


@pytest.mark.parametrize("text", [
    "✏️ 👩‍💻 ❤️‍🔥 👍🏽 1️⃣", "café naïve", "日本語", "עברית", "e\u0301",
])
def test_given_line_contains_ordinary_unicode_text_then_nothing_is_labeled(text: str) -> None:
    html = render(parse(_HEADER + f"+{text}\n".encode()))
    assert f"+{text}" in _visible_text(html)


@pytest.mark.parametrize(("old", "new"), [
    (b"a\r\n", b"a\n"),
    (b"\tx\n", b"    x\n"),
    (b"a  \n", b"a\n"),
    ("\u00e9\n".encode(), "e\u0301\n".encode()),
    ("\u212b\n".encode(), "\u00c5\n".encode()),
    ("\uac00\n".encode(), "\u1100\u1161\n".encode()),
    ("✏️\n".encode(), "✏\n".encode()),
    (b"\xe9\n", b"\xe8\n"),
])
def test_given_line_changed_in_a_way_that_is_hard_to_see_then_old_and_new_lines_look_different(old: bytes, new: bytes) -> None:
    for (a, b) in ((old, new), (new, old)):
        html = render(parse(_HEADER + b"-" + a + b"+" + b))
        (old_text, new_text) = [_normalize(t[1:]) for t in _changed_rows(html)]
        assert old_text != new_text


def test_given_all_lines_end_with_crlf_then_line_endings_are_not_labeled() -> None:
    html = render(parse(_HEADER.replace(b" ok\n", b" ok\r\n") + b"-a\r\n+b\r\n+c\n\\ No newline at end of file\n"))
    assert "[CR]" not in _visible_text(html)


def test_given_one_line_ends_with_crlf_then_its_line_ending_is_labeled() -> None:
    html = render(parse(_HEADER + b"+a\r\n"))
    assert "+a[CR]" in _visible_text(html)


def test_given_lines_differ_in_any_bytes_then_they_look_different() -> None:
    rnd = random.Random(0)
    alphabet = [
        b"a", b"e", b" ", b"  ", b"\t", b"\r", b"\0", b"\xe9", b"\xe8", b"[NUL]", b"<",
        *(c.encode() for c in "\u0301\u00e9\u200b\u200d\ufe0f\u202e\u212b\u00c5\u1100\u1161\uac00✏👩💻\ufffd"),
    ]
    for _ in range(5000):
        old = b"".join(rnd.choices(alphabet, k=rnd.randint(1, 4)))
        new = b"".join(rnd.choices(alphabet, k=rnd.randint(1, 4)))
        if old == new:
            continue
        html = "".join(_render_changed_rows(old, new))
        (old_text, new_text) = [_normalize(t[1:]) for t in _changed_rows(html)]
        assert old_text != new_text, (old, new)


# === Test: File Modes ===

def test_given_file_made_executable_then_mode_change_is_shown(repo: Path) -> None:
    (repo / "a.txt").chmod(0o755)
    html = render(_diff(repo))
    assert "Mode changed: 100644 → 100755" in html
    assert "No changes" not in html


def test_given_added_file_is_executable_then_mode_is_shown(repo: Path) -> None:
    (repo / "run.sh").write_text("evil\n")
    (repo / "run.sh").chmod(0o755)
    _git(repo, "add", "--all")
    assert "New file mode: 100755" in render(_diff(repo, "--cached"))


# === Test: Unrecognized Output ===

def test_given_merge_conflict_then_combined_diff_is_shown_as_unrecognized(repo: Path) -> None:
    _git(repo, "checkout", "--quiet", "-b", "other")
    (repo / "a.txt").write_text("theirs\n")
    _git(repo, "commit", "--quiet", "--all", "--message", "theirs")
    _git(repo, "checkout", "--quiet", "main")
    (repo / "a.txt").write_text("ours\n")
    _git(repo, "commit", "--quiet", "--all", "--message", "ours")
    subprocess.run(["git", "merge", "other"], cwd=repo, capture_output=True)

    (file_diff,) = _diff(repo)
    assert (file_diff.status, file_diff.new_path) == ("unrecognized", "a.txt")
    assert file_diff.unrecognized_lines[0] == "diff --cc a.txt"
    assert "+ theirs" in file_diff.unrecognized_lines
    assert "+ theirs" in render([file_diff])


def test_given_output_is_not_a_patch_then_is_shown_as_unrecognized(repo: Path) -> None:
    (repo / "a.txt").write_text("changed\n")
    html = render(_diff(repo, "--stat"))
    assert "a.txt" in html
    assert "No changes" not in html


def test_given_unrecognized_line_in_hunk_then_it_and_later_lines_are_shown_as_unrecognized() -> None:
    (file_diff, other) = parse(_HEADER + b"Submodule lib 123..456:\n  > <b>commit</b>\n")
    assert _lines(file_diff) == [("context", "ok")]
    assert other.status == "unrecognized"
    assert other.unrecognized_lines == ["Submodule lib 123..456:", "  > <b>commit</b>"]
    assert "&lt;b&gt;commit" in render([other])


# === Utility ===

def _render_changed_rows(old: bytes, new: bytes) -> list[str]:
    (file_diff,) = parse(_HEADER + b"-" + old + b"\n+" + new + b"\n")
    return [_render_file(file_diff, 0, FileStats.of(file_diff), 2)]


def _changed_rows(html: str) -> list[str]:
    """Returns the visible text of each added or removed line."""
    return [
        _visible_text(cell, "\ue000{}\ue000") for cell in
        re.findall(r'<tr class="line-(?:added|removed)">.*?<td class="content">(.*?)</td>', html, re.DOTALL)
    ]


def _visible_text(html: str, label_format: str = "[{}]") -> str:
    """Approximates the text visible to a user, including labels."""
    html = re.sub(r'<span class="hidden-char" data-label="([^"]*)"[^>]*>', lambda m: label_format.format(m.group(1)), html)
    html = re.sub(r'<span class="trailing-ws">( *)</span>', lambda m: "·" * len(m.group(1)), html)
    return unescape(re.sub(r"<[^>]*>", "", html))


def _normalize(text: str) -> str:
    """Makes text equal if it would look equal."""
    text = re.sub("[\u200d\ufe0f]", "", text)
    return unicodedata.normalize("NFC", text).rstrip(" ")


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[Path]:
    """A git repo with a single committed file."""
    _git(tmp_path, "init", "--quiet", "--initial-branch=main")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "a.txt").write_text("original\n")
    _git(tmp_path, "add", "--all")
    _git(tmp_path, "commit", "--quiet", "--message", "initial")
    yield tmp_path


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _diff(repo: Path, *args: str) -> list[FileDiff]:
    """Diffs the repo with the same command that the gvc CLI uses."""
    return parse(subprocess.run(
        [*GIT_DIFF_COMMAND, *args], cwd=repo, check=True, capture_output=True
    ).stdout)


def _lines(file_diff: FileDiff) -> list[tuple[str, str]]:
    return [
        (line.kind, line.text)
        for hunk in file_diff.hunks
        for line in hunk.lines
    ]
