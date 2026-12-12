"""WS07: real Git scope witnesses, current Revision Service, no live remotes."""
import json
import subprocess
from pathlib import Path
from urllib.parse import urlencode
import pytest
from main_computer.revision_service import RevisionError, RevisionService
from main_computer.revision_service.website_scope import resolve
from main_computer.viewport_routes_revision_service import dispatch, ROOT as API
from main_computer.mcel_navigation_contract import validate_workspace_query
from main_computer.website_project_manifest import read_website_project_files
from test_mcel_web_studio_ws02 import seed
from test_revision_service_revctrl02b1 import setup, git, enroll, commit_fixture
from test_revision_service_revctrl02b2 import wait

ROOT=Path(__file__).resolve().parents[1]
SCRIPTS=ROOT/'main_computer/web/applications/scripts'
ALPHA='runtime/websites/alpha-site/index.html'
BETA='runtime/websites/beta-site/index.html'

@pytest.fixture
def websites(setup):
    s,a,b=setup;commit_fixture(a);commit_fixture(b);seed(a)
    # Starter HTML is written as native text by the project creator. This
    # fixture promises canonical historical blobs even on Windows, where
    # core.autocrlf=false intentionally preserves whatever bytes we add.
    for name in (ALPHA,BETA):
        path=a/name
        path.write_bytes(path.read_bytes().replace(b'\r\n',b'\n'))
    git(a,'add','--',ALPHA,BETA);git(a,'commit','-m','website baseline')
    for name in (ALPHA,BETA):
        assert b'\r' not in git(a,'show','HEAD:'+name)
    p=enroll(s,a,'Actual website repository')['id'];q=enroll(s,b,'Different repository')['id']
    return s,a,b,p,q


def call(s,method,path,query=None,body=None):
    return dispatch(s,method,API+'/'+path,urlencode(query or {}),body)[1]


def refuse(code,fn):
    with pytest.raises(RevisionError) as exc:fn()
    assert exc.value.code==code,exc.value.payload()


def test_exact_scope_resolution_and_stale_revision(websites):
    s,a,b,p,q=websites;revision=read_website_project_files(a,'alpha-site')['revision'];head=git(a,'rev-parse','HEAD')
    v=call(s,'GET','website-scope',{'site':'alpha-site','revision':revision})
    assert (v['project_id'],v['path_prefix'],v['revision'])==(p,'runtime/websites/alpha-site',revision)
    refuse('WEBSITE_REPOSITORY_MISMATCH',lambda:resolve(s,'alpha-site',q))
    refuse('INVALID_WEBSITE_SCOPE',lambda:resolve(s,'../alpha-site'))
    (a/ALPHA).write_bytes(b'changed')
    refuse('STALE_WEBSITE_REVISION',lambda:resolve(s,'alpha-site',revision=revision))
    assert git(a,'rev-parse','HEAD')==head
    assert len(s.list()['projects'])==2
    # A different source checkout is not permission to use its Git history.
    other=RevisionService(s.state_root,s.roots,write_roots=s.write_roots,main_root=a,checkout_root=b)
    assert resolve(other,'alpha-site')['project_id']==p


def test_ignored_and_unregistered_sites_not_auto_enrolled(websites):
    s,a,b,p,q=websites
    (a/'.gitignore').write_bytes(b'runtime/websites/hub-site/\n')
    refuse('WEBSITE_NOT_VERSIONED',lambda:resolve(s,'hub-site'))
    fresh=RevisionService(s.state_root.parent/'fresh',s.roots,main_root=a)
    refuse('WEBSITE_REPOSITORY_UNREGISTERED',lambda:resolve(fresh,'alpha-site'))
    assert not fresh.list()['projects']
    # A nested independent repository is not silently assigned to its parent.
    nested=a/'runtime/websites/alpha-site';git(nested,'init','--template=')
    refuse('WEBSITE_REPOSITORY_UNREGISTERED',lambda:resolve(s,'alpha-site'))
    n=enroll(s,nested,'Independent website')['id']
    assert resolve(s,'alpha-site')['project_id']==n and resolve(s,'alpha-site')['path_prefix']==''


def test_scoped_changes_history_and_reads(websites):
    s,a,b,p,q=websites;repo='repositories/'+p+'/'
    (a/ALPHA).write_bytes(b'alpha changed');(a/BETA).write_bytes(b'beta changed')
    (a/'old.txt').write_bytes(b'unrelated');(a/'runtime/websites/alpha-site/new.txt').write_bytes(b'new')
    v=call(s,'GET',repo+'changes',{'site':'alpha-site','limit':1});assert v['total']>=2
    rows=v['changes'];token=v['observation_token'];offset=v['next_offset']
    while offset is not None:
        v=call(s,'GET',repo+'changes',{'site':'alpha-site','offset':offset,'token':token,'limit':1});rows+=v['changes'];offset=v['next_offset']
    assert {ALPHA,'runtime/websites/alpha-site/new.txt'}<={r['path'] for r in rows}
    assert all(r['path'].startswith('runtime/websites/alpha-site/') for r in rows)
    refuse('STALE_OBSERVATION',lambda:call(s,'GET',repo+'changes',{'site':'beta-site','offset':1,'token':token}))
    git(a,'add','--',BETA);git(a,'commit','-m','beta only');beta_oid=git(a,'rev-parse','HEAD').decode().strip()
    history=call(s,'GET',repo+'history',{'site':'alpha-site'});assert all(r['oid']!=beta_oid for r in history['revisions'])
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:call(s,'GET',repo+'history',{'site':'alpha-site','path':BETA}))
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:call(s,'GET',repo+'content',{'site':'alpha-site','oid':beta_oid,'path':BETA}))
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:call(s,'GET',repo+'precise-diff',{'site':'alpha-site','path':BETA}))


def test_real_scoped_commit_and_restore(websites):
    s,a,b,p,q=websites;old=git(a,'rev-parse','HEAD').decode().strip()
    (a/ALPHA).write_bytes(b'alpha selected\n');(a/BETA).write_bytes(b'beta staged\n');git(a,'add','--',BETA)
    payload={'kind':'preserve_selected_work','project_id':p,'expected_version':1,'paths':[ALPHA],'source':'worktree','message':'Save alpha only'}
    scope={'site':'alpha-site'}
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:call(s,'POST','intents',scope,{**payload,'paths':[ALPHA,BETA]}))
    refuse('WEBSITE_SCOPE_OPERATION_REFUSED',lambda:call(s,'POST','intents',scope,{**payload,'kind':'switch_branch'}))
    outside=call(s,'POST','intents',None,{**payload,'paths':[BETA],'source':'index'})['plan']
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:call(s,'POST','plans/'+outside['id']+'/execute',scope,{'digest':outside['digest'],'idempotency_key':'f'*32,'confirm':True}))
    plan=call(s,'POST','intents',scope,payload)['plan']
    op=call(s,'POST','plans/'+plan['id']+'/execute',scope,{'digest':plan['digest'],'idempotency_key':'a'*32,'confirm':True})['operation']
    result=wait(s,op['id']);assert result['state']=='succeeded',result
    assert git(a,'diff','--name-only','HEAD^','HEAD').splitlines()==[ALPHA.encode()]
    assert git(a,'diff','--cached','--name-only').splitlines()==[BETA.encode()]
    assert (a/BETA).read_bytes()==b'beta staged\n'
    restore={'kind':'restore_historical_file','project_id':p,'expected_version':1,'revision':old,'path':ALPHA}
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:call(s,'POST','intents',scope,{**restore,'historical_path':BETA}))
    pl=call(s,'POST','intents',scope,restore)['plan']
    op=call(s,'POST','plans/'+pl['id']+'/execute',scope,{'digest':pl['digest'],'idempotency_key':'b'*32,'confirm':True})['operation']
    result=wait(s,op['id']);assert result['state']=='succeeded',result
    assert (a/ALPHA).read_bytes()==git(a,'show',old+':'+ALPHA)
    assert (a/BETA).read_bytes()==b'beta staged\n'


def test_address_codec_scope_parity():
    p='a'*32;path='/applications/revision-control/changes';valid='project='+p+'&site=alpha-site'
    invalid=['site=alpha-site','project='+p+'&site=../alpha-site','project='+p+'&site=alpha-site&site=beta-site']
    assert validate_workspace_query(path,valid)
    assert all(not validate_workspace_query(path,q) for q in invalid)
    cases=[['revision-control',path+'?'+q] for q in [valid,*invalid]]
    r=subprocess.run(['node',str(ROOT/'tests/mcel_workspace_address_authority_cases.cjs'),'codec'],input=json.dumps(cases),text=True,capture_output=True,timeout=30)
    assert r.returncode==0,r.stderr
    assert json.loads(r.stdout)==[path+'?'+valid,None,None,None]


def open_revision_tools(page):
    """Exercise the actual MCEL workspace tab, not a hidden form or direct intent."""
    from playwright.sync_api import expect
    tab=page.get_by_role('tab',name='Revision Control',exact=True)
    form=page.locator('[data-mcel-region="interface-region:web-studio.revisions"] form[data-intent="intent:open-revisions"]')
    expect(tab).to_be_visible()
    tab.click()
    expect(tab).to_have_attribute('aria-selected','true')
    expect(form).to_be_visible()
    button=form.get_by_role('button',name='Open scoped Revision Control',exact=True)
    expect(button).to_be_visible()
    expect(button).to_be_enabled()
    return button


def test_browser_web_studio_handoff_guard(websites):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_web_studio_application import render_web_studio_page
    from test_mcel_web_studio_ws02 import call as project_call
    from urllib.parse import urlsplit
    s,a,b,p,q=websites;requests=[]
    def bridge(path,body):
        requests.append(path)
        if path.startswith(API+'/'):
            u=urlsplit(path)
            try:return dispatch(s,'GET',u.path,u.query)
            except RevisionError as e:return e.status,e.payload()
        return project_call(a,path,body)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1400,'height':900});page.expose_function('ws07Request',bridge)
            shim='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.ws07Request(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load');assert page.evaluate('window.__mcelAppMountReady') is True
            from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
            witness=install_intent_witness(page,"web-studio","WS07 isolated browser contract")
            run=lambda n,a=None:execute_intent(page,witness,n,a)
            assert run('choose-site',{'key':'alpha-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            t=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');original=t.input_value();t.fill('unsaved source')
            assert run('open-revisions',{'view':'changes'})['disposition']=='failed'
            assert not any(path.startswith(API+'/website-scope') for path in requests)
            t.fill(original)
            from playwright.sync_api import expect
            expect(page.locator('form[data-intent="intent:open-revisions"]')).to_be_hidden()
            button=open_revision_tools(page)
            button.click()
            page.wait_for_function('p=>document.querySelector("#mcel-workbench-status").textContent.includes("/applications/revision-control/changes?project="+p+"&site=alpha-site")',arg=p)
            assert len([path for path in requests if path.startswith(API+'/website-scope')])==1
            # Preserve the existing independent History handoff witness as well.
            assert run('open-revisions',{'view':'history'})['disposition']=='completed'
            page.wait_for_function('p=>document.querySelector("#mcel-workbench-status").textContent.includes("/applications/revision-control/history?project="+p+"&site=alpha-site")',arg=p)
            assert len([path for path in requests if path.startswith(API+'/website-scope')])==2
            (a/ALPHA).write_bytes(b'external change')
            assert run('open-revisions',{'view':'changes'})['disposition']=='failed'
            page.evaluate('window.__mcelWorkbench.app.unmount()')
        finally:browser.close()


def test_revision_port_scoped_workflow(websites):
    """Real backend reads and exact mutations through the existing RC port, in Chromium."""
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from urllib.parse import urlsplit
    s,a,b,p,q=websites;requests=[]
    (a/ALPHA).write_bytes(b'alpha change');(a/BETA).write_bytes(b'beta change')
    def bridge(method,path,body):
        requests.append((method,path,body));u=urlsplit(path)
        try:return dispatch(s,method,u.path,u.query,body)
        except RevisionError as e:return e.status,e.payload()
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page();page.expose_function('ws07RevisionRequest',bridge)
            page.add_script_tag(path=str(SCRIPTS/'mcel-revision-control-ports.js'))
            result=page.evaluate('''async ([p,q])=>{
              const port=McelRevisionControlPorts.create({confirm:()=>true,randomKey:()=>"c".repeat(32),fetcher:async(path,opt)=>{const [status,v]=await window.ws07RevisionRequest(opt.method,path,opt.body?JSON.parse(opt.body):null);return {ok:status<400,status,json:async()=>v}}});
              const invoke=(n,a={},risk="external-read")=>port.invoke({appId:"revision-control",intentId:"intent:"+n,effectId:"effect:"+n+".request",capabilityId:"capability:revision-"+(risk==="consequential"?"executor":"observer"),operation:n,runtimeMethod:n.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),risk,arguments:a});
              const reject=async(fn)=>{try{await fn();return false;}catch(_){return true;}};
              port.setAddressProject(p);port.setWebsiteSite("alpha-site");port.setAddressCommit(()=>true);
              const selected=port.beforeCollectionSelection("intent:choose-project",p,"");
              const other=port.beforeCollectionSelection("intent:choose-project",q,p);
              const context=await invoke("read-context",{project:p});
              const files=await invoke("load-changes",{project:p});
              const item=files.find(v=>v.title.endsWith("/index.html"));
              const history=await invoke("load-history",{project:p,path:"",search:""});
              const denied=await reject(()=>invoke("load-history",{project:p,path:"runtime/websites/beta-site/index.html",search:""}));
              const remoteDenied=await reject(()=>invoke("discover-remotes",{project:p}));
              await invoke("toggle-file",{project:p,file:item.id});
              const review=await invoke("preserve-selected",{project:p,source:"worktree",message:"Browser selected alpha"});
              const guard=!port.canDepart();await invoke("approve-plan",{project:p},"consequential");
              const blockedPending=!port.canDepart();
              let progress;for(let i=0;i<60;i++){progress=await invoke("refresh-operation-result",{project:p});if(["succeeded","failed","recovery"].includes(progress.phase))break;await new Promise(r=>setTimeout(r,100));}
              const canDepart=port.canDepart();port.dispose();return {selected,other,context,files,history,denied,remoteDenied,review,guard,blockedPending,progress,canDepart};
            }''',[p,q])
            assert result['selected'] and not result['other'] and 'Website scope: alpha-site' in result['context']['repository']
            assert all(v['title'].startswith('runtime/websites/alpha-site/') for v in result['files'])
            assert result['history'] and result['denied'] and result['remoteDenied'] and result['guard']
            assert result['review']['status']=='REVIEWED' and result['progress']['phase']=='succeeded',result
            assert result['canDepart']
            assert git(a,'diff','--name-only','HEAD^','HEAD').splitlines()==[ALPHA.encode()]
            assert (a/BETA).read_bytes()==b'beta change'
            assert all('site=alpha-site' in path for method,path,body in requests if method=='POST')
        finally:browser.close()


def test_shell_handoff_preserves_website_address():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    project='b'*32;destination='/applications/revision-control/history?project='+project+'&site=alpha-site'
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1280,'height':850});page.route('**/*',lambda route:route.abort())
            page.set_content(render_applications_shell_candidate(canonical_promoted=True),wait_until='domcontentloaded')
            page.evaluate('''()=>{const data=new Map();Object.defineProperty(window,'sessionStorage',{value:{get length(){return data.size},key:i=>[...data.keys()][i]??null,getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,String(v))}});window.commits=[];history.pushState=(s,t,url)=>commits.push(url);__mcelApplicationsShell.select('web-studio',true);document.querySelector('#mcel-shell-frame').srcdoc='<body data-active-app="web-studio"><p>source</p></body>';commits.length=0;}''')
            page.frame_locator('#mcel-shell-frame').locator('p').wait_for()
            result=page.evaluate('''href=>{const shell=__mcelApplicationsShell,source=document.querySelector('#mcel-shell-frame');let dirty=true;const lease=shell.registerResourceNavigation(source.contentWindow,{bindingId:'fixture-web-studio',isCurrent:()=>true,isDirty:()=>dirty,authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{}});if(!lease)throw Error('lease refused');const blocked=shell.requestWorkspaceOpen(source.contentWindow,'revision-control',href,()=>true);dirty=false;const stale=shell.requestWorkspaceOpen(source.contentWindow,'revision-control',href,()=>false);const unscoped=shell.requestWorkspaceOpen(source.contentWindow,'revision-control',href.split('&site=')[0],()=>true);const accepted=shell.requestWorkspaceOpen(source.contentWindow,'revision-control',href,()=>true);return {blocked,stale,unscoped,accepted,active:shell.getActive(),src:document.querySelector('#mcel-shell-frame').getAttribute('src'),commits};}''',destination)
            assert result=={'blocked':False,'stale':False,'unscoped':False,'accepted':True,'active':'revision-control','src':destination+'&mcel-shell-child=1','commits':[destination]},result
        finally:browser.close()


@pytest.mark.skipif(__import__('os').environ.get('MCEL_WS07_LIVE_NAVIGATION')!='1',reason='Opt-in real loopback navigation gate')
def test_live_scoped_navigation(websites):
    """Actual HTTP transport and actual paired hosts; isolated dispatcher, not production gateway."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import urlsplit
    from threading import Thread
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_web_studio_application import render_web_studio_page
    from main_computer.mcel_revision_control_application import render_revision_control_page
    from test_mcel_web_studio_ws02 import call as project_call, BASE
    s,a,b,p,q=websites;requests=[]
    (a/ALPHA).write_bytes(b'live alpha');(a/BETA).write_bytes(b'live beta')
    pages={'/applications/web-studio':render_web_studio_page(ROOT),**{'/applications/revision-control/'+v:render_revision_control_page(ROOT,initial_view=v) for v in ('changes','history')}}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):self.serve('GET')
        def do_POST(self):self.serve('POST')
        def serve(self,method):
            requests.append((method,self.path));u=urlsplit(self.path)
            if method=='GET' and u.path in pages:
                status,content,ctype=200,pages[u.path].encode(),'text/html; charset=utf-8'
            elif u.path.startswith(API+'/') or u.path.startswith(BASE):
                body=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0)))) if method=='POST' else None
                try:
                    status,value=dispatch(s,method,u.path,u.query,body) if u.path.startswith(API+'/') else project_call(a,self.path,body)
                except RevisionError as e:status,value=e.status,e.payload()
                content,ctype=json.dumps(value).encode(),'application/json'
            else:status,content,ctype=404,b'not found','text/plain'
            self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    url=f'http://127.0.0.1:{server.server_port}';dest=url+'/applications/revision-control/changes?project='+p+'&site=alpha-site'
    try:
        with sync_playwright() as pw:
            browser,_=launch_semantic_browser(pw)
            try:
                page=browser.new_page(viewport={'width':1400,'height':900});page.on('dialog',lambda d:d.accept())
                page.goto(url+'/applications/web-studio?site=alpha-site',wait_until='load');assert page.evaluate('window.__mcelAppMountReady')
                run=lambda n,args={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,args])
                # The canonical tools tab defaults to Preview. Open the Revision Control
                # tab through its real control before submitting the generated form.
                page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site" && !document.querySelector("#mcel-workbench").inert')
                button=open_revision_tools(page)
                button.click();page.wait_for_url(dest)
                assert page.evaluate('window.__mcelAppMountReady')
                page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:changes")?.some(v=>v.title.endsWith("/index.html"))')
                observe=lambda n:page.evaluate('n=>window.__mcelWorkbench.app.readState("state:"+n)',n)
                assert observe('project')==p and 'Website scope: alpha-site' in observe('context')['repository']
                assert all(v['title'].startswith('runtime/websites/alpha-site/') for v in observe('changes'))
                assert run('switch-view',{'choice':'history'})['disposition']=='completed'
                assert page.url==dest.replace('/changes?','/history?')
                page.go_back();page.wait_for_url(dest);page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:view")==="changes"')
                page.reload(wait_until='load');assert page.evaluate('window.__mcelAppMountReady')
                page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:changes")?.some(v=>v.title.endsWith("/index.html"))')
                assert all(v['title'].startswith('runtime/websites/alpha-site/') for v in observe('changes'))
                page.get_by_role('link',name='Exit website scope — open full repository').click();page.wait_for_url(dest.split('&site=')[0]);assert page.evaluate('window.__mcelAppMountReady')
                page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:changes")?.some(v=>v.title==="runtime/websites/beta-site/index.html")')
                assert not any(m=='POST' for m,_ in requests)
            finally:browser.close()
    finally:server.shutdown();server.server_close();thread.join()
