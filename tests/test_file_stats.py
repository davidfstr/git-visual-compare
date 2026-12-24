"""
Tests for the per-file change stats shown in the file outline and in
section headers.
"""

from gvc.renderer import FileStats
from harness.app import GvcApp
from harness.diff_fixture import DiffFixture
from harness.playwrightkit import expect, Locator, Page
import pytest


# === Test: Box Counts ===

@pytest.mark.parametrize(("added", "removed", "max_total", "expected"), [
    # Largest file fills all boxes
    (0, 413, 413, (0, 10)),
    (2214, 1873, 4087, (5, 5)),
    # Other files are scaled linearly
    (0, 176, 413, (0, 4)),
    (101, 0, 413, (2, 0)),
    # Halves round up
    (25, 0, 100, (3, 0)),
    # Small changes still get a box
    (1, 0, 10_000, (1, 0)),
    # Both added and removed lines get a box, if there are any
    (1, 1, 10_000, (1, 1)),
    (999, 1, 1000, (9, 1)),
    (1, 999, 1000, (1, 9)),
    # No changed lines
    (0, 0, 413, (0, 0)),
    (0, 0, 0, (0, 0)),
])
def test_box_counts(added: int, removed: int, max_total: int, expected: tuple[int, int]) -> None:
    assert FileStats(added, removed).box_counts(max_total) == expected


# === Test: Appearance ===

def test_given_diff_window_then_outline_and_section_headers_show_change_stats(
    subtests: pytest.Subtests,
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    # (path, title, total, added boxes, removed boxes, empty boxes in header)
    for (path, title, total, added, removed, empty) in [
        ("modified.py", "101 added, 101 removed", "202", 5, 5, 0),
        ("added.py", "1 added, 0 removed", "1", 1, 0, 9),
        ("deleted.py", "0 added, 1 removed", "1", 0, 1, 9),
        ("renamed_new.py", "0 added, 0 removed", "0", 0, 0, 10),
        ("binary.bin", "Binary file", "–", 0, 0, 0),
    ]:
        with subtests.test(path=path):
            outline_stats = page.locator("#file-outline .outline-row", has_text=path).locator(".stats")
            header_stats = page.locator(".file-section > summary", has_text=path).locator(".stats")
            for stats in (outline_stats, header_stats):
                expect(stats).to_have_attribute("title", title)
                expect(stats.locator(".stats-total")).to_have_attribute("data-total", total)
                expect(stats.locator(".stats-box-added")).to_have_count(added)
                expect(stats.locator(".stats-box-removed")).to_have_count(removed)
            expect(outline_stats.locator(".stats-box-empty")).to_have_count(0)
            expect(header_stats.locator(".stats-box-empty")).to_have_count(empty)


def test_given_narrow_window_then_long_paths_are_shortened_and_stats_remain_visible(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)
    page.evaluate("() => { document.getElementById('diff-content').style.width = '330px'; }")

    row = page.locator("#file-outline .outline-row", has_text="renamed_new.py")
    summary = page.locator(".file-section > summary", has_text="renamed_new.py")
    for (container, path_selector) in ((row, ".outline-path"), (summary, ".file-path")):
        assert container.locator(path_selector).evaluate("(e) => e.scrollWidth > e.clientWidth") is True
        # End of path remains visible, and its start is cut off
        assert container.locator(path_selector).evaluate("""(e) => {
            const outer = e.getBoundingClientRect();
            const inner = e.querySelector("bdi").getBoundingClientRect();
            return inner.right <= outer.right + 1 && inner.left < outer.left;
        }""") is True
        assert container.locator(".stats").evaluate("""(e) =>
            e.getBoundingClientRect().right <=
            document.getElementById("diff-content").getBoundingClientRect().right
        """) is True


# === Test: Interactions ===

def test_when_stats_in_outline_clicked_then_scrolls_diff_of_file_into_view(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    # NOTE: Stats must be inside the link to also be covered by its hover highlight
    last_link = page.locator("#file-outline .outline-file").last
    href = last_link.get_attribute("href")
    assert href is not None
    target = page.locator(href)

    expect(target).not_to_be_in_viewport()
    last_link.locator(".stats").click()
    expect(target).to_be_in_viewport()


def test_when_file_marked_reviewed_then_only_its_stats_are_dimmed(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)

    def outline_stats(idx: int) -> Locator:
        return page.locator(f"#file-outline .outline-row[data-file-idx='{idx}'] .stats")

    def header_stats(idx: int) -> Locator:
        return page.locator(f"#file-{idx} > summary .stats")

    page.locator("#file-0 > summary .reviewed-check").click()
    expect(outline_stats(0)).to_have_css("opacity", "0.45")
    expect(header_stats(0)).to_have_css("opacity", "0.45")
    expect(outline_stats(1)).to_have_css("opacity", "1")
    expect(header_stats(1)).to_have_css("opacity", "1")

    # Stats are dimmed using only opacity, and not also by graying their text
    unreviewed_color = outline_stats(1).evaluate("(e) => getComputedStyle(e).color")
    assert isinstance(unreviewed_color, str)
    expect(outline_stats(0)).to_have_css("color", unreviewed_color)


def test_when_find_number_that_appears_only_in_stats_then_no_match(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    window = gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    page = gvc_app.page(window)
    _assert_total_shown(page, "202")

    page.press("Meta+f")
    page.locator("#find-input").fill("202")
    expect(page.locator("#find-input")).to_have_class("no-match")
    expect(page.locator("mark.find-match")).to_have_count(0)


def _assert_total_shown(page: Page, total: str) -> None:
    expect(page.locator(f"#file-outline .stats-total[data-total='{total}']")).to_have_count(1)


