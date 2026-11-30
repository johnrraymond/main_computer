"""The Calculator and other MCEL applications load the same background CSS."""
from pathlib import Path

from main_computer.mcel_calculator_expanded_host import render_expanded_page
from main_computer.mcel_semantic_other_apps_host import CSS as WORKBENCH_CSS

ROOT = Path(__file__).resolve().parents[1]
STYLE = "main_computer/web/applications/styles/mcel-semantic-workbench.css"


def test_calculator_does_not_read_expert_css(monkeypatch):
    assert WORKBENCH_CSS == STYLE
    assert not (ROOT / "main_computer/web/applications/styles/mcel-semantic-expert.css").exists()
    original = Path.read_text
    seen = []

    def read(path, *args, **kwargs):
        if path.name == "mcel-semantic-expert.css":
            raise AssertionError("Calculator loaded the obsolete Expert background CSS")
        if path.name == "mcel-semantic-workbench.css":
            seen.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    html = render_expanded_page(ROOT, promoted=True)
    assert len(seen) == 1
    assert "Semantic Calculator" in html or "Main Computer Calculator" in html
    assert "Semantic Calculator ready" in html


def test_unified_background_scopes_do_not_overlap():
    css = (ROOT / STYLE).read_text(encoding="utf8")
    assert "/* Calculator semantic background rules (formerly expert.css). */" in css
    assert ":where(body.mcel-workbench-page)" in css
    assert ":where(body.mcel-expert-page)" in css
    assert "html:has(> body.mcel-workbench-page){color-scheme:dark}" in css
    assert "body.mcel-expert-page" in css


def test_calculator_first_paint_is_dark_before_runtime_mount():
    from io import BytesIO
    from PIL import Image
    from playwright.sync_api import sync_playwright
    from tools.mcel_patch14_7_capability_negotiation_frob import _chrome

    html = render_expanded_page(ROOT, promoted=True)
    # Stop before the IR and operational scripts: this is the canvas that
    # the browser may paint while the remainder of the page is loading.
    prefix, marker, _ = html.partition('<script id="mcel-expanded-ir"')
    assert marker
    with sync_playwright() as p:
        browser = _chrome(p, None)
        try:
            page = browser.new_page(viewport={"width": 640, "height": 480},
                                    color_scheme="light")
            page.set_content(prefix + "</body></html>")
            assert not page.evaluate("Boolean(window.__mcelExpanded)")
            pixel = Image.open(BytesIO(page.screenshot())).convert("RGB").getpixel((320, 240))
            assert max(pixel) < 128, pixel
        finally:
            browser.close()
