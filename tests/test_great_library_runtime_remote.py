"""GLR07E canonical Coolify API admission; opt-in fresh or resumed hosted acceptance."""
import base64
import json
import os
import re
import time
import uuid
import zlib
from pathlib import Path
import pytest
from main_computer import web_studio_coolify as api, web_studio_publishing as pub
from main_computer import web_studio_glr_remote as glr, web_studio_glr_provision as local
from main_computer import web_studio_remote_release as remote, website_project_manifest as w
from test_mcel_web_studio_ws09d3 import ROOT, SITE, CONFIG, RID, repo, op, ok, publish, create_via_mcel, save_revision
from test_great_library_runtime_provision import choose


def setup(repo,monkeypatch):
    root,c=repo;choose(root)
    original=c.request
    deployment=str(uuid.uuid4())
    def request(method,path,body=None):
        result=original(method,path,body)
        if method=='PATCH' or method=='POST' and path=='/services':
            names=set(api.saved_spec(c.item)['services'])
            c.item['applications']=[{'name':n,'fqdn':CONFIG['domain'] if n=='web' else '', 'status':'running:healthy'} for n in sorted(names-{glr.DB})]
            c.item['databases']=[{'name':glr.DB,'fqdn':'','status':'running:healthy'}] if glr.DB in names else []
            c.item['status']='running:healthy'
        return result
    def read(url,path,limit,*,expected_ip):
        assert path=='/api/v1/auth/scope' and url==CONFIG['domain'] and expected_ip
        return json.dumps({'runtime_id':'great-library','deployment_id':deployment,'network_scope':glr.scope(pub._remote_receipts(root,SITE)[-1]['remote_owner'])}).encode()
    monkeypatch.setattr(c,'request',request);monkeypatch.setattr(remote,'https_read',read)
    return root,c,deployment


def test_plan_create_republish(repo,monkeypatch):
    root,c,deployment=setup(repo,monkeypatch)
    p=ok(root,'plan',lane='remote-prod');assert not c.calls and p['read_only']
    assert glr.is_packaged(p['target']) and not local.bound(root,SITE)
    first=ok(root,'publish',lane='remote-prod',plan_id=p['plan_id'],confirm=True)['receipt'];assert first['verified'],first
    assert first['packaged_runtime_verify']['deployment_id']==deployment
    spec=api.saved_spec(c.item);assert set(spec['services'])=={'web',glr.API,glr.DB} and len(spec['volumes'])==3
    assert all('ports' not in service and 'build' not in service for service in spec['services'].values())
    assert spec['services'][glr.API]['environment']['GLR_OPERATOR_WALLETS']==''
    secret=spec['services'][glr.DB]['environment']['POSTGRES_PASSWORD'];assert secret==spec['services'][glr.API]['environment']['GLR_DB_PASSWORD'] and len(secret)==64
    assert secret not in json.dumps(pub._remote_receipts(root,SITE))
    cmd=spec['services'][glr.API]['command'];compile(cmd[3],'<remote-bootstrap>','exec')
    bundle=json.loads(zlib.decompress(base64.b64decode(''.join(cmd[4:]))));assert local._digest({k:base64.b64decode(v) for k,v in bundle['files'].items()})==bundle['digest']
    web=spec['services']['web']['command'];compile(web[3],'<remote-web>','exec')
    b=json.loads(zlib.decompress(base64.b64decode(''.join(web[4:]))));compile(base64.b64decode(b['gateway']),'<remote-gateway>','exec')
    assert secret not in json.dumps(b)
    save_revision(root,SITE,html='<html>new frontend</html>')
    second=publish(root);assert second['verified'],second
    next_spec=api.saved_spec(c.item)
    assert second['resource_uuid']==first['resource_uuid']==RID and second['packaged_runtime_verify']==first['packaged_runtime_verify']
    assert next_spec['volumes']==spec['volumes'] and all(next_spec['services'][k]==spec['services'][k] for k in (glr.API,glr.DB))
    assert next_spec['services']['web']!=spec['services']['web'] and second['target']['packaged_previous_deployment']==deployment
    assert c.calls==[('POST','/services'),('POST','/services/'+RID+'/start'),('PATCH','/services/'+RID),('POST','/services/'+RID+'/restart?latest=false')]


@pytest.mark.parametrize('change',['storage','topology','source','identity','foreign-route'])
def test_refusal_before_update(repo,monkeypatch,change):
    root,c,deployment=setup(repo,monkeypatch);assert publish(root)['verified'];writes=c.calls[:]
    if change=='storage':
        s=api.saved_spec(c.item);s['volumes']['glr_assets']['name']='foreign';c.item['docker_compose_raw']=json.dumps(s)
    elif change=='topology':choose(root,rows=[])
    elif change=='source':
        old=local.package
        def drift(*args,**kwargs):
            ev,fs=old(*args,**kwargs);fs=dict(fs,**{'library/app.py':fs['library/app.py']+b'\n'});return ev|{'source_digest':local._digest(fs)},fs
        monkeypatch.setattr(local,'package',drift)
    elif change=='identity':
        monkeypatch.setattr(remote,'https_read',lambda *a,**kw:json.dumps({'runtime_id':'great-library','deployment_id':str(uuid.uuid4()),'network_scope':glr.scope(pub._remote_receipts(root,SITE)[0]['remote_owner'])}).encode())
    elif change=='foreign-route':c.item['databases'][0]['fqdn']='https://unexpected.example'
    if change=='identity':
        v=publish(root);assert not v['verified'] and v['state']=='refused_before_write'
    else:assert op(root,'plan',lane='remote-prod')[0]==400
    assert c.calls==writes


def test_reconcile_observation_only(repo,monkeypatch):
    root,c,deployment=setup(repo,monkeypatch);read=remote.https_read
    monkeypatch.setattr(remote,'https_read',lambda *a,**kw: b'{}')
    first=publish(root);assert not first['verified'] and first['state']=='reconciliation_required'
    writes=c.calls[:];assert op(root,'plan',lane='remote-prod')[0]==400
    monkeypatch.setattr(remote,'https_read',read)
    result=ok(root,'reconcile',receipt_id=first['receipt_id'])['receipt'];assert result['verified'] and result['packaged_runtime_verify']['deployment_id']==deployment
    assert c.calls==writes


def test_independent_storage(repo,monkeypatch):
    root,c,_=setup(repo,monkeypatch);p=ok(root,'plan',lane='remote-prod');target=p['target'];_,_,files=api.target(root,w.load_website_project(root,SITE),CONFIG)
    one=api.spec(root,target,files,'1'*32,'2'*32);two=api.spec(root,target,files,'3'*32,'4'*32)
    assert {v['name'] for v in one['volumes'].values()}.isdisjoint(v['name'] for v in two['volumes'].values())
    assert one['services'][glr.DB]['environment']['POSTGRES_PASSWORD']!=two['services'][glr.DB]['environment']['POSTGRES_PASSWORD']
    assert one['services'][glr.API]['environment']['GLR_NETWORK_SCOPE']!=two['services'][glr.API]['environment']['GLR_NETWORK_SCOPE']


def test_no_adoption_or_mixed_runtime(repo,monkeypatch):
    from test_mcel_web_studio_ws09d9 import declaration
    root,c,_=setup(repo,monkeypatch);choose(root,rows=[*local.ONLY,*declaration()['runtimes']])
    assert op(root,'plan',lane='remote-prod')[0]==400 and not c.calls


def resume_selection():
    site=os.environ.get('MCEL_GLR07E_RESUME_SITE')
    receipt_id=os.environ.get('MCEL_GLR07E_RESUME_RECEIPT')
    if site is None and receipt_id is None:return None
    assert site and re.fullmatch(r'glr07e-[a-f0-9]{16}',site), 'Exact disposable GLR07E site required'
    assert receipt_id and re.fullmatch(r'[a-f0-9]{32}',receipt_id), 'Exact verified receipt required'
    return site,receipt_id


def resume_receipt(root,site,receipt_id,config,client,binding,*,report_name='report.json'):
    # Read-only admission: never create, reconfigure or replay an uncertain release.
    assert report_name in ('report.json','reference-remote.json')
    anchor=root/'runtime/reports/great_library_runtime'/site/report_name
    assert anchor.is_file() and not anchor.is_symlink() and anchor.stat().st_size<=65536, 'Original disposable report required'
    origin=json.loads(anchor.read_text(encoding='utf-8'))
    assert origin['site']==site and origin['url']==config['domain'], 'Disposable report target differs'
    rows=pub._remote_receipts(root,site)
    assert rows and not pub._unresolved(rows), 'Unresolved or missing remote history'
    first=rows[-1]
    assert first['receipt_id']==receipt_id and first['verified'] is True and first['state']=='finished', 'Latest verified remote receipt required'
    assert first['site_id']==site and first['operation']=='publish' and first['lane']=='remote-prod'
    target=first['target']
    assert target['mode']=='coolify-api' and target['site_slug']==site and glr.is_packaged(target) and not target.get('adoption')
    assert origin['resource_uuid']==first['resource_uuid'], 'Disposable resource changed'
    assert target['url']==config['domain'] and all(target.get(k)==v for k,v in config.items()), 'Receipt target differs'
    assert pub._target(root,w.load_website_project(root,site))==api.validate(config), 'Saved target differs'
    assert binding['environment_name']=='website-harness' and all(target.get(k)==v for k,v in binding.items()), 'Controller placement changed'
    proof=first['packaged_runtime_verify']
    assert proof['verified'] is True and proof['network_scope']==glr.scope(first['remote_owner'])
    # api.verify checks exact ownership, saved Compose, HTTPS release and private
    # runtime readiness. It updates the supplied proof, so use a copy and compare.
    observed=dict(first)
    assert api.verify(client,target,observed)==first['resource_uuid'], 'Remote resource changed'
    assert observed['packaged_runtime_verify']==proof, 'Persistent runtime identity changed'
    return first


@pytest.mark.parametrize('site,receipt_id,valid',[
    (None,None,True),('glr07e-'+'a'*16,'b'*32,True),
    ('glr07e-'+'a'*16,None,False),(None,'b'*32,False),
    ('../other','b'*32,False),('glr07e-'+'a'*16,'bad',False),
])
def test_resume_selection(monkeypatch,site,receipt_id,valid):
    for name,value in (('MCEL_GLR07E_RESUME_SITE',site),('MCEL_GLR07E_RESUME_RECEIPT',receipt_id)):
        if value is None:monkeypatch.delenv(name,raising=False)
        else:monkeypatch.setenv(name,value)
    if valid:assert resume_selection()==(None if site is None else (site,receipt_id))
    else:
        with pytest.raises(AssertionError):resume_selection()


@pytest.mark.parametrize('change',['none','receipt','resource','target','binding','unresolved','identity','compose'])
def test_resume_existing_read_only(repo,monkeypatch,change):
    root,c,_=setup(repo,monkeypatch)
    # The real publisher creates the receipt; only the live controller is simulated.
    first=publish(root);assert first['verified']
    writes=c.calls[:];rows=pub._remote_receipts(root,SITE);stored=rows[-1]
    config=CONFIG.copy();binding={k:stored['target'][k] for k in ('origin_digest','generation','environment_id','environment_name','server_ip','management_transport')}
    # Fixture placement is named smoke; model the dedicated live harness placement.
    binding['environment_name']='website-harness';stored['target']['environment_name']='website-harness'
    monkeypatch.setattr(pub,'_remote_receipts',lambda *a:rows)
    report=root/'runtime/reports/great_library_runtime'/SITE/'report.json';report.parent.mkdir(parents=True)
    anchor={'site':SITE,'url':config['domain'],'resource_uuid':RID,'receipt_id':first['receipt_id'],'status':'FAIL'}
    receipt_id=first['receipt_id']
    if change=='receipt':receipt_id='f'*32
    if change=='resource':anchor['resource_uuid']='anotherresource'
    if change=='target':config['domain']='https://other.example/'
    if change=='binding':binding['generation']='changed'
    if change=='unresolved':rows.append({'verified':False,'state':'reconciliation_required'})
    if change=='identity':monkeypatch.setattr(remote,'https_read',lambda *a,**kw:json.dumps({'runtime_id':'great-library','deployment_id':str(uuid.uuid4()),'network_scope':glr.scope(stored['remote_owner'])}).encode())
    if change=='compose':c.item['docker_compose_raw']='{}'
    report.write_text(json.dumps(anchor),encoding='utf-8');before=report.read_bytes()
    if change=='none':assert resume_receipt(root,SITE,receipt_id,config,c,binding)==stored
    else:
        with pytest.raises((AssertionError,ValueError)):resume_receipt(root,SITE,receipt_id,config,c,binding)
    assert c.calls==writes and report.read_bytes()==before


@pytest.mark.skipif(os.environ.get('MCEL_GLR07E_LIVE')!='1',reason='Explicit opt-in remote website-harness acceptance')
def test_live_coolify():
    from main_computer.website_coolify_harness import wait
    from main_computer.multisession_key_signing import private_key_to_address,sign_personal_message
    from tools.great_library_runtime_publication import asset
    import secrets, socket, ssl, http.client
    resume=resume_selection()
    site=resume[0] if resume else 'glr07e-'+uuid.uuid4().hex[:16]
    config=CONFIG|{k:os.environ['MCEL_WS09D3_'+k.upper()] for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid')}
    url,token,_,_,_=api.registered_controller(ROOT/'runtime/state',config['network'],config['controller_id'],site)
    client=api.Coolify(url,token,registered_controller=True)
    host=client.request('GET','/servers/'+config['server_uuid'])['ip']
    if host in ('localhost','127.0.0.1','::1','host.docker.internal'):host=api.urlsplit(client.url).hostname
    ips=api.addresses(host);assert len(ips)==1;ip=next(iter(ips));assert ':' not in ip
    config['domain']='https://'+site+'.'+ip+'.sslip.io/'
    client,binding=api.context(ROOT,config);assert binding['environment_name']=='website-harness'
    folder=ROOT/'runtime/reports/great_library_runtime'/site
    if resume:
        first=resume_receipt(ROOT,site,resume[1],config,client,binding)
        report=folder/('resume-'+uuid.uuid4().hex+'.json')
    else:
        assert not (ROOT/'runtime/websites'/site).exists()
        folder.mkdir(parents=True)
        report=folder/'report.json'
    result={'status':'FAIL','site':site,'url':config['domain'],'checks':{},'cleanup':'NOT_CREATED'}
    if resume:result.update(mode='resume',resume_receipt_id=resume[1],receipt_id=first['receipt_id'],resource_uuid=first['resource_uuid'],cleanup='EXISTING_RETAINED')
    def journal():report.write_text(json.dumps(result,indent=2),encoding='utf-8')
    def reconcile(r):
        result['receipt_id']=r['receipt_id'];result['resource_uuid']=r.get('resource_uuid');journal()
        print('GLR07E RECEIPT',r['receipt_id'],r.get('resource_uuid'),flush=True)
        if r['verified']:return r
        assert r['state']=='reconciliation_required',r.get('verification_error')
        def observe():
            v=ok(ROOT,'reconcile',site,receipt_id=r['receipt_id'])['receipt']
            result['resource_uuid']=v.get('resource_uuid');journal()
            return v if v['verified'] else None
        return wait(observe,600,'GLR07E_REMOTE_NOT_VERIFIED')
    # Pin the admitted HTTPS address and certificate; never send bearer or
    # signed messages to a redirect, proxy, or a different deployment.
    def call(method,path,data=None,bearer=None,expect=200,raw=False):
        hostname=api.urlsplit(config['domain']).hostname
        assert api.addresses(hostname)=={ip}
        class Pinned(http.client.HTTPSConnection):
            def connect(self):
                s=socket.create_connection((ip,443),timeout=self.timeout)
                try:self.sock=self._context.wrap_socket(s,server_hostname=hostname)
                except BaseException:s.close();raise
        headers={'Accept':'application/json','Accept-Encoding':'identity'}
        if bearer:headers['Authorization']='Bearer '+bearer
        if data is not None:headers['Content-Type']='application/json'
        conn=Pinned(hostname,443,timeout=30,context=ssl.create_default_context())
        try:
            conn.request(method,'/api/v1'+path,body=json.dumps(data).encode() if data is not None else None,headers=headers)
            r=conn.getresponse();body=r.read(8*1024*1024+1);assert len(body)<=8*1024*1024 and r.status==expect,(method,path,r.status)
            if expect!=200:return None
            return body if raw else json.loads(body) if body else None
        finally:conn.close()
    print('GLR07E RESUME' if resume else 'GLR07E DISPOSABLE',site,config['domain'],flush=True);journal()
    try:
        if resume:
            result['checks']['resume_existing']='PASS';journal()
        else:
            create_via_mcel(ROOT,site);choose(ROOT,site);ok(ROOT,'configure-target',site,config=json.dumps(config),confirm=True)
            first=reconcile(publish(ROOT,site));result['checks']['create']='PASS';journal()
        scope=call('GET','/auth/scope');proof=first['packaged_runtime_verify']
        assert scope=={'runtime_id':'great-library','deployment_id':proof['deployment_id'],'network_scope':proof['network_scope']}
        incumbent=pub._remote_receipts(ROOT,site)[-1]
        assert incumbent['receipt_id']==first['receipt_id']
        item=api.owned(client,incumbent['target'],incumbent['remote_owner'],incumbent['resource_uuid'])
        assert item and api.observed_spec(item)==incumbent['compose_digest']
        prior_spec=api.saved_spec(item)
        key=secrets.randbelow(2**255-1)+1;address=private_key_to_address(key)
        c=call('POST','/auth/challenge',{'wallet_address':address});msg=json.loads(c['message']);assert all(msg.get(k)==v for k,v in scope.items()) and msg['wallet_address']==address and msg['purpose']=='authenticate-great-library'
        bearer=call('POST','/auth/verify',{'challenge_id':c['challenge_id'],'signature':sign_personal_message(c['message'],key)})['access_token']
        pid,eid=str(uuid.uuid4()),str(uuid.uuid4());content=b'GLR07E persistent signed publication'
        call('PUT','/authors/me',{'display_name':'Disposable author'},bearer)
        call('POST','/publications',{'publication_id':pid,'title':'GLR07E witness','description':'Disposable','collection':'GLR07E'},bearer)
        draft=call('POST',f'/publications/{pid}/editions',{'edition_id':eid,'access_mode':'free','assets':[asset('content',content),asset('preview',b'preview')]},bearer)
        msg=json.loads(draft['message']);assert all(msg.get(k)==v for k,v in scope.items()) and msg['wallet_address']==address and msg['publication_id']==pid and msg['edition_id']==eid and msg['purpose']=='publish-great-library-edition'
        call('POST',f'/editions/{eid}/publish',{'signature':sign_personal_message(draft['message'],key)},bearer)
        call('POST','/auth/logout',bearer=bearer)
        assert call('GET',f'/editions/{eid}/assets/content',raw=True)==content
        call('POST','/culturecoin/purchases',{},expect=404);call('GET','/operator/status',expect=404)
        result['checks']['signed_publication']='PASS';journal()
        result.update(publication_id=pid,edition_id=eid);journal()
        save_revision(ROOT,site,html=f'<html><body>GLR07E frontend revision {eid}</body></html>')
        second=reconcile(publish(ROOT,site));assert first['resource_uuid']==second['resource_uuid'] and first['receipt_id']!=second['receipt_id']
        assert first['packaged_runtime_verify']==second['packaged_runtime_verify'] and call('GET','/auth/scope')==scope and call('GET',f'/editions/{eid}/assets/content',raw=True)==content
        stored=pub._remote_receipts(ROOT,site)[-1];item=api.owned(client,stored['target'],stored['remote_owner'],stored['resource_uuid']);assert item and api.observed_spec(item)==stored['compose_digest']
        assert stored['receipt_id']==second['receipt_id'] and stored['remote_owner']==incumbent['remote_owner']
        spec=api.saved_spec(item)
        api.require(spec['volumes']==prior_spec['volumes'] and all(spec['services'][k]==prior_spec['services'][k] for k in (glr.API,glr.DB)), 'Persistent declaration changed')
        result['checks']['release_continuity']='PASS';journal()
        client.request('POST','/services/'+item['uuid']+'/stop?docker_cleanup=false')
        wait(lambda:client.request('GET','/services/'+item['uuid']).get('status','').split(':')[0] in ('exited','stopped'),180,'GLR07E_DISPOSABLE_STOP_NOT_VERIFIED')
        result['cleanup']='STOPPED_VOLUMES_RETAINED';result['status']='PASS_REMOTE_PACKAGED_RUNTIME';journal()
    finally:
        journal();print('GLR07E',result['status'],report,flush=True)


def test_remote_gateway_requires_scope_schema_and_incumbent_identity(monkeypatch):
    import http.client
    owner='a'*32;deployment=str(uuid.uuid4());row=local.package(ROOT)[0]
    responses={'/readyz':{'ok':True,'dependencies':{'database':{'ok':True,'schema_version':row['schema_version']},'assets':{'ok':True}}},'/api/v1/runtime':{'runtime_id':'great-library','runtime_version':row['runtime_version'],'api_version':'v1'},'/api/v1/auth/scope':{'runtime_id':'great-library','deployment_id':deployment,'network_scope':glr.scope(owner)}}
    class Connection:
        def __init__(self,host,port,timeout):assert (host,port)==(glr.API,8080)
        def request(self,method,path):assert method=='GET';self.path=path
        def getresponse(self):
            from types import SimpleNamespace
            return SimpleNamespace(status=200,read=lambda _:json.dumps(responses[self.path]).encode())
        def close(self):pass
    monkeypatch.setattr(http.client,'HTTPConnection',Connection)
    ctx={};exec(compile(glr.release.GATEWAY+glr.READY,'<remote gateway>','exec'),ctx)
    ready=ctx['glr_ready']({'runtimes':[row]},owner,deployment)
    assert ready(glr.API) and not ready(glr.DB)
    responses['/api/v1/auth/scope']['deployment_id']=str(uuid.uuid4());assert not ready(glr.API)
    responses['/api/v1/auth/scope']['deployment_id']=deployment
    responses['/readyz']['dependencies']['database']['schema_version']+=1;assert not ready(glr.API)
