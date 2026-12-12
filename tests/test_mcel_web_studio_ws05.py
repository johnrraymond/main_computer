"""WS05 acceptance: real disposable project/SQLite authority; explicitly doubled Docker seam."""
import json
import sqlite3
from pathlib import Path
import pytest
from main_computer import website_project_manifest as websites
from main_computer import web_studio_runtime as runtime
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws02 import BASE, call, seed

ROOT = Path(__file__).resolve().parents[1]
SITE = 'alpha-site'

def project(root,site=SITE):return websites.read_website_project_files(root,site)
def inspect(root,site=SITE):
    status,value=call(root,BASE+'/runtime?site='+site);assert status==200,value;return value

def mutate(root,op,**kwargs):
    return call(root,BASE+'/runtime',{'site_id':SITE,'revision':project(root)['revision'],'operation':op,'confirm':True,**kwargs})

def ok(root,op,**kwargs):
    status,value=mutate(root,op,**kwargs);assert status==200,value
    assert value['receipt']['operation']==op and value['receipt']['source']=='backend'
    assert value['project']['revision']==value['runtime']['revision']==project(root)['revision']
    return value

@pytest.fixture
def repo(tmp_path):seed(tmp_path);return tmp_path

def files(root):return {str(p.relative_to(root)):p.read_bytes() for p in (root/'runtime/websites').rglob('*') if p.is_file()}

def test_read_only_config_and_declarations(repo):
    before=files(repo); v=inspect(repo);assert v['configuration_only'] is True and v['runtime_plan']['state']=='not_selected';assert files(repo)==before
    config={'runtime':'fastapi','base_path':'/api','entry':'backend/app.py','capabilities':['api','forms','webhooks'],'routes':[{'method':'POST','path':'/api/contact','name':'Contact','source':'backend/app.py'},{'method':'POST','path':'/api/webhooks/inbound','name':'Webhook','source':'backend/app.py'}]}
    builder=json.loads(project(repo)['builder']);builder['arbitrary_other_section']={'keep':True};websites.save_website_project_files(repo,SITE,builder=json.dumps(builder))
    beta=project(repo,'beta-site'); v=ok(repo,'configure-backend',config=json.dumps(config));assert v['runtime']['config']==config and v['receipt']['verified'] is False
    assert json.loads(project(repo)['builder'])['arbitrary_other_section']=={'keep':True};assert project(repo,'beta-site')==beta
    for name in ('node-express','worker'):
        v=ok(repo,'configure-backend',config=json.dumps({**config,'runtime':name}));assert not v['receipt']['verified']
    for bad in ({**config,'runtime':'invalid'},{**config,'entry':'../beta-site/app.py'},{**config,'capabilities':['forms','forms']},{**config,'routes':config['routes']*2}):
        prior=files(repo);assert mutate(repo,'configure-backend',config=json.dumps(bad))[0]==400;assert files(repo)==prior

def test_real_sqlite_and_blog_preparation_preserve_data(repo,monkeypatch):
    # No Docker / deployment execution is admitted by these steps. Existing
    # port lookup is an observation; fix the result to keep this test isolated.
    monkeypatch.setattr(websites,'_main_computer_directus_owner_for_port',lambda *a:None)
    monkeypatch.setattr(websites,'configure_website_directus_runtime',lambda *a,**k:pytest.fail('Unexpected live runtime start'))
    before=project(repo,'beta-site'); p=repo/'runtime/websites'/SITE/'data/content.sqlite'
    assert mutate(repo,'prepare-sqlite')[0]==400
    intent=ok(repo,'select-blog');assert not p.exists() and not intent['receipt']['verified'];assert mutate(repo,'select-blog')[0]==400
    assert mutate(repo,'bind-directus',mode='create_new',port='28200')[0]==400
    v=ok(repo,'prepare-sqlite');assert p.is_file() and v['runtime']['sqlite']['source_exists']
    with sqlite3.connect(p) as db:
        db.execute('CREATE TABLE operator_content (value TEXT)');db.execute("INSERT INTO operator_content VALUES ('preserve me')")
    saved=p.read_bytes();v=ok(repo,'prepare-sqlite');assert v['receipt']['action']=='existing_database_preserved';assert p.read_bytes()==saved
    v=ok(repo,'bind-directus',mode='create_new',port='28200');assert v['receipt']['action']=='binding_saved_not_started';assert not v['receipt']['verified'];assert v['runtime']['connection']['database_volume']==SITE+'_directus_database'
    assert mutate(repo,'bind-directus',mode='use_existing',port='28201')[0]==400
    v=ok(repo,'prepare-blog');assert v['receipt']['action']=='prepared_pending_deploy' and not v['receipt']['verified']
    assert (repo/'runtime/websites'/SITE/'src/content/directus-client.js').is_file();assert v['runtime']['runtime_plan']['state']!='ready'
    assert p.read_bytes()==saved and project(repo,'beta-site')==before
    prior=files(repo);assert mutate(repo,'prepare-blog')[0]==400;assert mutate(repo,'select-blog')[0]==400;assert files(repo)==prior

def test_stale_mutation_and_destructive_operations_refused(repo):
    revision=project(repo)['revision'];websites.save_website_project_files(repo,SITE,css='/* intervening */')
    prior=files(repo)
    assert call(repo,BASE+'/runtime',{'site_id':SITE,'revision':revision,'operation':'select-blog','confirm':True})[0]==409
    for op,args in [('select-blog',{'confirm':False}),('prepare-sqlite',{'overwrite_sqlite':True}),('bind-directus',{'mode':'overwrite_existing','port':'28200'}),('reset-directus',{})]:
        assert mutate(repo,op,**args)[0]==400
    assert files(repo)==prior

def test_directus_execution_requires_actual_verified_receipt(repo,monkeypatch):
    ok(repo,'select-blog');ok(repo,'prepare-sqlite');ok(repo,'bind-directus',mode='create_new',port='28200')
    monkeypatch.setattr(runtime,'verify_start_scope',lambda *a:None)
    invocations=[]
    def fake(root,site,**kw):
        invocations.append((root,site,kw));return {'site_id':site,'ok':True,'verified':False}
    monkeypatch.setattr(websites,'configure_website_directus_runtime',fake)
    assert mutate(repo,'start-directus')[0]==400;assert invocations==[(repo,SITE,{'verify':True,'timeout_s':180.0})]
    monkeypatch.setattr(websites,'configure_website_directus_runtime',lambda *a,**k:{'site_id':'beta-site','ok':True,'verified':True})
    assert mutate(repo,'start-directus')[0]==400
    # Protocol seam only: this is NOT evidence of Docker execution.
    monkeypatch.setattr(websites,'configure_website_directus_runtime',lambda *a,**k:{'site_id':SITE,'ok':True,'verified':True,'cms_verify':[{'ok':True,'service':SITE+'-directus','public_url':'http://127.0.0.1:28200'}],'directus_bootstrap':[{'ok':True,'service':SITE+'-directus'}]})
    assert ok(repo,'start-directus')['receipt']['verified'] is True
    # Existing destructive intent must not reach the execution seam.
    websites.save_website_directus_connection(repo,SITE,{'mode':'overwrite_existing','destructive_confirmation':True})
    monkeypatch.setattr(websites,'configure_website_directus_runtime',lambda *a,**k:pytest.fail('Reset was admitted'))
    assert mutate(repo,'start-directus')[0]==400

def test_shared_directus_refused(repo,monkeypatch):
    ok(repo,'select-blog');ok(repo,'prepare-sqlite');ok(repo,'bind-directus',mode='create_new',port='28200')
    websites.save_website_directus_connection(repo,'beta-site',{'mode':'create_new','database_volume':SITE+'_directus_database','public_port':28201})
    monkeypatch.setattr(websites,'configure_website_directus_runtime',lambda *a,**k:pytest.fail('Shared volumes were admitted'))
    assert mutate(repo,'start-directus')[0]==400

def test_browser_runtime_contract(repo,monkeypatch,request):
    from urllib.parse import urlsplit
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from tools.mcel_test_intent_witness import install_intent_witness, execute_intent, intent_witness_snapshot
    from uuid import uuid4
    monkeypatch.setattr(websites,'_main_computer_directus_owner_for_port',lambda *a:None)
    witness=None
    with sync_playwright() as p:
        browser,browser_source=launch_semantic_browser(p)
        print("WS05 BROWSER",browser_source,flush=True)
        try:
            page=browser.new_page(viewport={'width':1360,'height':900},service_workers='block'); errors=[]
            origin='https://web-studio-acceptance.invalid'
            address=origin+'/applications/web-studio'
            served=False; unexpected=[]; mutations=[]
            html=render_web_studio_page(ROOT)
            def note(*args):
                print('WS05 BROWSER',*args,flush=True)
            def dialog(d):
                note('DIALOG',d.type)
                if d.type=='beforeunload':
                    unexpected.append(('beforeunload',page.url));d.dismiss()
                else:d.accept()
            def note_request(req):
                if req.is_navigation_request() and req.frame==page.main_frame:
                    note('MAIN NAVIGATION REQUEST',req.method,req.url)
            def fixture_route(route):
                nonlocal served
                req=route.request;u=urlsplit(req.url)
                path=u.path+('?' + u.query if u.query else '')
                if req.is_navigation_request() and req.frame==page.main_frame and req.url==address and not served:
                    served=True;route.fulfill(status=200,content_type='text/html; charset=utf-8',body=html);return
                if req.url==origin+'/favicon.ico' and req.method=='GET' and not req.is_navigation_request():
                    route.fulfill(status=204,body='');return
                if req.url.startswith(origin+'/') and not req.is_navigation_request() and ((req.method=='GET' and u.path in (BASE,BASE+'/open',BASE+'/runtime')) or (req.method=='POST' and u.path==BASE+'/runtime')):
                    body=req.post_data_json if req.method=='POST' else None
                    if req.method=='POST':
                        assert isinstance(body,dict)
                        mutations.append(body.get('operation'))
                    note('API',req.method,u.path)
                    status,value=call(repo,path,body)
                    note('API STATUS',status)
                    route.fulfill(status=status,content_type='application/json',body=json.dumps(value));return
                unexpected.append((req.method,req.url));note('UNEXPECTED REQUEST',req.method,req.url);route.abort()
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',dialog)
            page.on('request',note_request)
            page.on('framenavigated',lambda f:note('MAIN NAVIGATED',f.url) if f==page.main_frame else None)
            page.on('crash',lambda *_:note('PAGE CRASH'))
            page.on('close',lambda *_:note('PAGE CLOSED'))
            cdp=page.context.new_cdp_session(page)
            cdp.send('Page.enable')
            main_frame_id=cdp.send('Page.getFrameTree')['frameTree']['frame']['id']
            def requested_navigation(event):
                if event.get('frameId')==main_frame_id:
                    note('CDP MAIN NAVIGATION',event.get('reason'),event.get('url'))
            cdp.on('Page.frameRequestedNavigation',requested_navigation)
            cdp.on('Page.frameScheduledNavigation',requested_navigation)
            main_contexts=set()
            def created_context(event):
                ctx=event.get('context',{});aux=ctx.get('auxData',{})
                if aux.get('frameId')==main_frame_id and aux.get('isDefault'):
                    main_contexts.add(ctx['id']);note('MAIN CONTEXT CREATED',ctx['id'])
            def destroyed_context(event):
                cid=event.get('executionContextId')
                if cid in main_contexts:main_contexts.discard(cid);note('MAIN CONTEXT DESTROYED',cid)
            def cleared_contexts(_):
                main_contexts.clear();note('EXECUTION CONTEXTS CLEARED')
            cdp.on('Runtime.executionContextCreated',created_context)
            cdp.on('Runtime.executionContextDestroyed',destroyed_context)
            cdp.on('Runtime.executionContextsCleared',cleared_contexts)
            cdp.send('Runtime.enable')
            # Real document origin and native fetch, but every request stays in
            # the test process. Never fulfill a second document navigation.
            page.route('**/*',fixture_route)
            page.goto(address,wait_until='load')
            assert served and page.evaluate('window.__mcelAppMountReady') is True
            page.evaluate('window.__ws05DocumentIdentity = crypto.randomUUID()')
            identity=page.evaluate('window.__ws05DocumentIdentity')
            witness=install_intent_witness(page, 'web-studio', request.node.nodeid)
            def same_document():
                assert page.evaluate('window.__ws05DocumentIdentity')==identity,'Unexpected document replacement'
                assert not unexpected,unexpected
            def run(n,a=None):
                note('INTENT BEGIN',n,'URL',page.url)
                try:
                    result=execute_intent(page,witness,n,a)
                except Exception as exc:
                    note('INTENT INTERRUPTED',n,type(exc).__name__,'URL',page.url)
                    raise
                same_document()
                note('INTENT END',n,result.get('disposition'))
                return result
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            assert run('inspect-runtime')['disposition']=='completed'
            assert page.url==address+'?site='+SITE
            config=json.loads(page.evaluate('window.__mcelWorkbench.app.readState("state:runtime-report").configRaw'))
            config={**config,'runtime':'fastapi','capabilities':['api','forms'],'routes':[]}
            assert run('configure-backend',{'config':json.dumps(config)})['disposition']=='completed'
            assert json.loads(project(repo)['builder'])['backend']['runtime']=='fastapi'
            textarea=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');old=textarea.input_value();textarea.fill('<h1>unsaved</h1>')
            assert run('select-blog')['disposition']=='failed';assert textarea.input_value()=='<h1>unsaved</h1>';textarea.fill(old)
            for n,a in [('select-blog',{}),('prepare-sqlite',{}),('bind-directus',{'mode':'create_new','port':'28200','database_volume':'','uploads_volume':''}),('prepare-blog',{})]:
                r=run(n,a);assert r['disposition']=='completed',r
                assert page.evaluate('window.__mcelWorkbench.app.readState("state:source").revision')==project(repo)['revision']
            assert run('inspect-runtime')['disposition']=='completed'
            report=page.evaluate('window.__mcelWorkbench.app.readState("state:runtime-report")');assert report['site']==SITE and report['configuration']!='ready'
            assert run('choose-site',{'key':'beta-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="beta-site"')
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.site==="beta-site"')
            assert page.url==address+'?site=beta-site'
            assert mutations==['configure-backend','select-blog','prepare-sqlite','bind-directus','prepare-blog'],mutations
            same_document()
            page.evaluate('window.__mcelWorkbench.app.unmount()');assert not errors,errors
        finally:
            try:
                if witness is not None:
                    witness['finalObservation']=intent_witness_snapshot(page)
                    witness['mutations']=mutations
                    witness['unexpectedRequests']=unexpected
                    witness['pageErrors']=errors
                    path=ROOT/'runtime/reports/mcel-web-studio-intent-witness'/f'{uuid4().hex}.json'
                    try:
                        path.parent.mkdir(parents=True,exist_ok=True)
                        path.write_text(json.dumps(witness,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
                        print(f'MCEL WEB STUDIO INTENT WITNESS {path}',flush=True)
                    except OSError as exc:
                        print(f'MCEL WEB STUDIO INTENT WITNESS WRITE FAILED {exc}\n'+json.dumps(witness),flush=True)
            finally:browser.close()


def test_directus_owner_scope_refuses_foreign_port_and_volume(repo,monkeypatch):
    from types import SimpleNamespace
    p=websites.load_website_project(repo,SITE)
    connection={'service_name':SITE+'-directus','public_port':28200,'database_volume':SITE+'_directus_database','uploads_volume':SITE+'_directus_uploads','mode':'create_new'}
    owner={'project':websites.site_compose_project_name(SITE),'service':connection['service_name'],'image':'directus/directus:11.5.1','status':'running','id':'abcdef123456'}
    monkeypatch.setattr(websites,'_docker_containers_for_compose_service',lambda *a:{'checked':True,'owners':[owner]})
    monkeypatch.setattr(websites,'_docker_containers_publishing_port',lambda *a:{'checked':True,'owners':[{**owner,'project':'foreign'}]})
    with pytest.raises(websites.WebsiteProjectError,match='Foreign service or port'):runtime.verify_start_scope(repo,p,connection)
    monkeypatch.setattr(websites,'_docker_containers_publishing_port',lambda *a:{'checked':True,'owners':[owner]})
    monkeypatch.setattr(websites,'_container_args',lambda *a:list(a))
    monkeypatch.setattr(websites.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout='foreign-container\n'))
    with pytest.raises(websites.WebsiteProjectError,match='Foreign volume'):runtime.verify_start_scope(repo,p,connection)
    monkeypatch.setattr(websites.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout='abcdef1234567890\n'))
    runtime.verify_start_scope(repo,p,connection)
    monkeypatch.setattr(websites,'_docker_containers_publishing_port',lambda *a:{'checked':False,'owners':[]})
    with pytest.raises(websites.WebsiteProjectError,match='inspection unavailable'):runtime.verify_start_scope(repo,p,connection)


def test_blog_preparation_refuses_existing_custom_source(repo,monkeypatch):
    ok(repo,'select-blog');ok(repo,'prepare-sqlite');ok(repo,'bind-directus',mode='create_new',port='28200')
    p=repo/'runtime/websites'/SITE/'src/content/directus-client.js';p.parent.mkdir(parents=True,exist_ok=True);p.write_text('// operator-authored source',encoding='utf-8')
    before=files(repo);assert mutate(repo,'prepare-blog')[0]==400;assert files(repo)==before


@pytest.mark.skipif(__import__('os').environ.get('MCEL_WS05_LIVE_DIRECTUS')!='1',reason='Explicit opt-in to start a disposable Directus service and retain its named volumes')
def test_live_directus_disposable(tmp_path):
    """Actual Docker/Podman gate; no mocking and no real website resources.

    The opt-in authorizes a unique project and named volumes. Teardown stops
    only that Compose project; volumes are deliberately retained for evidence.
    """
    import os, shutil, socket, uuid, subprocess
    from main_computer.container_runtime import resolve_container_runtime
    site='ws05-'+uuid.uuid4().hex[:16]
    shutil.copytree(ROOT/'deploy/local-platform',tmp_path/'deploy/local-platform')
    websites.create_website_project(tmp_path,site,site)
    with socket.socket() as sock:
        sock.bind(('0.0.0.0',0));port=sock.getsockname()[1]
    def execute(op,**kw):
        status,value=call(tmp_path,BASE+'/runtime',{'site_id':site,'revision':project(tmp_path,site)['revision'],'operation':op,'confirm':True,**kw})
        assert status==200,value
        return value
    project_name=websites.site_compose_project_name(site)
    print('WS05 LIVE DISPOSABLE',site,'port',port,'compose',project_name,'volumes',site+'_directus_database',site+'_directus_uploads',flush=True)
    started=False
    try:
        execute('select-blog');execute('prepare-sqlite');execute('bind-directus',mode='create_new',port=str(port));execute('prepare-blog')
        started=True
        value=execute('start-directus');assert value['receipt']['verified'] is True and value['receipt']['checks']=={'service':True,'bootstrap':True}
        assert value['runtime']['runtime_plan']['state']!='ready'  # no website deploy in this gate
        print('WS05 LIVE RECEIPT',json.dumps(value['receipt']),flush=True)
    finally:
        if started:
            # Never delete volumes. The exact temporary compose scope is the
            # only authorized cleanup target. Report failure rather than hide it.
            compose=websites.site_generated_compose_path(tmp_path,site)
            if compose.is_file():
                cmd=resolve_container_runtime(cwd=tmp_path,probe=False).compose_args('-p',project_name,'-f',str(compose),'down')
                result=subprocess.run(cmd,cwd=tmp_path,text=True,capture_output=True,timeout=120,check=False)
                print('WS05 LIVE CLEANUP',result.returncode,'retained volumes',site+'_directus_database',site+'_directus_uploads',flush=True)
                assert result.returncode==0,'Disposable Directus container teardown failed; inspect the printed Compose project'
