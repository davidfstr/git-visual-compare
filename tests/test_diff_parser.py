"""
Tests that `git diff` output is parsed correctly.
"""

from gvc.diff_parser import parse


# === Test: Lines Resembling File Headers ===

def test_given_changed_lines_resembling_file_headers_then_are_parsed_as_changed_lines() -> None:
    (file_diff,) = parse(
        b"diff --git a/query.sql b/query.sql\n"
        b"index 7d2e37d..f4f8630 100644\n"
        b"--- a/query.sql\n"
        b"+++ b/query.sql\n"
        b"@@ -1,3 +1,3 @@\n"
        b"--- old comment\n"
        b"--- /dev/null\n"
        b" keep\n"
        b"+++ new line\n"
        b"+++ /dev/null\n"
    )
    (hunk,) = file_diff.hunks
    assert [(line.kind, line.old_lineno, line.new_lineno, line.text) for line in hunk.lines] == [
        ("removed", 1, None, "-- old comment"),
        ("removed", 2, None, "-- /dev/null"),
        ("context", 3, 1, "keep"),
        ("added", None, 2, "++ new line"),
        ("added", None, 3, "++ /dev/null"),
    ]
    assert file_diff.status == "modified"


def test_given_file_diff_follows_hunk_then_its_file_headers_are_not_parsed_as_changed_lines() -> None:
    file_diffs = parse(
        b"diff --git a/a.txt b/a.txt\n"
        b"--- a/a.txt\n"
        b"+++ b/a.txt\n"
        b"@@ -1 +1 @@\n"
        b"-a\n"
        b"+b\n"
        b"diff --git a/c.txt b/c.txt\n"
        b"deleted file mode 100644\n"
        b"--- a/c.txt\n"
        b"+++ /dev/null\n"
        b"@@ -1 +0,0 @@\n"
        b"-c\n"
    )
    assert [
        (fd.status, [(line.kind, line.text) for hunk in fd.hunks for line in hunk.lines])
        for fd in file_diffs
    ] == [
        ("modified", [("removed", "a"), ("added", "b")]),
        ("deleted", [("removed", "c")]),
    ]
