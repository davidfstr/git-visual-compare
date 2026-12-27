"""Render a list of FileDiff objects into a self-contained HTML document."""

from dataclasses import dataclass
from functools import cache
from gvc.diff_parser import LargeDiffInfo
from gvc.hidden_chars import (
    appearance, describe, label_hidden_chars, to_copyable,
)
import html
import importlib.resources
import secrets
from typing import assert_never, TYPE_CHECKING


if TYPE_CHECKING:
    from gvc.diff_parser import FileDiff, Hunk, LineDiff


# ------------------------------------------------------------------------------
# Public API

def render(
    file_diffs: list["FileDiff"],
    large_diff_info: LargeDiffInfo | None = None,
) -> str:
    """Return a complete HTML document string for the given diff."""
    css, js, html_template = _assets()

    stats_list = [FileStats.of(fd) for fd in file_diffs]
    max_total = max((stats.total for stats in stats_list), default=0)

    outline_html = _render_outline(file_diffs, stats_list, max_total)
    diff_parts = [
        _render_file(fd, i, stats, max_total)
        for i, (fd, stats) in enumerate(zip(file_diffs, stats_list, strict=True))
    ]
    full_diff_html = "\n".join(diff_parts) if diff_parts else (
        '<p style="padding:24px;color:var(--hunk-fg)">No changes.</p>'
    )

    if large_diff_info is not None:
        diff_html = (
            _render_large_diff_gate(large_diff_info) +
            f'<template id="full-diff-hidden">'
            f'<nav id="file-outline">{outline_html}</nav>'
            f'\n{full_diff_html}'
            f'</template>'
        )
        outline_html = ""
    else:
        diff_html = full_diff_html

    doc = html_template
    doc = doc.replace("SCRIPT_NONCE", secrets.token_urlsafe(16))
    doc = doc.replace("/* INLINE_CSS */", css)
    doc = doc.replace("/* INLINE_JS */", js)
    doc = doc.replace("<!-- OUTLINE_HTML -->", outline_html)
    doc = doc.replace("<!-- DIFF_HTML -->", diff_html)
    return doc



# ------------------------------------------------------------------------------
# Large Diff Gate

def _render_large_diff_gate(large_diff_info: LargeDiffInfo) -> str:
    size_mb = large_diff_info.byte_count / 1_000_000
    return (
        f'<div id="large-diff-gate">'
        f'This is a large diff ({size_mb:.1f} MB, ~{large_diff_info.line_count:,} lines). '
        f'<a href="#">Click here to load.</a>'
        f'</div>'
    )



# ------------------------------------------------------------------------------
# Outline Rendering

def _render_outline(
    file_diffs: list["FileDiff"],
    stats_list: list[FileStats],
    max_total: int,
) -> str:
    parts: list[str] = []
    parts.append(
        '<div id="outline-controls">'
        '<button class="outline-ctrl-btn" data-open="true">Expand all</button>'
        '<button class="outline-ctrl-btn" data-open="false">Collapse all</button>'
        '</div>'
    )
    for idx, (fd, stats) in enumerate(zip(file_diffs, stats_list, strict=True)):
        status_icon, status_label, file_path = _diff_header(fd)
        file_path_e = _e(file_path)
        file_path_attr = _e_attr(file_path)
        parts.append(
            f'<div class="outline-row" data-file-idx="{idx}">'
                f'<button class="outline-handle" type="button" '
                    f'aria-haspopup="menu" aria-label="Reorder" title="Reorder" '
                    f'draggable="true">☰</button>'
                f'<a class="outline-file" href="#file-{idx}" title="{status_label}: {file_path_attr}">'
                    f'<span class="outline-status">{status_icon}</span>'
                    f'<span class="outline-path"><bdi dir="ltr">{file_path_e}</bdi></span>'
                    f'{_render_stats(stats, max_total, show_empty_boxes=False)}'
                f'</a>'
            f'</div>'
        )
    return "\n".join(parts)


def _diff_header(fd: FileDiff) -> tuple[str, str, str]:
    status_icon, status_label = _STATUS_ICONS.get(
        fd.status,
        (_UNKNOWN_STATUS_ICON, fd.status.capitalize()))
    if fd.status in ("renamed", "copied"):
        file_path = f"{fd.old_path} → {fd.new_path}"
    else:
        file_path = fd.new_path or fd.old_path
    return status_icon, status_label, file_path



# ------------------------------------------------------------------------------
# Change Stats Rendering

_MAX_STATS_BOXES = 10


@dataclass(frozen=True)
class FileStats:
    """Counts of the lines changed in a file."""
    added: int
    removed: int
    is_binary: bool = False
    is_unrecognized: bool = False

    @staticmethod
    def of(fd: FileDiff) -> FileStats:
        return FileStats(
            fd.added_count,
            fd.removed_count,
            is_binary=(fd.status == "binary"),
            is_unrecognized=(fd.status == "unrecognized"),
        )

    @property
    def total(self) -> int:
        return self.added + self.removed

    def box_counts(self, max_total: int) -> tuple[int, int]:
        """
        Return the number of (added, removed) boxes that depict the size of this
        file's change, on a linear scale where the file with the most changed
        lines (max_total) fills all of the boxes.

        Any nonzero count is depicted by at least 1 box, however small it is.
        """
        if self.total == 0:
            return (0, 0)
        box_count = max(1, _div_round(_MAX_STATS_BOXES * self.total, max_total))
        if self.removed == 0:
            return (box_count, 0)
        if self.added == 0:
            return (0, box_count)
        box_count = max(2, box_count)
        added_boxes = _div_round(box_count * self.added, self.total)
        added_boxes = min(max(1, added_boxes), box_count - 1)
        return (added_boxes, box_count - added_boxes)


def _render_stats(stats: FileStats, max_total: int, *, show_empty_boxes: bool) -> str:
    """
    Render boxes depicting the size of a file's change, then its total line count.

    If show_empty_boxes then unfilled boxes are shown too, giving a sense of scale
    in places where there are no nearby files to compare with.
    """
    if stats.is_binary or stats.is_unrecognized:
        description = "Binary file" if stats.is_binary else "Unrecognized"
        total = "–"
        boxes = ""
    else:
        description = f"{stats.added:,} added, {stats.removed:,} removed"
        total = str(stats.total)
        added_boxes, removed_boxes = stats.box_counts(max_total)
        empty_boxes = _MAX_STATS_BOXES - added_boxes - removed_boxes
        boxes = (
            '<i class="stats-box-empty"></i>' * (empty_boxes if show_empty_boxes else 0) +
            '<i class="stats-box-added"></i>' * added_boxes +
            '<i class="stats-box-removed"></i>' * removed_boxes
        )
    # Reserve the same width for every file's total, so that boxes line up
    total_width = len(str(max_total))
    # NOTE: The total is rendered with a CSS pseudo-element so that it is
    #       excluded from Find
    return (
        f'<span class="stats" role="img" title="{description}" aria-label="{description}">'
            f'<span class="stats-boxes">{boxes}</span>'
            f'<span class="stats-total" data-total="{total}" style="min-width:{total_width}ch"></span>'
        f'</span>'
    )


def _div_round(a: int, b: int) -> int:
    """Return a/b for nonnegative integers, rounded to nearest, with halves rounded up."""
    return (2 * a + b) // (2 * b)



# ------------------------------------------------------------------------------
# Per-File Rendering

_STATUS_ICONS = {
    "added":    ("➕", "Added"),
    "deleted":  ("❌", "Deleted"),
    "modified": ("✏️", "Modified"),
    "renamed":  ("🚚", "Renamed"),
    "copied":   ("🖇️", "Copied"),  # also considered: 📋, ⧉
    "binary":   ("📄", "Binary"),
    "unrecognized": ("⚠️", "Unrecognized"),
}
_UNKNOWN_STATUS_ICON = "❓"


def _render_file(fd: FileDiff, idx: int, stats: FileStats, max_total: int) -> str:
    status_icon, status_label, file_path = _diff_header(fd)
    file_path_e = _e(file_path)
    file_path_attr = _e_attr(file_path)

    parts: list[str] = []
    parts.append(
        f'<details class="file-section" id="file-{idx}" open>'
        f'<summary>'
            f'<span class="file-status-icon" title="{status_label}">{status_icon}</span>'
            f'<span class="file-path" title="{file_path_attr}"><bdi dir="ltr">{file_path_e}</bdi></span>'
            f'{_render_stats(stats, max_total, show_empty_boxes=True)}'
            f'<label class="reviewed-label" data-file-idx="{idx}">'
                f'<input type="checkbox" class="reviewed-check" data-file-idx="{idx}"> Reviewed'
            f'</label>'
        f'</summary>'
    )

    mode_message = _mode_message(fd)
    if mode_message is not None:
        parts.append(f'<p class="file-note">{_e(mode_message)}</p>')
    if fd.unrecognized_lines:
        parts.append(
            '<p class="file-note">⚠️ gvc does not understand this part of the diff. '
            'Showing it exactly as output by git:</p>'
            f'<pre class="unrecognized-lines">{"\n".join(_e(line) for line in fd.unrecognized_lines)}</pre>'
        )

    if fd.status == "binary":
        parts.append('<p style="padding:6px 12px;color:var(--hunk-fg)">Binary file differs</p>')
    elif not fd.hunks:
        no_hunks_message = _no_hunks_message(fd)
        if no_hunks_message is not None:
            parts.append(f'<p style="padding:6px 12px;color:var(--hunk-fg)">{no_hunks_message}</p>')
    else:
        show_cr = _has_mixed_line_endings(fd)
        parts.append('<table class="diff-table"><tbody>')
        for hunk in fd.hunks:
            # Hunk seam row
            parts.append(
                '<tr class="line-hunk">'
                '<td class="ln-old" data-ln=""></td>'
                '<td class="ln-new" data-ln=""></td>'
                f'<td class="content"><span class="line-marker"> </span>{_e(hunk.header)}</td>'
                '</tr>'
            )
            lookalikes = _lookalike_lines(hunk)
            for (line_idx, line) in enumerate(hunk.lines):
                if line.kind == "added":
                    row_class = "line-added"
                    marker = "+"
                elif line.kind == "removed":
                    row_class = "line-removed"
                    marker = "-"
                elif line.kind == "context":
                    row_class = "line-context"
                    marker = " "
                elif line.kind == "noeol":
                    parts.append(
                        '<tr class="line-noeol">'
                        '<td class="ln-old" data-ln=""></td>'
                        '<td class="ln-new" data-ln=""></td>'
                        f'<td class="content"><span class="line-marker"> </span>{_e(line.text)}</td>'
                        '</tr>'
                    )
                    continue
                else:
                    assert_never(line.kind)

                content_html = _render_content(
                    line.text, line.trailing_ws, reveal=line_idx in lookalikes)
                if line.has_cr and (show_cr or _lacks_newline(hunk, line_idx)):
                    content_html += _e("\r")
                parts.append(
                    f'<tr class="{row_class}">'
                    f'<td class="ln-old" data-ln="{_lineno(line.old_lineno)}"></td>'
                    f'<td class="ln-new" data-ln="{_lineno(line.new_lineno)}"></td>'
                    f'<td class="content"><span class="line-marker">{marker}</span>{content_html}</td>'
                    '</tr>'
                )
        parts.append('</tbody></table>')

    parts.append('</details>')
    return "".join(parts)


def _has_mixed_line_endings(fd: FileDiff) -> bool:
    """Whether only some of the lines shown for a file end with CRLF."""
    return len({
        line.has_cr
        for hunk in fd.hunks
        for (i, line) in enumerate(hunk.lines)
        if line.kind != "noeol" and not _lacks_newline(hunk, i)
    }) > 1


def _lacks_newline(hunk: Hunk, line_idx: int) -> bool:
    next_lines = hunk.lines[line_idx + 1 : line_idx + 2]
    return len(next_lines) == 1 and next_lines[0].kind == "noeol"


def _lookalike_lines(hunk: Hunk) -> set[int]:
    """
    Return the indexes of removed and added lines which would look the same as
    each other despite being different.
    """
    lookalikes: set[int] = set()
    # Compare the lines in each run of removed and added lines
    removed: list[int] = []
    added: list[int] = []
    def end_run() -> None:
        if removed and added:
            (removed_texts, added_texts) = (
                _texts_by_appearance(hunk.lines, idxs) for idxs in (removed, added)
            )
            for idx in removed + added:
                key = appearance(hunk.lines[idx].text, _TAB_SIZE)
                if key in removed_texts and key in added_texts and removed_texts[key] != added_texts[key]:
                    lookalikes.add(idx)
        removed.clear()
        added.clear()
    for (i, line) in enumerate(hunk.lines):
        if line.kind == "removed":
            removed.append(i)
        elif line.kind == "added":
            added.append(i)
        elif line.kind == "context":
            end_run()
    end_run()
    return lookalikes


def _texts_by_appearance(lines: list[LineDiff], idxs: list[int]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for i in idxs:
        result.setdefault(appearance(lines[i].text, _TAB_SIZE), set()).add(lines[i].text)
    return result


def _no_hunks_message(fd: FileDiff) -> str | None:
    """
    Explain why a file has no hunks,
    or return None if other notes already describe the file completely.
    """
    if fd.unrecognized_lines:
        return None
    if fd.content_changed:
        return "Content changes not shown by git"
    if fd.status in ("added", "deleted"):
        return "Empty file"
    if fd.status in ("renamed", "copied"):
        return "No content changes"
    if _mode_message(fd) is not None:
        return None
    # NOTE: Not expected in practice. Git named the file but reported nothing about it.
    return "No changes reported by git"


def _mode_message(fd: FileDiff) -> str | None:
    """Describe any file mode that a reviewer should know about."""
    if fd.old_mode is not None and fd.new_mode is not None:
        return f"Mode changed: {_describe_mode(fd.old_mode)} → {_describe_mode(fd.new_mode)}"
    if fd.new_mode is not None and fd.new_mode != _REGULAR_FILE_MODE:
        return f"New file mode: {_describe_mode(fd.new_mode)}"
    return None


_REGULAR_FILE_MODE = "100644"
_MODE_DESCRIPTIONS = {
    "100755": "executable",
    "120000": "symbolic link",
    "160000": "submodule",
}


def _describe_mode(mode: str) -> str:
    description = _MODE_DESCRIPTIONS.get(mode)
    return f"{mode} ({description})" if description is not None else mode



# ------------------------------------------------------------------------------
# Utility: Asset Loading

_JS_FILES = ("diff.js", "diff-reorder.js")


@cache
def _assets() -> tuple[str, str, str]:
    _CSS = _load_asset("diff.css")
    _JS = "\n\n".join(_load_asset(name) for name in _JS_FILES)
    _HTML_TEMPLATE = _load_asset("diff.html")
    return _CSS, _JS, _HTML_TEMPLATE


def _load_asset(name: str) -> str:
    pkg = importlib.resources.files("gvc") / "assets" / name
    return pkg.read_text(encoding="utf-8")


# ------------------------------------------------------------------------------
# Utility: HTML

def _e(text: str, *, reveal: bool = False) -> str:
    """HTML-escape a string, labeling any hidden characters."""
    # NOTE: Labels contain only ASCII markup so must be added after escaping
    return label_hidden_chars(html.escape(text, quote=False), _render_hidden_char, reveal=reveal)


def _render_hidden_char(char: str, label: str) -> str:
    # NOTE: The label is rendered with a CSS pseudo-element,
    #       and diff.js replaces it with the original character when copied
    return (
        f'<span class="hidden-char" data-label="{label}" '
        f'data-code="{ord(to_copyable(char))}" title="{describe(char)}"></span>'
    )


def _e_attr(text: str) -> str:
    """
    HTML-escape a string for use inside a quoted attribute value,
    labeling any hidden characters.
    """
    return label_hidden_chars(html.escape(text, quote=True), lambda _, label: f"[{label}]")


def _lineno(n: int | None) -> str:
    return str(n) if n is not None else ""


def _render_content(text: str, trailing_ws: bool, *, reveal: bool = False) -> str:
    """
    Return HTML for a content cell: escape, expand tabs, optionally
    wrap trailing whitespace in a highlight span.

    If reveal then label tabs and other characters that make lines that differ
    look the same.
    """
    expanded = text if reveal else _expand_tabs(text)
    if trailing_ws or reveal:
        stripped = expanded.rstrip(" ")
        ws = expanded[len(stripped):]
        return _e(stripped, reveal=reveal) + f'<span class="trailing-ws">{_e(ws)}</span>'
    return _e(expanded)


_TAB_SIZE = 4


def _expand_tabs(text: str, tabsize: int = _TAB_SIZE) -> str:
    """Expand tabs to spaces (4-column per macOS convention)."""
    return text.expandtabs(tabsize)


# ------------------------------------------------------------------------------
