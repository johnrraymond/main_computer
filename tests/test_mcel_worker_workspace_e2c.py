"""Worker top-level navigation; no network/identity addressing or write replay."""
import json
import pytest
from main_computer.mcel_navigation_contract import make_destination, NavigationContractError
from test_mcel_workspace_address_authority import node
from test_mcel_worker_hub_navigation import MOCK_LOCAL_BACKEND
from main_computer.mcel_worker_application import render_worker_page

BASE='/applications/worker'
@pytest.mark.parametrize('suffix',['','?view=hub-choice','?view=worker','?view=requester'])
def test_worker_codec(suffix):
    href=BASE+suffix
    make_destination('workspace.worker',href)
    assert json.loads(node('codec',input=json.dumps([['worker',href]])))==[href]

@pytest.mark.parametrize('query',['view=','view=jobs','view=worker&view=requester','view=worker&network=mainnet','identity=abc','hub=testnet','view=%FF'])
def test_worker_reject_operational_addresses(query):
    href=BASE+'?'+query
    with pytest.raises(NavigationContractError):make_destination('workspace.worker',href)
    assert json.loads(node('codec',input=json.dumps([['worker',href]])))==[None]


def test_worker_shell_history_no_writes():
    from urllib.parse import urlsplit, parse_qs
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from playwright.sync_api import sync_playwright
    origin='http://mcel-navigation.test'
    shell=render_applications_shell_candidate(canonical_promoted=True)
    html=render_worker_page(canonical=True).replace('<head>','<head><script>('+MOCK_LOCAL_BACKEND+')();</script>',1)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        ctx=browser.new_context(service_workers='block',viewport={'width':1280,'height':850})
        ctx.set_default_timeout(30000)
        writes=[]
        def route(r):
            u=urlsplit(r.request.url)
            if r.request.is_navigation_request() and u.path==BASE:
                r.fulfill(status=200,content_type='text/html',body=html if parse_qs(u.query).get('mcel-shell-child')==['1'] else shell);return
            if r.request.method not in ('GET','HEAD'):writes.append((r.request.method,r.request.url))
            r.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"FIXTURE_INERT"}')
        ctx.route('**/*',route)
        try:
            p=ctx.new_page()
            def expect(view):
                p.wait_for_function("v=>{const a=document.querySelector('#mcel-shell-frame')?.contentWindow?.__mcelWorker?.app;return a?.readState('state:worker-view')===v&&a.readState('state:selected-network')==='testnet'}",arg=view)
                assert parse_qs(urlsplit(p.url).query).get('view')==[view],p.url
                f=p.locator('#mcel-shell-frame').element_handle().content_frame()
                assert f.evaluate('workerRequests.filter(r=>r.method!=="GET")')==[]
                assert not writes,writes
                return f
            p.goto(origin+BASE+'?view=worker');f=expect('worker')
            f.locator('[data-mcel-purpose="navigation"] [data-value="requester"]').click();f=expect('requester')
            f.locator('[data-mcel-purpose="navigation"] [data-value="hub-choice"]').click();expect('hub-choice')
            count=p.evaluate('history.length')
            p.go_back();expect('requester');p.go_back();expect('worker');p.go_forward();expect('requester')
            assert p.evaluate('history.length')==count
            p.reload();expect('requester')
        finally:
            ctx.close();browser.close()


def test_worker_view_history_fixture():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            p=browser.new_page(viewport={'width':1280,'height':850})
            p.set_default_timeout(15000)
            p.evaluate(MOCK_LOCAL_BACKEND)
            p.evaluate("""()=>{window.probeURL=new URL('http://mcel.test/applications/worker?view=worker');window.commits=[];for(const k of ['pushState','replaceState'])history[k]=(s,t,h)=>{commits.push([k,h]);probeURL=new URL(h,probeURL)};window.traverse=h=>{probeURL=new URL(h,probeURL);dispatchEvent(new PopStateEvent('popstate'))};}""")
            html=render_worker_page(canonical=True)
            for old,new in [('workerWorkspaceAddress:window.location.pathname===','workerWorkspaceAddress:window.probeURL.pathname==='),('const u=new URL(global.location.href);\n        if(u.pathname===workerBase)','const u=new URL(global.probeURL.href);\n        if(u.pathname===workerBase)'),('global.location?.protocol?.startsWith("http")&&global.location.pathname+global.location.search!==href','global.probeURL.protocol.startsWith("http")&&global.probeURL.pathname+global.probeURL.search!==href'),('receive(global.location.pathname+global.location.search)','receive(global.probeURL.pathname+global.probeURL.search)')]:
                assert old in html;html=html.replace(old,new,1)
            p.set_content(html)
            def expect(view):
                p.wait_for_function("v=>window.__mcelWorker?.app.readState('state:worker-view')===v&&__mcelWorker.app.readState('state:selected-network')==='testnet'",arg=view)
                assert p.evaluate('probeURL.searchParams.get("view")')==view
                assert p.evaluate('workerRequests.filter(r=>r.method!=="GET")')==[]
            expect('worker')
            p.locator('[data-mcel-purpose="navigation"] [data-value="requester"]').click();expect('requester')
            p.locator('[data-mcel-purpose="navigation"] [data-value="hub-choice"]').click();expect('hub-choice')
            count=p.evaluate('commits.length')
            p.evaluate("traverse('/applications/worker?view=worker')");expect('worker')
            p.evaluate("traverse('/applications/worker?view=requester')");expect('requester')
            assert p.evaluate('commits.length')==count
        finally:
            browser.close()
