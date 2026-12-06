"""SLH target routes belong to the shell; signers and operations do not."""
import json
from urllib.parse import urlsplit, parse_qs
import pytest
from main_computer.mcel_slh_application import ROUTES, render_slh_page
from main_computer.mcel_slh_target_navigation import MANAGEMENT_ROUTES
from main_computer.mcel_navigation_contract import make_destination, NavigationContractError
from test_mcel_workspace_address_authority import node


def test_existing_slh_routes_are_portable():
    routes=list(ROUTES)
    for href in routes:
        make_destination('workspace.slh',href)
    assert json.loads(node('codec',input=json.dumps([['slh',h] for h in routes])))==routes


@pytest.mark.parametrize('query',['signer=abc','ticket=abc','controller=abc','peer=abc','action=start','mcel-shell-child=1'])
def test_private_slh_fields_are_not_addresses(query):
    href='/applications/slh/network?'+query
    with pytest.raises(NavigationContractError):
        make_destination('workspace.slh',href)
    assert json.loads(node('codec',input=json.dumps([['slh',href]])))==[None]


def test_unknown_slh_workspace_refused():
    assert json.loads(node('codec',input=json.dumps([['slh','/applications/slh/unknown']])))==[None]


def _is_observational_post(method, path, body):
    if method != 'POST' or not isinstance(body, dict):
        return False
    if path == '/api/applications/slh/seh/deployment':
        return (body.get('target') == 'local' and body.get('operation')
                in ('inspect', 'operation-state', 'operation-status'))
    # Desktop Activity Center checks account inventory, not mailbox mutations.
    # The inert fixture returns 503, so no successful read job can be polled.
    return (path == '/api/applications/email'
            and body == {'action': 'read-start', 'request': {'action': 'status'}})


@pytest.mark.parametrize('method,path,body,expected', [
    ('POST', '/api/applications/email', {'action':'read-start','request':{'action':'status'}}, True),
    ('POST', '/api/applications/email', {'action':'read-start','request':{'action':'send'}}, False),
    ('POST', '/api/applications/email', {'action':'mark-read'}, False),
    ('POST', '/api/applications/email', {'action':'send'}, False),
    ('POST', '/api/applications/email', {'action':'read-start','request':{'action':'status','extra':True}}, False),
    ('POST', '/api/applications/slh/seh/deployment', {'target':'local','operation':'inspect'}, True),
    ('POST', '/api/applications/slh/seh/deployment', {'target':'local','operation':'deploy'}, False),
    ('POST', '/api/applications/slh/seh/deployment', {'target':'remote','operation':'inspect'}, False),
    ('POST', '/api/unknown', {'action':'read-start','request':{'action':'status'}}, False),
    ('PUT', '/api/applications/email', {'action':'read-start','request':{'action':'status'}}, False),
    ('POST', '/api/applications/email', None, False),
])
def test_slh_history_observation_admission(method, path, body, expected):
    assert _is_observational_post(method, path, body) is expected


def test_slh_shell_target_history():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    origin='http://mcel-navigation.test'
    shell=render_applications_shell_candidate(canonical_promoted=True)
    pages={v:render_slh_page(v) for v in set(ROUTES.values())}
    unexpected=[]
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        ctx=browser.new_context(service_workers='block',viewport={'width':1280,'height':850})
        ctx.set_default_timeout(30000)
        def route(r):
            u=urlsplit(r.request.url)
            if r.request.is_navigation_request() and u.path in ROUTES:
                child=parse_qs(u.query).get('mcel-shell-child')==['1']
                r.fulfill(status=200,content_type='text/html',body=pages[ROUTES[u.path]] if child else shell)
                return
            if r.request.method not in ('GET','HEAD'):
                try: body=json.loads(r.request.post_data or '{}')
                except ValueError: body={}
                if not _is_observational_post(r.request.method,u.path,body):
                    unexpected.append((r.request.method,u.path,body.get('operation') or body.get('action') if isinstance(body,dict) else '<invalid body>'))
            r.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"FIXTURE_INERT"}')
        ctx.route('**/*',route)
        try:
            p=ctx.new_page()
            def expect(path,target):
                try:
                    p.wait_for_function('''([path,target])=>{const f=document.querySelector('#mcel-shell-frame'),d=f?.contentDocument;return location.pathname===path&&f.contentWindow.location.pathname===path&&d?.body?.dataset.mcelSlhTarget===target&&d.querySelector('a[data-slh-target="'+target+'"][aria-selected="true"]')&&f.contentWindow.__mcelSlh?.app}''',arg=[path,target])
                except Exception as exc:
                    observed=p.evaluate('''()=>{const f=document.querySelector('#mcel-shell-frame');return {src:f?.getAttribute('src'),target:f?.contentDocument?.body?.dataset.mcelSlhTarget,status:f?.contentDocument?.querySelector('#mcel-workbench-status')?.textContent}}''')
                    raise AssertionError(f'Expected path={path}, target={target}; URL={p.url}; observed={observed}; writes={unexpected}') from exc
                assert not unexpected,unexpected
                return p.frame_locator('#mcel-shell-frame')
            p.goto(origin+MANAGEMENT_ROUTES['network']);f=expect(MANAGEMENT_ROUTES['network'],'network')
            count=p.evaluate('history.length')
            f.locator('a[data-slh-target="remote-seh"]').click();f=expect(MANAGEMENT_ROUTES['remote-seh'],'remote-seh')
            assert p.evaluate('history.length')==count+1
            f.locator('a[data-slh-target="network"]').click();expect(MANAGEMENT_ROUTES['network'],'network')
            assert p.evaluate('history.length')==count+2
            p.go_back();expect(MANAGEMENT_ROUTES['remote-seh'],'remote-seh')
            p.go_forward();expect(MANAGEMENT_ROUTES['network'],'network')
            p.reload();expect(MANAGEMENT_ROUTES['network'],'network')
            f=p.frame_locator('#mcel-shell-frame')
            f.locator('a[data-slh-target="local"]').click();expect(MANAGEMENT_ROUTES['local'],'local')
            p.go_back();expect(MANAGEMENT_ROUTES['network'],'network')
            assert not unexpected,unexpected
            assert p.evaluate("__mcelApplicationsShell.select('desktop',true)") is True
            p.wait_for_function("()=>__mcelApplicationsShell.getActive()==='desktop'")
            p.go_back();expect(MANAGEMENT_ROUTES['network'],'network')
            p.goto(origin+'/applications/slh/network/workers');expect('/applications/slh/network/workers','network')
            assert p.frame_locator('#mcel-shell-frame').locator('body').get_attribute('data-mcel-slh-initial-view')=='worker-bank'
            assert not unexpected,unexpected
        finally:
            ctx.close();browser.close()


def test_slh_target_links_delegate_to_canonical_parent():
    """Actual generated child, synthetic parent transport; no HTTP required."""
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    html=render_slh_page('network').replace('<head>','<head><script>window.fetch=async()=>({ok:false,status:503,json:async()=>({ok:false})});</script>',1)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            p=browser.new_page(viewport={'width':1280,'height':850});p.set_default_timeout(15000)
            p.set_content('<iframe id="child" style="width:1200px;height:800px"></iframe>')
            p.evaluate('''html=>{window.calls=[];window.__mcelApplicationsShell={canonicalPromoted:true,registerWorkspaceAddress:(child,id,restore)=>{calls.push(['register',id,restore===null]);return {navigate:href=>{calls.push(['navigate',href]);return true},release:()=>{calls.push(['release'])}}}};document.querySelector('#child').srcdoc=html;}''',html)
            f=p.frame_locator('#child')
            f.locator('a[data-slh-target="remote-seh"]').wait_for(state='visible')
            assert p.evaluate('calls')==[['register','slh',True]]
            f.locator('a[data-slh-target="remote-seh"]').click()
            assert p.evaluate('calls')==[['register','slh',True],['navigate','/applications/slh/remote-seh']]
            assert f.locator('a[data-slh-target="network"]').get_attribute('aria-selected')=='true'
            # A modified link is not swallowed by the parent binding.
            modified=f.locator('a[data-slh-target="local"]').evaluate('''link=>{const e=new MouseEvent('click',{button:0,ctrlKey:true,bubbles:true,cancelable:true});document.addEventListener('click',function stop(ev){if(ev===e){window.modPrevented=ev.defaultPrevented;ev.preventDefault();}},{once:true});link.dispatchEvent(e);return window.modPrevented;}''')
            assert modified is False
            assert len(p.evaluate('calls'))==2
        finally:browser.close()
