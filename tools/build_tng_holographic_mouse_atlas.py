"""Regenerate the shipped 33-channel TNG optical atlas using Chromium.

Run from the repository: python -m tools.build_tng_holographic_mouse_atlas
The runtime needs neither Playwright nor the generator. PNG bytes may vary
with the Chromium version; the optical source and output dimensions are fixed.
"""
from pathlib import Path
import json
from playwright.sync_api import sync_playwright
from tools.mcel_phase2b_browser import launch_semantic_browser

ROOT = Path(__file__).resolve().parents[1]
CHROME = ROOT / 'main_computer/web/applications/scripts/mcel-semantic-chrome-presentation-law.js'
SOURCE = ROOT / 'tools/tng_holographic_mouse_atlas.js'
START = '  // BEGIN GENERATED TNG HOLOGRAPHIC ATLAS\n'
END = '  // END GENERATED TNG HOLOGRAPHIC ATLAS\n'


def main():
    with sync_playwright() as pw:
        browser, launcher = launch_semantic_browser(pw)
        try:
            urls = browser.new_page().evaluate(SOURCE.read_text(encoding='utf-8'))
        finally:
            browser.close()
    if len(urls) != 33 or len(set(urls)) != 33 or not all(
        u.startswith('data:image/png;base64,') for u in urls
    ):
        raise RuntimeError('Incomplete optical atlas')
    source = CHROME.read_text(encoding='utf-8')
    if source.count(START) != 1 or source.count(END) != 1:
        raise RuntimeError('Expected exactly one generated atlas block')
    before, rest = source.split(START)
    _, after = rest.split(END)
    atlas = ('  const holographicMouseAtlas = Object.freeze([\n' +
             ',\n'.join('    ' + json.dumps(u) for u in urls) + '\n  ]);\n')
    CHROME.write_text(before + START + atlas + END + after, encoding='utf-8')
    print(f'TNG_HOLOGRAPHIC_ATLAS PASS channels=33 browser={launcher}')


if __name__ == '__main__':
    main()
