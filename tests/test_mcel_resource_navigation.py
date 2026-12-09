"""D2b/c/D3 foundation: production helper and actual shell enrollment.

The receiver adapters are synthetic. No live resource operation is certified.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_navigation_contract import FILE_RESOURCE_HANDLERS, resource_navigation_protocol

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / 'tests/mcel_resource_navigation_cases.cjs'
CASES = (
    'resolve_registry', 'incompatible_handler', 'untrusted_fields', 'unsafe_paths',
    'pure_resolution', 'missing_authorization', 'duplicate_delivery', 'conflicting_id',
    'storage_refusal', 'storage_before_effect', 'receiver_refusal', 'uncertain_no_replay',
    'wrong_ack', 'reload_tombstone', 'receipt_budget', 'nested_admission', 'explicit_recursion',
    'budget', 'ancestor_grant', 'exact_grant', 'placement_separation', 'dirty_descendant',
    'rebind_invalidates', 'stale_resource', 'stale_document', 'child_first_disposal',
    'inflight_revocation', 'inflight_departure', 'concurrent_requests', 'forged_lease',
    'restoration_address_tree', 'restoration_no_replay', 'restoration_invalid_tree',
    'restoration_stale_focus', 'receipt_finalization_failure', 'authorization_reentrant',
)

@pytest.mark.parametrize('case', CASES)
def test_resource_navigation_contract(case):
    result = subprocess.run(['node', str(CASE), case], capture_output=True, text=True, timeout=15, cwd=ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == 'PASS ' + case


def test_shell_catalog_matches_existing_registry_and_file_associations():
    page = render_applications_shell_candidate(canonical_promoted=True)
    catalog = json.loads(re.search(r'id="mcel-applications-shell-registry" type="application/json">(.*?)</script>', page).group(1))
    assert catalog['resourceNavigationProtocol'] == resource_navigation_protocol(catalog['apps'])
    assert catalog['resourceNavigationProtocol']['fileHandlers'] == FILE_RESOURCE_HANDLERS
    assert catalog['resourceNavigationProtocol']['slots'] == {'onlyoffice': {'workbook-chat': ['chat-console']}, 'code-editor': {'repository-terminal': ['terminal']}}
    assert 'browser' in catalog['resourceNavigationProtocol']['routes']


def test_real_shell_enrollment_and_destruction_guard():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={'width':1280,'height':800})
            page.set_content(render_applications_shell_candidate(), wait_until='load')
            page.evaluate('''() => {history.pushState=()=>{}; const s=__mcelApplicationsShell;
              s.select('onlyoffice',true);document.querySelector('#mcel-shell-frame').srcdoc='<body data-active-app="onlyoffice"><p>workbook</p></body>'; }''')
            page.frame_locator('#mcel-shell-frame').locator('p').wait_for()
            result = page.evaluate('''() => {const s=__mcelApplicationsShell, child=document.querySelector('#mcel-shell-frame').contentWindow;
              const log=[]; let dirty=true; const adapter={bindingId:'workbook-A',isCurrent:()=>true,isDirty:()=>false,authorize:()=>true,deliver:()=>{},dispose:()=>log.push('root')};
              const invalid=s.registerResourceNavigation(window,adapter);
              const p=s.registerResourceNavigation(child,adapter);
              const b=p.admit('workbook-chat','chat-console',{...adapter,bindingId:'thread-A',isDirty:()=>dirty,dispose:()=>log.push('child')});
              const denied=s.select('calculator',true),same=s.getActive();dirty=false;
              const accepted=s.select('calculator',true);
              return {invalid,denied,same,accepted,active:s.getActive(),rootLive:p.isLive(),childLive:b.isLive(),log};}''')
            assert result == {'invalid':None,'denied':False,'same':'onlyoffice','accepted':True,'active':'calculator','rootLive':False,'childLive':False,'log':['child','root']}
        finally:
            browser.close()


def test_existing_file_classifier_preserves_association_precedence():
    # The source export omits the game manifest required by viewport startup.
    # Execute the actual pure classifier function without booting the server.
    import ast
    from main_computer.mcel_navigation_contract import file_resource_handler
    source = ROOT / 'main_computer/viewport_routes_file_explorer.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ViewportFileExplorerRoutesMixin')
    func = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_file_explorer_category')
    namespace = {'Path': Path, 'file_resource_handler': file_resource_handler}
    exec(compile(ast.Module(body=[func], type_ignores=[]), str(source), 'exec'), namespace)
    classifier = namespace['_file_explorer_category']
    for path, kind, expected in [
        ('assets/data.csv','file',('spreadsheet','onlyoffice')),
        ('game_projects/scripts/logic.py','file',('game','game-editor')),
        ('reports/readme.md','file',('text','document')),
        ('source.py','file',('code','code-editor')),
        ('picture.png','file',('asset','game-editor')),
        ('unknown.bin','file',('other',None)),
        ('game_projects','directory',('game','game-editor')),
    ]:
        assert classifier(None, Path(path), path, kind) == expected


def test_shell_delivery_and_document_replacement_with_synthetic_receiver():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={'width':1280,'height':800})
            page.set_content(render_applications_shell_candidate(), wait_until='load')
            page.evaluate('''() => {history.pushState=()=>{}; const s=__mcelApplicationsShell;
              const data=new Map();Object.defineProperty(window,'sessionStorage',{value:{get length(){return data.size},key:i=>[...data.keys()][i]??null,getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)}});
              s.select('onlyoffice',true);document.querySelector('#mcel-shell-frame').srcdoc='<body data-active-app="onlyoffice"><p>first</p></body>'; }''')
            page.frame_locator('#mcel-shell-frame').locator('p').wait_for()
            first = page.evaluate('''async () => {const s=__mcelApplicationsShell,child=document.querySelector('#mcel-shell-frame').contentWindow;
              window.oldChild=child;window.delivered=0;window.adapter={bindingId:'book-A',isCurrent:()=>true,isDirty:()=>false,authorize:()=>true,deliver:p=>{delivered++;return {status:'delivered',handoffId:p.handoffId}},dispose:()=>{}};
              window.oldPort=s.registerResourceNavigation(child,adapter);
              window.request={schema:'mcel.resource-navigation.v1',operation:'open',placement:'current',handoffId:'handoff-0123456789',target:{kind:'file',appId:null,rootId:'workspace',relativePath:'a.xlsx',category:'spreadsheet'}};
              const r=await oldPort.request(request,oldPort.lease),duplicate=await oldPort.request(request,oldPort.lease);
              document.querySelector('#mcel-shell-frame').srcdoc='<body data-active-app="onlyoffice"><h1>replacement</h1></body>';
              return {status:r.status,duplicate:duplicate.status,delivered};}''')
            assert first == {'status':'delivered','duplicate':'already-delivered','delivered':1}
            page.frame_locator('#mcel-shell-frame').locator('h1').wait_for()
            second = page.evaluate('''async () => {const s=__mcelApplicationsShell,child=document.querySelector('#mcel-shell-frame').contentWindow;
              const fresh=s.registerResourceNavigation(child,{...adapter,bindingId:'book-B'});
              const stale=await oldPort.request(request,oldPort.lease);
              const replay=await fresh.request(request,fresh.lease);
              const freshLive=fresh.isLive();window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));const persisted=fresh.isLive();window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:false}));
              return {sameProxy:oldChild===child,oldLive:oldPort.isLive(),freshLive,stale:stale.status,replay:replay.status,delivered,persisted,permanent:fresh.isLive()};}''')
            assert second == {'sameProxy':True,'oldLive':False,'freshLive':True,'stale':'refused','replay':'refused','delivered':1,'persisted':True,'permanent':False}
        finally:
            browser.close()
