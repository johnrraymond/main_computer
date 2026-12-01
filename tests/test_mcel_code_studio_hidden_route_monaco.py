"""Route isolation after retirement of the duplicate Studio controller."""
from pathlib import Path

from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from tools.mcel_code_editor_functional_parity_frob import candidate_html, click
from tools.mcel_phase2b_browser import launch_semantic_browser
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def test_code_editor_route_has_no_legacy_studio_mount():
    shell = (ROOT / "main_computer/web/applications.html").read_text()
    other = render_semantic_page("task-manager", ROOT, promoted=True)
    assert "applications/scripts/code-editor-mcel-studio.js" not in shell
    assert "window.MainComputerCodeStudio =" not in other
    assert 'id="code-editor-app"' not in other
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={"width": 1272, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.set_content(candidate_html(ROOT))
            assert page.locator("#mcel-workbench-status").inner_text() == "Semantic candidate ready"
            assert page.evaluate("typeof window.MainComputerCodeStudio") == "undefined"
            assert page.locator("#code-editor-app").count() == 0
            click(page, "list-files")
            page.locator('[data-record-key="src"] button').click()
            page.locator('[data-record-key="src/a.js"] button').click()
            page.locator('[data-fake-monaco-path="src/a.js"]').wait_for()
            assert page.evaluate("window.__editorMonacoMounts.filter(x=>x.path==='src/a.js').length") == 1
            assert not errors, errors
        finally:
            browser.close()
