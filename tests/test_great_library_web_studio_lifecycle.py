"""Fixed local Great Library adoption, semantic transport and lifecycle boundaries."""
import json
from pathlib import Path
import pytest
from main_computer import web_studio_glr_local as glr
from main_computer import website_project_manifest as w
from main_computer import web_studio_publishing as pub
from main_computer import web_studio_runtime as runtime
from main_computer.mcel_web_studio_application import compile_web_studio
from test_mcel_web_studio_ws02 import call, BASE

DEPLOYMENT='0ca6a918-83f8-4d79-819d-24d200058a3b'
IDS=dict(zip(glr.SERVICES,('1'*64,'2'*64,'3'*64)))

@pytest.fixture
def docker(monkeypatch):
    state={s:True for s in glr.SERVICES}; actions=[]; faults=set()
    def inspect(s):
        mounts={'database':{'/var/lib/postgresql/data':'database'},'great-library':{'/var/lib/great-library/assets':'assets','/var/lib/great-library/fence':'monetary_fence'},'website':{}}[s]
        ports={str(p)+'/tcp':[{'HostIp':'127.0.0.1','HostPort':str(p)}] for p in (8780,8781)} if s=='great-library' else {}
        return {'Id':IDS[s], 'Name':'/'+glr.PROJECT+'-'+s+'-1','Config':{'Labels':{'com.docker.compose.project':'foreign' if 'foreign' in faults and s=='website' else glr.PROJECT,'com.docker.compose.service':s}},'Mounts':[{'Type':'volume','Destination':k,'Name':glr.PROJECT+'_'+v} for k,v in mounts.items()], 'HostConfig':{'PortBindings':ports,'NetworkMode':'container:'+IDS['great-library'] if s=='website' else 'network'},'State':{'Running':state[s],'Health':{'Status':'healthy' if state[s] else 'unhealthy'}}}
    def command(*args):
        if args[0]=='inspect':return json.dumps([inspect(s) for s in glr.SERVICES])
        assert args[0] in ('start','stop')
        service=next(s for s,cid in IDS.items() if cid==args[-1]);actions.append((args[0],service))
        if 'command' in faults:raise w.WebsiteProjectError('injected failure')
        state[service]=args[0]=='start'
        return ''
    def http(deployment):
        if deployment!=DEPLOYMENT or 'http' in faults:raise w.WebsiteProjectError('identity mismatch')
        assert all(state.values())
    monkeypatch.setattr(glr,'_docker',command);monkeypatch.setattr(glr,'_verify_http',http)
    return state,actions,faults


def adopted(root):
    assert glr.register(root,DEPLOYMENT)['verified']
    return w.load_website_project(root,glr.SITE)


def action(root,project,name,**changes):
    body={'site_id':project.id,'revision':w._website_revision(project),'operation':'manage-local','action':name,'confirm':True}
    return call(root,BASE+'/publishing',body|changes)


def test_adoption_and_discovery_are_read_only_after_registration(tmp_path,docker):
    state,actions,faults=docker
    project=adopted(tmp_path)
    assert glr.register(tmp_path,DEPLOYMENT)['state']=='healthy'
    assert call(tmp_path,BASE)[1]['sites']==[{'id':glr.SITE,'name':'Great Library','kind':glr.KIND}]
    assert call(tmp_path,BASE+'/open?site='+glr.SITE)[1]['site']['kind']==glr.KIND
    assert pub.inspect(tmp_path,glr.SITE)['local_lifecycle']['verified']
    assert runtime.inspect_runtime(tmp_path,glr.SITE)['local_lifecycle']['verified']
    assert pub.visit(tmp_path,glr.SITE,'local')['url']==glr.URLS['public']
    assert not actions
    with pytest.raises(w.WebsiteProjectError):pub.visit(tmp_path,glr.SITE,'remote-prod')


def test_stop_start_restart_preserve_ids_and_order(tmp_path,docker):
    state,actions,_=docker;project=adopted(tmp_path)
    status,out=action(tmp_path,project,'stop');assert status==200 and out['receipt']['verified']
    assert actions==[('stop',s) for s in reversed(glr.SERVICES)] and not any(state.values())
    assert pub.inspect(tmp_path,glr.SITE)['local_lifecycle']['state']=='stopped'
    actions.clear();status,out=action(tmp_path,project,'start');assert status==200 and out['receipt']['verified']
    assert actions==[('start',s) for s in glr.SERVICES]
    actions.clear();status,out=action(tmp_path,project,'restart');assert status==200 and out['receipt']['verified']
    assert actions==[('stop',s) for s in reversed(glr.SERVICES)]+[('start',s) for s in glr.SERVICES]
    assert w.load_website_project(tmp_path,glr.SITE).manifest==project.manifest
    assert len(list((tmp_path/'runtime/reports/web-studio/publishing').glob('*.json')))==3


def test_wrong_scope_or_foreign_container_refuses(tmp_path,docker):
    state,actions,faults=docker
    with pytest.raises(w.WebsiteProjectError):glr.register(tmp_path,'a'*8+'-aaaa-aaaa-aaaa-'+'a'*12)
    assert not (tmp_path/'runtime/websites'/glr.SITE).exists()
    project=adopted(tmp_path);faults.add('foreign')
    assert action(tmp_path,project,'stop')[0]==400 and not actions
    assert pub.inspect(tmp_path,glr.SITE)['local_lifecycle']['state']=='unavailable'


def test_confirm_revision_and_fixed_actions(tmp_path,docker):
    project=adopted(tmp_path); _,actions,_=docker
    for changes in ({'confirm':False},{'revision':'bad'},{'action':'down --volumes'},{'container':'foreign'}):
        assert action(tmp_path,project,'start',**changes)[0] in (400,409)
    ordinary=w.create_website_project(tmp_path,'other-site','Other')
    assert action(tmp_path,ordinary,'stop')[0]==400
    assert not actions


def test_no_static_mutation_or_generic_publishing(tmp_path,docker):
    project=adopted(tmp_path);rev=w._website_revision(project)
    with pytest.raises(w.WebsiteProjectError):w.save_website_project_files(tmp_path,glr.SITE,html='new')
    with pytest.raises(w.WebsiteProjectError):w.archive_website_project(tmp_path,glr.SITE)
    with pytest.raises(w.WebsiteProjectError):w.create_website_project(tmp_path,glr.SITE,'overwrite')
    with pytest.raises(w.WebsiteProjectError):w.publish_website(tmp_path,glr.SITE)
    assert call(tmp_path,BASE+'/publishing',{'site_id':glr.SITE,'revision':rev,'operation':'plan','lane':'local'})[0]==400
    assert call(tmp_path,BASE+'/preview',{'site_id':glr.SITE,'revision':rev,'mode':'saved','overlay':{}})[0]==400
    assert w._website_revision(w.load_website_project(tmp_path,glr.SITE))==rev


def test_failure_receipt_never_claims_success(tmp_path,docker):
    project=adopted(tmp_path);_,actions,faults=docker;faults.add('command')
    status,out=action(tmp_path,project,'stop')
    assert status==200 and out['receipt']['verified'] is False and out['receipt']['state']=='reconciliation_required'
    assert actions==[('stop','website')]
    saved=json.loads((tmp_path/'runtime/reports/web-studio/publishing'/(out['receipt']['receipt_id']+'.json')).read_text())
    assert saved==out['receipt']


def test_canonical_semantic_intent():
    ir=compile_web_studio(Path(__file__).resolve().parents[1]);assert 'intent:manage-local' in {i['id'] for i in ir['intents']}


def test_browser_manage_adopted_site(tmp_path,docker):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_web_studio_application import render_web_studio_page
    state,actions,_=docker;adopted(tmp_path)
    w.create_website_project(tmp_path,'other-site','Other')
    html=render_web_studio_page(Path(__file__).resolve().parents[1])
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1360,'height':900})
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda d:d.accept())
            page.expose_function('wsTestRequest',lambda path,body:call(tmp_path,path,body))
            bridge="""<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>"""
            page.set_content(html.replace('</head>',bridge+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            execute=lambda n,a={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
            assert execute('choose-site',{'key':glr.SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="great-library"')
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.canManageLocal===true')
            assert page.evaluate('window.__mcelWorkbench.app.readState("state:source").editable') is False
            assert execute('manage-local',{'action':'stop'})['disposition']=='completed'
            assert not any(state.values()) and actions==[('stop',s) for s in reversed(glr.SERVICES)]
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.configuration==="stopped"')
            assert execute('manage-local',{'action':'start'})['disposition']=='completed'
            assert all(state.values())
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.configuration==="healthy"')
            assert execute('choose-site',{'key':'other-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="other-site"')
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.site==="other-site"')
            assert page.evaluate('window.__mcelWorkbench.app.readState("state:runtime-report").canManageLocal') is False
            assert not errors,errors
        finally:browser.close()
