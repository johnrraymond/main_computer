"""Canonical Chat Console authority and removal of the desktop duplicate mount."""
from pathlib import Path
import json
from main_computer.mcel_application_authority import audit
from main_computer.mcel_chat_console_host import render_chat_console_page
from tools.mcel_requirements_registry import build_registry, build_lab_payload
from tools.mcel_sanity_check import _extract_browser_payload
ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'main_computer/web/applications'

def test_only_canonical_notebook_mount_survives():
    shell = (WEB.parent/'applications.html').read_text()
    route = (WEB/'scripts/app-routing.js').read_text()
    assert '@include applications/apps/chat-console.html' not in shell
    assert 'id="chat-console-app"' not in shell
    assert 'initChatConsoleApp()' not in route
    assert 'chatConsoleApp.style.display' not in route
    assert '"chat-console"' in route.split('const semanticCanonicalApps = new Set(',1)[1].split(');',1)[0]
    assert not (WEB/'apps/chat-console.html').exists()
    for f in ('application.js','application.html'):
        assert not (ROOT/'tools/fixtures/mcel_semantic_chat_console'/f).exists()
    html = render_chat_console_page(ROOT,promoted=True)
    assert html.count('id="chat-console-app"') == 1
    assert html.count('id="chat-console-notebook"') == 1
    for lang in ('js','python','basic'):
        assert shell.count(f'id="chat-console-{lang}-worker-source"') == 1
        assert html.count(f'id="chat-console-{lang}-worker-source"') == 1
        assert f'@include applications/scripts/chat-console-{lang}-worker.js' in shell

def test_enrollment_is_source_derived_and_not_certification():
    assert not [f for f in audit(ROOT)['findings'] if f['appId']=='chat-console']
    registry=build_registry(ROOT); assert registry.valid, registry.errors
    actual=_extract_browser_payload((WEB/'scripts/mcel-requirements-registry.js').read_text())
    expected=build_lab_payload(registry)
    assert actual['app_contracts']['chat-console']==expected['app_contracts']['chat-console']
    contract = actual['app_contracts']['chat-console']
    # Complete declaration families do not certify live runtime effects.
    assert contract['contract_complete'] is True
    assert contract['status'] == 'specified'
    assert contract['current_runtime_status'] == 'scope-limited-semantic-runtime'
    assert contract['target_runtime_status'] == 'full-application-semantic-runtime'
    assert contract['block_type_counts']['mcel-acceptance'] == 1
    m=json.loads((ROOT/'mcel_apps/chat-console/mcel.app.json').read_text())
    assert m['conformance']['currentMode']=='paired-source-compiled'
    assert m['conformance']['missingBridges']


def test_embedded_notebook_runs_worker_and_selects_results_without_standalone_dom():
    """Exercise the same worker and library assets the desktop embeds, with no hidden notebook."""
    import re
    from playwright.sync_api import sync_playwright
    from tools.mcel_chat_console_layout_oracle import _launch
    from tools.mcel_chat_console_functional_parity_frob import SCRIPTS_TO_LOAD, POST_SCRIPTS
    from tests.test_mcel_chat_console_p4_canonical_mount import page_with_storage
    shell=(WEB.parent/'applications.html').read_text()
    workers=re.findall(r'<script type="text/plain" id="chat-console-(?:js|python|basic)-worker-source">.*?</script>',shell,re.S)
    assert len(workers)==3
    for i,worker in enumerate(workers):
        workers[i]=re.sub(r'<!-- @include applications/scripts/([^ ]+) -->',lambda m:(WEB/'scripts'/m[1]).read_text(),worker)
    html='<html><body data-active-app="website-builder"><div data-chat-console-embed="website-builder" id="embed"></div>'+''.join(workers)+'</body></html>'
    with sync_playwright() as pw:
        browser=_launch(pw)
        try:
            page=page_with_storage(browser,html)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            try:
                for name in (*SCRIPTS_TO_LOAD,'mcel-semantic-chat-console.js',*POST_SCRIPTS):
                    page.add_script_tag(content=(WEB/'scripts'/name).read_text())
                assert page.evaluate('''() => !!MainComputerChatConsole.mountEmbedded('#embed', {embedId:'website-builder',activeApp:'website-builder',layout:'compact'})''')
                assert page.locator('#chat-console-app').count()==0
                page.evaluate('''() => MainComputerChatConsole.addCell('javascript','vars.retirementWitness=42; console.log("EMBED_WORKER_OK");')''')
                page.locator('#embed .chat-cell').last.get_by_role('button',name='Run').click()
                page.wait_for_function('''() => chatConsoleState.variables.retirementWitness === 42''')
                assert 'EMBED_WORKER_OK' in page.locator('#embed').inner_text()
                page.evaluate('''() => {
                  const first=chatConsoleState.cells.find(c=>c.type==='output');
                  const source=chatConsoleState.cells.find(c=>c.id===first.source_cell_id);
                  const second=JSON.parse(JSON.stringify(first)); second.id='embedded-second-variant';second.variant_index=1;
                  chatConsoleState.cells.push(second);source.output_variant_ids=[first.id,second.id];source.selected_output_variant_index=1;
                  saveChatConsoleState('fixture second result');renderChatConsoleNotebook();
                }''')
                page.locator('#embed button[aria-label="Previous result"]').first.click()
                assert page.locator('#embed .chat-output-counter').first.inner_text()=='1/2'
                page.evaluate('''() => { window.fetch=async (path, options)=>{if(path!=='/api/applications/chat-console/shared-variables/export')throw Error(path);window.__exportPayload=JSON.parse(options.body);const id=window.__exportPayload.operation_id;return {ok:true,json:async()=>({ok:true,schema:'mcel.navigation-export-receipt.v1',id,operation_id:id,status:'completed',effect:'workbook-created',path:'Chat variables-'+id+'.xlsx',spreadsheet_url:'/applications/onlyoffice?chat_vars='+id,count:1})};};window.open=()=>{}; }''')
                page.evaluate('''() => exportChatConsoleVariablesToSpreadsheet()''')
                assert page.evaluate('window.__exportPayload.variables.retirementWitness')==42
                assert errors==[]
            finally:page.close()
        finally:browser.close()
