"""Actual shell history and browser localStorage; disposable backend and Monaco."""
from urllib.parse import urlsplit,parse_qs,urlencode
from playwright.sync_api import sync_playwright
from tools.mcel_phase2b_browser import launch_semantic_browser
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from test_mcel_code_editor_repository import scoped_html,state,open_file

ORIGIN='http://mcel-navigation.test'
BASE=ORIGIN+'/applications/code-editor'


def test_repository_switch_history_and_independent_tab_restore():
    html=scoped_html();shell=render_applications_shell_candidate(canonical_promoted=True)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        context=browser.new_context(service_workers='block',viewport={'width':1280,'height':850});context.set_default_timeout(60000)
        context.set_default_navigation_timeout(180000)
        def route(r):
            u=urlsplit(r.request.url)
            if r.request.is_navigation_request() and u.scheme+'://'+u.netloc==ORIGIN and u.path=='/applications/code-editor':
                r.fulfill(status=200,content_type='text/html; charset=utf-8',body=html if parse_qs(u.query).get('mcel-shell-child')==['1'] else shell);return
            r.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"FIXTURE_INERT"}')
        context.route('**/*',route)
        def ready(p,repo,active):
            p.wait_for_function('([repo,active])=>{const f=document.querySelector("#mcel-shell-frame"),w=f?.contentWindow,r=w?.document.querySelector("#mcel-workbench");return r?.dataset.mcelRepository===repo&&!r.inert&&w.__mcelWorkbench?.app.documentWorkspaceState().activeFile===active}',arg=[repo,active],polling=250,timeout=180000)
            return p.locator('#mcel-shell-frame').element_handle().content_frame()
        def addressed(p,repo,file):
            p.wait_for_function('([repo,file])=>{const q=new URLSearchParams(location.search);return q.get("repo")===repo&&q.get("file")===file&&q.size===2}',arg=[repo,file])
        try:
            p=context.new_page();p.goto(BASE+'?'+urlencode({'repo':'one','file':'src/a.js'}),wait_until='domcontentloaded')
            f=ready(p,'one','src/a.js');open_file(f,'src/b.js');addressed(p,'one','src/b.js')
            assert state(f)['openFiles']==['src/a.js','src/b.js']
            # Repository switch refuses dirty source, including programmatic submission.
            f.locator('textarea[data-fake-monaco-path="src/b.js"]').fill('unsaved');assert state(f)['dirty']
            f.get_by_role('textbox',name='Repository root').fill('two');f.get_by_role('button',name='Open repository').click()
            assert 'Save or discard' in f.locator('[data-mcel-repository-status]').inner_text();addressed(p,'one','src/b.js')
            f.locator('textarea[data-fake-monaco-path="src/b.js"]').fill('one B\n');assert not state(f)['dirty']
            f.get_by_role('button',name='Open repository').click();f=ready(p,'two','');addressed(p,'two','')
            open_file(f,'src/a.js');addressed(p,'two','src/a.js');assert state(f)['openFiles']==['src/a.js'];assert f.evaluate('__editorModel.value')=='two A\n'
            p.go_back(wait_until='domcontentloaded');f=ready(p,'two','');addressed(p,'two','')
            p.go_back(wait_until='domcontentloaded');f=ready(p,'one','src/b.js');addressed(p,'one','src/b.js');assert state(f)['openFiles']==['src/a.js','src/b.js']
            p.go_forward(wait_until='domcontentloaded');f=ready(p,'two','');addressed(p,'two','')
            p.go_forward(wait_until='domcontentloaded');f=ready(p,'two','src/a.js');addressed(p,'two','src/a.js')
            p.reload(wait_until='domcontentloaded');f=ready(p,'two','src/a.js');assert f.evaluate('__editorModel.value')=='two A\n'
            other=context.new_page();other.goto(BASE+'?'+urlencode({'repo':'one','file':'src/a.js'}),wait_until='domcontentloaded');g=ready(other,'one','src/a.js');assert state(g)['openFiles']==['src/a.js','src/b.js'];assert g.evaluate('__editorModel.value')=='one A\n'
            assert f.evaluate('__editorEffects')==[] and g.evaluate('__editorEffects')==[]
        finally:context.close();browser.close()
