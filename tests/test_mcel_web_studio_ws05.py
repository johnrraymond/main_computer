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

def test_browser_runtime_contract(repo,monkeypatch):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    monkeypatch.setattr(websites,'_main_computer_directus_owner_for_port',lambda *a:None)
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1360,'height':900}); errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
            page.expose_function('wsTestRequest',lambda path,body:call(repo,path,body))
            bridge='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',bridge+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,a={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            assert run('inspect-runtime')['disposition']=='completed'
            config=json.loads(page.evaluate('window.__mcelWorkbench.app.readState("state:runtime-report")'))['config']
            config={**config,'runtime':'fastapi','capabilities':['api','forms'],'routes':[]}
            assert run('configure-backend',{'config':json.dumps(config)})['disposition']=='completed'
            assert json.loads(project(repo)['builder'])['backend']['runtime']=='fastapi'
            textarea=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');old=textarea.input_value();textarea.fill('<h1>unsaved</h1>')
            assert run('select-blog')['disposition']=='failed';assert textarea.input_value()=='<h1>unsaved</h1>';textarea.fill(old)
            for n,a in [('select-blog',{}),('prepare-sqlite',{}),('bind-directus',{'mode':'create_new','port':'28200'}),('prepare-blog',{})]:
                r=run(n,a);assert r['disposition']=='completed',r
                assert page.evaluate('window.__mcelWorkbench.app.readState("state:source").revision')==project(repo)['revision']
            assert run('inspect-runtime')['disposition']=='completed'
            report=json.loads(page.evaluate('window.__mcelWorkbench.app.readState("state:runtime-report")'));assert report['site_id']==SITE and report['runtime_plan']['state']!='ready'
            assert run('choose-site',{'key':'beta-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="beta-site"')
            assert not page.evaluate('window.__mcelWorkbench.app.readState("state:runtime-report")')
            page.evaluate('window.__mcelWorkbench.app.unmount()');assert not errors,errors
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
