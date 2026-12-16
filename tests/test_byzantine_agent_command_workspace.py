"""BA command workspace: check actual generated MCEL at the reported window size."""
import os
import shutil

import pytest

from tools.byzantine_agent_smoke import Host, dispatch


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST') != '1', reason='Opt-in Chromium acceptance')
def test_command_workspace_compact_and_interactive(tmp_path):
    from playwright.sync_api import sync_playwright, expect

    host = Host(tmp_path)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=shutil.which('chromium'))
            try:
                page = browser.new_page(viewport={'width': 1272, 'height': 585})
                page.on('dialog', lambda dialog: dialog.accept())
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))

                def fixture(source, request):
                    try:
                        return dict(ok=True, data=dispatch(request['operation'], request['arguments'], tmp_path, host.manager))
                    except Exception as error:
                        return dict(ok=False, data={'error': str(error)})

                page.expose_binding('fixtureDispatch', fixture)
                page.set_content(host.html.decode().replace('<head>', '<head><script>window.fetch=async(path,opts)=>{const r=await window.fixtureDispatch(JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>', 1), wait_until='load')
                assert page.evaluate('window.__baReady')
                page.locator('[name=design]').select_option('wec-single')
                page.locator('[name=rounds]').fill('2')
                page.get_by_role('button', name='Run experiment').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('WAITING_INPUT · 1 / 4')
                page.wait_for_timeout(150)
                conversation = page.locator('.mi-circ-panel')
                box = conversation.bounding_box()
                assert box['height'] >= 350
                query = page.locator('[data-selected-message=true][data-message-role=request]')
                answer = page.locator('[data-selected-message=true][data-message-role=response]')
                assert query.bounding_box()['y'] >= box['y'] - 2
                assert answer.bounding_box()['y'] + answer.bounding_box()['height'] <= box['y'] + box['height'] + 2
                next_button = page.get_by_role('button', name='Next query', exact=True)
                assert next_button.bounding_box()['x'] >= box['x'] + box['width']
                assert page.evaluate('''() => {const p=document.querySelector('.mi-circ-panel'); const controls=document.querySelector('[data-mcel-zone=controls]');return controls.scrollHeight<=controls.clientHeight+2 && getComputedStyle(p.closest('[data-mcel-zone=workspace]')).overflowY==='hidden';}''')
                provenance = answer.locator('.mi-chat-provenance')
                assert not provenance.evaluate('e=>e.open')
                provenance.locator('summary').click()
                expect(provenance).to_contain_text('No operational RAG')
                assert provenance.evaluate('e=>e.open')
                provenance.locator('summary').click()
                next_button.click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('WAITING_INPUT · 2 / 4')
                page.set_viewport_size({'width': 650, 'height': 800})
                page.wait_for_timeout(150)
                assert conversation.bounding_box()['height'] >= 200
                expect(next_button).to_be_visible()
                page.set_viewport_size({'width': 1272, 'height': 585})
                page.get_by_role('button', name='Experimental Setup', exact=True).click()
                expect(page.locator('[name=rounds]')).to_have_value('2')
                page.get_by_role('button', name='Live Observation And Replay', exact=True).click()
                expect(next_button).to_be_visible()
                assert not errors
            finally:
                browser.close()
    finally:
        host.close()
