"""Controlled adoption of a separately deployed stateless web consumer.
No actual legacy production takeover or remote controller access in this fixture.
"""
import copy
import json
import os
import shutil
import uuid
from pathlib import Path
import pytest
from main_computer import web_studio_coolify as api, web_studio_publishing as pub
from main_computer import web_studio_remote_release as remote, website_project_manifest as w
from test_mcel_web_studio_ws09d3 import ROOT, SITE, CONFIG, RID, repo, ok, op, publish, save_revision, plan
from test_mcel_web_studio_ws09d7d import (enable_blog, LocalDocker, IndependentBackend,
    ExistingServiceDestination, cms_witness, PRIVATE)


def incumbent(root,client,config,rid):
    # Independent owner installs a web-only release without going through MCEL
    # publication, creating a receipt, or setting MCEL ownership metadata.
    _,target,files=api.target(root,w.load_website_project(root,SITE),config)
    spec=api.spec(root,target,files,'1'*32,'2'*32)
    spec['services']['web'].pop('labels')
    client.item={'uuid':rid,'name':'independent-web-'+rid,'description':'Independently deployed website',
                 'environment_id':target['environment_id'],'applications':[{'name':'web','uuid':'component1234',
                 'fqdn':config['domain'].rstrip('/'),'status':'running:unknown:excluded'}],
                 'databases':[],'status':'running:unknown:excluded','docker_compose_raw':json.dumps(spec)}
    return target


def review(root,config,rid):
    return ok(root,'review-adoption',config=json.dumps(config),resource_uuid=rid)


def adopt(root,config,rid,review_id):
    return ok(root,'adopt-resource',config=json.dumps(config),resource_uuid=rid,review_id=review_id,confirm=True)


@pytest.fixture
def existing(repo,monkeypatch):
    root,client=repo
    incumbent(root,client,CONFIG,RID);client.online=True
    monkeypatch.setattr(remote,'https_read',lambda *a,**k:b'incumbent homepage')
    return root,client


def test_review_adopt_and_replace_without_create(existing):
    root,client=existing
    before=copy.deepcopy(client.item)
    pub._save_receipt(root,{'site_id':SITE,'lane':'remote-prod','receipt_id':'a'*32,
        'target':{'mode':'scp','url':CONFIG['domain']},'resource_uuid':RID,'verified':True,
        'recorded_at':'2026-01-01T00:00:00Z'})
    assert op(root,'plan',lane='remote-prod')[0]==400
    reviewed=review(root,CONFIG,RID)
    assert reviewed['read_only'] and client.item==before and not client.calls
    a=adopt(root,CONFIG,RID,reviewed['review_id'])['receipt']
    assert a['action']=='adoption_recorded_no_remote_write' and not a['verified']
    assert client.item==before and not client.calls and len(pub._remote_receipts(root,SITE))==1
    assert op(root,'adopt-resource',config=json.dumps(CONFIG),resource_uuid=RID,review_id=reviewed['review_id'],confirm=True)[0]==400
    save_revision(root,SITE,html='<h1>New website</h1>')
    first=publish(root)
    assert first['verified'] and first['resource_uuid']==RID
    assert client.item['name']==before['name'] and client.item['description']==before['description']
    assert client.item['applications']==before['applications']
    assert api.saved_spec(client.item)['services']['web']['labels'][api.LABEL]==w.load_website_project(root,SITE).manifest[api.ADOPTION_KEY]['owner']
    save_revision(root,SITE,css='body {color: navy}')
    second=publish(root)
    assert second['verified'] and second['resource_uuid']==RID and second['receipt_id']!=first['receipt_id']
    assert client.calls==[('PATCH','/services/'+RID),('POST','/services/'+RID+'/restart?latest=false')]*2
    assert op(root,'configure-target',config=json.dumps(CONFIG|{'domain':'https://other.example/'}),confirm=True)[0]==400


@pytest.mark.parametrize('change',['mount','extra_service','unknown_env','label','cms','domain','component','foreign_name','not_running','managed'])
def test_review_refuses_unapproved_scope(existing,change):
    root,client=existing; spec=api.saved_spec(client.item);web=spec['services']['web'];cfg=CONFIG.copy()
    if change=='mount':web['volumes']=['db:/data']
    if change=='extra_service':spec['services']['database']={'image':'postgres'}
    if change=='unknown_env':web['environment']['DATABASE_PASSWORD']='not-for-publication'
    if change=='label':web['labels']={api.LABEL:'other-owner'}
    if change=='cms':web['environment']['DIRECTUS_URL']='https://other.example'
    if change=='domain':client.item['applications'][0]['fqdn']='https://other.example'
    if change=='component':client.item['applications'][0].pop('uuid')
    if change=='foreign_name':client.item['name']='web-studio-other'
    if change=='not_running':client.item['applications'][0]['status']='exited'
    if change=='managed':cfg['cms_mode']='managed'
    client.item['docker_compose_raw']=json.dumps(spec)
    assert op(root,'review-adoption',config=json.dumps(cfg),resource_uuid=RID)[0]==400
    assert not client.calls and api.ADOPTION_KEY not in w.load_website_project(root,SITE).manifest


@pytest.mark.parametrize('when',['confirm','plan','publish'])
def test_changed_incumbent_refused(existing,when):
    root,client=existing;reviewed=review(root,CONFIG,RID)
    if when!='confirm':adopt(root,CONFIG,RID,reviewed['review_id'])
    if when=='publish':p=plan(root)
    spec=api.saved_spec(client.item);spec['services']['web']['restart']='no';client.item['docker_compose_raw']=json.dumps(spec)
    if when=='confirm':code,_=op(root,'adopt-resource',config=json.dumps(CONFIG),resource_uuid=RID,review_id=reviewed['review_id'],confirm=True)
    elif when=='plan':code,_=op(root,'plan',lane='remote-prod')
    else:code,_=op(root,'publish',lane='remote-prod',plan_id=p['plan_id'],confirm=True)
    assert code==400 and not client.calls


def test_changed_homepage_blocks_first_publication(existing,monkeypatch):
    root,client=existing
    adopt(root,CONFIG,RID,review(root,CONFIG,RID)['review_id'])
    monkeypatch.setattr(remote,'https_read',lambda *a,**k:b'changed incumbent')
    assert op(root,'plan',lane='remote-prod')[0]==400 and not client.calls


def test_other_project_legacy_resource_claim_refused(existing):
    root,client=existing
    other=w.load_website_project(root,'beta-site')
    manifest=other.manifest
    manifest.setdefault('publish_targets',{}).setdefault('remote_prod',{})['resource_uuid']=RID
    (other.path/'site.json').write_text(json.dumps(manifest),encoding='utf-8')
    assert op(root,'review-adoption',config=json.dumps(CONFIG),resource_uuid=RID)[0]==400
    assert not client.calls


def test_review_is_not_publication_authority(existing):
    root,client=existing
    reviewed=review(root,CONFIG,RID)
    assert op(root,'adopt-resource',config=json.dumps(CONFIG),resource_uuid=RID,review_id=reviewed['review_id'],confirm=False)[0]==400
    assert op(root,'adopt-resource',config=json.dumps(CONFIG),resource_uuid=RID,review_id='not-the-review',confirm=True)[0]==400
    assert api.ADOPTION_KEY not in w.load_website_project(root,SITE).manifest and not client.calls


def test_uncertain_adoption_write_is_observe_only(existing):
    root,client=existing;adopt(root,CONFIG,RID,review(root,CONFIG,RID)['review_id']);client.fail=True
    r=publish(root);assert r['state']=='reconciliation_required' and r['remote_intent']=='adopt-update'
    assert op(root,'plan',lane='remote-prod')[0]==400
    assert not ok(root,'reconcile',receipt_id=r['receipt_id'])['receipt']['verified']
    assert client.calls==[('PATCH','/services/'+RID)]


@pytest.mark.skipif(os.environ.get('MCEL_WS09D7E_DOCKER')!='1',reason='Explicit opt-in isolated local Docker adoption fixture')
def test_independent_website_adoption_and_replacement(tmp_path,monkeypatch):
    run_id=uuid.uuid4().hex[:16];folder=ROOT/'runtime/reports/web-studio/WS09D7E'/run_id
    folder.mkdir(parents=True,exist_ok=False);path=folder/'report.json'
    report={'schema':'web-studio.ws09d7e.v1','run_id':run_id,'status':'INCOMPLETE','checks':{},'releases':[],
            'transport':'MOCK_COOLIFY_LOCAL_DOCKER','live_coolify_tested':False,'public_site_tls_tested':False}
    backend=None;client=None
    def stage(name):
        report['stage']=name;path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print('WS09D7E',name,flush=True)
    try:
        stage('provision-independent-backend')
        backend=IndependentBackend(LocalDocker(),tmp_path/'backend',run_id);backend.start()
        proof=cms_witness(lambda *a,**k:backend.command('exec','-T','witness',*a,**k),backend,'create')
        before=backend.identity();report['backend_before']=before;report['cms_proof']=proof
        root=tmp_path/'repo';root.mkdir();w.create_website_project(root,SITE,SITE);enable_blog(root)
        for n in (w.SITE_RUNTIME_SOURCE,Path('deploy/coolify/remote_site_release.py')):
            p=root/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,p)
        config=CONFIG|{'controller_id':'coolify-mock','domain':'https://web-'+run_id+'.example.test/','cms_url':backend.url}
        binding={'origin_digest':'a'*64,'generation':'mock','environment_id':19,'environment_name':'isolated-fixture','server_ip':'192.0.2.1','management_transport':'HTTPS'}
        client=ExistingServiceDestination(root,config,run_id,backend)
        def context(repo,cfg):
            assert repo==root and cfg==config,'Mock target escape refused';return client,binding.copy()
        def forbidden(*args,**kwargs):pytest.fail('Real controller access forbidden')
        monkeypatch.setattr(api,'context',context);monkeypatch.setattr(api,'Coolify',forbidden)
        monkeypatch.setattr(api,'registered_controller',forbidden);monkeypatch.setattr(remote,'https_read',client.read)
        stage('independent-incumbent-deployment')
        save_revision(root,SITE,html='<!doctype html><html><body><h1>Independent incumbent website</h1></body></html>')
        original=incumbent(root,client,config,client.rid);client.start()
        old_id=client.container_id();old=copy.deepcopy(client.item)
        assert remote.verify_public(original,'2'*32) and not pub._remote_receipts(root,SITE)
        assert b'Independent incumbent website' in client.http('/',1024*1024)[1]
        assert cms_witness(lambda *a,**k:client.docker('exec','-T','web',*a,**k),backend,'verify',proof)==proof
        stage('read-only-review-and-confirm-adoption')
        reviewed=review(root,config,client.rid);adopt(root,config,client.rid,reviewed['review_id'])
        assert client.item==old and client.container_id()==old_id and not client.writes and not pub._remote_receipts(root,SITE)
        report['checks']['adoption_without_remote_mutation']='PASS'
        stage('replace-adopted-website')
        save_revision(root,SITE,html='<!doctype html><html><body><main><h1>MCEL replacement website</h1></main></body></html>',css='main {color: navy}',js='console.log("replacement")')
        r=publish(root);assert r['verified'] and r['resource_uuid']==client.rid
        assert remote.verify_public(r['target'],r['receipt_id']) and r['target']['url']==config['domain']
        assert client.container_id()!=old_id and client.item['name']==old['name'] and client.item['applications']==old['applications']
        assert client.writes==[('PATCH','/services/'+client.rid),('POST','/services/'+client.rid+'/restart?latest=false')]
        assert b'MCEL replacement website' in client.http('/',1024*1024)[1]
        assert client.http('/api/site/blog/posts/ws09d2a-published',1024*1024)[0]==200
        assert client.http('/api/site/blog/posts/ws09d2a-draft',1024*1024)[0]==404
        for private in PRIVATE:assert client.http('/'+private,4096)[0]==404
        report['releases'].append({'receipt_id':r['receipt_id'],'resource_uuid':r['resource_uuid'],'domain':r['target']['url'],'old_web_container':old_id,'new_web_container':client.container_id()})
        report['checks']['same_resource_domain_replaced_without_create']='PASS'
        stage('verify-existing-services-and-authenticated-write')
        assert cms_witness(lambda *a,**k:client.docker('exec','-T','web',*a,**k),backend,'verify',proof,write=True)==proof
        code,body=client.http('/api/site/blog/posts/ws09d7d-after-replacement',1024*1024)
        assert code==200 and json.loads(body)['post']['body']=='Written after replacement'
        after=backend.identity();assert before==after
        report['backend_after']=after;report['checks']['same_backend_instances_schema_credentials_and_volumes']='PASS'
        report['checks']['published_draft_upload_and_authenticated_write']='PASS'
        report['checks']['private_resource_confidentiality']='PASS';report['status']='PASS_CONTROLLED_ADOPTION'
    except BaseException as exc:
        report.update(status='FAIL',error_type=type(exc).__name__);raise
    finally:
        try:
            if client:client.close()
            if backend:backend.close()
            report['checks']['disposable_cleanup']='PASS'
        except BaseException:
            report['status']='FAIL_CLEANUP';raise
        finally:
            path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print('WS09D7E',report['status'],'REPORT',path,flush=True)
