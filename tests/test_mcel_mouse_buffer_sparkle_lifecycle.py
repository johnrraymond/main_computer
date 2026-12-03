"""The TNG acquisition signal must survive shared mount lifecycle changes."""
from pathlib import Path
import shutil
from playwright.sync_api import sync_playwright

ASSET = Path(__file__).resolve().parents[1] / 'main_computer/web/applications/scripts/mcel-mouse-buffer.js'


def test_acquisition_signal_and_release():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=shutil.which('chromium') or None)
        try:
            page = browser.new_page()
            page.set_content('<main id="app"><span id="text" style="font:24px monospace">Alpha bravo charlie</span><button id="control">Control</button></main>')
            page.add_script_tag(path=str(ASSET))
            assert page.evaluate("!!McelMouseBuffer.install(app,'task-manager')")
            def state():
                return page.evaluate("[app.getAttribute('data-mcel-mouse-buffer'),app.getAttribute('data-mcel-mouse-buffer-dragging')]")
            rect = page.locator('#text').bounding_box()
            x, y = rect['x'] + 2, rect['y'] + rect['height']/2
            def start():
                page.mouse.move(x, y)
                page.mouse.down()
                assert state() == ['acquiring', None]
                page.mouse.move(x+2, y)
                assert state() == ['acquiring', None]
                page.mouse.move(x+100, y, steps=5)
                assert state() == ['acquiring', 'true']
            assert state() == ['ready', None]
            start()
            page.mouse.up()
            assert state() == ['ready', None]
            assert page.evaluate('McelMouseBuffer.get().inspect().populated')
            start()
            page.keyboard.press('Escape')
            assert state() == ['ready', None]
            page.mouse.up()
            start()
            page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}))")
            assert state() == ['ready', None]
            assert page.evaluate('!!McelMouseBuffer.get()')
            page.mouse.up()
            start()
            assert page.evaluate('McelMouseBuffer.release(app)')
            assert state() == [None, None]
            assert page.evaluate("!McelMouseBuffer.get()&&!CSS.highlights.has('mcel-mouse-buffer')")
            page.mouse.up()
            assert page.evaluate("!!McelMouseBuffer.install(app,'task-manager')")
            start()
            page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:false}))")
            assert state() == [None, None]
            page.mouse.up()
            assert page.evaluate('!McelMouseBuffer.get()')
        finally:
            browser.close()
