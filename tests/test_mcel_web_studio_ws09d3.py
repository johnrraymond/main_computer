"""Canonical API-only publishing route; actual saved artifacts and receipt handling."""
import base64
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
import pytest
from main_computer import web_studio_coolify as api, web_studio_remote_release as remote, web_studio_publishing as pub
from main_computer import website_project_manifest as w
from deploy.coolify import remote_site_release as protocol, push_site_scp
from test_mcel_web_studio_ws02 import ROOT, BASE, call, seed

SITE='alpha-site';URL=BASE+'/publishing'
CONFIG={'controller_id':'coolify-b','network':'testnet','server_uuid':'server123','project_uuid':'project123','environment_uuid':'environment123','domain':'https://alpha.example/','cms_url':''}
BINDING={'origin_digest':'a'*64,'generation':'33','environment_id':19,'environment_name':'smoke','server_ip':'8.8.8.8','management_transport':'HTTPS'}
RID='resource1234'


def op(root,operation,site=SITE,**kwargs):
    return call(root,URL,{'site_id':site,'revision':w.read_website_project_files(root,site)['revision'],'operation':operation,**kwargs})


def ok(root,operation,site=SITE,**kwargs):
    status,data=op(root,operation,site,**kwargs);assert status==200,data;return data


def plan(root,site=SITE):return ok(root,'plan',site,lane='remote-prod')


def publish(root,site=SITE):
    p=plan(root,site);return ok(root,'publish',site,lane='remote-prod',plan_id=p['plan_id'],confirm=True)['receipt']


def create_via_mcel(root,site):
    code,result=call(root,BASE+'/create',{'site_id':site,'name':site})
    assert code==200,result
    assert result['site']['id']==site,'Unexpected site allocation; no publication admitted'
    return result


def save_revision(root,site,**files):
    before=w.read_website_project_files(root,site)['revision']
    code,result=call(root,BASE+'/save',{'site_id':site,'revision':before,'files':files})
    assert code==200,result
    assert result['site']['id']==site and result['revision']!=before
    return result


def verify_publication(root,site,receipt):
    # Reuse the qualified, pinned TLS witness for the confidentiality probes;
    # deployment and receipt verification remain the canonical MCEL authority.
    from tools.web_studio_ws09d2a import PRIVATE, public_request
    from main_computer.website_coolify_harness import safe_status
    assert receipt['verified'] and receipt['site_id']==site
    target=receipt['target']
    assert remote.verify_public(target,receipt['receipt_id'])
    witness={'domain':target['url'],'server_ip':target['server_ip']}
    for path in (*PRIVATE,'site.json',protocol.MARKER):
        assert public_request(witness,'/'+path)[0]==404, 'Private resource reachable: '+path
    stored=next(r for r in pub._remote_receipts(root,site) if r['receipt_id']==receipt['receipt_id'])
    client,binding=api.context(root,pub._target(root,w.load_website_project(root,site)))
    assert all(target.get(k)==v for k,v in binding.items())
    item=api.owned(client,target,stored['remote_owner'],stored['resource_uuid'])
    assert item and api.observed_spec(item)==stored['compose_digest']
    assert safe_status(item['applications'][0].get('status')).split(':')[0]=='running'
    status,visit=call(root,URL+'?site='+site+'&lane=remote-prod')
    assert status==200 and visit['url']==target['url'] and visit['evidence']=='recorded-verified'
    print('WS09D3 MCEL PUBLICATION VERIFIED',site,receipt['receipt_id'],receipt['resource_uuid'],flush=True)



class Client:
    def __init__(self,root):self.root=root;self.item=None;self.calls=[];self.online=False;self.fail=False
    def services(self):return [self.item] if self.item else []
    def request(self,method,path,body=None):
        if method=='GET':
            if path.endswith('/resources'):return [{'uuid':RID}] if self.item else []
            assert path=='/services/'+RID;return self.item.copy()
        self.calls.append((method,path))
        rows=pub._remote_receipts(self.root,SITE);assert rows and rows[-1]['remote_intent'] and not rows[-1]['verified']
        if self.fail:raise TimeoutError()
        if path=='/services':
            assert self.item is None and body['force_domain_override'] is False
            self.item={'uuid':RID,'name':body['name'],'description':body['description'],'environment_id':19,'applications':[{'name':'web','fqdn':CONFIG['domain'].rstrip('/')}],'databases':[]}
        if method=='PATCH' or path=='/services':self.item['docker_compose_raw']=base64.b64decode(body['docker_compose_raw']).decode()
        if path.endswith('/start') or '/restart?' in path:self.online=True
        return {'uuid':RID}


@pytest.fixture
def repo(tmp_path,monkeypatch):
    create_via_mcel(tmp_path,SITE)
    for other in ('beta-site','hub-site'):w.create_website_project(tmp_path,other,other)
    for n in (w.SITE_RUNTIME_SOURCE,Path('deploy/coolify/remote_site_release.py')):
        p=tmp_path/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/n,p)
    client=Client(tmp_path)
    monkeypatch.setattr(api,'context',lambda root,config:(client,BINDING.copy()))
    monkeypatch.setattr(remote,'verify_public',lambda *a:client.online)
    ok(tmp_path,'configure-target',config=json.dumps(CONFIG),confirm=True)
    return tmp_path,client


def test_canonical_create_reconcile_redeploy(repo):
    root,c=repo
    p=plan(root);assert not c.calls and p['target']['mode']=='coolify-api'
    # Public verification can lag after the create/start request.
    old=remote.verify_public
    remote.verify_public=lambda *a:False
    try:r=ok(root,'publish',lane='remote-prod',plan_id=p['plan_id'],confirm=True)['receipt']
    finally:remote.verify_public=old
    assert r['command_completed'] and not r['verified'] and r['resource_uuid']==RID
    assert c.calls==[('POST','/services'),('POST','/services/'+RID+'/start')]
    assert op(root,'plan',lane='remote-prod')[0]==400
    r=ok(root,'reconcile',receipt_id=r['receipt_id'])['receipt'];assert r['verified'] and len(c.calls)==2
    assert op(root,'reconcile',receipt_id=r['receipt_id'])[0]==400
    save_revision(root,SITE,css='body { color: red }')
    r=publish(root);assert r['verified'] and r['resource_uuid']==RID
    assert c.calls[-2:]==[('PATCH','/services/'+RID),('POST','/services/'+RID+'/restart?latest=false')]
    assert call(root,URL+'?site='+SITE+'&lane=remote-prod')[1]['evidence']=='recorded-verified'


def test_foreign_storage_and_legacy_refusal(repo):
    root,c=repo;assert publish(root)['verified'];before=c.calls.copy()
    spec=json.loads(c.item['docker_compose_raw']);spec['services']['web']['volumes']=['operator:/data'];c.item['docker_compose_raw']=json.dumps(spec)
    assert op(root,'plan',lane='remote-prod')[0]==400 and c.calls==before
    assert op(root,'configure-target',config=json.dumps(CONFIG|{'domain':'https://other.example/'}),confirm=True)[0]==400
    assert op(root,'configure-target',site='beta-site',config=json.dumps({'remote_host':'root@host'}),confirm=True)[0]==400
    with pytest.raises(ValueError,match='retired'):push_site_scp.transfer()
    with pytest.raises(ValueError,match='retired'):remote.observe()


def test_uncertain_create_is_never_replayed(repo):
    root,c=repo;c.fail=True;r=publish(root);assert r['state']=='reconciliation_required'
    assert op(root,'plan',lane='remote-prod')[0]==400
    assert not ok(root,'reconcile',receipt_id=r['receipt_id'])['receipt']['verified']
    assert c.calls==[('POST','/services')]


def test_real_inline_release_install(repo,tmp_path):
    if sys.platform!='linux':pytest.skip('Release worker subprocess requires Linux mountinfo/flock')
    root,c=repo;project=w.load_website_project(root,SITE)
    _,t,files=api.target(root,project,CONFIG)
    owner='a'*32;receipt='b'*32;spec=api.spec(root,t,files,owner,receipt)
    assert set(spec)=={'services'} and 'volumes' not in spec['services']['web']
    cmd=spec['services']['web']['command'];prefix=cmd[3].split('spec=importlib')[0]+'\nprint(str(target))'
    out=subprocess.run([sys.executable,*cmd[1:3],prefix,*cmd[4:]],capture_output=True,text=True,encoding='utf-8',timeout=20,check=True,env=os.environ|{'TMPDIR':str(tmp_path),'TMP':str(tmp_path),'TEMP':str(tmp_path)})
    dest=Path(out.stdout.strip());assert dest.is_relative_to(tmp_path)
    assert {n:(dest/n).read_bytes() for n in files}==files
    assert protocol.observe(dest,SITE,owner,receipt,t['artifact_digest'])=={'state':'complete'}


def test_cms_binding_no_storage_mutation(repo):
    root,c=repo;project=w.load_website_project(root,SITE);m=project.manifest;m['features']['blog']={'enabled':True,'cms':'directus'}
    (project.path/'site.json').write_text(json.dumps(m),encoding='utf-8')
    with pytest.raises(ValueError,match='Bind an existing'):api.target(root,w.load_website_project(root,SITE),CONFIG)
    cfg=CONFIG|{'cms_url':'https://cms.example'};_,t,files=api.target(root,w.load_website_project(root,SITE),cfg)
    spec=api.spec(root,t,files,'a'*32,'b'*32)
    assert set(spec['services'])=={'web'} and spec['services']['web']['environment']['DIRECTUS_URL']=='https://cms.example'
    assert json.loads(files['site.json'])['backend']['cms']['publish']['url']=='https://cms.example'
    assert 'volumes' not in spec and 'volumes' not in spec['services']['web']


@pytest.mark.skipif(os.environ.get('MCEL_WS09D3_LIVE')!='1',reason='Explicit opt-in actual disposable Coolify API publication')
def test_live_canonical_coolify():
    from main_computer.website_coolify_harness import wait
    # Actual repository / Mother registry, unique project only. No existing site binding.
    site='ws09d3-'+uuid.uuid4().hex[:16]
    config=CONFIG|{k:os.environ['MCEL_WS09D3_'+k.upper()] for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid')}
    url,token,hints,_,_=api.registered_controller(ROOT/'runtime/state',config['network'],config['controller_id'],site)
    client=api.Coolify(url,token,registered_controller=True)
    server=client.request('GET','/servers/'+config['server_uuid']);host=server.get('ip')
    if host in ('localhost','127.0.0.1','::1','host.docker.internal'):host=api.urlsplit(client.url).hostname
    ip=next(iter(api.addresses(host)));assert ':' not in ip
    config['domain']='https://'+site+'.'+ip+'.sslip.io/'
    _,binding=api.context(ROOT,config)
    assert binding['environment_name']=='website-harness','Only the dedicated website-harness environment is admitted'
    assert not (ROOT/'runtime/websites'/site).exists(),'Disposable site collision'
    print('WS09D3 DISPOSABLE',site,config['domain'],flush=True)
    create_via_mcel(ROOT,site)
    save_revision(ROOT,site,html='<html><body><h1>MCEL publication one '+site+'</h1></body></html>')
    ok(ROOT,'configure-target',site,config=json.dumps(config),confirm=True)
    def reconcile(r):
        print('WS09D3 RECEIPT',r['receipt_id'],r.get('resource_uuid'),flush=True)
        if r['verified']:return r
        exited_since=None;last_state=None;last_print=0
        def observe():
            nonlocal exited_since,last_state,last_print
            v=ok(ROOT,'reconcile',site,receipt_id=r['receipt_id'])['receipt']
            state=(v.get('remote_state'),v.get('verification_error',{}).get('code'))
            now=time.monotonic()
            if state!=last_state or now-last_print>=15:
                print('WS09D3 OBSERVE',*state,flush=True);last_state=state;last_print=now
            if v.get('verification_error',{}).get('code')=='CONTAINER_EXITED':
                if exited_since is None: exited_since=time.monotonic()
                elif time.monotonic()-exited_since>=30:
                    raise AssertionError('Website runtime persistently exited; inspect exact receipt through website harness')
            else: exited_since=None
            return v if v['verified'] else None
        return wait(observe,360,'CANONICAL_RELEASE_NOT_VERIFIED')
    first=reconcile(publish(ROOT,site));verify_publication(ROOT,site,first)
    save_revision(ROOT,site,html='<html><body><h1>MCEL publication two '+site+'</h1></body></html>',css='body { color: blue }')
    second=reconcile(publish(ROOT,site));verify_publication(ROOT,site,second)
    assert first['resource_uuid']==second['resource_uuid'] and first['receipt_id']!=second['receipt_id']
    assert first['target']['artifact_digest']!=second['target']['artifact_digest'] and first['target']['index_sha256']!=second['target']['index_sha256']
    rows=pub._remote_receipts(ROOT,site);last=rows[-1];item=api.owned(client,last['target'],last['remote_owner'],last['resource_uuid']);assert item
    client.request('POST','/services/'+item['uuid']+'/stop?docker_cleanup=false')
    wait(lambda:client.request('GET','/services/'+item['uuid']).get('status','').split(':')[0] in ('exited','stopped'),180,'DISPOSABLE_STOP_NOT_VERIFIED')
    print('WS09D3 LIVE CANONICAL COOLIFY PASS',site,flush=True)


def test_real_controller_discovery_and_placement_contract(tmp_path,monkeypatch):
    calls=[]
    class InventoryClient:
        url='https://controller.example';token='private-controller-token';management_transport='HTTPS'
        def __init__(self,url,token,*,registered_controller):assert registered_controller and token==self.token
        def request(self,method,path):
            assert method=='GET';calls.append(path)
            server={'uuid':CONFIG['server_uuid'],'name':'localhost','ip':'8.8.8.8','is_usable':True,'is_reachable':True}
            project={'uuid':CONFIG['project_uuid'],'name':'Disposable'}
            env={'uuid':CONFIG['environment_uuid'],'name':'smoke','id':19}
            return {'/servers':[server],'/projects':[project],'/servers/'+server['uuid']:server,'/projects/'+project['uuid']:project,'/projects/'+project['uuid']+'/environments':[env],'/projects/'+project['uuid']+'/'+env['uuid']:env}[path]
    monkeypatch.setattr(api,'registered_controller',lambda *a:('https://controller.example','private-controller-token',{},33,'testnet'))
    monkeypatch.setattr(api,'Coolify',InventoryClient)
    monkeypatch.setattr(api,'addresses',lambda host:{'8.8.8.8'})
    seed(tmp_path)
    value=ok(tmp_path,'discover-controller',config=json.dumps({'controller_id':'coolify-b','network':'testnet'}))
    assert value['inventory']['environments_by_project'][CONFIG['project_uuid']][0]['uuid']==CONFIG['environment_uuid']
    assert 'private-controller-token' not in json.dumps(value)
    client,binding=api.context(tmp_path,CONFIG);assert binding['server_ip']=='8.8.8.8' and binding['environment_id']==19
    assert all('/exec' not in x for x in calls)
    monkeypatch.setattr(api,'addresses',lambda host:{'8.8.8.8'} if host=='8.8.8.8' else {'9.9.9.9'})
    with pytest.raises(ValueError):api.context(tmp_path,CONFIG)


def test_plan_binds_admitted_artifacts_and_refuses_missing_compose(repo):
    root,c=repo;p=plan(root);project=w.load_website_project(root,SITE)
    (project.path/'assets').mkdir(exist_ok=True);(project.path/'assets/test.png').write_bytes(b'changed')
    assert op(root,'publish',lane='remote-prod',plan_id=p['plan_id'],confirm=True)[0]==400 and not c.calls
    r=publish(root);assert r['verified'];c.item.pop('docker_compose_raw');before=c.calls.copy()
    assert op(root,'plan',lane='remote-prod')[0]==400 and c.calls==before
