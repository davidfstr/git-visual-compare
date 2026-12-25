"""
Tests that everything `git diff` reports is visible in gvc, attributed to the
correct file, even if a malicious contributor controls the content being diffed.

See doc/SECURITY_MODEL.md.
"""

from collections.abc import Iterator
from gvc.cli import GIT_DIFF_COMMAND
from gvc.diff_parser import FileDiff, parse
from gvc.renderer import render
from pathlib import Path
import pytest
import subprocess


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
    # Unprintable characters remain escaped, since they could disguise the path
    ("new\nline.py", '"new\\nline.py"'),
    ("bidi\u202eyp.exe", '"bidi\\342\\200\\256yp.exe"'),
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
