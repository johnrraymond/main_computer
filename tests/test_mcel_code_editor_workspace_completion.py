"""Repository workspace conservation: real storage logic, source routes and native editor.

The browser witness uses deterministic disposable source/Monaco fixtures. It
never calls a source-write, revision-write, Aider or terminal-command endpoint.
"""
import json
from pathlib import Path
import shutil
import subprocess

import pytest
from playwright.sync_api import sync_playwright
from test_mcel_code_editor_repository import editor_server, isolated, state, open_file
from tools.mcel_phase2b_browser import launch_semantic_browser
from test_viewport_editor_project_transaction_routes import _post

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'main_computer/web/applications/scripts'


def node_test(body, *scripts):
    node = shutil.which('node')
    assert node, 'Node.js is required for repository-workspace contract tests'
    source = 'global.window=global;const assert=require("node:assert/strict");\n'
    source += '\n'.join((SCRIPTS / script).read_text(encoding='utf-8') for script in scripts)
    source += '\n(async()=>{\n' + body + '\n})().catch(e=>{console.error(e);process.exitCode=1;});'
    run = subprocess.run([node, '-'], input=source, text=True, encoding='utf-8', capture_output=True, timeout=30)
    assert run.returncode == 0, run.stdout + '\n' + run.stderr


NAV = 'mcel-resource-navigation.js'
WORKSPACE = 'mcel-code-editor-workspace.js'


def test_recovery_baseline_repository_and_storage_failure():
    node_test(r'''
    const data=new Map(),backend={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};
    const a={repo:'one',scope:'a'.repeat(64)},b={repo:'two',scope:'b'.repeat(64)};
    const path='src/a.js',w=McelCodeEditorWorkspace;
    const draft={loadedValue:'old',draft:'edited',dirty:true,editable:true,conflict:false};
    const first=w.fileState(a,backend);assert.equal(first.recover(path,'old',true),null);
    assert.equal(first.writeDraft(path,draft),true);assert.equal(first.conserved(path,draft),true);
    const second=w.fileState(a,backend);assert.deepEqual(second.recover(path,'old',true),draft);
    const other=w.fileState(b,backend);assert.equal(other.recover(path,'other',true),null);
    const conflict=second.recover(path,'external',true);
    assert.deepEqual(conflict,{...draft,editable:false,conflict:true});
    assert.equal(second.recover(path,'edited',true),null); // source already contains the draft
    assert.equal(second.recover(path,'old',false).conflict,true);
    const next={...draft,draft:'second tab'};assert.equal(second.writeDraft(path,next),true);
    assert.throws(()=>first.writeDraft(path,draft),/another tab/);assert.equal(first.conserved(path,draft),false);
    assert.throws(()=>first.writeDraft(path,null),/another tab/);
    assert.equal(second.writeDraft(path,null),true);assert.equal(w.fileState(a,backend).recover(path,'old',true),null);
    const broken=w.fileState(a,{getItem:()=>null,setItem:()=>{throw Error('quota');}});
    assert.throws(()=>broken.writeDraft(path,draft),/quota/);assert.equal(broken.conserved(path,draft),false);
    const malformed=w.fileState(a,{getItem:()=>'{',setItem:()=>{throw Error('unexpected write');}});
    assert.throws(()=>malformed.recover(path,'old',true),/Invalid recovery/);
    assert.throws(()=>malformed.writeDraft(path,draft),/Invalid recovery/);
    ''', NAV, WORKSPACE)


def test_workspace_metadata_view_and_recent_root_isolation():
    node_test(r'''
    const data=new Map(),backend={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};
    const w=McelCodeEditorWorkspace,a={repo:'one',scope:'a'.repeat(64),workspaceScope:'c'.repeat(64)},b={repo:'two',scope:'b'.repeat(64),workspaceScope:'c'.repeat(64)};
    const store=w.storage(a,backend);assert.equal(store.read().expandedDirectories,null);
    store.write({openFiles:['src/a.js'],activeFile:'src/a.js',terminal:'/applications/terminal?session=session-a',expandedDirectories:['src','src/deep']});
    store.write({openFiles:['src/a.js','src/b.js']});
    assert.deepEqual(store.read().expandedDirectories,['src','src/deep']);assert.equal(store.read().terminal,'/applications/terminal?session=session-a');
    assert.equal(w.storage(b,backend).read().terminal,null);
    const view={lineNumber:7,column:3,scrollTop:90,scrollLeft:12};
    w.fileState(a,backend).view('src/a.js',view);
    assert.deepEqual(w.fileState(a,backend).view('src/a.js'),view);assert.equal(w.fileState(b,backend).view('src/a.js'),null);
    assert.equal(w.fileState(a,backend).view('src/a.js',{...view,lineNumber:0}),null);
    assert.deepEqual(w.fileState(a,backend).view('src/a.js'),view);
    w.recentRepositories(a,backend).remember('one');w.recentRepositories(b,backend).remember('two');
    assert.deepEqual(w.recentRepositories(a,backend).read(),['two','one']);
    assert.deepEqual(w.recentRepositories({...a,workspaceScope:'d'.repeat(64)},backend).read(),[]);
    ''', NAV, WORKSPACE)


def test_graphical_repository_listing_and_revision_registry_are_read_only():
    node_test(r'''
    const w=McelCodeEditorWorkspace,info={repo:'one',scope:'a'.repeat(64),directory:'C:/work/one/src'},requests=[];let supported=true;
    global.fetch=async(url,opts)=>{
      requests.push([url,opts.method||'GET',opts.body]);const reply=d=>({ok:true,json:async()=>d});
      if(url.endsWith('/repository/resolve'))return reply({ok:true,repository:info,workspace_scope:'c'.repeat(64),git_owner:{supported,repository:supported?'C:/work/one':null}});
      if(url.endsWith('/editor/files'))return reply({repository:info,path:'',entries:[{kind:'dir',path:'src',name:'Source'},{kind:'file',path:'file.js'},{kind:'dir',path:'../outside'},{kind:'dir',path:'a/b'}]});
      if(url.startsWith('/api/revision/projects?'))return reply({ok:true,projects:[{id:'b'.repeat(32),path:'C:\\work\\two'},{id:'a'.repeat(32),path:'C:\\WORK\\one',name:'One'}],next_cursor:null});
      throw Error('Unexpected request '+url);
    };
    assert.deepEqual(await w.repositoryDirectories('one'),[{repo:'one/src',name:'Source'}]);
    assert.equal((await w.revisionProject(info)).id,'a'.repeat(32));
    supported=false;assert.equal(await w.revisionProject(info),null);
    await assert.rejects(()=>w.revisionProject({...info,directory:'C:/work/missing'}),/workspace changed/);
    assert.deepEqual(requests.map(r=>r[1]),['POST','POST','POST','GET','POST','POST']);
    assert.equal(JSON.parse(requests[1][2]).repo_scope,'one');
    ''', NAV, WORKSPACE)


def test_real_file_explorer_resolves_exact_code_target_and_directory(editor_server):
    base, root, project = editor_server
    # The fixture is a directory; explicitly mark the nearest repository.
    marker = project / '.git'
    if not marker.exists(): marker.mkdir()
    payload = {'root_id':'workspace','relative_path':'apps/demo/app.js','kind':'file'}
    result = _post(base, '/api/applications/file-explorer/code-address', payload)
    assert result['repository']['repo'] == 'apps/demo' and result['file'] == 'app.js'
    assert result['read_only'] is True
    folder = _post(base, '/api/applications/file-explorer/code-address', {'root_id':'workspace','relative_path':'apps','kind':'directory'})
    assert folder['repository']['repo'] == 'apps' and folder['file'] is None
    for bad in ({**payload,'relative_path':'../app.js'}, {**payload,'kind':'directory'}, {**payload,'relative_path':'missing.js'}):
        _post(base, '/api/applications/file-explorer/code-address', bad, expected_status=400)
    (root/'outside.js').write_text('plain source',encoding='utf-8')
    plain = _post(base, '/api/applications/file-explorer/code-address', {**payload,'relative_path':'outside.js'})
    assert plain['repository']['repo']=='.' and plain['file']=='outside.js'
    assert _post(base,'/api/applications/editor/repository/resolve',{'repo':'apps/demo'})['workspace_scope']==_post(base,'/api/applications/editor/repository/resolve',{'repo':'.'})['workspace_scope']


def test_read_port_handoff_retains_exact_address_and_rejects_stale_evidence():
    node_test(r'''
    const calls=[],navs=[];let finish;
    const reply=data=>({ok:true,status:200,json:async()=>data});
    const fetcher=async(url,opts)=>{
      const body=JSON.parse(opts.body);calls.push([url,body]);
      if(url.endsWith('/roots'))return reply({roots:[{id:'workspace',label:'Workspace'}]});
      if(url.endsWith('/list'))return reply({root_id:'workspace',relative_path:body.relative_path,entries:body.relative_path===''?[{relative_path:'src',name:'src',kind:'directory'}]:[{relative_path:'src/a.js',name:'a.js',kind:'file',suggested_app:'code-editor'}]});
      if(url.endsWith('/code-address')){
        const out={ok:true,root_id:body.root_id,relative_path:body.relative_path,kind:body.kind,repository:{repo:'src'},file:body.kind==='directory'?null:'a.js'};
        if(finish===false)return new Promise(resolve=>{finish=()=>resolve(reply(out));});
        return reply(out);
      }throw Error('Unexpected '+url);
    };
    const port=McelSemanticReadPorts.create({appId:'file-explorer',fetcher,navigate:route=>{navs.push(route);return true;}});
    const spec={'load-roots':['filesystem-read','roots','listRoots'],'browse':['filesystem-read','list','listDirectory'],'enter-directory':['filesystem-read','enter','openDirectory'],'open-with':['application-navigation','open','openSuggestedApp'],'open-repository':['application-navigation','open-repository','openRepository']};
    const req=(name,args)=>{const [cap,op,method]=spec[name];return {appId:'file-explorer',intentId:'intent:'+name,effectId:'effect:'+name+'.request',capabilityId:'capability:'+cap,operation:op,runtimeMethod:method,risk:'external-read',arguments:args};};
    const root={rootId:'workspace'},folder={...root,relativePath:'src'},file={...root,relativePath:'src/a.js'};
    await port.invoke(req('load-roots',{}));await port.invoke(req('browse',root));await port.invoke(req('enter-directory',folder));
    assert.equal(await port.authorize(req('open-repository',{...root,directory:'unobserved'})),false);
    await port.invoke(req('open-with',file));await port.invoke(req('open-repository',{...root,directory:'src'}));
    assert.deepEqual(navs,['/applications/code-editor?repo=src&file=a.js','/applications/code-editor?repo=src']);
    finish=false;const stale=port.invoke(req('open-with',file));await Promise.resolve();await port.invoke(req('browse',root));finish();await assert.rejects(stale,/editor-target-not-current/);assert.equal(navs.length,2);
    ''', NAV, 'mcel-semantic-read-ports.js')


def test_native_editor_restores_draft_and_directory_without_source_write():
    # Actual generated host, with disposable filesystem/Monaco and copied local
    # storage to simulate a fresh mount. No live provider or source mutations.
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            p=isolated(browser,'one','src/a.js')
            p.locator('textarea[data-fake-monaco-path="src/a.js"]').fill('unsaved recovery')
            assert state(p)['dirty'] and p.evaluate('__mcelWorkbench.app.editorDraftsConserved()')
            # Explicitly collapse src; restoration must respect the stored empty expansion list.
            p.locator('[data-mcel-tree-toggle="src"]').click()
            saved=p.evaluate('__repoSaved');assert p.evaluate('__editorEffects')==[]
            assert json.loads(saved['mcel.code-editor.workspace.v1:'+'a'*64])['expandedDirectories']==[]
            p.close()
            p=isolated(browser,'one','src/a.js',saved)
            assert state(p)['dirty'] and p.evaluate('__editorModel.value')=='unsaved recovery'
            assert p.evaluate('__mcelWorkbench.app.editorDraftsConserved()')
            assert p.locator('[data-mcel-tree-toggle="src"]').get_attribute('aria-expanded')=='false'
            p.evaluate('__mcelWorkbench.app.clearEditorActive()')
            assert state(p)['activeFile']=='' and state(p)['dirty']
            open_file(p,'src/a.js')
            assert p.evaluate('__editorModel.value')=='unsaved recovery'
            assert p.evaluate('__editorEffects')==[]
            p.get_by_role('button',name='Discard draft',exact=True).click()
            assert not state(p)['dirty'] and p.evaluate('__editorModel.value')=='one A\n'
            assert p.evaluate('__editorEffects')==[]
            p.close()
        finally:browser.close()


def test_shell_addressed_handoff_is_one_history_commit_and_failure_preserves_source():
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    from test_mcel_resource_activation_pilot import STORAGE
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            p=browser.new_page(viewport={'width':1280,'height':850});p.set_default_timeout(60000)
            p.route('**/*',lambda route:route.abort())
            p.set_content(render_applications_shell_candidate(canonical_promoted=True),wait_until='domcontentloaded',timeout=180000)
            p.evaluate(STORAGE)
            p.evaluate('()=>{__mcelApplicationsShell.select("file-explorer",true);document.querySelector("#mcel-shell-frame").srcdoc="<p>source</p>";commits.length=0;}')
            p.frame_locator('#mcel-shell-frame').locator('p').wait_for()
            result=p.evaluate('''()=>{
                const shell=__mcelApplicationsShell,source=document.querySelector('#mcel-shell-frame'),href='/applications/code-editor?repo=src&file=a.js';
                const stale=shell.requestWorkspaceOpen(source.contentWindow,'code-editor',href,()=>false);
                const original=history.pushState;history.pushState=()=>{throw Error('history unavailable');};
                const failed=shell.requestWorkspaceOpen(source.contentWindow,'code-editor',href,()=>true);
                const preserved=document.querySelector('#mcel-shell-frame')===source&&shell.getActive()==='file-explorer';
                history.pushState=original;
                const accepted=shell.requestWorkspaceOpen(source.contentWindow,'code-editor',href,()=>true);
                const active=shell.getActive(),target=document.querySelector('#mcel-shell-frame');
                return {stale,failed,preserved,accepted,active,src:target.getAttribute('src'),commits,replaced:target!==source};
            }''')
            assert result=={'stale':False,'failed':False,'preserved':True,'accepted':True,'active':'code-editor',
                            'src':'/applications/code-editor?repo=src&file=a.js&mcel-shell-child=1',
                            'commits':['/applications/code-editor?repo=src&file=a.js'],'replaced':True},result
            p.close()
        finally:browser.close()


def test_embedded_terminal_restores_retained_address_without_republish_or_replay():
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            p=browser.new_page();p.set_content('<nav></nav><main></main>')
            for script in (NAV,'mcel-terminal-sessions.js'):
                p.add_script_tag(content=(SCRIPTS/script).read_text(encoding='utf-8'))
            result=p.evaluate('''async()=>{
              const records=[{id:'session-a',label:'A'},{id:'session-b',label:'B'}];
              let retained='/applications/terminal?session=session-a',writes=[],effects=[];
              window.McelElementRegistry={mountElement(){return {getState:()=>({busy:false}),subscribe:()=>()=>{},destroy(){},fit(){},focus(){},ready:Promise.resolve(true)};}};
              const props={port:{list:async()=>({sessions:records}),create:async()=>{effects.push('create');},run:async()=>{effects.push('run');}},embeddedAddress:{read:()=>retained,write:v=>{retained=v;writes.push(v);return true;}}};
              const mount=()=>McelTerminalSessions.mount(document.querySelector('nav'),document.querySelector('main'),props);
              const settle=async()=>{for(let i=0;i<8;i++)await Promise.resolve();};
              let r=mount();await settle();const first=r.getAddress(),initialWrites=writes.length;
              document.querySelector('[data-mcel-terminal-select="session-b"]').click();await settle();r.destroy();
              r=mount();await settle();const restored=r.getAddress();r.destroy();
              retained='/applications/terminal?session=missing';r=mount();await settle();const missing=r.getAddress(),message=document.querySelector('[data-mcel-terminal-empty]').textContent;r.destroy();
              return {first,initialWrites,writes,effects,restored,missing,message,retained};
            }''')
            assert result['first']=='/applications/terminal?session=session-a' and result['initialWrites']==0
            assert result['restored']=='/applications/terminal?session=session-b'
            assert result['writes']==['/applications/terminal?session=session-b'] and result['effects']==[]
            assert result['missing']=='/applications/terminal' and 'unavailable' in result['message']
            assert result['retained']=='/applications/terminal?session=missing'
            p.close()
        finally:browser.close()


def test_monaco_model_uri_and_view_are_repository_scoped():
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            p=browser.new_page();p.set_content('<main></main>')
            p.add_script_tag(content=(SCRIPTS/'code-editor-monaco-adapter.js').read_text(encoding='utf-8'))
            result=p.evaluate('''async()=>{
              const models=new Map(),views=[];let current;
              window.monaco={Uri:{parse:s=>s},editor:{getModel:u=>models.get(u),createModel:(value,language,u)=>{const model={getValue:()=>value,setValue:v=>{value=v;},onDidChangeContent:()=>({dispose(){}})};models.set(u,model);return model;},create:(host,opts)=>{let pos={lineNumber:1,column:1},scroll={scrollTop:0,scrollLeft:0};current={layout(){},dispose(){},setPosition:p=>{pos=p;},getPosition:()=>pos,setScrollPosition:s=>{scroll=s;},getScrollTop:()=>scroll.scrollTop,getScrollLeft:()=>scroll.scrollLeft};return current;}}};
              const host=document.querySelector('main'),view={lineNumber:7,column:4,scrollTop:100,scrollLeft:12};
              const a=await MainComputerMonacoAdapter.mount({host,path:'src/a..js',value:'A',scope:'a'.repeat(64),initialView:view,onView:v=>views.push(v)});
              const initial=current.getPosition(),initialScroll=current.getScrollTop();current.setPosition({lineNumber:8,column:2});
              const b=await MainComputerMonacoAdapter.mount({host,path:'src/a..js',value:'B',scope:'b'.repeat(64)});
              const c=await MainComputerMonacoAdapter.mount({host,path:'src/a__js',value:'C',scope:'b'.repeat(64)});
              return {ok:[a.ok,b.ok,c.ok],initial,initialScroll,views,models:[...models].map(([k,m])=>[k,m.getValue()])};
            }''')
            assert result['ok']==[True,True,True],result
            assert result['initial']=={'lineNumber':7,'column':4} and result['initialScroll']==100
            assert result['views']==[{'lineNumber':8,'column':2,'scrollTop':100,'scrollLeft':12}]
            assert [v for _,v in result['models']]==['A','B','C'] and len({k for k,_ in result['models']})==3
            p.close()
        finally:browser.close()
