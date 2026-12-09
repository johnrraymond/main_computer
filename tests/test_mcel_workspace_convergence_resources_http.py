"""Real Chromium shell + native hosts over routed HTTP. Disposable APIs only.
No network request reaches a live backend; no command is run or document written.
"""
from urllib.parse import urlsplit, parse_qs, urlencode
from test_mcel_workspace_convergence_resources import browser, html_for, op
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
import pytest

ORIGIN='http://mcel-navigation.test'

def setup(browser):
    context=browser.new_context(viewport={'width':1280,'height':850},service_workers='block');context.set_default_timeout(15000)
    shell=render_applications_shell_candidate(canonical_promoted=True)
    pages={a:html_for(a) for a in ('document','terminal','file-explorer')}
    def route(r):
        u=urlsplit(r.request.url);p=u.path
        if r.request.is_navigation_request() and u.scheme+'://'+u.netloc==ORIGIN and p.startswith('/applications/'):
            a=p.split('/')[2]
            if a in pages:
                r.fulfill(status=200,content_type='text/html; charset=utf-8',body=pages[a] if parse_qs(u.query).get('mcel-shell-child')==['1'] else shell);return
        r.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"FIXTURE_INERT"}')
    context.route('**/*',route)
    return context

def url(app,params):return ORIGIN+'/applications/'+app+('?' + urlencode(params) if params else '')
def child(p,app):
    p.wait_for_function('a=>__mcelApplicationsShell?.getActive()===a&&document.querySelector("#mcel-shell-frame")?.contentWindow?.__mcelWorkbench?.appId===a',arg=app)
    f=p.locator('#mcel-shell-frame').element_handle().content_frame()
    f.wait_for_function("!document.querySelector('#mcel-workbench').inert")
    return f

def open_page(context,app,params):
    p=context.new_page();p.goto(url(app,params));return p,child(p,app)
def expect(p,app,params):
    p.wait_for_function('([path,q])=>location.pathname===path&&JSON.stringify(Object.fromEntries(new URLSearchParams(location.search)))===JSON.stringify(q)',arg=['/applications/'+app,params])

def ready(f,app,params):
    if app=='terminal':
        f.wait_for_function('s=>document.querySelector(`[data-mcel-terminal-select="${s}"]`)?.getAttribute("aria-pressed")==="true"',arg=params['session'])
        assert f.evaluate('terminalActions.every(a=>a==="list")&&runRequests.length===0')
    elif app=='document':
        f.wait_for_function("p=>__mcelWorkbench.app.readState('state:opened-document')?.startsWith(p+' —')",arg=params['document'])
        assert f.evaluate("calls.every(c=>!c[0].endsWith('/write')&&!c[0].endsWith('/ai'))")
    else:
        f.wait_for_function("p=>__mcelWorkbench.app.readState('state:selected-root')===p.root&&document.querySelector('[data-mcel-current-directory]')?.textContent===('/'+(p.directory||''))",arg=params)
        if 'search' in params:assert f.locator('form[data-intent="intent:search"] input[name="query"]').input_value()==params['search']
        if 'preview' in params:assert f.evaluate("__mcelWorkbench.app.readState('state:preview')?.entry?.id")==params['preview']
        assert f.evaluate("calls.every(c=>['roots','list','search','read'].includes(c[0].split('/file-explorer/')[1]))")

@pytest.mark.parametrize('app,a,b',[('terminal',{'session':'session-a'},{'session':'session-b'}),('document',{'document':'sample.md'},{'document':'other.md'}),('file-explorer',{'root':'workspace','directory':'src/deep','search':'Alpha β','preview':'src/deep/Alpha β.md'},{'root':'workspace','directory':'src'})])
def test_real_shell_resource_history_and_fresh_tab(browser,app,a,b):
    context=setup(browser)
    try:
        p,f=open_page(context,app,a);ready(f,app,a);expect(p,app,a)
        if app=='terminal':f.locator('[data-mcel-terminal-select="session-b"]').click()
        elif app=='document':op(f,'select-document',{'key':'other.md'},'selected');op(f,'open-document')
        else:op(f,'enter-directory',{'relativePath':'src'})
        expect(p,app,b);ready(f,app,b)
        # The shell must not reset the address of an already selected application.
        assert p.evaluate('a=>__mcelApplicationsShell.select(a,true)',app);expect(p,app,b)
        p.go_back();expect(p,app,a);ready(child(p,app),app,a)
        p.go_forward();expect(p,app,b);ready(child(p,app),app,b)
        p.reload();expect(p,app,b);ready(child(p,app),app,b)
        fresh,other=open_page(context,app,a);ready(other,app,a);expect(fresh,app,a);expect(p,app,b)
    finally:context.close()
