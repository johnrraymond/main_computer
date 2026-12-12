"""GLR07D local packaged runtime admission, persistence and gateway tests."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid
from types import SimpleNamespace
import pytest
import yaml
from main_computer import website_project_manifest as w
from main_computer import web_studio_glr_provision as p
from main_computer import web_studio_publishing as pub
from main_computer import local_platform_lifecycle as life
from test_mcel_web_studio_ws06 import repo, success, op, files, SITE, ROOT
from test_mcel_web_studio_ws05 import ok
from glr_external_fixture import bind_test_package


def choose(root,site=SITE,rows=None):
    bind_test_package(root)
    project=w.load_website_project(root,site)
    data=json.loads((project.path/'builder.json').read_text())
    data['backend']={'runtimes':p.ONLY if rows is None else rows}
    w.save_website_project_files(root,site,builder=json.dumps(data))
    return w.load_website_project(root,site)


def placement(root,site=SITE):
    pr=w.load_website_project(root,site)
    l=w.lane_config(root,pr,'local')
    return pr,l['service'],l['port']


def fake_docker(monkeypatch):
    monkeypatch.setattr(p,'check_ownership',lambda *a,**k:set())


def test_plan_is_read_only_and_other_lanes_refused(repo,monkeypatch):
    choose(repo);fake_docker(monkeypatch);before=files(repo)
    result=success(repo,'plan',lane='local')
    assert result['target']['packaged_runtime']==p.package(repo)[0] and result['read_only']
    assert files(repo)==before and not p.bound(repo,SITE)
    for lane in ('dev','remote-prod'):assert op(repo,'plan',lane=lane)[0]==400
    assert files(repo)==before


def test_confirmed_publisher_extends_existing_compose(repo,monkeypatch):
    choose(repo);fake_docker(monkeypatch)
    calls=[]
    monkeypatch.setattr(w,'_site_container_recreate_plan',lambda *a:{'required':False,'reasons':[]})
    monkeypatch.setattr(w.subprocess,'run',lambda command,**kw:(calls.append(command) or SimpleNamespace(returncode=0,stdout='',stderr='')))
    monkeypatch.setattr(w,'_wait_for_status_url',lambda *a:{'ok':True,'payload':{'ok':True,'site_id':SITE,'site_lane':'local','has_manifest':True,'has_index_html':True,'has_style_css':True}})
    monkeypatch.setattr(w,'_probe_text_url',lambda *a:{'ok':True,'body':'<html>site</html>'})
    monkeypatch.setattr(p,'verify',lambda *a,**k:{'verified':True,'deployment_id':str(uuid.uuid4())})
    plan=success(repo,'plan',lane='local');v=success(repo,'publish',lane='local',plan_id=plan['plan_id'],confirm=True)
    assert v['receipt']['verified'] and v['receipt']['packaged_runtime_verify']['verified']
    pr,service,port=placement(repo);s=p.read_state(repo,SITE);compose=w.site_generated_compose_path(repo,SITE)
    spec=yaml.safe_load(compose.read_text()); rows=spec['services']
    assert set(rows)=={service,p.API,p.DB} and calls[-1][-1]==service
    assert rows[service]['ports']==[f'127.0.0.1:{port}:8080']
    assert rows[service]['depends_on']=={p.API:{'condition':'service_healthy'}}
    assert rows[p.API]['depends_on']=={p.DB:{'condition':'service_healthy'}}
    assert not rows[p.API].get('ports') and not rows[p.DB].get('ports')
    assert {k:v['name'] for k,v in spec['volumes'].items()}==p.volume_names(s)
    assert rows[p.API]['environment']['GLR_OPERATOR_WALLETS']=='' and 'GLR_COMMERCE_FIXTURE' not in rows[p.API]['environment']
    private=p.directory(repo,SITE);secret=(private/'database.env').read_text().split('=',1)[1].strip()
    assert secret not in compose.read_text() and secret not in json.dumps(v)
    assert not private.is_relative_to(pr.path)
    compile((private/'gateway/launch.py').read_text(),'launch.py','exec')
    assert op(repo,'publish',lane='local',plan_id=plan['plan_id'],confirm=True)[0]==400


def test_snapshot_isolation_and_reuse(repo,monkeypatch):
    choose(repo);w.ensure_website_project_local_platform(repo,w.load_website_project(repo,'beta-site'));choose(repo,'beta-site');fake_docker(monkeypatch)
    a=p.prepare(repo,*placement(repo)); b=p.prepare(repo,*placement(repo,'beta-site'))
    assert a['owner']!=b['owner'] and set(p.volume_names(a).values()).isdisjoint(p.volume_names(b).values())
    f=p.directory(repo,SITE)/'database.env';secret=f.read_bytes()
    assert p.prepare(repo,*placement(repo))==a and f.read_bytes()==secret
    assert secret!=(p.directory(repo,'beta-site')/'database.env').read_bytes()
    (p.directory(repo,SITE)/'package/library/app.py').write_text('changed')
    with pytest.raises(ValueError,match='snapshot changed'):p.prepare(repo,*placement(repo))


def test_plan_source_drift_and_direct_publish_refused(repo,monkeypatch):
    choose(repo);fake_docker(monkeypatch);plan=success(repo,'plan',lane='local')
    original=p.package
    def drift(*args,**kwargs):
        ev,fs=original(*args,**kwargs);return ev|{'source_digest':'f'*64},fs
    monkeypatch.setattr(p,'package',drift)
    assert op(repo,'publish',lane='local',plan_id=plan['plan_id'],confirm=True)[0]==400
    with pytest.raises(w.WebsiteProjectError,match='not admitted'):w.publish_website(repo,SITE,strict_identity=True)
    assert not p.bound(repo,SITE)


def test_volume_and_container_ownership(repo,monkeypatch):
    choose(repo);pr,service,port=placement(repo)
    def docker(root,*args):
        if args[0]=='ps':return 'foreign\n'
        if args[0]=='inspect':return json.dumps([{'Config':{'Labels':{'com.docker.compose.service':service,'com.docker.compose.project':w.site_compose_project_name(SITE)}}}])
        raise AssertionError(args)
    monkeypatch.setattr(p,'_docker',docker)
    with pytest.raises(ValueError,match='foreign'):p.prepare(repo,pr,service,port)
    assert not p.bound(repo,SITE)
    with monkeypatch.context() as m:
        fake_docker(m);s=p.prepare(repo,pr,service,port)
    s['deployment_id']=str(uuid.uuid4())
    monkeypatch.setattr(p,'_docker',lambda root,*args:'' if args[0]=='ps' or args[:2]==('volume','ls') else pytest.fail(str(args)))
    with pytest.raises(ValueError,match='storage missing'):p.check_ownership(repo,SITE,service,s)


def test_binding_pins_topology_and_lifecycle_commands(repo,monkeypatch):
    choose(repo);fake_docker(monkeypatch);s=p.prepare(repo,*placement(repo))
    with pytest.raises(ValueError,match='retirement review'):choose(repo,rows=[])
    with pytest.raises(ValueError,match='retirement review'):w.archive_website_project(repo,SITE)
    assert life.lifecycle_plan(repo,SITE,lane='local',action='start').command[-3:]==['-d','--no-build',s['service']]
    assert life.lifecycle_plan(repo,SITE,lane='local',action='stop').command[-4:]==['stop',s['service'],p.API,p.DB]
    with pytest.raises(ValueError,match='local lane'):life.lifecycle_plan(repo,SITE,lane='dev',action='start')
    from main_computer.local_platform_compose import write_generated_websites_compose
    assert s['service'] not in write_generated_websites_compose(repo)['services']


def test_identity_verification_pins_uuid(repo,monkeypatch):
    choose(repo);fake_docker(monkeypatch);s=p.prepare(repo,*placement(repo));deployment=str(uuid.uuid4())
    monkeypatch.setattr(p,'check_ownership',lambda *a,**k:{s['service'],p.API,p.DB})
    class Response:
        status=200
        def __init__(self,v):self.v=v
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def read(self,n):return json.dumps(self.v).encode()
    def open_(url,timeout):
        if url.endswith('runtime-composition'):return Response({'receipt':s['owner'],'digest':s['digest'],'runtimes':{p.API:{'receipt':s['owner'],'runtime':p.KIND,'source_digest':s['digest']}}})
        return Response({'runtime_id':p.KIND,'deployment_id':deployment,'network_scope':p.scope_name(s)})
    monkeypatch.setattr(p,'build_opener',lambda *a:SimpleNamespace(open=open_))
    assert p.verify(repo,SITE,bind=True,timeout=0)['deployment_id']==deployment
    assert p.read_state(repo,SITE)['deployment_id']==deployment
    assert p.verify(repo,SITE,timeout=0)['verified']
    deployment=str(uuid.uuid4())
    with pytest.raises(ValueError,match='identity verification failed'):p.verify(repo,SITE,bind=True,timeout=0)



def test_gateway_live_readiness_pins_scope_and_database_identity(monkeypatch):
    import sys
    from main_computer.web_studio_runtime_release import GATEWAY
    ctx={};exec(GATEWAY+'\n'+p.LOCAL_LAUNCH,ctx)
    owner='a'*32;digest='b'*64;scope='ws-local-'+owner;deployment=str(uuid.uuid4())
    binding={'owner':owner,'digest':digest,'deployment_id':deployment}
    observed={'runtime_id':'great-library','network_scope':scope,'deployment_id':deployment}
    values={'/readyz':{'ok':True,'dependencies':{'database':{'ok':True,'schema_version':5},'assets':{'ok':True}}},'/api/v1/runtime':{'runtime_id':'great-library','runtime_version':'0.9.0','api_version':'v1'},'/api/v1/auth/scope':observed}
    class Connection:
        def __init__(self,host,port,timeout):assert (host,port)==(p.API,8080)
        def request(self,method,path):self.path=path
        def getresponse(self):return SimpleNamespace(status=200,read=lambda n:json.dumps(values[self.path]).encode())
        def close(self):pass
    ctx['http']=SimpleNamespace(client=SimpleNamespace(HTTPConnection=Connection,HTTPException=OSError))
    captured={}
    ctx['attach']=lambda app,composition,receipt,**kwargs:captured.update(kwargs)
    monkeypatch.setitem(sys.modules,'app',SimpleNamespace(main=lambda:None))
    original=Path.read_text
    monkeypatch.setattr(Path,'read_text',lambda self,*a,**k:json.dumps(binding) if str(self).replace('\\','/').endswith('/glr-gateway/binding.json') else original(self,*a,**k))
    monkeypatch.setattr(sys,'path',list(sys.path))
    ctx['run']({'digest':digest},owner,scope,'0.9.0',5)
    ready=captured['ready_override'];assert ready(p.API) and not ready('foreign')
    observed['network_scope']='foreign';assert not ready(p.API)
    observed['network_scope']=scope;observed['deployment_id']=str(uuid.uuid4());assert not ready(p.API)
    observed['deployment_id']=deployment;values['/readyz']['dependencies']['database']['schema_version']=4;assert not ready(p.API)


@pytest.mark.skipif(os.environ.get('MCEL_GLR07D_LIVE')!='1',reason='Opt-in disposable Docker packaged local runtime')
def test_live_disposable(tmp_path):
    from main_computer.container_runtime import resolve_container_runtime
    from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message
    from tools.great_library_runtime_publication import Client,asset
    import secrets
    # This test deliberately provisions only fresh random site IDs in a disposable root.
    shutil.copytree(ROOT/'deploy/local-platform',tmp_path/'deploy/local-platform')
    ids=['glr07d-'+uuid.uuid4().hex[:16] for _ in range(2)]
    evidence=[]
    report=ROOT/'runtime/reports/great_library_runtime'/('GLR07D-'+uuid.uuid4().hex)/'report.json'
    report.parent.mkdir(parents=True)
    try:
        for site in ids:
            w.create_local_platform_website_project(tmp_path,site,site,regenerate_compose=False);choose(tmp_path,site)
            plan=success(tmp_path,'plan',site=site,lane='local');print('GLR07D PLAN',site,flush=True)
            v=success(tmp_path,'publish',site=site,lane='local',plan_id=plan['plan_id'],confirm=True)
            print('GLR07D PUBLISH',site,v['receipt']['action'],flush=True)
            assert v['receipt']['verified'],v['receipt'];evidence.append(v['receipt'])
        states=[p.read_state(tmp_path,site) for site in ids]
        assert states[0]['deployment_id']!=states[1]['deployment_id']
        a,b=[Client(f"http://127.0.0.1:{s['port']}") for s in states]
        scope=a.call('GET','/auth/scope');assert scope['deployment_id']==states[0]['deployment_id'] and scope['network_scope']==p.scope_name(states[0])
        key=secrets.randbelow(2**255-1)+1;address=private_key_to_address(key)
        c=a.call('POST','/auth/challenge',{'wallet_address':address});msg=json.loads(c['message'])
        assert all(msg.get(k)==v for k,v in scope.items()) and msg['wallet_address']==address and msg['purpose']=='authenticate-great-library'
        token=a.call('POST','/auth/verify',{'challenge_id':c['challenge_id'],'signature':sign_personal_message(c['message'],key)})['access_token']
        pid,eid=str(uuid.uuid4()),str(uuid.uuid4());content=b'GLR07D persistent publication acceptance'
        a.call('PUT','/authors/me',{'display_name':'Disposable author'},token=token)
        a.call('POST','/publications',{'publication_id':pid,'title':'GLR07D persisted book','description':'Disposable test','collection':'GLR07D'},token=token)
        draft=a.call('POST',f'/publications/{pid}/editions',{'edition_id':eid,'access_mode':'free','assets':[asset('content',content),asset('preview',b'preview')]},token=token)
        msg=json.loads(draft['message']);assert all(msg.get(k)==v for k,v in scope.items()) and msg['publication_id']==pid and msg['edition_id']==eid and msg['wallet_address']==address and msg['purpose']=='publish-great-library-edition'
        a.call('POST',f'/editions/{eid}/publish',{'signature':sign_personal_message(draft['message'],key)},token=token)
        a.call('POST','/auth/logout',token=token)
        assert b.call('GET',f'/publications/{pid}',expect=None)==404
        assert a.call('POST','/culturecoin/purchases',{},expect=None)==404
        assert a.call('GET','/operator/status',expect=None)==404
        assert a.call('GET',f'/editions/{eid}/assets/content',raw=True)==content
        for action in ('stop','start'):
            v=success(tmp_path,'manage-local',site=ids[0],action=action,confirm=True)
            assert v['receipt']['lifecycle_action']==action
            if action=='start':assert v['receipt']['verified']
        assert a.call('GET','/auth/scope')==scope and a.call('GET',f'/editions/{eid}/assets/content',raw=True)==content
        assert b.call('GET',f'/publications/{pid}',expect=None)==404
        evidence.append({'isolation':True,'signed_publication':True,'persisted_bytes':True,'restart_identity':True,'monetary_writes_blocked':True})
        status='PASS_LOCAL_PACKAGED_RUNTIME'
    except BaseException:
        status='FAIL';raise
    finally:
        cleanup=[]
        for site in ids:
            compose=w.site_generated_compose_path(tmp_path,site) if (tmp_path/'runtime/websites'/site).is_dir() else None
            if compose and compose.is_file() and p.bound(tmp_path,site):
                try:
                    s=p.read_state(tmp_path,site);p.check_ownership(tmp_path,site,s['service'],s)
                    cmd=resolve_container_runtime(cwd=tmp_path,probe=False).compose_args('-p',w.site_compose_project_name(site),'-f',str(compose),'down','--volumes')
                    r=subprocess.run(cmd,cwd=tmp_path,capture_output=True,text=True,timeout=120);cleanup.append({'site':site,'returncode':r.returncode})
                except Exception as exc:cleanup.append({'site':site,'returncode':1,'reason':type(exc).__name__})
        if any(x['returncode'] for x in cleanup):status='FAIL_CLEANUP'
        report.write_text(json.dumps({'status':status,'checks':evidence,'cleanup':cleanup},indent=2));print('GLR07D',status,report,flush=True)
        assert not any(x['returncode'] for x in cleanup)
