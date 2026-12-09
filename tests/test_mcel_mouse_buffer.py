"""MCEL shared host mouse acquisition and real browser clipboard witness."""
from pathlib import Path
import shutil
import pytest

ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT / 'main_computer/web/applications/scripts/mcel-mouse-buffer.js'


def test_all_canonical_hosts_receive_shared_mouse_service():
    from main_computer.mcel_applications_registry import SEMANTIC_APPS, attach_inert_presentation
    from main_computer.mcel_calculator_expanded_host import render_expanded_page
    from main_computer.mcel_chat_console_host import render_chat_console_page
    from main_computer.mcel_document_candidate_host import render_document_candidate
    from main_computer.mcel_email_application import render_email_page
    from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
    from main_computer.mcel_semantic_other_apps_host import render_semantic_page
    from main_computer.mcel_slh_application import render_slh_page
    from main_computer.mcel_terminal_application import render_terminal_page
    from main_computer.mcel_wallet_application import render_wallet_page
    from main_computer.mcel_worker_application import render_worker_page
    renders = {
        'calculator': (lambda: render_expanded_page(ROOT, promoted=True), 'mcel-expanded-root'),
        'chat-console': (lambda: render_chat_console_page(ROOT, promoted=True), 'chat-console-app'),
        'code-editor': (lambda: render_semantic_page('code-editor', ROOT, promoted=True), 'mcel-workbench'),
        'file-explorer': (lambda: render_semantic_page('file-manager', ROOT, promoted=True), 'mcel-workbench'),
        'task-manager': (lambda: render_semantic_page('task-manager', ROOT, promoted=True), 'mcel-workbench'),
        'document': (lambda: render_document_candidate(ROOT), 'mcel-workbench'),
        'email': (lambda: render_email_page(ROOT), 'mcel-workbench'),
        'onlyoffice': (lambda: render_onlyoffice_page(ROOT), 'mcel-onlyoffice-root'),
        'slh': (lambda: render_slh_page('overview', ROOT), 'mcel-workbench'),
        'terminal': (lambda: render_terminal_page(ROOT), 'mcel-workbench'),
        'wallet': (lambda: render_wallet_page(ROOT), 'mcel-workbench'),
        'worker': (lambda: render_worker_page(ROOT, canonical=True), 'mcel-workbench'),
    }
    assert set(renders) == SEMANTIC_APPS
    for app, (render, root) in renders.items():
        html = render()
        assert html.count('window.McelMouseBuffer.install(') == 1, app
        assert f'"appId":"{app}","rootId":"{root}"' in html, app
        assert ASSET.read_text(encoding='utf-8') in html, app
    page = '<html><head></head><body><div id="app"></div></body></html>'
    assert 'McelMouseBuffer' not in attach_inert_presentation(page, ROOT, 'task-manager', 'app', promoted=False)
    assert 'McelMouseBuffer' not in attach_inert_presentation(page, ROOT, 'desktop', 'app', promoted=True)


def test_mouse_buffer_real_iframe_clipboard_and_native_controls():
    pw = pytest.importorskip('playwright.sync_api')
    child = '''<style>body{font:24px monospace} #target,#other{display:inline-block}</style>
      <main id="app" data-mcel-semantic-chrome="chrome-tng-side-rails">
      <div id="row" data-record-key="a"><span id="target">Alpha bravo charlie</span></div>
      <div><span id="other">Delta echo foxtrot</span></div>
      <button id="control">Control</button><input id="edit" value="native input">
      <div contenteditable="true" id="editor">Native editor</div>
      </main><script>window.clicks=0;row.onclick=()=>clicks++;control.onclick=()=>clicks+=10;</script>
      <script>''' + ASSET.read_text(encoding='utf-8') + '''</script>
      <script>McelMouseBuffer.install(app,'task-manager')</script>'''
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=shutil.which('chromium') or None)
        try:
            page = browser.new_page()
            page.set_content('<iframe id="frame" width="850" height="400"></iframe><input id="witness">')
            page.locator('#frame').evaluate('(el,html)=>el.srcdoc=html', child)
            loc = page.frame_locator('#frame')
            loc.locator('#target').wait_for()
            frame = page.frames[1]
            def drag(selector):
                rect = loc.locator(selector).bounding_box()
                y = rect['y'] + rect['height']/2
                page.mouse.move(rect['x']+1, y)
                page.mouse.down()
                page.mouse.move(rect['x']+rect['width']-1, y, steps=12)
                page.mouse.up()
            def inspect():
                return frame.evaluate('McelMouseBuffer.get().inspect()')
            def paste_witness():
                page.locator('#witness').fill('')
                page.locator('#witness').focus()
                page.keyboard.press('Control+v')
                return page.locator('#witness').input_value()
            drag('#target')
            assert inspect()['text'] == 'Alpha bravo charlie'
            assert inspect()['nativeSelection'] == '' and inspect()['sourceStillVisible']
            assert frame.evaluate('clicks') == 0
            assert frame.evaluate("getComputedStyle(target,'::highlight(mcel-mouse-buffer)').textDecorationColor") == 'rgb(232, 188, 88)'
            assert frame.evaluate("getComputedStyle(target,'::highlight(mcel-mouse-buffer)').textDecorationThickness") == '1px'
            page.keyboard.press('Control+c')
            assert paste_witness() == 'Alpha bravo charlie'
            drag('#other')
            assert inspect()['text'] == 'Delta echo foxtrot'
            assert paste_witness() == 'Alpha bravo charlie'  # acquisition never writes clipboard
            loc.locator('#control').click()
            assert frame.evaluate('clicks') == 10
            assert inspect()['text'] == 'Delta echo foxtrot'
            frame.evaluate("app.setAttribute('data-mcel-semantic-chrome','chrome-vulcan')")
            assert frame.evaluate("getComputedStyle(other,'::highlight(mcel-mouse-buffer)').textDecorationColor") == 'rgb(57, 127, 223)'
            assert inspect()['text'] == 'Delta echo foxtrot'
            frame.evaluate("other.textContent='replacement' ")
            assert not inspect()['sourceStillVisible'] and inspect()['text'] == 'Delta echo foxtrot'
            page.keyboard.press('Control+c')
            assert paste_witness() == 'Delta echo foxtrot'
            loc.locator('#edit').click()
            page.keyboard.press('Control+a')
            page.keyboard.press('Control+c')
            assert paste_witness() == 'native input'
            assert inspect()['text'] == 'Delta echo foxtrot'
            loc.locator('#target').click()
            assert not inspect()['populated'] and frame.evaluate('clicks') == 11
            drag('#target')
            page.keyboard.press('Escape')
            assert not inspect()['populated']
            frame.evaluate('McelMouseBuffer.get().destroy()')
            assert frame.evaluate("!McelMouseBuffer.get() && !CSS.highlights.has('mcel-mouse-buffer') && !app.hasAttribute('data-mcel-mouse-buffer')")
        finally:
            browser.close()
