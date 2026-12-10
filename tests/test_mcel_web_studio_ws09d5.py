"""Managed CMS publication: use the canonical MCEL handlers, not the independent campaign.
The live persistence witness is test-only, injected into the two disposable web
startup commands. It has no production route or credential-returning API.
"""
import base64
import json
import os
import shutil
import socket
import time
import uuid
import zlib
from pathlib import Path
import pytest
from main_computer import web_studio_coolify as api, web_studio_publishing as pub, web_studio_remote_release as remote
from main_computer import website_project_manifest as w
from test_mcel_web_studio_ws09d3 import (repo, ROOT, BASE, SITE, CONFIG, RID, op, ok, plan, publish, create_via_mcel, save_revision, verify_publication, call)

MANAGED=CONFIG|{'cms_mode':'managed'}


def prepare_blog(root,site,port):
    for operation,extra in [('select-blog',{}),('prepare-sqlite',{}),('bind-directus',{'mode':'create_new','port':str(port)}),('prepare-blog',{})]:
        code,value=call(root,BASE+'/runtime',{'site_id':site,'revision':w.read_website_project_files(root,site)['revision'],'operation':operation,'confirm':True,**extra})
        assert code==200, value


def bundle(spec):return json.loads(zlib.decompress(base64.b64decode(''.join(spec['services']['web']['command'][4:]))))


@pytest.fixture
def managed_repo(repo,monkeypatch):
    root,c=repo
    dest=root/api.CMS_SOURCE;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/api.CMS_SOURCE,dest)
    monkeypatch.setattr(w,'_main_computer_directus_owner_for_port',lambda *a:None)
    prepare_blog(root,SITE,28200)
    ok(root,'configure-target',config=json.dumps(MANAGED),confirm=True)
    original=c.request
    def request(method,path,body=None):
        result=original(method,path,body)
        if method=='POST' and path=='/services':
            c.item['applications'][0]['status']='running:unknown:excluded'
            c.item['applications'].append({'name':'cms','fqdn':None,'status':'running:unknown'})
            c.item['status']='running:unknown'
        return result
    monkeypatch.setattr(c,'request',request)
    return root,c


def test_managed_create_and_update_preserve_exact_cms(managed_repo):
    root,c=managed_repo
    p=plan(root);assert not c.calls
    assert p['target']['cms_mode']=='managed' and 'cms_bootstrap_sha256' in p['target']
    first=ok(root,'publish',lane='remote-prod',plan_id=p['plan_id'],confirm=True)['receipt']
    assert first['verified'] and first['resource_uuid']==RID
    old=api.saved_spec(c.item);assert set(old['services'])=={'web','cms'}
    assert set(old['volumes'])=={'database','uploads'} and not old['services']['cms'].get('ports')
    assert old['services']['web']['environment']['DIRECTUS_URL']==api.CMS_URL
    assert bundle(old)['cms_bootstrap'] and 'WS_CMS_PASSWORD' in old['services']['web']['environment']
    for key in ('SECRET','ADMIN_PASSWORD'):
        secret=old['services']['cms']['environment'][key]
        assert secret not in json.dumps(first) and secret not in json.dumps(p)
        assert all(secret not in path.read_text() for path in (root/'runtime/reports/web-studio/publishing').glob('*.json'))
    save_revision(root,SITE,css='body { color: navy }')
    second=publish(root);assert second['verified'] and second['resource_uuid']==first['resource_uuid']
    new=api.saved_spec(c.item)
    assert old['services']['cms']==new['services']['cms'] and old['volumes']==new['volumes']
    assert 'cms_bootstrap' not in bundle(new) and 'WS_CMS_PASSWORD' not in new['services']['web']['environment']
    assert c.calls[-2:]==[('PATCH','/services/'+RID),('POST','/services/'+RID+'/restart?latest=false')]
    assert op(root,'configure-target',config=json.dumps(CONFIG),confirm=True)[0]==400


def test_managed_storage_drift_and_public_cms_refused(managed_repo):
    root,c=managed_repo;assert publish(root)['verified'];before=c.calls[:]
    original=c.item['docker_compose_raw'];changed=json.loads(original);changed['volumes']['database']['name']='foreign';c.item['docker_compose_raw']=json.dumps(changed)
    assert op(root,'plan',lane='remote-prod')[0]==400 and c.calls==before
    c.item['docker_compose_raw']=original;c.item['applications'][1]['fqdn']='https://cms.example'
    assert op(root,'plan',lane='remote-prod')[0]==400 and c.calls==before


def test_managed_cms_requires_explicit_configuration(repo):
    root,c=repo
    with pytest.raises(ValueError):api.validate(MANAGED|{'cms_url':'https://external.example'})
    with pytest.raises(ValueError):api.target(root,w.load_website_project(root,SITE),MANAGED)
    assert not c.calls


def test_cms_revision_requires_exact_storage(managed_repo):
    root,c=managed_repo;assert publish(root)['verified'];old=api.saved_spec(c.item)
    _,t,files=api.target(root,w.load_website_project(root,SITE),MANAGED)
    owner=pub._remote_receipts(root,SITE)[-1]['remote_owner']
    old['services']['cms']['volumes']=['other:/directus/database']
    with pytest.raises(ValueError,match='configuration changed'):api.spec(root,t,files,owner,'a'*32,previous_spec=old)


def test_managed_runtime_requires_cms_component_running(managed_repo):
    root,c=managed_repo;first=publish(root);assert first['verified']
    c.item['applications'][1]['status']='exited'
    stored=pub._remote_receipts(root,SITE)[-1]
    with pytest.raises(ValueError,match='not running'):api.verify(c,stored['target'],stored)


def witness_spec(original,root,target,files,owner,receipt,*,site,expected,previous_spec=None):
    from tools.web_studio_ws09d2a import CMS_WITNESS
    value=original(root,target,files,owner,receipt,previous_spec=previous_spec)
    # No changes to unrelated sites, the real configuration, ownership or
    # release receipt. Instrument only this explicitly admitted test site.
    assert target['site_slug']==site and api.managed(target)
    web=value['services']['web'];cmd=web['command']
    mode='create' if previous_spec is None else 'verify'
    assert mode=='create' or expected is not None
    # Reuse the accepted private CMS content witness, inside the container.
    source=api.cms_bootstrap_source(root)+b'\n'+CMS_WITNESS.encode()
    packed=base64.b64encode(zlib.compress(source,9)).decode()
    # Embed only the witness program; password comes from the CMS env and
    # is removed before app.main. No administration endpoint is created.
    insert='\nimport hashlib\nctx={"__name__":"ws09d5_witness","email":"admin@example.com","password":os.environ.pop("WS09D5_WITNESS_PASSWORD"),"mode":'+repr(mode)+',"expected_proof":'+repr(expected)+',"hashlib":hashlib}\nexec(compile(zlib.decompress(base64.b64decode('+repr(packed)+')), "<cms-witness>", "exec"),ctx)\nproof=ctx["proof"];ctx.clear()\n'
    cmd[3]=cmd[3].replace("spec=importlib.util.spec_from_file_location",insert+'spec=importlib.util.spec_from_file_location',1).replace('app.main()', 'original_status=app.status_payload\ndef witness_status():\n    value=original_status();value["ws09d5_cms_digest"]=proof;return value\napp.status_payload=witness_status\napp.main()',1)
    web['environment']['WS09D5_WITNESS_PASSWORD']=value['services']['cms']['environment']['ADMIN_PASSWORD']
    assert sum(len(x.encode())+1 for x in cmd)<=api.MAX_INLINE
    return value


def test_disposable_content_witness_fits_real_bundle(managed_repo):
    root,c=managed_repo;_,target,files=api.target(root,w.load_website_project(root,SITE),MANAGED)
    owner='a'*32
    first=witness_spec(api.spec,root,target,files,owner,'b'*32,site=SITE,expected=None)
    second=witness_spec(api.spec,root,target,files,owner,'c'*32,site=SITE,expected='d'*64,previous_spec=first)
    for spec in (first,second):
        cmd=spec['services']['web']['command']
        compile(cmd[3],'<test-witness-startup>','exec')
        assert sum(len(x.encode())+1 for x in cmd)<=api.MAX_INLINE
    assert first['services']['cms']==second['services']['cms'] and first['volumes']==second['volumes']


@pytest.mark.skipif(os.environ.get('MCEL_WS09D5_LIVE')!='1',reason='Explicit opt-in canonical managed CMS publication')
def test_live_canonical_managed_cms(monkeypatch):
    from main_computer.website_coolify_harness import wait, safe_status
    from tools.web_studio_ws09d2a import CMS_WITNESS, public_request
    site='ws09d5-'+uuid.uuid4().hex[:16]
    config=MANAGED|{k:os.environ['MCEL_WS09D3_'+k.upper()] for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid')}
    url,token,_,_,_=api.registered_controller(ROOT/'runtime/state',config['network'],config['controller_id'],site)
    client=api.Coolify(url,token,registered_controller=True)
    server=client.request('GET','/servers/'+config['server_uuid']);host=server['ip']
    if host in ('localhost','127.0.0.1','::1','host.docker.internal'):host=api.urlsplit(client.url).hostname
    ip=next(iter(api.addresses(host)));assert ':' not in ip
    config['domain']='https://'+site+'.'+ip+'.sslip.io/'
    _,binding=api.context(ROOT,config);assert binding['environment_name']=='website-harness'
    assert not (ROOT/'runtime/websites'/site).exists()
    print('WS09D5 DISPOSABLE',site,config['domain'],flush=True)
    create_via_mcel(ROOT,site)
    # Prepare the actual Blog using existing MCEL authorities, no local CMS start.
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    prepare_blog(ROOT,site,port)
    save_revision(ROOT,site,html='<html><body><h1>Managed CMS release one '+site+'</h1></body></html>')
    ok(ROOT,'configure-target',site,config=json.dumps(config),confirm=True)
    original=api.spec;expected=None
    def with_witness(root,target,files,owner,receipt,*,previous_spec=None):
        return witness_spec(original,root,target,files,owner,receipt,site=site,expected=expected,previous_spec=previous_spec)
    # The canonical publisher still performs real create/update/reconcile;
    # only this test's web startup gets a disposable content witness.
    monkeypatch.setattr(api,'spec',with_witness)
    def reconcile(r):
        print('WS09D5 RECEIPT',r['receipt_id'],r.get('resource_uuid'),flush=True)
        if r['verified']:return r
        last=None;printed=0
        def observe():
            nonlocal last,printed
            v=ok(ROOT,'reconcile',site,receipt_id=r['receipt_id'])['receipt']
            state=(v.get('remote_state'),v.get('verification_error',{}).get('code'))
            if state!=last or time.monotonic()-printed>=15:
                print('WS09D5 OBSERVE',*state,flush=True);last=state;printed=time.monotonic()
            return v if v['verified'] else None
        return wait(observe,360,'CANONICAL_MANAGED_CMS_NOT_VERIFIED')
    def inspect(r):
        verify_publication(ROOT,site,r)
        t=r['target'];witness={'domain':t['url'],'server_ip':t['server_ip']}
        code,body=public_request(witness,'/api/site/status?ws_release='+r['receipt_id']);assert code==200
        proof=json.loads(body)['ws09d5_cms_digest'];assert len(proof)==64
        code,body=public_request(witness,'/api/site/blog/posts/ws09d2a-published');assert code==200
        post=json.loads(body)['post'];assert post['body']=='WS09D2A published'
        assert public_request(witness,'/api/site/blog/posts/ws09d2a-draft')[0]==404
        stored=next(x for x in pub._remote_receipts(ROOT,site) if x['receipt_id']==r['receipt_id'])
        item=api.owned(client,t,stored['remote_owner'],r['resource_uuid']);assert item
        assert all(safe_status(x.get('status')).split(':')[0]=='running' for x in item['applications']+(item.get('databases') or []))
        spec=api.saved_spec(item)
        return proof,post['id'],api.sha({'cms':spec['services']['cms'],'volumes':spec['volumes']})
    first=reconcile(publish(ROOT,site));one=inspect(first);expected=one[0]
    print('WS09D5 FIRST CMS WITNESS PASS',expected,flush=True)
    save_revision(ROOT,site,html='<html><body><h1>Managed CMS release two '+site+'</h1></body></html>')
    second=reconcile(publish(ROOT,site));two=inspect(second)
    assert first['resource_uuid']==second['resource_uuid'] and first['receipt_id']!=second['receipt_id']
    assert first['target']['artifact_digest']!=second['target']['artifact_digest'] and one==two
    print('WS09D5 SAME POSTS DRAFT UPLOAD AND STORAGE PASS',two[0],flush=True)
    client.request('POST','/services/'+second['resource_uuid']+'/stop?docker_cleanup=false')
    wait(lambda:client.request('GET','/services/'+second['resource_uuid']).get('status','').split(':')[0] in ('exited','stopped'),180,'DISPOSABLE_STOP_NOT_VERIFIED')
    print('WS09D5 LIVE CANONICAL MANAGED CMS PASS',site,flush=True)
