"""Coarse Email workspace addresses; real native renderer, fixture mail transport."""
import json
from urllib.parse import urlencode
import pytest
from main_computer.mcel_navigation_contract import make_destination, NavigationContractError
from main_computer.mcel_email_application import render_email_page
from test_mcel_workspace_address_authority import node
from test_mcel_email_native import browser, page, wait_view

BASE='/applications/email'
@pytest.mark.parametrize('params',[{'account':'unified'},*({'account':'account:atomic:agent','folder':f} for f in ('inbox','starred','sent','drafts','all','spam','trash'))])
def test_codec(params):
    href=BASE+'?'+urlencode(params)
    make_destination('workspace.email',href)
    assert json.loads(node('codec',input=json.dumps([['email',href]])))==[href]

@pytest.mark.parametrize('query',['folder=inbox','account=account%3Aa','account=unified&folder=inbox','account=account%3Aa&folder=unknown','account=account%3Aa&folder=inbox&message=1','account=unified&search=private','account=unified&account=unified','account=account%3Aa%40example.test&folder=inbox','account=account%3Aa&folder=%FF'])
def test_reject_private_and_invalid(query):
    href=BASE+'?'+query
    with pytest.raises(NavigationContractError):make_destination('workspace.email',href)
    assert json.loads(node('codec',input=json.dumps([['email',href]])))==[None]


def test_workspace_restore_without_mail_mutations(page):
    # Substitute only the browser history/address transport, not Email or its port.
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'same@example.test'},'atomic:agent':{email:'same@example.test'}};window.probeURL=new URL('http://mcel.test/applications/email?account=account%3Aatomic%3Aagent&folder=sent');window.commits=[];for(const k of ['pushState','replaceState'])history[k]=(s,t,h)=>{commits.push([k,h]);probeURL=new URL(h,probeURL)};window.traverse=h=>{probeURL=new URL(h,probeURL);dispatchEvent(new PopStateEvent('popstate'))};}''')
    html=render_email_page()
    for old,new in [('const u=new URL(location.href);if(u.pathname===base)','const u=new URL(probeURL.href);if(u.pathname===base)'),('global.location?.protocol?.startsWith("http")&&global.location.pathname+global.location.search!==href','global.probeURL.protocol.startsWith("http")&&global.probeURL.pathname+global.probeURL.search!==href'),('receive(global.location.pathname+global.location.search)','receive(global.probeURL.pathname+global.probeURL.search)')]:
        assert old in html;html=html.replace(old,new,1)
    page.set_content(html);wait_view(page,'mail')
    def expect(account,folder,wire_account):
        page.wait_for_function('''([a,f,w])=>__mcelEmail.app.readState('state:mail-view')==='mail'&&__mcelEmail.app.readState('state:selected-account')===a&&__mcelEmail.app.readState('state:selected-folder')===(a==='unified'?'':'folder:'+JSON.stringify([w,f]))&&testMail.calls.some(x=>x.action==='list'&&x.account===w&&x.folder===f)''',arg=[account,folder,wire_account])
    expect('account:atomic:agent','sent','atomic:agent')
    page.locator('[data-select-key="account:alpha"]').click();expect('account:alpha','inbox','alpha')
    page.get_by_role('button',name='Trash',exact=True).click();expect('account:alpha','trash','alpha')
    assert page.evaluate('probeURL.searchParams.get("folder")')=='trash'
    count=page.evaluate('commits.length')
    page.evaluate("traverse('/applications/email?account=account%3Aatomic%3Aagent&folder=sent')");expect('account:atomic:agent','sent','atomic:agent')
    page.evaluate("traverse('/applications/email?account=account%3Aalpha&folder=trash')");expect('account:alpha','trash','alpha')
    assert page.evaluate('commits.length')==count
    assert set(page.evaluate('testMail.calls.map(x=>x.action)')) <= {'status','list'}


def test_shell_history_and_reload(browser):
    from urllib.parse import urlsplit, parse_qsl
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    origin='http://mcel-navigation.test'
    ctx=browser.new_context(viewport={'width':1400,'height':850},service_workers='block')
    ctx.set_default_timeout(15000)
    shell=render_applications_shell_candidate(canonical_promoted=True)
    html=render_email_page();calls=[]
    def route(r):
        u=urlsplit(r.request.url)
        if r.request.is_navigation_request() and u.scheme+'://'+u.netloc==origin and u.path==BASE:
            child=dict(parse_qsl(u.query)).get('mcel-shell-child')=='1'
            r.fulfill(status=200,content_type='text/html; charset=utf-8',body=html if child else shell);return
        if u.path=='/api/applications/email' and r.request.method=='POST' and r.request.post_data:
            try: envelope=json.loads(r.request.post_data)
            except ValueError: envelope={}
            q=envelope.get('request',envelope);action=q.get('action')
            if action:
                calls.append(q)
                result={'senders':{'alpha':{'email':'same@example.test'},'beta':{'email':'same@example.test'}},'observed_sources':['gofer','atomic']}
                if action=='list':result.update(messages=[],available=0,total=0,page_size=20,truncated=False)
                if action in ('status','list'):
                    r.fulfill(status=200,json={'ok':True,'job':'fixture','done':True,'pending':[],'errors':{},'result':result});return
        r.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"FIXTURE_INERT"}')
    ctx.route('**/*',route)
    def expect(p,account,folder=None):
        params={'account':account};
        if folder:params['folder']=folder
        assert dict(parse_qsl(urlsplit(p.url).query))==params,p.url
        p.wait_for_function('''([a,f])=>{const app=document.querySelector('#mcel-shell-frame')?.contentWindow?.__mcelEmail?.app;return app?.readState('state:mail-view')==='mail'&&app.readState('state:selected-account')===a&&app.readState('state:selected-folder')===(f?'folder:'+JSON.stringify([a.slice(8),f]):'')}''',arg=[account,folder])
        return p.locator('#mcel-shell-frame').element_handle().content_frame()
    try:
        p=ctx.new_page();p.goto(origin+BASE+'?'+urlencode({'account':'account:alpha','folder':'sent'}));f=expect(p,'account:alpha','sent')
        f.locator('[data-select-key="account:beta"]').click()
        p.wait_for_function("new URLSearchParams(location.search).get('account')==='account:beta'")
        f=expect(p,'account:beta','inbox')
        f.get_by_role('button',name='Trash',exact=True).click()
        p.wait_for_function("new URLSearchParams(location.search).get('folder')==='trash'")
        f=expect(p,'account:beta','trash')
        p.go_back();expect(p,'account:beta','inbox')
        p.go_back();expect(p,'account:alpha','sent')
        p.go_forward();expect(p,'account:beta','inbox')
        p.reload();expect(p,'account:beta','inbox')
        assert calls and {q['action'] for q in calls} <= {'status','list'},calls
    finally:ctx.close()
