"""One HTTP-origin integration witness: actual shell + Explorer + editor hosts.

This is intentionally separate from the short storage/authority regression gate.
All resources and operations are disposable browser fixtures.
"""
from urllib.parse import urlencode, urlsplit, parse_qs
from playwright.sync_api import Error, sync_playwright
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from test_mcel_code_editor_repository import scoped_html, state
from tools.mcel_phase2b_browser import launch_semantic_browser

ORIGIN='http://mcel-navigation.test'
FILE_JS=r'''<script>
window.fetch=async(url,opts)=>{const q=JSON.parse(opts.body||'{}');let d={ok:true};
if(url.endsWith('/roots'))d.roots=[{id:'workspace',label:'Workspace'}];
else if(url.endsWith('/list'))Object.assign(d,{root_id:q.root_id,relative_path:q.relative_path,entries:q.relative_path===''?[{relative_path:'one',name:'one',kind:'directory'}]:q.relative_path==='one'?[{relative_path:'one/src',name:'src',kind:'directory'}]:[{relative_path:'one/src/a.js',name:'a.js',kind:'file',category:'code',suggested_app:'code-editor',bytes:6}]});
else if(url.endsWith('/code-address'))Object.assign(d,{root_id:q.root_id,relative_path:q.relative_path,kind:q.kind,repository:{repo:'one'},file:q.kind==='directory'?null:'src/a.js'});
else throw Error('unexpected fixture '+url);return {ok:true,status:200,json:async()=>d};};
</script>'''


def test_explorer_handoff_restores_exact_repository_and_active_file():
    shell=render_applications_shell_candidate(canonical_promoted=True)
    explorer=render_semantic_page('file-manager',promoted=True).replace('<head>','<head>'+FILE_JS,1)
    editor=scoped_html()
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        context=browser.new_context(service_workers='block',viewport={'width':1280,'height':850});context.set_default_timeout(180000);context.set_default_navigation_timeout(180000)
        def route(r):
            u=urlsplit(r.request.url)
            if r.request.is_navigation_request() and u.scheme+'://'+u.netloc==ORIGIN and u.path in ('/applications/file-explorer','/applications/code-editor'):
                child=parse_qs(u.query).get('mcel-shell-child')==['1'];r.fulfill(status=200,content_type='text/html; charset=utf-8',body=(explorer if u.path.endswith('file-explorer') else editor) if child else shell);return
            r.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"FIXTURE_INERT"}')
        context.route('**/*',route)
        p=context.new_page()
        def frame(app):
            try:p.wait_for_function('app=>{const f=document.querySelector("#mcel-shell-frame"),w=f?.contentWindow,r=w?.document.querySelector("#mcel-workbench");return w?.__mcelWorkbench?.appId===app&&r&&!r.inert}',arg=app,polling=250)
            except Exception as exc:
                raise AssertionError(f'Expected app {app}; current top URL {p.url}; observed {p.evaluate("()=>{const f=document.querySelector(\"#mcel-shell-frame\");return {active:window.__mcelApplicationsShell?.getActive(),src:f?.getAttribute(\"src\"),status:f?.contentDocument?.querySelector(\"#mcel-workbench-status\")?.textContent}}") }') from exc
            return p.locator('#mcel-shell-frame').element_handle().content_frame()
        def nav(intent,args,expected):
            r=f.evaluate('([i,a])=>__mcelWorkbench.app.execute("intent:"+i,a)',[intent,args]);assert r['disposition']==expected,r
        try:
            p.goto(ORIGIN+'/applications/file-explorer?'+urlencode({'root':'workspace','directory':'one/src'}),wait_until='domcontentloaded')
            f=frame('file-explorer');nav('choose-entry',{'key':'one/src/a.js'},'selected')
            before=p.evaluate('history.length')
            # The real intent may retire its own frame before Playwright can
            # acknowledge evaluation. Only tolerate that exact transport race;
            # destination and history assertions below remain mandatory.
            try:
                f.evaluate('()=>{void __mcelWorkbench.app.execute("intent:open-with");}')
            except Error as exc:
                if 'Frame was detached' not in str(exc) or not f.is_detached():
                    raise
            p.wait_for_url(ORIGIN+'/applications/code-editor?repo=one&file=src%2Fa.js',wait_until='commit');g=frame('code-editor')
            g.wait_for_function('__mcelWorkbench.app.documentWorkspaceState().activeFile==="src/a.js"',polling=250)
            assert state(g)['openFiles']==['src/a.js'] and g.evaluate('__editorModel.value')=='one A\n'
            assert parse_qs(urlsplit(p.url).query)=={'repo':['one'],'file':['src/a.js']}
            assert p.evaluate('history.length')==before+1
            assert g.evaluate('__editorEffects')==[]
            p.go_back(wait_until='domcontentloaded');f=frame('file-explorer')
            # Directory handoff has no child file parameter; remembered file state
            # is recovered by the receiving repository workspace itself.
            nav('enter-directory',{'relativePath':'one'},'completed')
            f.locator('[data-mcel-open-repository]').click();g=frame('code-editor')
            g.wait_for_function('__mcelWorkbench.app.documentWorkspaceState().activeFile==="src/a.js"',polling=250)
            assert parse_qs(urlsplit(p.url).query)=={'repo':['one'],'file':['src/a.js']}
            assert g.evaluate('__editorEffects')==[]
        finally:context.close();browser.close()
