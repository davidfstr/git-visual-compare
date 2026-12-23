"""Tests that usage of the "gvc" command line utility behaves correctly."""

from harness.app import GvcApp
from harness.diff_fixture import DiffFixture
from harness.sandbox import GvcSandbox
import os
import platform
import pytest
import sys
from unittest.mock import patch


_IN_SEATBELT_SANDBOX = (
    # Claude Code's own sandbox
    (os.environ.get("CLAUDECODE") == "1" and os.environ.get("SANDBOX_RUNTIME") == "1") or
    # Agent Safehouse, configured by ./.safehouse.
    # Safehouse sets this variable so that tools can detect its sandbox:
    # https://github.com/eugene1g/agent-safehouse/pull/38
    os.environ.get("APP_SANDBOX_CONTAINER_ID") == "agent-safehouse"
)


# === Test: Application: Lifecycle ===

def test_when_run_on_non_macos_then_exits_with_message() -> None:
    # Pop gvc.cli so it re-imports fresh inside the patched context.
    # This ensures top-level pyobjc imports (absent on non-macOS) are also simulated.
    saved = sys.modules.pop("gvc.cli", None)
    try:
        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(sys.modules, {"AppKit": None, "Foundation": None}),
            pytest.raises(SystemExit) as exc_info,
        ):
            import gvc.cli
            gvc.cli.main()
    finally:
        sys.modules.pop("gvc.cli", None)
        if saved is not None:
            sys.modules["gvc.cli"] = saved

    assert exc_info.value.code == "gvc: requires macOS."


def test_when_gvc_run_in_terminal_given_no_gui_running_then_starts_gui_and_opens_new_diff_window(
    subtests: pytest.Subtests,
    diff_fixture: DiffFixture,
) -> None:
    # NOTE: On a fresh CI runner, Gatekeeper/Launch Services registration
    #       of the freshly created bundle plus pyobjc framework imports can take
    #       >5s before the first window appears.
    COLD_START_TIMEOUT = 15.0
    
    with subtests.test(gui_type='source'):
        with GvcSandbox() as sandbox, GvcApp(sandbox) as app:
            app.run_cli(diff_fixture.args, cwd=diff_fixture.repo, timeout=COLD_START_TIMEOUT)
            app.wait_for_windows(1)

    with subtests.test(gui_type='stub_app'):
        if _IN_SEATBELT_SANDBOX:
            # It is difficult to get the `open` command used by enable_stub_app()
            # to operate correctly inside a Seatbelt sandbox:
            # - Claude Code's Seatbelt sandbox cannot be configured with
            #   the `(allow lsopen)` rule that `open` needs
            # - ./.safehouse does not provide an unknown set of
            #   Mach IPC permissions needed for `open` to forward env vars
            #   to what it launches
            pytest.skip('cannot test "open" inside Seatbelt sandbox')
        with GvcSandbox().enable_stub_app() as sandbox, GvcApp(sandbox) as app:
            app.run_cli(diff_fixture.args, cwd=diff_fixture.repo, timeout=COLD_START_TIMEOUT)
            app.wait_for_windows(1)

            # Ensure not running under Rosetta, which slows launch considerably
            assert app.gui_machine() == platform.machine()

    with subtests.test(gui_type='bundled_app'):
        # TODO: Build .app with PyInstaller. Ensure its bundled GUI works.
        pytest.skip('not yet automated')


def test_when_gvc_run_in_terminal_given_gui_running_then_opens_new_diff_window_in_existing_gui(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    gvc_app.wait_for_windows(1)

    gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    gvc_app.wait_for_windows(2)


@pytest.mark.skip('not yet automated')
def test_when_gvc_gui_running_when_press_command_q_then_gui_quits() -> None:
    pass


# === Test: Git Diff Options ===

# NOTE: Most of the following "git diff ..." examples are documented in
#       the README and therefore must continue to work

@pytest.mark.skip('not yet automated')
def test_can_show_diff_of_working_tree() -> None:
    # Command: gvc
    pass


@pytest.mark.skip('not yet automated')
def test_can_show_diff_of_staged_changes() -> None:
    # Command: gvc --cached
    pass


@pytest.mark.skip('not yet automated')
def test_can_show_diff_of_individual_commit() -> None:
    # Command: gvc HEAD~1 HEAD
    pass


@pytest.mark.skip('not yet automated')
def test_can_show_diff_of_commit_range() -> None:
    # Command: gvc HEAD~3 HEAD
    pass


@pytest.mark.skip('not yet automated')
def test_can_show_diff_between_arbitrary_commits() -> None:
    # Command: gvc abc123 def456
    pass


@pytest.mark.skip('not yet automated')
def test_can_show_diff_limited_to_specific_files_or_directories() -> None:
    # Command: gvc HEAD~1 HEAD -- src/foo.py
    pass


@pytest.mark.skip('not yet automated')
def test_can_show_diff_ignoring_whitespace() -> None:
    # Command: gvc -w HEAD~1 HEAD
    pass


@pytest.mark.skip('not yet automated')
def test_can_show_diff_with_additional_context_lines() -> None:
    # Command: gvc -U20 HEAD~1 HEAD
    pass
