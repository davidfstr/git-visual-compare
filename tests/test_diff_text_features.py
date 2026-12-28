"""
Tests that features interacting with the text of a displayed diff operate
correctly.
"""

from harness.app import GvcApp
from harness.diff_fixture import DiffFixture
from harness.playwrightkit import expect, Page
from harness.sandbox import GvcSandbox
import json
from pathlib import Path
import pytest
import subprocess
import time
from typing import assert_never, Literal


# === Test: Font Size Adjustable ===

@pytest.mark.skip('not yet automated')
def test_when_command_plus_or_equals_pressed_then_font_size_increases_in_all_diff_windows() -> None:
    pass


@pytest.mark.skip('not yet automated')
def test_when_command_minus_pressed_then_font_size_decreases_in_all_diff_windows() -> None:
    pass


@pytest.mark.skip('not yet automated')
def test_min_font_size_is_currently_8_pt() -> None:
    pass


@pytest.mark.skip('not yet automated')
def test_max_font_size_is_currently_32_pt() -> None:
    pass


def test_when_gvc_is_quit_and_reopened_and_new_diff_window_appears_then_uses_same_font_size_as_before_quit(
    gvc_sandbox: GvcSandbox,
    diff_fixture: DiffFixture,
) -> None:
    with GvcApp(gvc_sandbox) as app1:
        window = app1.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
        page = app1.page(window)
        _wait_for_page_init_to_apply_font_size(page)
        initial_size = _read_font_size(page)
        page.press("Meta+=")
        expected_size = initial_size + 1
        _wait_until_font_size_saved(gvc_sandbox, expected_size)

    with GvcApp(gvc_sandbox) as app2:
        window2 = app2.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
        page2 = app2.page(window2)
        _wait_for_page_init_to_apply_font_size(page2)
        actual_size = _read_font_size(page2)
        assert actual_size == expected_size


def _wait_for_page_init_to_apply_font_size(page: Page, timeout: float = 5.0) -> None:
    """Waits until diff.js init() has run (--font-size inline style is set by applyFontSize)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        style_val = page.evaluate(
            "() => document.documentElement.style.getPropertyValue('--font-size')"
        )
        if isinstance(style_val, str) and style_val:
            return
        time.sleep(0.1)
    pytest.fail(f"Page init (applyFontSize) did not complete within {timeout}s")


def _read_font_size(page: Page) -> int:
    size = page.evaluate("""
        () => parseFloat(
            getComputedStyle(document.documentElement).getPropertyValue('--font-size')
        ) || 13
    """)
    assert isinstance(size, (int, float))
    return int(size)


def _wait_until_font_size_saved(sandbox: GvcSandbox, expected: int, timeout: float = 3.0) -> None:
    prefs_path = sandbox.root / "data" / "prefs.json"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            data = json.loads(prefs_path.read_text())
            if data.get("font_size") == expected:
                return
        except (FileNotFoundError, ValueError):
            pass
        time.sleep(0.05)
    pytest.fail(f"Prefs not saved with font_size={expected} within {timeout}s")


# === Test: Select and Copy ===

def test_can_click_and_drag_within_diff_text_to_select_diff_text(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    # ...including + and - markers but excluding line numbers
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    selected_text = page.evaluate("""() => {
        // Simulate a click-and-drag selection spanning two consecutive diff rows.
        const rows = Array.from(document.querySelectorAll(
            'tr.line-added, tr.line-removed, tr.line-context'
        ));
        if (rows.length < 2) throw new Error('need ≥2 diff rows');
        const cell0 = rows[0].querySelector('td.content');
        const cell1 = rows[1].querySelector('td.content');
        if (!cell0 || !cell1) throw new Error('missing content cells');

        const range = document.createRange();
        range.setStart(cell0, 0);
        range.setEnd(cell1, cell1.childNodes.length);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        return sel.toString();
    }""")

    # Ensure selection starts with a diff marker (+, -, or space from the content cell)
    # and in particular does not start with a line number (which should be excluded)
    assert isinstance(selected_text, str) and len(selected_text) > 0, \
        "expected non-empty selection"
    assert selected_text[0] in ("+", "-", " "), \
        f"selection should start with a diff marker, got {selected_text[0]!r}"


def test_given_diff_text_selected_when_press_command_c_then_copies_selected_text(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    # ...including + and - markers but excluding line numbers
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    copied_text = page.evaluate("""() => {
        // Set up the same two-row selection used in the visual-selection test.
        const rows = Array.from(document.querySelectorAll(
            'tr.line-added, tr.line-removed, tr.line-context'
        ));
        if (rows.length < 2) throw new Error('need ≥2 diff rows');
        const cell0 = rows[0].querySelector('td.content');
        const cell1 = rows[1].querySelector('td.content');
        if (!cell0 || !cell1) throw new Error('missing content cells');

        const range = document.createRange();
        range.setStart(cell0, 0);
        range.setEnd(cell1, cell1.childNodes.length);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);

        // Invoke the copy handler's logic directly to capture what Cmd+C would put
        // on the clipboard without going through the OS clipboard API.
        return _buildClipboardText(sel);
    }""")

    # Ensure copied text starts with a diff marker (+, -, or space from the content cell)
    # and in particular does not start with a line number (which should be excluded)
    assert isinstance(copied_text, str) and len(copied_text) > 0, \
        "expected non-empty clipboard text"
    assert copied_text[0] in ("+", "-", " "), \
        f"copied text should start with a diff marker, got {copied_text[0]!r}"
    assert "\n" in copied_text, \
        "expected multi-line clipboard text from a two-row selection"


# === Test: Find ===

@pytest.mark.parametrize("method", ["press_key", "select_menuitem"])
def test_when_command_f_pressed_then_find_bar_appears(
    method: Literal["press_key", "select_menuitem"],
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    expect(page.locator("#find-bar")).not_to_be_visible()

    if method == "press_key":
        page.press("Meta+f")
    elif method == "select_menuitem":
        gvc_app.select_menuitem(window, "Meta+f")
    else:
        assert_never(method)

    expect(page.locator("#find-bar")).to_be_visible()


def test_given_multiple_windows_with_same_title_when_find_menuitem_selected_then_find_bar_appears_in_focused_window_only(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window1 = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    window2 = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    assert window1.id != window2.id
    assert window1.title == window2.title
    page1 = gvc_app.page(window1)
    page2 = gvc_app.page(window2)
    expect(page1.locator("#find-bar")).not_to_be_visible()
    expect(page2.locator("#find-bar")).not_to_be_visible()

    # NOTE: The most recently opened window is focused
    gvc_app.select_menuitem(window2, "Meta+f")

    expect(page2.locator("#find-bar")).to_be_visible()
    expect(page1.locator("#find-bar")).not_to_be_visible()


def test_given_find_bar_visible_when_press_escape_then_find_bar_disappears(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    page.press("Meta+f")
    expect(page.locator("#find-bar")).to_be_visible()

    # Dispatch Escape from the find input; simulates the user pressing Escape
    # while focus is in the input. The handler is at document level so the
    # event bubbles up to it.
    page.locator("#find-input").press("Escape")
    expect(page.locator("#find-bar")).not_to_be_visible()


def test_given_find_bar_visible_when_type_keyword_then_occurrences_of_keyword_in_file_paths_and_diff_content_are_marked(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    page.press("Meta+f")
    # "modified" appears in the outline path "modified.py" and in the diff
    # line "+modified line" inside the file section — verifying both locations.
    page.locator("#find-input").fill("modified")

    expect(page.locator("#file-outline mark.find-match")).not_to_have_count(0)
    expect(page.locator(".file-section mark.find-match")).not_to_have_count(0)


@pytest.mark.parametrize("method", ["press_key", "select_menuitem"])
def test_given_marks_visible_when_press_command_g_to_find_next_then_next_mark_is_made_current_and_scrolled_into_view(
    method: Literal["press_key", "select_menuitem"],
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    _assert_find_step_advances(gvc_app, diff_fixture, key="Meta+g", direction=1, method=method)


@pytest.mark.parametrize("method", ["press_key", "select_menuitem"])
def test_given_marks_visible_when_press_shift_command_g_to_find_previous_then_previous_mark_is_made_current_and_scrolled_into_view(
    method: Literal["press_key", "select_menuitem"],
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    _assert_find_step_advances(gvc_app, diff_fixture, key="Shift+Meta+g", direction=-1, method=method)


def _assert_find_step_advances(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
    *,
    key: str,
    direction: int,
    method: Literal["press_key", "select_menuitem"],
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    page.press("Meta+f")
    page.locator("#find-input").fill("modified")

    marks = page.locator("mark.find-match")
    count = marks.count()
    assert count >= 2, f"need ≥2 marks to test find-step; got {count}"

    # runFind auto-selects the first match, so find-current should exist
    expect(page.locator("mark.find-current")).to_have_count(1)
    initial_idx = _current_mark_index(page)
    assert initial_idx >= 0, "expected a current mark after fill()"

    if method == "press_key":
        page.press(key)
    elif method == "select_menuitem":
        gvc_app.select_menuitem(window, key)
    else:
        assert_never(method)

    # NOTE: Menu items run their JS asynchronously, so must wait for the step
    expected = (initial_idx + direction) % count
    _wait_for_current_mark_index(page, expected)

    # The newly current mark must be in the viewport (the scroll-into-view contract)
    expect(page.locator("mark.find-current")).to_be_in_viewport()


def _wait_for_current_mark_index(page: Page, expected: int, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while (actual := _current_mark_index(page)) != expected:
        if time.monotonic() > deadline:
            pytest.fail(
                f"Expected current mark index {expected} within {timeout}s, got {actual}")
        time.sleep(0.05)


def _current_mark_index(page: Page) -> int:
    """Index of the `mark.find-current` within all `mark.find-match`, or -1."""
    idx = page.evaluate("""() => {
        const marks = Array.from(document.querySelectorAll('mark.find-match'));
        return marks.findIndex(m => m.classList.contains('find-current'));
    }""")
    assert isinstance(idx, int)
    return idx


@pytest.mark.skip('not yet automated')
def test_given_marks_visible_and_last_mark_is_current_when_press_command_g_to_find_next_then_wrap_around_overlay_briefly_appears() -> None:
    pass


@pytest.mark.skip('not yet automated')
def test_given_marks_visible_and_first_mark_is_current_when_press_shift_command_g_to_find_previous_then_wrap_around_overlay_briefly_appears() -> None:
    pass


# (TODO: Test case sensitive vs. case-insensitive matching)
# (TODO: Test whole word vs. non-whole word matching)
# (TODO: Test regex vs. non-regex matching)


# === Test: Hidden Characters ===

def test_given_line_contains_hidden_characters_then_labels_are_visible_and_copying_yields_original_characters(
    gvc_app: GvcApp,
    tmp_path: Path,
) -> None:
    line = "a\u202eb\u200bc\x00d\ufeffe\U000e0041f"
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    # Prevent NUL from causing git to treat the file as binary
    (tmp_path / ".gitattributes").write_text("*.py diff\n")
    (tmp_path / "f.py").write_text(line + "\n", encoding="utf-8")
    subprocess.run(["git", "add", "--all"], cwd=tmp_path, check=True)

    page = gvc_app.page(gvc_app.run_cli(["--cached", "--", "f.py"], cwd=tmp_path))
    expect(page.locator("#file-0")).to_be_visible()
    result = page.evaluate("""() => {
        const cell = document.querySelector("tr.line-added td.content");
        const sel = window.getSelection();
        sel.selectAllChildren(cell);
        return {
            widths: [...cell.querySelectorAll(".hidden-char")].map(
                (span) => span.getBoundingClientRect().width),
            copied: _buildClipboardText(sel),
        };
    }""")
    assert isinstance(result, dict)
    assert len(result["widths"]) == 5
    assert min(result["widths"]) > 10
    assert result["copied"] == "+" + line
