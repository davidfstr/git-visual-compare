"""Tests that usage of the "gvc" command line utility behaves correctly."""

from collections.abc import Iterator
from contextlib import contextmanager
import gvc
import gvc.cli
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


# === Test: Version ===

def test_when_run_with_version_option_then_prints_version_and_exits_without_running_git_diff(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with (
        patch.object(sys, "argv", ["gvc", "--version"]),
        patch("gvc.cli.subprocess.run") as run,
        patch("gvc.cli.subprocess.Popen") as popen,
    ):
        gvc.cli.main()

    assert capsys.readouterr().out == f"gvc {gvc.__version__}\n"
    run.assert_not_called()
    popen.assert_not_called()


def test_when_run_with_version_option_on_non_macos_then_prints_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with _non_macos_simulated(), patch.object(sys, "argv", ["gvc", "--version"]):
        import gvc.cli
        gvc.cli.main()

    assert capsys.readouterr().out == f"gvc {gvc.__version__}\n"


def test_given_version_is_a_file_path_when_run_then_passes_it_to_git_diff() -> None:
    # Command: gvc -- --version
    with (
        patch.object(sys, "argv", ["gvc", "--", "--version"]),
        patch("gvc.cli.subprocess.run") as run,
        pytest.raises(SystemExit) as exc_info,
    ):
        # Simulate failure of git, so that no GUI is launched
        run.return_value.returncode = 129
        run.return_value.stderr = b""
        gvc.cli.main()

    assert exc_info.value.code == 129
    assert run.call_args.args[0] == [*gvc.cli.GIT_DIFF_COMMAND, "--", "--version"]


# === Test: Application: Lifecycle ===

def test_when_run_on_non_macos_then_exits_with_message() -> None:
    with _non_macos_simulated(), pytest.raises(SystemExit) as exc_info:
        import gvc.cli
        gvc.cli.main()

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


# === Utility ===

@contextmanager
def _non_macos_simulated() -> Iterator[None]:
    """
    Context in which the current platform appears to not be macOS.

    Callers must import gvc.cli inside this context.
    """
    # Pop gvc.cli so it re-imports fresh inside the patched context.
    # This ensures top-level pyobjc imports (absent on non-macOS) are also simulated.
    saved = sys.modules.pop("gvc.cli", None)
    try:
        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(sys.modules, {"AppKit": None, "Foundation": None}),
        ):
            yield
    finally:
        sys.modules.pop("gvc.cli", None)
        if saved is not None:
            sys.modules["gvc.cli"] = saved


# === Test: Untrusted Repository ===

@pytest.mark.parametrize("python_path", [
    None,
    # Has empty entries, which mean the current directory
    os.pathsep,
])
def test_given_repository_contains_python_modules_when_gui_launched_then_does_not_import_them(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
    python_path: str | None,
) -> None:
    # Don't depend on the PYTHONPATH of the developer's shell
    gvc_app.sandbox.env.pop("PYTHONPATH", None)
    if python_path is not None:
        gvc_app.sandbox.env["PYTHONPATH"] = python_path

    # NOTE: Must be a module that is imported by the GUI but not by the CLI,
    #       because the test harness itself launches the CLI using "python -m"
    marker = diff_fixture.repo / "was_imported"
    (diff_fixture.repo / "webview.py").write_text(f"open({str(marker)!r}, 'w').close()\n")

    try:
        gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo)
    except TimeoutError:
        pass  # GUI crashed because it imported the wrong module
    assert not marker.exists()
