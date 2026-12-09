"""Repository-scoped navigation: shared codec, real authority, native browser."""
import json
import subprocess
from pathlib import Path
import pytest
from main_computer.mcel_navigation_contract import make_destination, NavigationContractError, revision_control_navigation_routes
from test_revision_control_revctrl03 import browser, host, execute, observe, until
from test_revision_service_revctrl02b1 import git, setup

ROOT=Path(__file__).resolve().parents[1]
SCRIPTS=ROOT/'main_computer/web/applications/scripts'

def codec(cases):
    r=subprocess.run(['node',str(ROOT/'tests/mcel_workspace_address_authority_cases.cjs'),'codec'],input=json.dumps(cases),text=True,capture_output=True,timeout=30)
    assert r.returncode==0,{'exit_status':r.returncode,'stdout':r.stdout,'stderr':r.stderr}
    return json.loads(r.stdout)

def test_project_codec_parity_and_private_fields():
    project='a'*32
    paths=list(revision_control_navigation_routes().values())
    valid=[('revision-control',p+q) for p in paths for q in ('','?project='+project)]
    invalid=[('revision-control',paths[1]+q) for q in ('?project=','?project=foo','?project='+'A'*32,'?project='+project+'&project='+project,'?project='+project+'&plan='+'b'*32,'?project='+project+'&confirm=true','?project=%FF','?project='+project+'&mcel-shell-child=1')]
    invalid.append(('revision-control','/applications/revision-control/unknown?project='+project))
    for _,href in valid:make_destination('workspace.probe',href)
    for _,href in invalid:
        with pytest.raises(NavigationContractError):make_destination('workspace.probe',href)
    assert codec(valid)==[h for _,h in valid]
    assert codec(invalid)==[None]*len(invalid)

def test_addressed_project_observation_and_departure_port():
    # Real production port, controlled read responses, no browser/backend writes.
    script=r'''
const assert=require('node:assert/strict');
require(process.argv[1]);
const p='a'.repeat(32),q='b'.repeat(32),missing='c'.repeat(32),requests=[];
const fixture=id=>({id,name:id,path:'/fixtures/'+id});
const port=McelRevisionControlPorts.create({fetcher:async(path,opt)=>{requests.push([path,opt.method]);const value=path.includes('/projects/'+q)?{ok:true,project:fixture(q)}:path.includes('/projects/'+missing)?{ok:false,code:'PROJECT_NOT_FOUND'}:{ok:true,projects:[fixture(p)],next_cursor:null};return{ok:value.ok,status:value.ok?200:404,json:async()=>value};}});
const request={appId:'revision-control',intentId:'intent:load-projects',effectId:'effect:load-projects.request',capabilityId:'capability:revision-observer',operation:'load-projects',runtimeMethod:'loadProjects',risk:'external-read',arguments:{}};
(async()=>{
 port.setAddressProject(q);const rows=await port.invoke(request);assert.deepEqual(rows.map(r=>r.id),[q,p]);assert(requests.some(r=>r[0].endsWith(q)));assert(requests.every(r=>r[1]==='GET'));
 port.setAddressCommit(()=>false);assert.equal(port.beforeCollectionSelection('intent:choose-project',q,''),false);assert.equal(port.currentProject(),'');
 port.setAddressCommit(()=>true);assert.equal(port.beforeCollectionSelection('intent:choose-project',q,''),true);assert.equal(port.currentProject(),q);
 port.setAddressProject(missing);const observed=await port.invoke(request);assert.deepEqual(observed.map(r=>r.id),[p]);assert.equal(port.currentProject(),q);assert(requests.some(r=>r[0].endsWith(missing)));port.dispose();console.log('PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
'''
    r=subprocess.run(['node','-e',script,str(SCRIPTS/'mcel-revision-control-ports.js')],capture_output=True,text=True,timeout=30)
    assert r.returncode==0,{'exit_status':r.returncode,'stdout':r.stdout,'stderr':r.stderr}
    assert 'PASS' in r.stdout

def test_browser_project_address_reload_traversal_and_selection(browser,host):
    url,s,a,b,p,q,requests,errors=host
    (a/'both.txt').write_bytes(b'address witness\n');head=git(a,'rev-parse','HEAD')
    page=browser.new_page(viewport={'width':1560,'height':1000});page_errors=[];page.on('pageerror',lambda e:page_errors.append(str(e)))
    base=url+'/applications/revision-control';address=lambda view,project:base+'/'+view+'?project='+project
    try:
        page.goto(address('changes',p),wait_until='load');assert page.evaluate('window.__mcelAppMountReady'),page.locator('#mcel-workbench-status').inner_text()
        until(page,'p=>window.__mcelWorkbench.app.readState("state:project")===p&&window.__mcelWorkbench.app.readState("state:changes")?.length===1',p)
        assert page.url==address('changes',p)
        file=observe(page,'changes')[0]['id'];execute(page,'choose-file',{'key':file});execute(page,'toggle-file');assert len(observe(page,'basket'))==1
        execute(page,'switch-view',{'choice':'history'});assert page.url==address('history',p)
        page.go_back();until(page,'()=>window.__mcelWorkbench.app.readState("state:view")==="changes"');assert len(observe(page,'basket'))==1
        page.go_forward();until(page,'()=>window.__mcelWorkbench.app.readState("state:view")==="history"')
        execute(page,'choose-project',{'key':q});until(page,'q=>window.__mcelWorkbench.app.readState("state:project")===q&&!!window.__mcelWorkbench.app.readState("state:context")',q)
        assert page.url==address('history',q)
        page.go_back();until(page,'p=>window.__mcelWorkbench.app.readState("state:project")===p&&!!window.__mcelWorkbench.app.readState("state:context")',p)
        page.go_forward();until(page,'q=>window.__mcelWorkbench.app.readState("state:project")===q&&!!window.__mcelWorkbench.app.readState("state:context")',q)
        page.reload(wait_until='load');assert page.evaluate('window.__mcelAppMountReady');assert observe(page,'project')==q
        missing='f'*32;page.goto(address('history',missing),wait_until='load');assert page.evaluate('window.__mcelAppMountReady');assert observe(page,'project')=='';assert 'unavailable' in page.locator('#mcel-workbench-status').inner_text().lower();assert page.url==address('history',missing)
        assert not any(method=='POST' for method,*_ in requests),requests
        assert git(a,'rev-parse','HEAD')==head
        assert not errors and not page_errors,(errors,page_errors)
    finally:page.close()


def test_inert_browser_repository_navigation_and_review_guard(browser,setup):
    # Deliberately no history/navigation claims: this isolated DOM witness
    # uses a direct Python dispatcher bridge, not a live gateway or HTTP origin.
    from urllib.parse import urlsplit
    from main_computer.mcel_revision_control_application import render_revision_control_page
    from main_computer.viewport_routes_revision_service import dispatch,ROOT as API
    from main_computer.revision_service import RevisionError
    from test_revision_service_revctrl02b1 import commit_fixture,enroll
    s,a,b=setup;commit_fixture(a);commit_fixture(b);p=enroll(s,a,'Alpha')['id'];q=enroll(s,b,'Beta')['id']
    (a/'both.txt').write_bytes(b'guard witness\n');requests=[]
    def bridge(method,path,body):
        requests.append((method,path));u=urlsplit(path)
        assert u.path.startswith(API+'/'),path
        try:status,value=dispatch(s,method,u.path,u.query,body)
        except RevisionError as e:status,value=e.status,{'ok':False,'code':e.code,'message':str(e)}
        return {'status':status,'value':value}
    page=browser.new_page(viewport={'width':1560,'height':1000});page_errors=[];page.on('pageerror',lambda e:page_errors.append(str(e)))
    try:
        page.expose_function('__revisionFixtureRequest',bridge)
        page.evaluate('''()=>{window.fetch=async(path,opts={})=>{const r=await window.__revisionFixtureRequest(opts.method||'GET',path,opts.body?JSON.parse(opts.body):null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>r.value}};window.confirm=()=>false;}''')
        page.set_content(render_revision_control_page(ROOT,initial_view='changes'),wait_until='domcontentloaded')
        assert page.evaluate('window.__mcelAppMountReady'),page.locator('#mcel-workbench-status').inner_text()
        execute(page,'choose-project',{'key':p});until(page,'()=>window.__mcelWorkbench.app.readState("state:changes")?.length===1')
        assert page.locator('[data-mcel-navigation-group]').count()==2
        assert page.locator('[data-intent="intent:switch-view"][href$="?project='+p+'"]').count()==16
        file=observe(page,'changes')[0]['id'];execute(page,'choose-file',{'key':file});execute(page,'toggle-file')
        execute(page,'switch-view',{'choice':'history'});execute(page,'switch-view',{'choice':'changes'});assert len(observe(page,'basket'))==1
        execute(page,'preserve-selected',{'message':'Guard witness','source':'worktree'});assert observe(page,'review')['status']=='REVIEWED'
        for name,args in [('switch-view',{'choice':'history'}),('choose-project',{'key':q})]:
            result=page.evaluate('([name,args])=>window.__mcelWorkbench.app.execute("intent:"+name,args)',[name,args]);assert result['disposition']=='refused-before-attempt',result
        assert observe(page,'project')==p and observe(page,'view')=='changes'
        execute(page,'discard-plan');execute(page,'choose-project',{'key':q});until(page,'q=>window.__mcelWorkbench.app.readState("state:project")===q&&!!window.__mcelWorkbench.app.readState("state:context")',q)
        assert not any('/execute' in path for _,path in requests),requests
        assert not page_errors,page_errors
    finally:page.close()


def test_shell_code_editor_handoff_exact_project_and_departure(browser):
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    page=browser.new_page(viewport={'width':1280,'height':850})
    project='b'*32;destination='/applications/revision-control/history?project='+project
    try:
        page.route('**/*',lambda route:route.abort())
        page.set_content(render_applications_shell_candidate(canonical_promoted=True),wait_until='domcontentloaded')
        page.evaluate('''()=>{const data=new Map();Object.defineProperty(window,'sessionStorage',{value:{get length(){return data.size},key:i=>[...data.keys()][i]??null,getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,String(v))}});window.commits=[];history.pushState=(s,t,url)=>commits.push(url);__mcelApplicationsShell.select('code-editor',true);document.querySelector('#mcel-shell-frame').srcdoc='<body data-active-app="code-editor"><p>source</p></body>';commits.length=0;}''')
        page.frame_locator('#mcel-shell-frame').locator('p').wait_for()
        result=page.evaluate('''href=>{const shell=__mcelApplicationsShell,source=document.querySelector('#mcel-shell-frame');let dirty=true;
          const lease=shell.registerResourceNavigation(source.contentWindow,{bindingId:'fixture-code-editor',isCurrent:()=>true,isDirty:()=>dirty,authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{}});
          if(!lease)throw Error('Source fixture lease refused');
          const blocked=shell.requestWorkspaceOpen(source.contentWindow,'revision-control',href,()=>true);dirty=false;
          const stale=shell.requestWorkspaceOpen(source.contentWindow,'revision-control',href,()=>false);
          const preserved=document.querySelector('#mcel-shell-frame')===source;
          const accepted=shell.requestWorkspaceOpen(source.contentWindow,'revision-control',href,()=>true),target=document.querySelector('#mcel-shell-frame');
          return {blocked,stale,preserved,accepted,active:shell.getActive(),src:target.getAttribute('src'),commits,replaced:source!==target};}''',destination)
        assert result=={'blocked':False,'stale':False,'preserved':True,'accepted':True,'active':'revision-control','src':destination+'&mcel-shell-child=1','commits':[destination],'replaced':True},result
    finally:page.close()


def test_rebase_preserves_wallet_and_slh_address_authority():
    valid=[('wallet','/applications/wallet?view=history&network=mainnet&historyNetwork=all'),
           ('wallet','/applications/wallet?view=transfer&network=testnet&historyNetwork=dev'),
           *[('slh','/applications/slh'+suffix) for suffix in ('','/local','/workers','/local/workers','/network','/network/workers','/remote-seh')]]
    invalid=[('wallet','/applications/wallet?network=bogus'),('wallet','/applications/wallet?view=unknown'),
             ('wallet','/applications/wallet?historyNetwork=bogus'),('wallet','/applications/wallet?project='+'a'*32),
             ('slh','/applications/slh/unknown'),('slh','/applications/slh/network?project='+'a'*32)]
    for _,href in valid:make_destination('workspace.probe',href)
    # The browser's SLH route allowlist is intentionally narrower than the
    # generic Python destination grammar (which also supports templates).
    for app,href in invalid:
        if href=='/applications/slh/unknown':continue
        with pytest.raises(NavigationContractError):make_destination('workspace.probe',href)
    assert codec(valid)==[href for _,href in valid]
    assert codec(invalid)==[None]*len(invalid)
