"""Wallet workspace destinations: never encode financial authority."""
import json
import pytest
from main_computer.mcel_navigation_contract import make_destination, NavigationContractError
from main_computer.mcel_wallet_application import render_wallet_page
from test_mcel_workspace_address_authority import node
from test_mcel_wallet_history_navigation import MOCK_WALLET_BACKEND, VIEWS
BASE='/applications/wallet'

@pytest.mark.parametrize('suffix',['','?network=testnet','?historyNetwork=all']+['?view='+v+'&network=dev&historyNetwork=all' for v in VIEWS])
def test_wallet_codec(suffix):
    href=BASE+suffix
    make_destination('workspace.wallet',href)
    assert json.loads(node('codec',input=json.dumps([['wallet',href]])))==[href]

@pytest.mark.parametrize('query',['view=','view=send','view=history&view=transfer','network=all','historyNetwork=slh','wallet=secret','recipient=abc','amount=5','authorization=token','review=abc','network=%FF'])
def test_wallet_reject_private_addresses(query):
    href=BASE+'?'+query
    with pytest.raises(NavigationContractError):make_destination('workspace.wallet',href)
    assert json.loads(node('codec',input=json.dumps([['wallet',href]])))==[None]


def exercise(p, expect, traverse, history_count):
    expect('history','testnet','all')
    p.locator('[data-mcel-purpose="navigation"] [data-value="transfer"]').click()
    expect('transfer','testnet','all')
    p.locator('[data-mcel-node="surface-node:wallet.transfer-hub-choice"] input[value="dev"]').check()
    expect('transfer','dev','all')
    p.locator('[data-mcel-purpose="navigation"] [data-value="history"]').click()
    expect('history','dev','all')
    p.locator('[data-mcel-node="surface-node:wallet.history-hub-choice"] input[value="dev"]').check()
    expect('history','dev','dev')
    count=history_count()
    traverse();expect('history','dev','all')
    assert history_count()==count


def test_wallet_workspace_fixture():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            p=browser.new_page(viewport={'width':1280,'height':850});p.set_default_timeout(15000)
            p.evaluate("""()=>{const m=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,v)}});}""")
            p.evaluate(MOCK_WALLET_BACKEND,'0x'+'1'*40)
            p.evaluate("""()=>{window.probeURL=new URL('http://mcel.test/applications/wallet?view=history&network=testnet&historyNetwork=all');window.commits=[];for(const k of ['pushState','replaceState'])history[k]=(s,t,h)=>{commits.push([k,h]);probeURL=new URL(h,probeURL)};window.traverse=h=>{probeURL=new URL(h,probeURL);dispatchEvent(new PopStateEvent('popstate'))};}""")
            html=render_wallet_page()
            for old,new in [('walletWorkspaceAddress=window.location.pathname===','walletWorkspaceAddress=window.probeURL.pathname==='),('const u=new URL(global.location.href);\n        u.searchParams.delete','const u=new URL(global.probeURL.href);\n        u.searchParams.delete'),('global.location?.protocol?.startsWith("http")&&global.location.pathname+global.location.search!==href','global.probeURL.protocol.startsWith("http")&&global.probeURL.pathname+global.probeURL.search!==href'),('receive(global.location.pathname+global.location.search)','receive(global.probeURL.pathname+global.probeURL.search)')]:
                assert old in html;html=html.replace(old,new,1)
            p.set_content(html)
            def expect(view,network,history):
                p.wait_for_function("([v,n,h])=>{const a=window.__mcelWallet?.app;return a?.readState('state:view')===v&&a.readState('state:wallet-hub-choice')===n&&a.readState('state:history-hub-choice')===h}",arg=[view,network,history])
                assert p.evaluate("['view','network','historyNetwork'].map(k=>probeURL.searchParams.get(k))")==[view,network,history]
                assert p.evaluate("__mcelWallet.app.readState('state:selected-wallet')")==''
                assert p.evaluate("walletRequests.filter(r=>!['inventory','local-observe','observe','summary','pending','organization','network-health','history','record',undefined].includes(r.body.operation))")==[]
            exercise(p,expect,lambda:p.evaluate("traverse('/applications/wallet?view=history&network=dev&historyNetwork=all')"),lambda:p.evaluate('commits.length'))
        finally:browser.close()


def test_wallet_shell_history_and_reload():
    from urllib.parse import urlsplit, parse_qs
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from playwright.sync_api import sync_playwright
    origin='http://mcel-navigation.test'
    shell=render_applications_shell_candidate(canonical_promoted=True)
    html=render_wallet_page().replace('<head>','<head><script>('+MOCK_WALLET_BACKEND+')('+json.dumps('0x'+'1'*40)+');</script>',1)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        ctx=browser.new_context(service_workers='block',viewport={'width':1280,'height':850});ctx.set_default_timeout(30000)
        unexpected=[]
        def route(r):
            u=urlsplit(r.request.url)
            if r.request.is_navigation_request() and u.path==BASE:
                r.fulfill(status=200,content_type='text/html',body=html if parse_qs(u.query).get('mcel-shell-child')==['1'] else shell);return
            if r.request.method not in ('GET','HEAD'):unexpected.append((r.request.method,r.request.url))
            r.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"FIXTURE_INERT"}')
        ctx.route('**/*',route)
        try:
            p=ctx.new_page()
            def expect(view,network,history):
                wanted=[view,network,history]
                try:
                    p.wait_for_function("""want=>{const a=document.querySelector('#mcel-shell-frame')?.contentWindow?.__mcelWallet?.app;return a&&['view','wallet-hub-choice','history-hub-choice'].every((k,i)=>a.readState('state:'+k)===want[i])}""",arg=wanted)
                except Exception as exc:
                    observed=p.evaluate("""()=>{const f=document.querySelector('#mcel-shell-frame');return {src:f?.getAttribute('src'),status:f?.contentDocument?.querySelector('#mcel-workbench-status')?.textContent,states:['view','wallet-hub-choice','history-hub-choice'].map(k=>f?.contentWindow?.__mcelWallet?.app.readState('state:'+k))}}""")
                    raise AssertionError(f'Expected {wanted}; URL={p.url}; observed={observed}') from exc
                assert [parse_qs(urlsplit(p.url).query).get(k) for k in ('view','network','historyNetwork')]==[[v] for v in wanted],p.url
                f=p.locator('#mcel-shell-frame').element_handle().content_frame()
                assert f.evaluate("__mcelWallet.app.readState('state:selected-wallet')")==''
                assert f.evaluate("walletRequests.filter(r=>!['inventory','local-observe','observe','summary','pending','organization','network-health','history','record',undefined].includes(r.body.operation))")==[]
                assert not unexpected,unexpected
                return f
            p.goto(origin+BASE+'?view=history&network=testnet&historyNetwork=all');f=expect('history','testnet','all')
            exercise(f,expect,lambda:p.go_back(),lambda:p.evaluate('history.length'))
            p.go_forward();expect('history','dev','dev')
            p.reload();expect('history','dev','dev')
        finally:ctx.close();browser.close()
