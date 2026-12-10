"""WS09D9C: canonical same-resource topology changes and independent storage.
Mock control plane; opt-in real local Docker with independently owned CMS.
"""
import json
import os
from pathlib import Path
import shutil
import time
import uuid

import pytest

from main_computer import web_studio_coolify as api, web_studio_publishing as pub
from main_computer import web_studio_remote_release as remote, website_project_manifest as w
from main_computer import web_studio_runtime_release as release
from main_computer.website_mutation_authority import atomic_bytes
from test_mcel_web_studio_ws09d3 import ROOT, SITE, CONFIG, BINDING, RID, repo, ok, op, publish, create_via_mcel
from test_mcel_web_studio_ws05 import ok as configure, mutate
from test_mcel_web_studio_ws09d5 import managed_repo
from test_mcel_web_studio_ws09d7d import (LocalDocker, IndependentBackend, ExistingServiceDestination,
                                          enable_blog, cms_witness, mount)
from test_mcel_web_studio_ws09d9b import full_declaration, save_source, ComposedDestination

SEQUENCE = (('fastapi',), ('fastapi','node-express','worker'), ('node-express','worker'), ('node-express',), ())


def set_topology(root, kinds, nonce):
    config=full_declaration();config['runtimes']=[r for r in config['runtimes'] if r['runtime'] in kinds]
    project=save_source(root,nonce,config)
    if 'worker' in kinds:
        # The job must call only the APIs admitted in this particular revision.
        peers=[(kind,release.NAMES[kind]) for kind in kinds if kind!='worker']
        entry=next(r['entry'] for r in config['runtimes'] if r['runtime']=='worker')
        path=project.path/entry
        source=path.read_text(encoding='utf-8').replace("[('fastapi','runtime-fastapi'),('node-express','runtime-node')]",repr(peers))
        path.write_text(source,encoding='utf-8')
    configure(root,'configure-backend',config=json.dumps(config))
    return config


def mock_components(client,monkeypatch,*,stuck=None):
    original=client.request
    def request(method,path,body=None):
        result=original(method,path,body)
        if method=='PATCH' or method=='POST' and path=='/services':
            names=set(api.saved_spec(client.item)['services'])
            prior={r['name']:r for r in client.item['applications']}
            for name in names:
                prior[name]={'name':name,'fqdn':CONFIG['domain'] if name=='web' else '', 'status':'running:unknown'}
            for name in prior.keys()-names:
                prior[name]['status']='running:unknown' if name==stuck else 'exited'
            client.item['applications']=list(prior.values())
            client.item['status']='running:unknown'
        return result
    monkeypatch.setattr(client,'request',request)


def test_five_revision_transition_and_readmission(repo,monkeypatch):
    root,c=repo;mock_components(c,monkeypatch)
    previous=set();known=set();receipts=[]
    for i,kinds in enumerate((*SEQUENCE,('fastapi',))):
        set_topology(root,kinds,str(i));wanted={release.NAMES[k] for k in kinds}
        plan=ok(root,'plan',lane='remote-prod');known|=wanted
        if i:
            assert plan['target']['runtime_topology']['before']==sorted(previous)
            assert plan['target']['runtime_topology']['after']==sorted(wanted)
            assert plan['target']['runtime_topology']['retired']==sorted(known-wanted)
            assert plan['target']['runtime_topology']['previous_receipt']==receipts[-1]['receipt_id']
            assert plan['target']['runtime_topology']['previous_compose_digest']==receipts[-1]['compose_digest']
        receipt=ok(root,'publish',lane='remote-prod',plan_id=plan['plan_id'],confirm=True)['receipt']
        assert receipt['verified'] and receipt['resource_uuid']==RID,receipt
        assert receipt['target']['url']==CONFIG['domain']
        assert set(api.saved_spec(c.item)['services'])=={'web'}|wanted
        assert {r['name'] for r in c.item['applications'] if r['status'].startswith('running')}=={'web'}|wanted
        receipts.append(receipt);previous=wanted
    assert len({r['receipt_id'] for r in receipts})==6
    assert len({r['remote_owner'] for r in pub._remote_receipts(root,SITE)})==1
    assert c.calls==[('POST','/services'),('POST','/services/'+RID+'/start')]+[('PATCH','/services/'+RID),('POST','/services/'+RID+'/restart?latest=false')]*5


def test_retired_running_requires_observation_only_reconciliation(repo,monkeypatch):
    root,c=repo;mock_components(c,monkeypatch,stuck='runtime-fastapi')
    set_topology(root,('fastapi',),'one');assert publish(root)['verified']
    set_topology(root,(),'two');receipt=publish(root)
    assert not receipt['verified'] and receipt['state']=='reconciliation_required'
    writes=c.calls[:];assert op(root,'plan',lane='remote-prod')[0]==400
    assert not ok(root,'reconcile',receipt_id=receipt['receipt_id'])['receipt']['verified']
    next(r for r in c.item['applications'] if r['name']=='runtime-fastapi')['status']='exited'
    assert ok(root,'reconcile',receipt_id=receipt['receipt_id'])['receipt']['verified']
    assert c.calls==writes


@pytest.mark.parametrize('change',['foreign','never_admitted','duplicate','public_retired','unknown_retired','running_retired','missing_web','compose_drift'])
def test_inventory_and_prior_compose_refusal(repo,monkeypatch,change):
    root,c=repo;mock_components(c,monkeypatch)
    set_topology(root,('fastapi',),'one');assert publish(root)['verified']
    set_topology(root,(),'two');assert publish(root)['verified']
    apps=c.item['applications'];retired=next(r for r in apps if r['name']=='runtime-fastapi')
    if change in ('foreign','never_admitted'):apps.append({'name':'foreign' if change=='foreign' else 'runtime-worker','status':'exited'})
    elif change=='duplicate':apps.append(retired.copy())
    elif change=='public_retired':retired['fqdn']='https://foreign.example/'
    elif change=='unknown_retired':retired['status']='unknown'
    elif change=='running_retired':retired['status']='running:unknown'
    elif change=='missing_web':apps[:]=[retired]
    else:
        spec=api.saved_spec(c.item);spec['services']['web']['volumes']=['foreign:/data'];c.item['docker_compose_raw']=json.dumps(spec)
    set_topology(root,('node-express',),'three');writes=c.calls[:]
    assert op(root,'plan',lane='remote-prod')[0]==400
    assert c.calls==writes


def test_invalid_routes_and_stale_plan_refused(repo,monkeypatch):
    root,c=repo;mock_components(c,monkeypatch)
    set_topology(root,('fastapi',),'one');assert publish(root)['verified']
    before=c.calls[:];config=full_declaration();a,b,_=config['runtimes'];b['routes']+=a['routes']
    assert mutate(root,'configure-backend',config=json.dumps({'runtimes':[b]}))[0]==400
    set_topology(root,('node-express',),'two');plan=ok(root,'plan',lane='remote-prod')
    set_topology(root,(),'three')
    assert op(root,'publish',lane='remote-prod',plan_id=plan['plan_id'],confirm=True)[0]==400
    assert c.calls==before


def test_managed_cms_declaration_preserved(managed_repo,monkeypatch):
    root,c=managed_repo;mock_components(c,monkeypatch)
    before=None
    for i,kinds in enumerate(SEQUENCE):
        set_topology(root,kinds,str(i));receipt=publish(root);assert receipt['verified'],receipt
        spec=api.saved_spec(c.item);persistent=(spec['services']['cms'],spec['volumes'])
        if before is None:before=persistent
        assert persistent==before
        assert set(spec['services'])=={'web','cms'}|{release.NAMES[k] for k in kinds}


class TopologyDestination(ExistingServiceDestination):
    """Deliver canonical argv; simulate controller orphan removal in isolated Docker."""
    def request(self,method,path,body=None):
        result=super().request(method,path,body)
        if method=='PATCH' or method=='POST' and path=='/services':
            names=set(api.saved_spec(self.item)['services'])
            prior={r['name']:r for r in self.item['applications']}
            for name in names:prior[name]={'name':name,'fqdn':self.config['domain'] if name=='web' else '', 'status':'created'}
            self.item['applications']=list(prior.values())
        return result

    def start(self):
        spec=api.saved_spec(self.item);names=set(spec['services'])
        assert set(spec)=={'services'} and 'web' in names and names<={'web',*release.NAMES.values()}
        assert all(not {'ports','volumes','privileged','network_mode','build'}&set(s) for s in spec['services'].values())
        assert spec['services']['web']['environment']['DIRECTUS_URL']==self.backend.url
        # Private runtime services use the default project network, which has
        # outbound access for pinned dependencies. Only web also joins CMS.
        web=spec['services']['web'];web['environment']['SSL_CERT_FILE']='/fixture/ca.pem'
        web['volumes']=[mount(self.backend.folder/'ca.pem','/fixture/ca.pem')];web['networks']=['default','consumer']
        spec['networks']={'consumer':{'external':True,'name':self.backend.network}}
        self.compose.write_text(json.dumps(spec),encoding='utf-8');self.started=True
        self.docker('up','-d','--force-recreate','--remove-orphans','--no-build',timeout=300)
        deadline=time.monotonic()+240
        while True:
            try:
                paths=['/api/site/status','/api/site/blog/runtime']
                if names!={'web'}:paths.append('/api/site/runtime-composition')
                if all(self.http(path,128*1024)[0]==200 for path in paths):break
            except (AssertionError,RuntimeError):pass
            assert time.monotonic()<deadline,'Topology revision never became ready'
            time.sleep(2)
        # Do not synthesize stopped status from the desired declaration.
        # Inspect all containers, including stopped orphans, before reporting it.
        actual=self.inventory();assert set(actual)==names
        self.item['status']='running:unknown:excluded'
        for row in self.item['applications']:row['status']=self.item['status'] if row['name'] in actual else 'exited'

    http_request=ComposedDestination.http_request

    def inventory(self):
        docker=self.backend.docker
        ids=docker.run('ps','-aq','--filter','label=com.docker.compose.project='+self.project).decode().split()
        assert ids
        rows=json.loads(docker.run('inspect',*ids));out={}
        for row in rows:
            name=row['Config']['Labels']['com.docker.compose.service'];assert name not in out and row['State']['Running']
            out[name]=row['Id']
        return out


@pytest.mark.skipif(os.environ.get('MCEL_WS09D9C_DOCKER')!='1',reason='Explicit opt-in isolated local Docker topology test')
def test_docker_topology_preserves_independent_services(tmp_path,monkeypatch):
    run=uuid.uuid4().hex[:16];folder=ROOT/'runtime/reports/web-studio/WS09D9C'/run;folder.mkdir(parents=True)
    report={'schema':'web-studio.ws09d9c.v1','status':'INCOMPLETE','transport':'MOCK_COOLIFY_LOCAL_DOCKER','live_coolify_tested':False,'releases':[]}
    def journal():atomic_bytes(folder/'report.json',(json.dumps(report,indent=2)+'\n').encode())
    backend=client=None;journal();print('WS09D9C REPORT',folder/'report.json',flush=True)
    try:
        backend=IndependentBackend(LocalDocker(),tmp_path/'backend',run);backend.start()
        proof=cms_witness(lambda *a,**k:backend.command('exec','-T','witness',*a,**k),backend,'create');before=backend.identity()
        report['backend_before']=before;report['cms_proof']=proof;journal()
        root=tmp_path/'repo';root.mkdir();create_via_mcel(root,SITE);enable_blog(root)
        for n in (w.SITE_RUNTIME_SOURCE,Path('deploy/coolify/remote_site_release.py')):
            p=root/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/n,p)
        cfg=CONFIG|{'domain':'https://ws09d9c-'+run+'.example.test/','cms_url':backend.url};binding=BINDING|{'server_ip':'192.0.2.1'}
        client=TopologyDestination(root,cfg,run,backend);client.project='ws09d9c-web-'+run
        def context(r,c):assert r==root and c==cfg;return client,binding.copy()
        def forbidden(*a,**k):pytest.fail('Real controller forbidden')
        monkeypatch.setattr(api,'context',context);monkeypatch.setattr(api,'Coolify',forbidden);monkeypatch.setattr(api,'registered_controller',forbidden);monkeypatch.setattr(remote,'https_read',client.read)
        ok(root,'configure-target',config=json.dumps(cfg),confirm=True)
        previous={}
        for i,kinds in enumerate(SEQUENCE):
            nonce=run+'-'+str(i);print('WS09D9C publish',i,kinds,flush=True);config=set_topology(root,kinds,nonce)
            receipt=publish(root);assert receipt['verified'],receipt
            assert receipt['resource_uuid']==client.rid and receipt['target']['url']==cfg['domain']
            inv=client.inventory();assert set(inv)=={'web'}|{release.NAMES[k] for k in kinds}
            # Inspect the complete project, including stopped containers. No
            # removed runtime may survive as an orphan; no reuse of old IDs.
            assert not set(previous.values())&set(inv.values());previous=inv
            for kind,base in (('fastapi','python'),('node-express','node')):
                if kind in kinds:
                    assert client.http_request('GET','/api/'+base+'/health',None)==(200,{'runtime':kind,'nonce':nonce})
                    assert client.http_request('POST','/api/'+base+'/echo',{'nonce':nonce})==(200,{'echo':{'nonce':nonce}})
                else:assert client.http('/api/'+base+'/health',4096)[0]==404
            if not kinds:assert client.http('/api/site/runtime-composition',4096)[0]==404
            if 'worker' in kinds:assert b'WS09D9B_WORKER_COMPLETED' in client.docker('logs','runtime-worker',timeout=30)
            for row in full_declaration()['runtimes']:assert client.http('/'+row['entry'],4096)[0]==404
            assert client.http('/api/site/blog/posts/ws09d2a-published',1024*1024)[0]==200
            assert client.http('/api/site/blog/posts/ws09d2a-draft',1024*1024)[0]==404
            assert cms_witness(lambda *a,**k:client.docker('exec','-T','web',*a,**k),backend,'verify',proof)==proof
            assert backend.identity()==before
            report['releases'].append({'receipt':receipt['receipt_id'],'resource_uuid':receipt['resource_uuid'],'services':inv,'topology':receipt['target'].get('runtime_topology')});journal()
        assert client.writes==[('POST','/services'),('POST','/services/'+client.rid+'/start')]+[('PATCH','/services/'+client.rid),('POST','/services/'+client.rid+'/restart?latest=false')]*4
        report['status']='PASS_RUNTIME_TOPOLOGY';report['backend_after']=backend.identity()
    except BaseException as exc:report.update(status='FAIL',error_type=type(exc).__name__);raise
    finally:
        try:
            try:
                if client:client.close()
            finally:
                if backend:backend.close()
            report['cleanup']='PASS'
        except BaseException:report.update(status='FAIL_CLEANUP',cleanup='FAIL');raise
        finally:journal();print('WS09D9C',report['status'],flush=True)
