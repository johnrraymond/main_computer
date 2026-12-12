"""WS06: real file/registry contracts; explicit execution seam and opt-in Docker gate."""
import json
import os
from pathlib import Path
import pytest
from main_computer import website_project_manifest as w
from main_computer import web_studio_publishing as pub
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws02 import BASE, call, seed
ROOT=Path(__file__).resolve().parents[1]
SITE='alpha-site'
URL=BASE+'/publishing'

def files(root):return {p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()}
def revision(root,site=SITE):return w._website_revision(w.load_website_project(root,site))
def op(root,operation,site=SITE,**kw):return call(root,URL,{'site_id':site,'revision':revision(root,site),'operation':operation,**kw})
def success(root,operation,**kw):
    code,v=op(root,operation,**kw);assert code==200,v;return v
@pytest.fixture
def repo(tmp_path,monkeypatch):
    seed(tmp_path);w.ensure_website_project_local_platform(tmp_path,w.load_website_project(tmp_path,SITE))
    monkeypatch.setattr(w,'_site_web_port_preflight',lambda *a:{'ok':True,'docker_checked':True,'owners':[]})
    return tmp_path

def test_plan_and_inspection_are_read_only(repo,monkeypatch):
    monkeypatch.setattr(w,'publish_website',lambda *a,**k:pytest.fail('Planning executed publisher'))
    before=files(repo)
    assert call(repo,URL+'?site='+SITE)[0]==200
    for lane in ('local','dev'):
        v=success(repo,'plan',lane=lane);assert v['read_only'] and v['target']['lane']==lane and v['target']['compose_project']==w.site_compose_project_name(SITE)
    assert files(repo)==before
    assert op(repo,'plan',lane='dev',html='unsaved')[0]==400
    assert op(repo,'plan',lane='dev',site='beta-site')[0]==400
    assert files(repo)==before

def test_single_use_and_content_binding(repo,monkeypatch):
    calls=[]
    def execute(root,site,**kw):calls.append((root,site,kw));return {'ok':True,'returncode':0,'verified':True}
    monkeypatch.setattr(w,'publish_website',execute)
    p=success(repo,'plan',lane='dev');assert op(repo,'publish',lane='local',plan_id=p['plan_id'],confirm=True)[0]==400;assert not calls
    p=success(repo,'plan',lane='local');(repo/'runtime/websites/alpha-site/new.txt').write_text('changed')
    assert op(repo,'publish',lane='local',plan_id=p['plan_id'],confirm=True)[0]==400;assert not calls
    p=success(repo,'plan',lane='local');assert op(repo,'publish',lane='local',plan_id=p['plan_id'],confirm=False)[0]==400
    v=success(repo,'publish',lane='local',plan_id=p['plan_id'],confirm=True);assert v['receipt']['verified'];assert calls==[(repo,SITE,{'lane':'local','dry_run':False,'verify':True,'timeout_s':600,'strict_identity':True})]
    assert op(repo,'publish',lane='local',plan_id=p['plan_id'],confirm=True)[0]==400;assert len(calls)==1
    p=success(repo,'plan',lane='dev');old=p['revision'];w.save_website_project_files(repo,SITE,css='/* changed */')
    assert call(repo,URL,{'site_id':SITE,'revision':old,'operation':'publish','lane':'dev','plan_id':p['plan_id'],'confirm':True})[0]==409

def test_failed_verification_and_foreign_port(repo,monkeypatch):
    p=success(repo,'plan',lane='local');monkeypatch.setattr(w,'publish_website',lambda *a,**k:{'ok':True,'returncode':0,'verified':False});v=success(repo,'publish',lane='local',plan_id=p['plan_id'],confirm=True);assert not v['receipt']['verified'] and v['receipt']['command_completed']
    monkeypatch.setattr(w,'_site_web_port_preflight',lambda *a:{'ok':True,'docker_checked':True,'owners':[{'project':'foreign','service':'foreign'}]});assert op(repo,'plan',lane='local')[0]==400
    monkeypatch.setattr(w,'_site_web_port_preflight',lambda *a:{'ok':True,'docker_checked':False,'owners':[]});assert op(repo,'plan',lane='local')[0]==400

def test_legacy_controller_and_scp_config_refused(repo):
    before=files(repo)
    c={'id':'remote-demo','name':'Remote demo','base_url':'https://coolify.example','roles':['remote-prod'],'default_for':[],'token_ref':'DEMO_TOKEN'}
    assert op(repo,'configure-controller',config=json.dumps(c),confirm=True)[0]==400
    assert op(repo,'configure-target',config=json.dumps({'controller_id':'remote-demo','domain':'https://alpha.example','remote_host':'deploy@host.example','remote_root':'/srv/main-computer/sites'}),confirm=True)[0]==400
    assert op(repo,'plan',lane='remote-prod')[0]==400 and files(repo)==before


def test_browser_publishing_contract(repo,monkeypatch,request):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from tools.mcel_test_intent_witness import install_intent_witness, execute_intent, intent_witness_snapshot
    from uuid import uuid4
    calls=[]
    witness=None
    def execute(*a,**k):calls.append(k);return {'ok':True,'returncode':0,'verified':False}
    monkeypatch.setattr(w,'publish_website',execute)
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1360,'height':900});page.on('dialog',lambda d:d.accept())
            page.expose_function('wsTestRequest',lambda path,body:call(repo,path,body))
            bridge='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',bridge+'</head>',1),wait_until='load');assert page.evaluate('window.__mcelAppMountReady') is True
            witness=install_intent_witness(page, 'web-studio', request.node.nodeid)
            run=lambda n,a=None:execute_intent(page,witness,n,a)
            assert run('choose-site',{'key':SITE})['disposition']=='selected';page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            assert run('publish-site',{'lane':'local'})['disposition']=='failed';assert not calls
            textarea=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');old=textarea.input_value();textarea.fill('<h1>unsaved</h1>')
            assert run('plan-publishing',{'lane':'local'})['disposition']=='failed';textarea.fill(old)
            assert run('plan-publishing',{'lane':'local'})['disposition']=='completed';assert not calls
            assert run('publish-site',{'lane':'dev'})['disposition']=='failed';assert not calls
            assert run('publish-site',{'lane':'local'})['disposition']=='completed';assert len(calls)==1
            assert 'not deployment-verified' in page.evaluate('window.__mcelWorkbench.app.readState("state:source").status')
            assert run('publish-site',{'lane':'local'})['disposition']=='failed';assert len(calls)==1
            page.evaluate('window.__mcelWorkbench.app.unmount()')
        finally:
            try:
                if witness is not None:
                    witness['finalObservation']=intent_witness_snapshot(page)
                    witness['publisherCallCount']=len(calls)
                    path=ROOT/'runtime/reports/mcel-web-studio-intent-witness'/f'{uuid4().hex}.json'
                    try:
                        path.parent.mkdir(parents=True,exist_ok=True)
                        path.write_text(json.dumps(witness,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
                        print(f'MCEL WEB STUDIO INTENT WITNESS {path}',flush=True)
                    except OSError as exc:
                        print(f'MCEL WEB STUDIO INTENT WITNESS WRITE FAILED {exc}\n'+json.dumps(witness),flush=True)
            finally:browser.close()

@pytest.mark.skipif(os.environ.get('MCEL_WS06_LIVE_LOCAL')!='1',reason='Opt-in disposable Docker local/dev publishing')
def test_live_disposable_local_dev(tmp_path):
    import shutil,uuid,subprocess
    from main_computer.container_runtime import resolve_container_runtime
    site='ws06-'+uuid.uuid4().hex[:16];shutil.copytree(ROOT/'deploy/local-platform',tmp_path/'deploy/local-platform')
    w.create_local_platform_website_project(tmp_path,site,site,regenerate_compose=False)
    name=w.site_compose_project_name(site)
    print('WS06 LIVE DISPOSABLE',site,name,flush=True)
    try:
        for lane in ('local','dev'):
            p=success(tmp_path,'plan',site=site,lane=lane);print('WS06 PLAN',p['target'],flush=True)
            v=success(tmp_path,'publish',site=site,lane=lane,plan_id=p['plan_id'],confirm=True);print('WS06 LIVE RECEIPT',v['receipt'],flush=True);assert v['receipt']['verified']
    finally:
        compose=w.site_generated_compose_path(tmp_path,site)
        if compose.is_file():
            cmd=resolve_container_runtime(cwd=tmp_path,probe=False).compose_args('-p',name,'-f',str(compose),'down')
            result=subprocess.run(cmd,cwd=tmp_path,text=True,capture_output=True,timeout=120,check=False);print('WS06 CLEANUP',result.returncode,flush=True);assert result.returncode==0

def test_execution_exception_is_uncertain_and_consumes_plan(repo,monkeypatch):
    p=success(repo,'plan',lane='local')
    def fail(*a,**k):raise TimeoutError('possibly already executed')
    monkeypatch.setattr(w,'publish_website',fail)
    v=success(repo,'publish',lane='local',plan_id=p['plan_id'],confirm=True)
    r=v['receipt'];assert not r['verified'] and r['action']=='deployment_outcome_uncertain'
    assert json.loads((repo/'runtime/reports/web-studio/publishing'/f"{r['receipt_id']}.json").read_text())==r
    assert op(repo,'publish',lane='local',plan_id=p['plan_id'],confirm=True)[0]==400

@pytest.mark.parametrize('wrong', ['identity','frontend',None])
def test_actual_publisher_strict_status_identity(repo,monkeypatch,wrong):
    from types import SimpleNamespace
    # Exercise the real publisher through its bounded infrastructure seams.
    monkeypatch.setattr(w,'_site_web_port_preflight',lambda *a:{'ok':True,'docker_checked':True,'owners':[]})
    monkeypatch.setattr(w,'_site_container_recreate_plan',lambda *a:{'required':False,'reasons':[]})
    monkeypatch.setattr(w.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout='',stderr=''))
    monkeypatch.setattr(w,'_wait_for_status_url',lambda *a:{'ok':True,'payload':{'ok':True,'site_id':'beta-site' if wrong=='identity' else SITE,'site_lane':'local','has_manifest':True,'has_index_html':True,'has_style_css':True}})
    monkeypatch.setattr(w,'_probe_text_url',lambda *a:{'ok':wrong!='frontend','body':'<html>site</html>'})
    v=w.publish_website(repo,SITE,lane='local',verify=True,strict_identity=True)
    assert v['verified'] is (wrong is None)
    assert w.load_website_project(repo,SITE).manifest['local_platform']['lanes']['local']['last_publish_verified'] is (wrong is None)
