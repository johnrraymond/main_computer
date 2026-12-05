"""Repository-scoped authority and isolated canonical editor workspace acceptance."""
from pathlib import Path
import hashlib
import json
import pytest
from main_computer.editor_repository import resolve_repository, request_repository
from tools.mcel_code_editor_functional_parity_frob import candidate_html
from tools.mcel_phase2b_browser import launch_semantic_browser
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def test_repository_identity_is_directory_not_name(tmp_path):
    for name in ('left/project', 'right/project'):
        (tmp_path/name).mkdir(parents=True)
    left = resolve_repository(tmp_path, 'left/project')
    right = resolve_repository(tmp_path, 'right/project')
    assert left.scope != right.scope
    assert resolve_repository(tmp_path, 'left/project') == left
    assert resolve_repository(tmp_path, '.').path == tmp_path.resolve()
    for bad in ('../', 'left/../right/project', str(tmp_path), 'left\\project', 'missing', 'left//project'):
        with pytest.raises((ValueError, OSError)):
            resolve_repository(tmp_path, bad)
    with pytest.raises(ValueError):
        request_repository(tmp_path, {'repo_scope': 'left/project', 'repo_dir': '.'})


def test_real_source_routes_keep_same_names_separate(editor_server):
    from test_viewport_editor_project_transaction_routes import _post, _sha
    base, repo, project = editor_server
    other = repo/'other'; other.mkdir()
    (other/'app.js').write_bytes(b'other contents\n')
    r1 = _post(base, '/api/applications/editor/repository/resolve', {'repo':'apps/demo'})['repository']
    r2 = _post(base, '/api/applications/editor/repository/resolve', {'repo':'other'})['repository']
    assert r1['scope'] != r2['scope']
    for r, text in ((r1,"console.log('before');\n"),(r2,'other contents\n')):
        out=_post(base,'/api/applications/editor/read',{'repo_scope':r['repo'],'files':['app.js']})
        assert out['repository']==r and out['files'][0]['content']==text
    save=_post(base,'/api/applications/editor/project/file/save',{'repo_scope':'other','path':'app.js','expected_before_sha256':_sha('other contents\n'),'replacement_text':'changed\n','explicit_save':True,'stale_source_checked':True,'write_policy':'explicit-save'})
    assert save['repository']==r2 and (other/'app.js').read_bytes()==b'changed\n'
    assert (project/'app.js').read_bytes()==b"console.log('before');\n"
    prepared=_post(base,'/api/applications/editor/project/transaction/prepare',{'repo_scope':'other','changes':[{'operation':'modify','path':'app.js','expected_before_sha256':_sha('changed\n'),'replacement_text':'reviewed\n'}]})
    _post(base,'/api/applications/editor/project/transaction/apply',{'repo_scope':'apps/demo','handle':prepared['handle'],'approved':True,'reviewed':True},expected_status=400)
    assert (other/'app.js').read_bytes()==b'changed\n'
    applied=_post(base,'/api/applications/editor/project/transaction/apply',{'repo_scope':'other','handle':prepared['handle'],'approved':True,'reviewed':True})
    assert applied['repository']==r2 and (other/'app.js').read_bytes()==b'reviewed\n'

# Reuse the incumbent deterministic source service and Monaco adapter; add only
# the repository resolver and repository receipts. No source write is performed.
from test_viewport_editor_project_transaction_routes import editor_server

SCOPED_JS=r'''<script>
const oldFetch=window.fetch;
window.__repoRequests=[];
window.fetch=async (uri,opts={})=>{
 const p=String(uri),b=JSON.parse(opts.body||'{}');window.__repoRequests.push({p,b});
 const repo=b.repo_scope||b.repo;const valid=['.','one','two'].includes(repo);
 const info={repo,scope:(repo==='one'?'a':repo==='two'?'b':'c').repeat(64),directory:'C:/workspace/'+repo};
 const reply=(data,status=200)=>({ok:status<400,status,json:async()=>data});
 if(p.endsWith('/repository/resolve'))return valid?reply({ok:true,repository:info}):reply({error:'missing root'},400);
 if(p.endsWith('/editor/aider/status'))return valid?reply({ok:true,repository:info,activities:[],archives:[]}):reply({error:'missing root'},400);
 if(p.endsWith('/terminal/run'))return reply({ok:true,sessions:[]});
 if(p.endsWith('/editor/files')||p.endsWith('/editor/read')){
  if(!valid)return reply({error:'missing scope'},400);
  window.__editorFiles={'src/a.js':repo+' A\n','src/b.js':repo+' B\n'};
  const res=await oldFetch(uri,opts);return reply({...await res.json(),repository:info},res.status);
 }
 return oldFetch(uri,opts);
};
</script>'''


def scoped_html(session_choice="Restore session"):
    html=candidate_html(ROOT,promoted=True)
    # Put the wrapper after the existing fake service, not before it.
    anchor='return reply({error:\'not-isolated-endpoint:\'+path},404);\n};\n</script>'
    assert html.count(anchor)==1
    # The acceptance fixture explicitly clicks the actual consent control.
    chooser = '' if session_choice is None else '<script>const sessionChooser=new MutationObserver(()=>{const d=document.querySelector("dialog[data-mcel-session-restore][open]");if(d){const b=[...d.querySelectorAll("button")].find(b=>b.textContent==='+json.dumps(session_choice)+');if(b){sessionChooser.disconnect();b.click();}}});sessionChooser.observe(document.documentElement,{subtree:true,childList:true,attributes:true,attributeFilter:["open"]});</script>'
    return html.replace(anchor,anchor+SCOPED_JS+chooser,1)


def isolated(browser,repo,file=None,saved=None,session_choice="Restore session",wait_ready=True):
    from urllib.parse import urlencode
    params={'repo':repo} if repo is not None else {}; params.update({'file':file} if file is not None else {})
    url='http://mcel-navigation.test/applications/code-editor?'+urlencode(params)
    html=scoped_html(session_choice)
    # set_content has about:blank location, so inject a portable address and
    # a disposable local storage backend only. Application code is unchanged.
    html=html.replace("location.pathname==='/applications/code-editor'?await", "true?await",1)
    html=html.replace('parseAddress(global.location),repository=', 'parseAddress({href:window.__repoProbeURL}),repository=',1)
    init='<script>window.__repoProbeURL='+json.dumps(url)+';window.__repoSaved='+json.dumps(saved or {})+';Object.defineProperty(window,"localStorage",{value:{getItem:k=>__repoSaved[k]||null,setItem:(k,v)=>{__repoSaved[k]=v},removeItem:k=>{delete __repoSaved[k]},get length(){return Object.keys(__repoSaved).length},key:i=>Object.keys(__repoSaved)[i]??null}});</script>'
    p=browser.new_page();p.set_default_timeout(180000);p.set_content(html.replace('<head>','<head>'+init,1),wait_until='domcontentloaded',timeout=180000)
    if wait_ready:
        p.wait_for_function('()=>!!window.__mcelWorkbench?.app&&!document.querySelector("#mcel-workbench").inert',polling=250)
        p.evaluate('()=>window.__mcelAppMountReady')
    return p


def state(p): return p.evaluate('__mcelWorkbench.app.documentWorkspaceState()')
def open_file(p,path):
    assert p.evaluate('p=>__mcelWorkbench.app.restoreEditorFile(p)',path)


def test_actual_editor_restores_repository_tabs_and_active_file():
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            p=isolated(browser,'one','src/a.js');assert state(p)['activeFile']=='src/a.js',p.locator('[data-mcel-repository-status]').inner_text()
            open_file(p,'src/b.js');assert state(p)['openFiles']==['src/a.js','src/b.js']
            p.locator('textarea[data-fake-monaco-path="src/b.js"]').fill('unsaved');assert state(p)['dirty']
            p.get_by_role('textbox',name='Repository root').fill('two');p.get_by_role('button',name='Open repository').click()
            assert 'Save or discard' in p.locator('[data-mcel-repository-status]').inner_text()
            p.locator('textarea[data-fake-monaco-path="src/b.js"]').fill('one B\n');assert not state(p)['dirty']
            saved=p.evaluate('__repoSaved');assert all(c['b'].get('repo_scope')=='one' for c in p.evaluate('__repoRequests') if c['p'].endswith(('/editor/files','/editor/read')))
            p.close()
            p=isolated(browser,'two','src/a.js',saved);assert state(p)['openFiles']==['src/a.js'];assert p.evaluate('__editorModel.value')=='two A\n'
            saved=p.evaluate('__repoSaved');p.close()
            p=isolated(browser,'one','src/a.js',saved);assert state(p)['openFiles']==['src/a.js','src/b.js'];assert state(p)['activeFile']=='src/a.js';assert p.evaluate('__editorModel.value')=='one A\n'
            assert p.evaluate('__editorEffects')==[]
            p.close()
            p=isolated(browser,'one','src/missing.js',saved);assert state(p)['activeFile']=='';assert 'unavailable' in p.locator('[data-mcel-repository-status]').inner_text().lower();assert p.evaluate('__repoSaved')==saved
        finally:browser.close()


def test_aider_contexts_are_repository_owned(editor_server):
    from test_viewport_editor_project_transaction_routes import _post
    base,repo,_=editor_server
    (repo/'other').mkdir()
    left=_post(base,'/api/applications/editor/aider/status',{'repo_scope':'apps/demo'})
    right=_post(base,'/api/applications/editor/aider/status',{'repo_scope':'other'})
    assert left['repository']['scope']!=right['repository']['scope']
    _post(base,'/api/applications/aider/context/reset',{'repo_scope':'apps/demo','files':['app.js']})
    a=_post(base,'/api/applications/editor/aider/status',{'repo_scope':'apps/demo'})
    b=_post(base,'/api/applications/editor/aider/status',{'repo_scope':'other'})
    assert a['active']['repo_dir']==str((repo/'apps/demo').resolve())
    assert b['active']['repo_dir']==str((repo/'other').resolve())
    assert a['active']['files']==['app.js'] and b['active']['files']==[]


def test_embedded_terminal_roster_and_commands_use_repository_owner(editor_server,monkeypatch):
    from test_viewport_editor_project_transaction_routes import _post
    from main_computer import terminal_server
    base,repo,_=editor_server
    (repo/'other').mkdir()
    left=resolve_repository(repo,'apps/demo');right=resolve_repository(repo,'other')
    roster=[{'id':'session-a','owner':'code-editor:'+left.scope,'cwd':str(left.path)}, {'id':'session-b','owner':'code-editor:'+right.scope,'cwd':str(right.path)}, {'id':'shared','owner':'shared','cwd':str(repo)}]
    effects=[]
    monkeypatch.setattr(terminal_server,'ensure',lambda root:'fixture')
    def rpc(endpoint,request):
        if request['action']=='list':return {'ok':True,'sessions':[dict(s) for s in roster]}
        effects.append(dict(request));return {'ok':True,'session':{'id':'new','owner':request.get('owner'),'cwd':request.get('cwd')}}
    monkeypatch.setattr(terminal_server,'rpc',rpc)
    route='/api/applications/terminal/run'
    result=_post(base,route,{'action':'list','repo_scope':'apps/demo'})
    assert [s['id'] for s in result['sessions']]==['session-a']
    _post(base,route,{'action':'delete','session_id':'session-b','repo_scope':'apps/demo'},expected_status=400)
    _post(base,route,{'command':'echo fixture','repo_scope':'apps/demo'},expected_status=400)
    _post(base,route,{'command':'echo fixture','session_id':'session-b','repo_scope':'apps/demo'},expected_status=400)
    assert effects==[]
    _post(base,route,{'action':'create','repo_scope':'apps/demo','cwd':str(right.path),'owner':'shared'})
    assert effects[0]['cwd']==str(left.path) and effects[0]['owner']=='code-editor:'+left.scope
