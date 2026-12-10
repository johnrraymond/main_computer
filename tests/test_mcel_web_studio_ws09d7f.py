"""Live disposable Coolify adoption of a web-only resource with an independent CMS.

Only Mother's registered testnet controller is admitted. No host commands,
production website access, credential copies, automatic mutation retries, or volume deletes.
One explicit operator-attested retry is admitted for an unchanged, failed CMS startup.
Backend identity evidence is API-level (not Docker container/volume inspection).
"""
import hashlib
import http.client
import io
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

import pytest

from main_computer import web_studio_coolify as api, web_studio_publishing as pub
from main_computer import web_studio_remote_release as remote, website_project_manifest as w
from main_computer.website_coolify_harness import WebsiteCoolifyError, safe_status, wait
from main_computer.website_mutation_authority import atomic_bytes
from test_mcel_web_studio_ws09d3 import ROOT, SITE, CONFIG, create_via_mcel, ok, publish, save_revision
from test_mcel_web_studio_ws09d7d import enable_blog, PRIVATE
from test_mcel_web_studio_ws09d7e import review, adopt
from tools.web_studio_ws09d2a import CMS_WITNESS, public_request


class AdoptionOnly:
    """Forward real observations; permit only one web PATCH and restart."""
    def __init__(self, client, rid, config, writes):
        self.client, self.rid, self.config, self.writes = client, rid, config, writes

    def services(self):
        return self.client.services()

    def request(self, method, path, body=None):
        if method != 'GET':
            expected = [('PATCH', '/services/'+self.rid),
                        ('POST', '/services/'+self.rid+'/restart?latest=false')]
            assert len(self.writes) < len(expected) and (method,path)==expected[len(self.writes)], 'Unexpected publication mutation'
            if method=='PATCH':
                spec=api.saved_spec(body)
                assert set(spec)=={'services'} and set(spec['services'])=={'web'}
                web=spec['services']['web']
                assert 'volumes' not in web and web['environment']['DIRECTUS_URL']==self.config['cms_url']
                assert body==api.payload({'url':self.config['domain']},spec), 'Unexpected publication target or payload'
            else:
                assert body is None
            self.writes.append((method,path)) # record intent even on uncertain outcome
        return self.client.request(method,path,body)


def backend_spec(cms_url, password, db_password, secret):
    return {'services':{
        'db':{'image':'postgres:16-alpine','environment':{'POSTGRES_DB':'content','POSTGRES_USER':'content','POSTGRES_PASSWORD':db_password},
              'volumes':['database:/var/lib/postgresql/data'],'restart':'unless-stopped',
              'healthcheck':{'test':['CMD','pg_isready','-U','content','-d','content'],'interval':'3s','timeout':'3s','retries':40}},
        'cms':{'image':api.CMS_IMAGE,'environment':{'SECRET':secret,'ADMIN_EMAIL':api.CMS_EMAIL,'ADMIN_PASSWORD':password,
               'DB_CLIENT':'pg','DB_HOST':'db','DB_PORT':'5432','DB_DATABASE':'content','DB_USER':'content','DB_PASSWORD':db_password,
               'PUBLIC_URL':cms_url,'WEBSOCKETS_ENABLED':'false'},'expose':['8055'],
               'volumes':['uploads:/directus/uploads'],'depends_on':{'db':{'condition':'service_healthy'}},'restart':'unless-stopped',
               'mem_limit':'768m','cpus':1.0}},'volumes':{'database':{},'uploads':{}}}


def independent_payload(config,binding,name,spec,route,port):
    assert route in ('cms','web') and port=={'cms':8055,'web':8080}[route]
    domain=config['cms_url'] if route=='cms' else config['domain']
    return {k:config[k] for k in ('project_uuid','environment_uuid','server_uuid')} | {
        'environment_name':binding['environment_name'],'name':name,'description':'WS09D7F disposable '+name,
        'docker_compose_raw':api.compose_wire(spec),'instant_deploy':False,'connect_to_docker_network':False,
        'force_domain_override':False,'redact_all_env_values_in_logs':True,
        'urls':[{'name':route,'url':domain.rstrip('/')+':'+str(port)}]}


def check(condition,message):
    # Live resource declarations can contain disposable credentials. Do not
    # allow pytest assertion rewriting to render their contents on a failure.
    if not condition:raise AssertionError(message)


def resource(client,config,binding,rid,name,spec,route):
    check(api.UUID.fullmatch(rid),'Invalid resource UUID')
    check(sum(x.get('uuid')==rid and x.get('name')==name for x in client.services())==1,'Resource not uniquely visible')
    row=client.request('GET','/services/'+rid)
    check(row.get('uuid')==rid and row.get('name')==name and row.get('description')=='WS09D7F disposable '+name,'Resource identity changed')
    check(row.get('environment_id')==binding['environment_id'],'Resource environment changed')
    check(all(not row.get(k) or row[k]==config[k] for k in ('server_uuid','project_uuid','environment_uuid')),'Resource placement changed')
    hosted=client.request('GET','/servers/'+config['server_uuid']+'/resources')
    if isinstance(hosted,dict):hosted=hosted.get('resources',hosted.get('data'))
    check(isinstance(hosted,list) and sum(x.get('uuid')==rid for x in hosted)==1,'Resource server placement changed')
    check(api.observed_spec(row)==api.sha(spec),'Independent declaration differs')
    components=row['applications']+(row.get('databases') or [])
    check(len(components)==len(spec['services']) and {x['name'] for x in components}==set(spec['services']),'Component inventory changed')
    domain=config['cms_url'] if route=='cms' else config['domain']
    check(all((x.get('fqdn') or '').rstrip('/')==(domain.rstrip('/') if x['name']==route else '') for x in components),'Resource route changed')
    check(all(isinstance(x.get('uuid'),str) and api.UUID.fullmatch(x['uuid']) for x in components),'Invalid component UUID')
    return row


def identity(row):
    components=row['applications']+(row.get('databases') or [])
    check(all(safe_status(x.get('status')).split(':')[0]=='running' for x in components),'Backend component not running')
    return {'resource_uuid':row['uuid'],'compose_digest':api.observed_spec(row),
            'components':{x['name']:x['uuid'] for x in components}}


def cms_opener(url,ip):
    """Pinned HTTPS request transport for the test-only independent CMS owner."""
    host=remote._public_https(url)
    def request(req,timeout=12):
        p=urlsplit(req.full_url)
        assert p.scheme=='https' and p.netloc==host and not p.fragment and p.path.startswith('/'), 'CMS request scope changed'
        assert api.addresses(host)=={ip}, 'CMS DNS changed'
        class Pinned(http.client.HTTPSConnection):
            def connect(self):
                raw=socket.create_connection((ip,443),timeout=self.timeout)
                try:self.sock=self._context.wrap_socket(raw,server_hostname=host)
                except BaseException:raw.close();raise
        conn=Pinned(host,443,timeout=timeout,context=ssl.create_default_context())
        try:
            conn.request(req.get_method(),p.path+('?' + p.query if p.query else ''),body=req.data,headers=dict(req.header_items()))
            response=conn.getresponse();raw=response.read(2*1024*1024+1)
            assert len(raw)<=2*1024*1024,'CMS response exceeds witness budget'
            if not 200<=response.status<300:
                raise HTTPError(req.full_url,response.status,'CMS_HTTP_ERROR',response.headers,io.BytesIO(raw))
            result=io.BytesIO(raw);result.status=response.status;return result
        except OSError as exc:
            if isinstance(exc,HTTPError):raise
            raise URLError('CMS transport unavailable') from None
        finally:conn.close()
    return request


def cms_witness(url,ip,password,mode,expected=None,*,write=False):
    # Reuse the accepted schema/permission bootstrap and content witness.
    # The test operator alone holds disposable admin credentials, never the web container.
    ctx={'__name__':'ws09d7f_witness'}
    exec(compile((ROOT/api.CMS_SOURCE).read_bytes(),'<cms-bootstrap>','exec'),ctx)
    opener=cms_opener(url,ip)
    ctx.update(urlopen=opener,open_cms=opener,hashlib=hashlib,email=api.CMS_EMAIL,password=password,
               mode=mode,expected_proof=expected)
    source=CMS_WITNESS.replace("base='http://cms:8055'",'base='+repr(url),1).replace('urllib.request.urlopen(req,','open_cms(req,',1)
    assert 'open_cms(req,' in source
    try:
        exec(compile(source,'<cms-witness>','exec'),ctx)
        token=ctx['token'];data=ctx['data']
        # Compare collection and field metadata/schema separately from the content witness.
        fields=data('/fields/posts',token=token)
        schema=api.sha({'collection':data('/collections/posts',token=token),
                        'fields':sorted(fields,key=lambda x:x['field'])})
        result={'content_digest':ctx['proof'],'schema_digest':schema}
        if write:
            row=data('/items/posts',method='POST',token=token,body={'slug':'ws09d7f-after-adoption','status':'published',
                    'title':'Adoption write','body':'Written after adoption','published_on':'2026-01-02'})
            assert data('/items/posts/'+str(row['id']),token=token)['body']=='Written after adoption'
            result['write_id']=row['id']
        return result
    finally:ctx.clear()


def test_publication_guard_rejects_backend_and_create():
    class Fake:
        def request(self,*args):return args
        def services(self):return []
    rid='webresource123';config=CONFIG|{'cms_url':'https://cms.example'};writes=[]
    guard=AdoptionOnly(Fake(),rid,config,writes)
    for method,path in [('POST','/services'),('PATCH','/services/backend123'),('POST','/services/backend123/stop'),('DELETE','/services/'+rid)]:
        with pytest.raises(AssertionError,match='Unexpected publication mutation'):guard.request(method,path)
    assert not writes
    spec={'services':{'web':{'environment':{'DIRECTUS_URL':config['cms_url']}}}}
    bad=api.payload({'url':config['domain']},spec|{'volumes':{'data':{}}})
    with pytest.raises(AssertionError):guard.request('PATCH','/services/'+rid,bad)
    assert not writes
    guard.request('PATCH','/services/'+rid,api.payload({'url':config['domain']},spec))
    guard.request('POST','/services/'+rid+'/restart?latest=false')
    with pytest.raises(AssertionError):guard.request('POST','/services/'+rid+'/restart?latest=false')
    assert len(writes)==2


def test_independent_backend_declaration():
    config=CONFIG|{'cms_url':'https://cms.example'}
    spec=backend_spec(config['cms_url'],'test-cms-password','test-db-password','test-secret')
    assert set(spec['services'])=={'db','cms'} and set(spec['volumes'])=={'database','uploads'}
    assert all('ports' not in x for x in spec['services'].values())
    assert spec['services']['cms']['environment']['DB_HOST']=='db'
    body=independent_payload(config,{'environment_name':'website-harness'},'ws09d7f-backend-test',spec,'cms',8055)
    assert api.saved_spec(body)==spec and body['force_domain_override'] is False and body['instant_deploy'] is False
    assert body['urls']==[{'name':'cms','url':'https://cms.example:8055'}]


def test_cms_request_rejects_out_of_scope_before_network(monkeypatch):
    from urllib.request import Request
    monkeypatch.setattr(api,'addresses',lambda *a:pytest.fail('Unexpected DNS lookup'))
    opener=cms_opener('https://cms.example','8.8.8.8')
    with pytest.raises(AssertionError,match='scope changed'):opener(Request('https://other.example/auth/login'))


STOPPED={'exited','stopped','dead'}
ACTIVE={'starting','running','restarting','healthy','unhealthy','degraded'}


def recovery_report(folder,run):
    check(re.fullmatch(r'[0-9a-f]{16}',run),'Invalid recovery run ID')
    check(folder.is_dir() and not folder.is_symlink() and folder.resolve()==folder.absolute(),'Recovery folder missing or indirect')
    path=folder/'report.json';root=folder/'fixture'
    check(path.is_file() and not path.is_symlink() and root.is_dir() and not root.is_symlink(),'Recovery fixture missing or indirect')
    report=json.loads(path.read_text(encoding='utf-8'))
    check(report.get('schema')=='web-studio.ws09d7f.v1' and report.get('run_id')==run and report.get('transport')=='REAL_COOLIFY_API_ONLY','Wrong recovery report identity')
    check(report.get('status')=='FAIL' and report.get('stage')=='provision-independent-postgresql-directus' and report.get('error_type')=='WebsiteCoolifyError','Recovery requires failed initial CMS startup')
    check(set(report.get('resources',{}))=={'cms'} and report.get('checks')=={} and report.get('writes')==[] and not list(root.iterdir()),'Recovery refused after seeding or incumbent creation')
    entry=report['resources']['cms']
    check(entry.get('name')=='ws09d7f-cms-'+run and entry.get('create_intent') is True and entry.get('start_intent') is True and api.UUID.fullmatch(entry.get('uuid','')) and re.fullmatch(r'[0-9a-f]{64}',entry.get('compose_digest','')),'Invalid original CMS creation evidence')
    check(not (folder/'cms-retry-intent.json').exists() and 'recovery' not in report,'Original CMS retry already consumed; inspect, do not replay')
    return report


def recover_backend(client,config,binding,report,folder,activity,journal):
    check(type(activity) is int and activity>0,'Explicit failed activity ID required')
    entry=report['resources']['cms'];rid=entry['uuid'];name=entry['name']
    row=client.request('GET','/services/'+rid)
    backend=api.saved_spec(row)
    check(api.sha(backend)==entry['compose_digest'],'Saved CMS declaration differs from original report')
    row=resource(client,config,binding,rid,name,backend,'cms')
    components=row['applications']+(row.get('databases') or [])
    check(safe_status(row.get('status')).split(':')[0] in STOPPED and all(safe_status(x.get('status')).split(':')[0] in STOPPED for x in components),'CMS must be confirmed stopped before explicit retry')
    # Verify exact original declaration shape before using the existing disposable
    # password in memory. Do not write it or the raw Compose to the report.
    env=backend['services']['cms']['environment'];db=backend['services']['db']['environment']
    password=env['ADMIN_PASSWORD'];db_password=db['POSTGRES_PASSWORD'];secret=env['SECRET']
    check(all(isinstance(x,str) and re.fullmatch(r'[0-9a-f]{64}',x) for x in (password,db_password,secret)),'Original disposable credentials unavailable')
    check(backend==backend_spec(config['cms_url'],password,db_password,secret),'Original CMS declaration shape changed')
    check(not any(x.get('name')=='ws09d7f-web-'+report['run_id'] for x in client.services()),'Unexpected incumbent already exists')
    evidence={'resource_uuid':rid,'failed_activity_id':activity,'source':'operator-attested-coolify-startup-error','start_intent':True,'start_acknowledged':False}
    # Exclusive durable intent: a crash or uncertain API result must never cause
    # an automatic second start. The REST API does not attest the activity ID.
    with (folder/'cms-retry-intent.json').open('x',encoding='utf-8') as handle:
        json.dump(evidence,handle);handle.flush();os.fsync(handle.fileno())
    report['recovery']=evidence;journal()
    print('WS09D7F1 RETRY EXACT CMS',rid,'operator-attested activity',activity,flush=True)
    client.request('POST','/services/'+rid+'/start')
    evidence['start_acknowledged']=True;journal()
    return rid,backend,password


def wait_ready(client,rid,verify,report,journal,reason,*,timeout=360,initial_grace=45,exit_grace=12):
    """Observe actual component state as well as HTTPS; do not mistake a queued start for failure."""
    stopped_since=None;seen_active=False;last=None;last_print=0;component_active=set();component_stopped={}
    def observe():
        nonlocal stopped_since,seen_active,last,last_print
        row=client.request('GET','/services/'+rid)
        check(row.get('uuid')==rid,'Readiness resource identity changed')
        parts=row.get('applications',[])+(row.get('databases') or [])
        check(bool(parts),'Readiness components missing')
        state=safe_status(row.get('status')).split(':')[0]
        states={x['name']:safe_status(x.get('status')).split(':')[0] for x in parts}
        now=time.monotonic()
        if state in ACTIVE or any(x in ACTIVE for x in states.values()):seen_active=True
        component_active.update(name for name,value in states.items() if value in ACTIVE)
        for name,value in states.items():
            if value in STOPPED and name in component_active:component_stopped.setdefault(name,now)
            else:component_stopped.pop(name,None)
        stopped=state in STOPPED and all(x in STOPPED for x in states.values())
        if stopped:
            if stopped_since is None:stopped_since=now
            result='NOT_RUNNING'
        else:
            stopped_since=None
            try:result='READY' if verify() else 'HTTPS_NOT_READY'
            except ssl.SSLCertVerificationError:result='TLS_CERTIFICATE_UNVERIFIED'
            except (OSError,ValueError,http.client.HTTPException) as exc:result=type(exc).__name__
        snapshot={'resource_uuid':rid,'status':state,'components':states,'verification':result}
        if snapshot!=last or now-last_print>=15:
            report['readiness']=snapshot;journal();print('WS09D7F OBSERVE',state,states,result,flush=True);last=snapshot;last_print=now
        if stopped and now-stopped_since >= (exit_grace if seen_active else initial_grace):
            raise WebsiteCoolifyError(reason+'_STARTUP_NOT_RUNNING')
        if any(now-since>=exit_grace for since in component_stopped.values()):
            raise WebsiteCoolifyError(reason+'_COMPONENT_EXITED')
        return result=='READY' and all(x=='running' for x in states.values())
    return wait(observe,timeout,reason)


@pytest.mark.skipif(os.environ.get('MCEL_WS09D7F_LIVE')!='1' or bool(os.environ.get('MCEL_WS09D7F_RESUME_RUN')),reason='Explicit opt-in fresh live adoption only')
def test_live_controlled_adoption(monkeypatch):
    run_workflow(monkeypatch)


@pytest.mark.skipif(not os.environ.get('MCEL_WS09D7F_RESUME_RUN'),reason='Explicit existing run recovery only')
def test_resume_live_controlled_adoption(monkeypatch):
    run=os.environ['MCEL_WS09D7F_RESUME_RUN']
    activity=os.environ.get('MCEL_WS09D7F_FAILED_ACTIVITY_ID','')
    check(re.fullmatch(r'[0-9a-f]{16}',run) and re.fullmatch(r'[1-9][0-9]{0,11}',activity),'Exact run and operator-attested failed activity ID required')
    check(os.environ.get('MCEL_WS09D7F_LIVE')=='1','Explicit live admission required')
    run_workflow(monkeypatch,run,int(activity))


def run_workflow(monkeypatch,resume=None,activity=None):
    run=resume or uuid.uuid4().hex[:16];folder=ROOT/'runtime/reports/web-studio/WS09D7F'/run
    root=folder/'fixture';path=folder/'report.json'
    if resume:
        report=recovery_report(folder,run)
    else:
        folder.mkdir(parents=True,exist_ok=False);root.mkdir()
        report={'schema':'web-studio.ws09d7f.v1','run_id':run,'status':'INCOMPLETE','checks':{},'resources':{},'writes':[],
            'transport':'REAL_COOLIFY_API_ONLY','backend_evidence':'Coolify resource/component UUIDs, saved declaration, authenticated schema and content; not physical Docker inspection'}
    def journal():atomic_bytes(path,(json.dumps(report,indent=2)+'\n').encode())
    def stage(name):
        report['stage']=name;journal();print('WS09D7F',name,flush=True)
    if not resume:journal()
    print('WS09D7F REPORT',path,flush=True)
    try:
        if not resume:stage('admit-disposable-placement')
        config={k:os.environ['MCEL_WS09D3_'+k.upper()] for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid')}
        assert config['network']=='testnet'
        url,token,_,_,_=api.registered_controller(ROOT/'runtime/state',config['network'],config['controller_id'],'ws09d7f-'+run)
        client=api.Coolify(url,token,registered_controller=True)
        server=client.request('GET','/servers/'+config['server_uuid']);host=server['ip']
        if host in ('localhost','127.0.0.1','::1','host.docker.internal'):host=api.urlsplit(client.url).hostname
        ips=api.addresses(host);assert len(ips)==1 and ':' not in next(iter(ips));ip=next(iter(ips))
        web_name='ws09d7f-web-'+run;backend_name='ws09d7f-cms-'+run
        config.update(domain='https://'+web_name+'.'+ip+'.sslip.io/',cms_url='https://'+backend_name+'.'+ip+'.sslip.io')
        client,binding=api.context(ROOT,config)
        assert binding['environment_name']=='website-harness' and binding['server_ip']==ip and api.addresses(urlsplit(config['cms_url']).hostname)=={ip}
        if resume:
            check(report.get('config')==config and report.get('binding')==binding,'Original controller placement changed')
        else:
            report.update(config=config,binding=binding);journal()
        def create(name,spec,route,port):
            assert not any(x.get('name')==name for x in client.services()),'Disposable name collision'
            entry={'name':name,'compose_digest':api.sha(spec),'create_intent':True};report['resources'][route]=entry;journal()
            result=client.request('POST','/services',independent_payload(config,binding,name,spec,route,port))
            rid=result.get('uuid');assert isinstance(rid,str) and api.UUID.fullmatch(rid)
            entry['uuid']=rid;journal();print('WS09D7F RESOURCE',route,rid,flush=True)
            wait(lambda:sum(x.get('uuid')==rid and x.get('name')==name for x in client.services())==1,30,'CREATED_RESOURCE_NOT_VISIBLE')
            resource(client,config,binding,rid,name,spec,route)
            entry['start_intent']=True;journal();client.request('POST','/services/'+rid+'/start')
            return rid
        if resume:
            dbid,backend,password=recover_backend(client,config,binding,report,folder,activity,journal)
            report['status']='INCOMPLETE';stage('resume-independent-postgresql-directus')
        else:
            stage('provision-independent-postgresql-directus')
            password=secrets.token_hex(32);backend=backend_spec(config['cms_url'],password,secrets.token_hex(32),secrets.token_hex(32))
            dbid=create(backend_name,backend,'cms',8055)
        def ping():
            return remote.https_read(config['cms_url'],'/server/ping',16,expected_ip=ip).strip()==b'pong'
        wait_ready(client,dbid,ping,report,journal,'INDEPENDENT_CMS_HTTPS_NOT_READY')
        # No seed retries. Failure retains the exact resources and the phase in the report.
        stage('seed-independent-cms')
        proof=cms_witness(config['cms_url'],ip,password,'create')
        before=identity(resource(client,config,binding,dbid,backend_name,backend,'cms'))
        report.update(backend_before=before,cms_before=proof);report['checks']['independent_seed']='PASS';journal()
        stage('deploy-independent-incumbent')
        create_via_mcel(root,SITE);enable_blog(root)
        for n in (w.SITE_RUNTIME_SOURCE,Path('deploy/coolify/remote_site_release.py')):
            p=root/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,p)
        assert not (root/'runtime/state').exists()
        real_context=api.context;guard_holder=[]
        def context(repo,cfg):
            assert repo==root and cfg==config,'Disposable target scope changed'
            actual,observed=real_context(ROOT,cfg);assert observed==binding,'Controller placement changed'
            if guard_holder:return AdoptionOnly(actual,guard_holder[0],config,report['writes']),observed
            return actual,observed
        monkeypatch.setattr(api,'context',context)
        save_revision(root,SITE,html='<html><body><h1>WS09D7F independent incumbent '+run+'</h1></body></html>')
        _,target,files=api.target(root,w.load_website_project(root,SITE),config)
        old_receipt=uuid.uuid4().hex;incumbent=api.spec(root,target,files,uuid.uuid4().hex,old_receipt)
        incumbent['services']['web'].pop('labels')
        rid=create(web_name,incumbent,'web',8080);assert rid!=dbid
        guard_holder.append(rid)
        def online():return remote.verify_public(target,old_receipt)
        wait_ready(client,rid,online,report,journal,'INCUMBENT_NOT_VERIFIED')
        assert not pub._remote_receipts(root,SITE)
        old=resource(client,config,binding,rid,web_name,incumbent,'web');old_id=api.adoption_identity(old)
        incumbent_proof=cms_witness(config['cms_url'],ip,password,'verify',proof['content_digest'])
        assert incumbent_proof==proof
        stage('review-and-adopt-without-remote-mutation')
        reviewed=review(root,config,rid);assert reviewed['read_only']
        adopt(root,config,rid,reviewed['review_id'])
        assert not report['writes'] and not pub._remote_receipts(root,SITE)
        assert api.adoption_identity(resource(client,config,binding,rid,web_name,incumbent,'web'))==old_id
        assert remote.verify_public(target,old_receipt)
        current_backend=identity(resource(client,config,binding,dbid,backend_name,backend,'cms'))
        assert current_backend==before
        report['checks']['adoption_without_remote_mutation']='PASS';journal()
        stage('publish-replacement-to-adopted-resource')
        save_revision(root,SITE,html='<html><body><main><h1>WS09D7F MCEL replacement '+run+'</h1></main></body></html>',css='main {color: navy}',js='console.log("replacement")')
        r=publish(root);report['receipt_id']=r['receipt_id'];journal()
        if not r['verified']:
            assert r['state']=='reconciliation_required','Publication refused before deployment'
            last=None;printed=0
            def observe():
                nonlocal last,printed
                value=ok(root,'reconcile',receipt_id=r['receipt_id'])['receipt']
                state=(value.get('remote_state'),value.get('verification_error',{}).get('code'))
                if state!=last or time.monotonic()-printed>=15:
                    print('WS09D7F OBSERVE',*state,flush=True);last=state;printed=time.monotonic()
                return value if value['verified'] else None
            r=wait(observe,360,'ADOPTED_RELEASE_NOT_VERIFIED')
        assert r['resource_uuid']==rid and r['target']['url']==config['domain'] and r['target']['cms_url']==config['cms_url']
        assert r['target']['artifact_digest']!=target['artifact_digest']
        assert report['writes']==[('PATCH','/services/'+rid),('POST','/services/'+rid+'/restart?latest=false')]
        stored=pub._remote_receipts(root,SITE)[-1];assert stored['verified'] and stored['receipt_id']==r['receipt_id']
        item=api.owned(client,r['target'],stored['remote_owner'],rid);new=api.saved_spec(item)
        assert api.adoption_identity(item)==old_id and api.observed_spec(item)==stored['compose_digest']
        assert identity(item)['resource_uuid']==rid and set(new)=={'services'} and set(new['services'])=={'web'}
        assert new['services']['web']['environment']['DIRECTUS_URL']==config['cms_url'] and 'volumes' not in new['services']['web']
        assert remote.verify_public(r['target'],r['receipt_id'])
        assert ('WS09D7F MCEL replacement '+run).encode() in remote.https_read(config['domain'],'/',1024*1024,expected_ip=ip)
        witness={'domain':config['domain'],'server_ip':ip}
        code,body=public_request(witness,'/api/site/blog/posts/ws09d2a-published');assert code==200 and json.loads(body)['post']['body']=='WS09D2A published'
        assert public_request(witness,'/api/site/blog/posts/ws09d2a-draft')[0]==404
        for n in PRIVATE:assert public_request(witness,'/'+n)[0]==404
        report['checks']['same_resource_domain_publication_and_confidentiality']='PASS';journal()
        stage('verify-existing-backend-and-authenticated-write')
        after=identity(resource(client,config,binding,dbid,backend_name,backend,'cms'));assert after==before
        observed=cms_witness(config['cms_url'],ip,password,'verify',proof['content_digest'],write=True)
        assert {k:observed[k] for k in proof}==proof
        code,body=public_request(witness,'/api/site/blog/posts/ws09d7f-after-adoption')
        assert code==200 and json.loads(body)['post']['body']=='Written after adoption'
        current_backend=identity(resource(client,config,binding,dbid,backend_name,backend,'cms'))
        assert current_backend==before
        report.update(backend_after=after,cms_after=observed);report['checks']['same_backend_declaration_schema_content_and_authenticated_write']='PASS';journal()
        stage('stop-exact-disposable-resources')
        # Stop only on completed verification, never delete volumes; preserve on earlier failure.
        for current,name,spec,route in ((rid,web_name,new,'web'),(dbid,backend_name,backend,'cms')):
            resource(client,config,binding,current,name,spec,route)
            report['resources'][route]['stop_intent']=True;journal()
            client.request('POST','/services/'+current+'/stop?docker_cleanup=false')
            wait(lambda:safe_status(client.request('GET','/services/'+current).get('status')).split(':')[0] in ('exited','stopped'),180,'DISPOSABLE_STOP_NOT_VERIFIED')
            report['resources'][route]['stopped']=True;journal()
        report['checks']['disposable_stop']='PASS';report['status']='PASS_LIVE_CONTROLLED_ADOPTION';journal()
    except BaseException as exc:
        report.update(status='FAIL',error_type=type(exc).__name__);
        if isinstance(exc,WebsiteCoolifyError):report['error_code']=exc.code
        if not resume or report.get('recovery'):journal()
        raise
    finally:print('WS09D7F',report['status'],'REPORT',path,flush=True)


# Recovery checks use a controlled controller. The actual resume gate above
# must still run against the retained live resource.
@pytest.fixture
def recovery_fixture(tmp_path):
    run='65ce2999162f4ce2';folder=tmp_path/run;folder.mkdir();(folder/'fixture').mkdir()
    rid='w1nersunhrqggcztwoslbnzu';name='ws09d7f-cms-'+run
    config=CONFIG|{'cms_url':'https://'+name+'.example'}
    binding={'environment_id':23,'environment_name':'website-harness'}
    spec=backend_spec(config['cms_url'],'a'*64,'b'*64,'c'*64)
    report={'schema':'web-studio.ws09d7f.v1','run_id':run,'transport':'REAL_COOLIFY_API_ONLY','status':'FAIL',
            'stage':'provision-independent-postgresql-directus','error_type':'WebsiteCoolifyError','checks':{},'writes':[],
            'resources':{'cms':{'name':name,'uuid':rid,'compose_digest':api.sha(spec),'create_intent':True,'start_intent':True}}}
    (folder/'report.json').write_text(json.dumps(report),encoding='utf-8')
    class Controller:
        def __init__(self):
            self.writes=[];self.row={'uuid':rid,'name':name,'description':'WS09D7F disposable '+name,'environment_id':23,
                'status':'exited','docker_compose_raw':json.dumps(spec),
                'applications':[{'name':'cms','uuid':'componentcms123','status':'exited','fqdn':config['cms_url']}],
                'databases':[{'name':'db','uuid':'componentdb123','status':'exited','fqdn':None}]}
        def services(self):return [{'uuid':rid,'name':name}]
        def request(self,method,path,body=None):
            if method=='POST':
                self.writes.append((method,path));return {}
            if path=='/services/'+rid:return self.row
            if path=='/servers/'+config['server_uuid']+'/resources':return [{'uuid':rid}]
            pytest.fail('Unexpected controller request')
    return folder,run,config,binding,Controller(),rid


def test_recovery_exact_existing_backend_and_one_start(recovery_fixture):
    folder,run,config,binding,client,rid=recovery_fixture
    report=recovery_report(folder,run)
    got,backend,password=recover_backend(client,config,binding,report,folder,561,lambda:None)
    assert got==rid and password=='a'*64
    assert api.sha(backend)==report['resources']['cms']['compose_digest']
    assert client.writes==[('POST','/services/'+rid+'/start')]
    assert report['recovery']['start_acknowledged'] is True
    marker=(folder/'cms-retry-intent.json').read_text()
    assert all(x*64 not in marker for x in 'abc')
    with pytest.raises(AssertionError,match='already consumed'):recovery_report(folder,run)
    with pytest.raises(FileExistsError):recover_backend(client,config,binding,report,folder,561,lambda:None)
    assert len(client.writes)==1


@pytest.mark.parametrize('change,reason', [('digest','declaration differs'),('running','confirmed stopped'),('placement','environment changed'),('web','incumbent already exists')])
def test_recovery_refuses_changed_resource(recovery_fixture,change,reason):
    folder,run,config,binding,client,rid=recovery_fixture
    report=recovery_report(folder,run)
    if change=='digest':client.row['docker_compose_raw']='{}'
    elif change=='running':client.row['applications'][0]['status']='running'
    elif change=='placement':client.row['environment_id']=999
    else:
        original=client.services;client.services=lambda:original()+[{'name':'ws09d7f-web-'+run,'uuid':'existingweb123'}]
    with pytest.raises(AssertionError,match=reason):recover_backend(client,config,binding,report,folder,561,lambda:None)
    assert not client.writes and not (folder/'cms-retry-intent.json').exists()


def test_recovery_refuses_after_seeding(recovery_fixture):
    folder,run,*_=recovery_fixture
    path=folder/'report.json';report=json.loads(path.read_text());report['stage']='seed-independent-cms';path.write_text(json.dumps(report))
    with pytest.raises(AssertionError,match='failed initial CMS startup'):recovery_report(folder,run)


def test_readiness_fails_early_when_all_components_stopped(monkeypatch,recovery_fixture):
    _,_,_,_,client,rid=recovery_fixture
    import sys
    module=sys.modules[__name__];clock=[0]
    monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    def fake_wait(fn,seconds,reason):
        while clock[0]<seconds:
            if fn():return True
            clock[0]+=3
        pytest.fail('Full HTTPS timeout reached')
    monkeypatch.setattr(module,'wait',fake_wait)
    report={}
    with pytest.raises(WebsiteCoolifyError,match='STARTUP_NOT_RUNNING'):
        wait_ready(client,rid,lambda:pytest.fail('HTTPS should not be attempted for stopped stack'),report,lambda:None,'CMS',initial_grace=30)
    assert clock[0]==30 and report['readiness']['verification']=='NOT_RUNNING'


def test_readiness_allows_queued_start_and_tls_delay(monkeypatch,recovery_fixture):
    _,_,_,_,client,rid=recovery_fixture
    import sys
    module=sys.modules[__name__];clock=[0];attempts=[0]
    monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    def fake_wait(fn,seconds,reason):
        while clock[0]<seconds:
            if clock[0]>=15:
                client.row['status']='running:unknown:excluded'
                for x in client.row['applications']+client.row['databases']:x['status']='running:unknown:excluded'
            if fn():return True
            clock[0]+=3
        pytest.fail('Full HTTPS timeout reached')
    monkeypatch.setattr(module,'wait',fake_wait)
    def verify():
        attempts[0]+=1
        if attempts[0]==1:raise ssl.SSLCertVerificationError('test')
        return True
    assert wait_ready(client,rid,verify,{},lambda:None,'CMS',initial_grace=30)
    assert clock[0]==18 and attempts[0]==2


def test_uncertain_start_retains_intent_and_refuses_replay(recovery_fixture):
    folder,run,config,binding,client,rid=recovery_fixture
    report=recovery_report(folder,run)
    original=client.request
    def request(method,path,body=None):
        result=original(method,path,body)
        if method=='POST':raise WebsiteCoolifyError('WEBSITE_COOLIFY_MUTATION_UNCERTAIN')
        return result
    client.request=request
    with pytest.raises(WebsiteCoolifyError,match='MUTATION_UNCERTAIN'):
        recover_backend(client,config,binding,report,folder,561,lambda:None)
    assert len(client.writes)==1 and report['recovery']['start_acknowledged'] is False
    with pytest.raises(AssertionError,match='already consumed'):recovery_report(folder,run)


def test_readiness_detects_individual_component_exit(monkeypatch,recovery_fixture):
    _,_,_,_,client,rid=recovery_fixture
    import sys
    module=sys.modules[__name__];clock=[0]
    monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    def fake_wait(fn,seconds,reason):
        while clock[0]<seconds:
            client.row['status']='degraded'
            client.row['databases'][0]['status']='running'
            client.row['applications'][0]['status']='starting' if clock[0]<3 else 'exited'
            if fn():pytest.fail('Unexpected readiness')
            clock[0]+=3
        pytest.fail('Full HTTPS timeout reached')
    monkeypatch.setattr(module,'wait',fake_wait)
    with pytest.raises(WebsiteCoolifyError,match='COMPONENT_EXITED'):
        wait_ready(client,rid,lambda:False,{},lambda:None,'CMS',exit_grace=12)
    assert clock[0]==15
