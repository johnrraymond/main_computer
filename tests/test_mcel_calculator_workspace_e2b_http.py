"""Required full shell HTTP witness; intentionally not a skip on HTTP failure."""
from urllib.parse import urlencode, urlsplit, parse_qsl
from test_mcel_calculator_workspace_e2b import BASE, browser, execute, render_expanded_page


def test_real_shell_history_and_fresh_tab(browser):
    """Production shell/child registration over routed HTTP; no live services."""
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    origin='http://mcel-navigation.test'
    context=browser.new_context(viewport={'width':1280,'height':850},service_workers='block')
    context.set_default_timeout(15000)
    shell=render_applications_shell_candidate(canonical_promoted=True)
    calculator=render_expanded_page(promoted=True)
    calls=[]
    def route(r):
        u=urlsplit(r.request.url)
        if r.request.is_navigation_request() and u.scheme+'://'+u.netloc==origin and u.path==BASE:
            child=dict(parse_qsl(u.query)).get('mcel-shell-child')=='1'
            r.fulfill(status=200,content_type='text/html; charset=utf-8',body=calculator if child else shell)
            return
        calls.append(r.request.url)
        r.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"FIXTURE_INERT"}')
    context.route('**/*',route)
    def child(p):
        p.wait_for_function('window.__mcelApplicationsShell?.getActive()==="calculator"&&document.querySelector("#mcel-shell-frame")?.contentWindow?.__mcelExpanded?.appId==="calculator"')
        return p.locator('#mcel-shell-frame').element_handle().content_frame()
    def result(f,value):
        f.wait_for_function("v=>__mcelExpanded.app.readState('state:arithmetic-result')===v",arg=value)
    a={'mode':'basic','expression':'2+3'};b={'mode':'basic','expression':'7*8'}
    def expect(p,params):
        assert dict(parse_qsl(urlsplit(p.url).query))==params,p.url
    try:
        p=context.new_page();p.goto(origin+BASE+'?'+urlencode(a));f=child(p);result(f,'5');expect(p,a)
        execute(f,'evaluate',{'expression':'7*8'});result(f,'56');expect(p,b)
        assert p.evaluate('__mcelApplicationsShell.select("calculator",true)');expect(p,b)
        p.go_back();expect(p,a);result(child(p),'5')
        p.go_forward();expect(p,b);result(child(p),'56')
        p.reload();expect(p,b);result(child(p),'56')
        fresh=context.new_page();fresh.goto(origin+BASE+'?'+urlencode(a));result(child(fresh),'5');expect(fresh,a);expect(p,b)
        assert not [u for u in calls if '/api/' in u],calls
    finally:context.close()
