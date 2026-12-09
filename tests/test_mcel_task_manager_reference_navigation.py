"""E2-TM: reference navigation through the real shell and generated host.
No real process/server/schedule mutation, no external provider, no live polling.
"""
from pathlib import Path
import re
import json

import pytest
from playwright.sync_api import sync_playwright
from main_computer.mcel_semantic_other_apps_host import render_semantic_page, compile_semantic_app
from main_computer.mcel_navigation_contract import task_manager_navigation_routes
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate, legacy_desktop_reference
from tools.mcel_phase2b_browser import launch_semantic_browser

ROOT=Path(__file__).resolve().parents[1]
ROUTES=task_manager_navigation_routes()

@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b,_=launch_semantic_browser(pw)
        try:yield b
        finally:b.close()


def test_single_route_authority_and_no_retired_helpers():
    nav=(ROOT/'main_computer/web/applications/scripts/dom-bindings/navigation.js').read_text(encoding='utf-8')
    for name in ('normalizedTaskNotebookTab','taskNotebookTabFromPath','taskManagerTabPath'):
        assert not re.search(r'\bfunction\s+'+name+r'\s*\(',nav)
    ir=compile_semantic_app('task-manager')
    view=next(i for i in ir['intents'] if i['id']=='intent:switch-view')
    assert view['effectRefs']==[] and view['risk']=='local-state'
    assert view['input'][0]['schema']['enum']==list(ROUTES)
    assert len(ir['intents'])==19
    ref=legacy_desktop_reference()
    assert len(ref['icons'])==20 and len(ref['launcher'])==21
    assert set(ref['svg'])=={i['app'] for i in ref['icons']}


def test_route_declaration_drift_fails_before_mount(monkeypatch):
    import main_computer.mcel_semantic_other_apps_host as host
    monkeypatch.setattr(host,'task_manager_navigation_routes',lambda: {k:v for k,v in ROUTES.items() if k!='operations'})
    with pytest.raises(host.CandidateHostError,match='addressable view declaration mismatch'):
        host.compile_semantic_app('task-manager')


def host_page(view=None,setup=""):
    html=render_semantic_page('task-manager',promoted=True,initial_view=view)
    # Disable timers and capture all capability attempts, including mutation verbs.
    fixture='''<script>window.calls=[];window.childHistory=[];window.transitions=[];
    window.fetch=async(url,opts={})=>{calls.push({url:String(url),method:opts.method||'GET'});return {ok:false,status:503,json:async()=>({error:{code:'INERT'}})};};
    const timer=window.setTimeout.bind(window);window.setTimeout=(fn,ms,...a)=>ms===75?987654:timer(fn,ms,...a);
    const interval=window.setInterval.bind(window);window.setInterval=(fn,ms,...a)=>ms===5000?987655:interval(fn,ms,...a);
    history.pushState=(...a)=>childHistory.push(a);document.addEventListener('mcel:view-transition',e=>transitions.push(e.detail.value),true);</script>'''
    return html.replace('</head>',fixture+'<script>'+setup+'</script></head>',1)


def embedded(browser,view=None,setup=""):
    p=browser.new_page(viewport={'width':1280,'height':800});p.set_default_timeout(12000)
    try:
        p.set_content(render_applications_shell_candidate(),wait_until='load')
        p.evaluate('''html=>{window.commits=[];history.pushState=(_,t,url)=>commits.push(url);__mcelApplicationsShell.select('task-manager',true);document.querySelector('#mcel-shell-frame').srcdoc=html;}''',host_page(view,setup))
        child=p.locator('#mcel-shell-frame').element_handle().content_frame()
        child.wait_for_function('!!window.__mcelWorkbench')
        p.evaluate('commits.length=0')
        child.evaluate('window.mountWitness=__mcelWorkbench.app;window.presentationWitness=McelUnifiedPresentationController.inspect(document.querySelector("#mcel-workbench"));calls.length=0')
        return p,child
    except BaseException:p.close();raise


def test_link_selector_and_programmatic_dispatch_share_shell_authority(browser):
    p,f=embedded(browser)
    try:
        # UI, API and private backing selector all take the same authority path.
        p.frame_locator('#mcel-shell-frame').locator('[data-value="operations"][role="button"]').click()
        r=f.evaluate('()=>__mcelWorkbench.app.execute("intent:switch-view",{choice:"cpu-gpu"})')
        assert r['disposition']=='completed'
        f.evaluate('''()=>{const s=document.querySelector('[data-mcel-navigation-state-adapter]');s.value='connections';s.dispatchEvent(new Event('change',{bubbles:true}));}''')
        f.wait_for_function('__mcelWorkbench.app.readState("state:view")==="connections"')
        commits=p.evaluate('commits.slice()')
        from urllib.parse import quote
        assert p.evaluate('typeof __mcelApplicationsShell.navigateView')=='undefined'
        assert len(commits)==3
        assert all(h.endswith('mcel-view='+quote(ROUTES[v],safe='')) for h,v in zip(commits,['operations','cpu-gpu','connections']))
        assert f.evaluate('childHistory.length')==0
        # No domain effects or duplicate transitions from the receiver.
        assert f.evaluate('calls')==[]
        assert f.evaluate('transitions')==['operations','cpu-gpu','connections']
        assert f.evaluate('mountWitness===__mcelWorkbench.app&&presentationWitness===McelUnifiedPresentationController.inspect(document.querySelector("#mcel-workbench"))')
        assert f.evaluate('__mcelWorkbench.app.receipts().filter(r=>r.intentId==="intent:switch-view").map(r=>r.disposition)')==['completed']*3
        # Restore the default view through the shell without recursive requests.
        p.evaluate('__mcelApplicationsShell.select("task-manager",true)')
        assert f.evaluate('__mcelWorkbench.app.readState("state:view")')=='server-processes'
        assert f.evaluate('transitions')==['operations','cpu-gpu','connections','server-processes']
        assert f.evaluate('calls')==[]
    finally:p.close()


def test_refused_navigation_never_falls_back_to_child_history(browser):
    p,f=embedded(browser)
    try:
        # The shell rejects invalid input; the app also refuses undeclared views.
        for args in ({'choice':'not-admitted'}, {'choice':'operations','extra':True}):
            r=f.evaluate('args=>__mcelWorkbench.app.execute("intent:switch-view",args)',args)
            assert r['disposition']=='refused-before-attempt'
        assert p.evaluate('commits')==[] and f.evaluate('transitions')==[]
        # Force a history failure after delivery. Do not report completion or
        # replay the state change, and never write independent child history.
        p.evaluate('()=>{history.pushState=()=>{throw Error("history write blocked")};}')
        r=f.evaluate('()=>__mcelWorkbench.app.execute("intent:switch-view",{choice:"operations"})')
        assert r['disposition']=='failed' and r['reason'].startswith('view-navigation-uncertain:')
        assert p.evaluate('__mcelApplicationsShell.getLastViewNavigationReceipt().status')=='uncertain'
        assert f.evaluate('transitions')==['operations'] and f.evaluate('childHistory')==[]
        assert f.evaluate('calls')==[]
    finally:p.close()


@pytest.mark.parametrize('view',list(ROUTES))
def test_direct_deep_link_restores_without_dispatch_or_history(browser,view):
    p=browser.new_page(viewport={'width':1280,'height':800})
    try:
        p.set_content(host_page(view),wait_until='domcontentloaded')
        p.wait_for_function('!!window.__mcelWorkbench')
        assert p.evaluate('__mcelWorkbench.app.readState("state:view")')==view
        assert p.locator('[data-mcel-purpose="navigation"] [aria-current="page"]').get_attribute('href')==ROUTES[view]
        assert p.evaluate('childHistory')==[] and p.evaluate('transitions')==[]
        assert p.evaluate('__mcelWorkbench.app.receipts().filter(r=>r.intentId==="intent:switch-view")')==[]
        assert p.evaluate('calls')==[]
    finally:p.close()


def test_reentrant_view_dispatch_is_refused_without_second_effect(browser):
    p,f=embedded(browser)
    try:
        f.evaluate('''()=>{const root=document.querySelector('#mcel-workbench');root.addEventListener('mcel:view-transition',()=>{
          window.competing=__mcelWorkbench.app.execute('intent:switch-view',{choice:'connections'});
        },{once:true});}''')
        result=f.evaluate('()=>__mcelWorkbench.app.execute("intent:switch-view",{choice:"operations"})')
        assert result['disposition']=='completed'
        competing=f.evaluate('()=>competing')
        assert competing['disposition']=='refused-before-attempt'
        assert f.evaluate('__mcelWorkbench.app.readState("state:view")')=='operations'
        assert f.evaluate('transitions')==['operations']
        assert len(p.evaluate('commits'))==1 and f.evaluate('calls')==[]
    finally:p.close()


def test_view_changes_preserve_pending_explicit_operation_without_replay(browser):
    from tools.mcel_task_manager_functional_parity_frob import FIXTURE_JS
    # The capability port captures its fetch function at construction. Install
    # this isolated transport before mount, not afterward. Only the fixture's
    # in-memory action witness changes; no real server action is performed.
    setup='('+FIXTURE_JS+')();'+'''(()=>{const original=fetch;window.fetch=async(url,opts)=>{const response=await original(url,opts);if(String(url).endsWith('/action'))await new Promise(resolve=>window.releaseAction=resolve);return response;};})();'''
    p,f=embedded(browser,setup=setup)
    try:
        r=f.evaluate('()=>__mcelWorkbench.app.execute("intent:switch-view",{choice:"operations"})')
        assert r['disposition']=='completed'
        f.locator('[data-mcel-workspace-subtabs] [role="tab"]').nth(2).click()
        f.locator('button[data-intent="intent:restart-server"]').click()
        f.wait_for_function('typeof releaseAction==="function"&&__taskEffects.length===1')
        requests=f.evaluate('__taskRequests.filter(r=>r.path.endsWith("/action"))')
        assert len(requests)==1 and requests[0]['body']['action']=='server_restart' and requests[0]['body']['request_id']
        for v in ['server-processes','all-processes','connections','cpu-gpu','operations']:
            receipt=f.evaluate('v=>__mcelWorkbench.app.execute("intent:switch-view",{choice:v})',v)
            assert receipt['disposition']=='completed',receipt
        assert f.evaluate('__taskEffects.length')==1
        assert f.evaluate('__taskRequests.filter(r=>r.path.endsWith("/action"))')==requests
        assert f.evaluate('mountWitness===__mcelWorkbench.app')
        f.evaluate('()=>releaseAction()')
        f.wait_for_function('__mcelWorkbench.app.receipts().some(r=>r.intentId==="intent:restart-server"&&r.disposition==="accepted-deferred")')
        assert f.evaluate('__taskEffects.length')==1
        assert f.evaluate('__mcelWorkbench.app.receipts().filter(r=>r.intentId==="intent:restart-server").length')==1
    finally:p.close()
