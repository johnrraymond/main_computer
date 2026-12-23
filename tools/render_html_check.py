"""Render gate: authored HTML must be rendered, screenshotted, and
checked for visible graph elements before delivery. Fails loudly
if screenshot cannot be produced or no SVG/bar elements exist.
Usage: python -u -m tools.render_html_check <report.html> [out.png]
"""
import sys
from pathlib import Path


def render_check(html_path, out_png=None):
    html_path = Path(html_path)
    text = html_path.read_text(encoding="utf-8")
    checks = {
        "has_svg_or_bars": ("<svg" in text or "background:#" in text),
        "has_numbers": any(ch.isdigit() for ch in text),
    }
    out = Path(out_png) if out_png else html_path.with_suffix(".png")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1100, "height": 1000})
            page.goto(html_path.resolve().as_uri())
            page.wait_for_timeout(400)
            checks["svg_count"] = page.locator("svg").count()
            checks["rect_count"] = page.locator("svg rect").count()
            page.screenshot(path=str(out), full_page=False)
            browser.close()
        checks["screenshot"] = str(out.resolve())
        checks["screenshot_exists"] = out.exists() and out.stat().st_size > 1000
    except Exception as exc:
        checks["screenshot_error"] = f"{type(exc).__name__}: {exc}"
        checks["screenshot_exists"] = False
    passed = (checks["has_svg_or_bars"] and checks["has_numbers"]
              and checks["screenshot_exists"])
    return {"checks": checks, "verdict": "PASS" if passed else "FAIL"}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: python -u -m tools.render_html_check <report.html> [out.png]")
        return 2
    result = render_check(argv[0], argv[1] if len(argv) > 1 else None)
    print(result)
    print(f"RENDER CHECK {result['verdict']}")
    return 0 if result["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
