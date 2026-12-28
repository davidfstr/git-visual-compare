"""
Tests that a diff window's Content Security Policy limits the harm from
an HTML injection vulnerability, if there was one.

See doc/SECURITY_MODEL.md.
"""

from collections.abc import Callable
from contextlib import closing
from gvc.renderer import render
from harness.app import GvcApp
from harness.diff_fixture import (
    DiffFixture, make_diff_fixture, make_large_diff_fixture,
)
from harness.playwrightkit import expect
import pytest
import re
import time


def test_given_html_is_injected_then_cannot_run_scripts_or_access_network(
    gvc_app: GvcApp,
    diff_fixture: DiffFixture,
) -> None:
    page = gvc_app.page(gvc_app.run_cli(diff_fixture.args, cwd=diff_fixture.repo))
    expect(page.locator("#file-0")).to_be_visible()

    # NOTE: Uses only data: URLs, so that nothing is contacted if the policy fails
    page.evaluate("""() => {
        window.ran = [];
        window.blocked = [];
        document.addEventListener("securitypolicyviolation", (e) => {
            window.blocked.push(e.effectiveDirective);
        });
        document.body.insertAdjacentHTML("beforeend", `
            <img src="data:," onerror="window.ran.push('handler')">
            <a id="injected-link" href="javascript:window.ran.push('url')">x</a>
            <iframe srcdoc="<script>parent.ran.push('iframe')</` + `script>"></iframe>
        `);
        document.getElementById("injected-link").click();
        const script = document.createElement("script");
        script.textContent = "window.ran.push('script')";
        document.body.append(script);
        fetch("data:,x").then(() => window.ran.push("fetch"), () => {});
        return true;
    }""")

    # Wait for every kind of access to be blocked
    deadline = time.monotonic() + 3.0
    blocked: object = None
    while time.monotonic() < deadline:
        blocked = page.evaluate("() => window.blocked")
        assert isinstance(blocked, list)
        if {"img-src", "connect-src", "script-src-attr", "script-src-elem"} <= set(blocked):
            break
        time.sleep(0.1)
    else:
        raise AssertionError(f"Not everything was blocked. {blocked=}")
    assert page.evaluate("() => window.ran") == []


@pytest.mark.parametrize("make_fixture", [make_diff_fixture, make_large_diff_fixture])
def test_controls_within_diff_content_still_work(
    gvc_app: GvcApp,
    make_fixture: Callable[[], DiffFixture],
) -> None:
    with closing(make_fixture()) as fixture:
        page = gvc_app.page(gvc_app.run_cli(fixture.args, cwd=fixture.repo))
        if make_fixture is make_large_diff_fixture:
            page.locator("#large-diff-gate a").click()
        expect(page.locator("#file-0")).to_be_visible()

        def open_states() -> object:
            return page.evaluate(
                "() => [...new Set([...document.querySelectorAll('details.file-section')].map((d) => d.open))]"
            )

        page.evaluate("() => { document.querySelector('.outline-ctrl-btn[data-open=false]').click(); return true; }")
        assert open_states() == [False]
        page.evaluate("() => { document.querySelector('.outline-ctrl-btn[data-open=true]').click(); return true; }")
        assert open_states() == [True]

        page.locator("#file-1 > summary .reviewed-check").click()
        assert page.evaluate("() => document.getElementById('file-1').open") is False
        page.locator("#file-1 > summary .reviewed-check").click()
        assert page.evaluate("() => document.getElementById('file-1').open") is True


def test_script_nonce_is_unpredictable() -> None:
    nonces = {_script_nonce(render([])) for _ in range(10)}
    assert len(nonces) == 10


def test_script_is_located_before_any_diff_content() -> None:
    # Otherwise an injected unclosed <script> tag could absorb the nonce
    html = render([])
    assert html.index("<script") < html.index("<body>")
    assert html.count("<script") == 1


def _script_nonce(html: str) -> str:
    (policy_nonce,) = re.findall(r"'nonce-([^']+)'", html)
    (script_nonce,) = re.findall(r'<script nonce="([^"]+)">', html)
    assert isinstance(script_nonce, str)
    assert policy_nonce == script_nonce
    return script_nonce
