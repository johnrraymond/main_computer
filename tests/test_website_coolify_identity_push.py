"""Independent website CLI admission and lifecycle dispatch, controlled API."""
import json
import base64
from types import SimpleNamespace
from urllib.parse import urlsplit
import pytest
from tools import website_coolify_acceptance as cli
from tools import web_studio_ws09d2a as deployment

BASE=['push','--network','testnet','--controller','coolify-b','--admit-disposable','--confirm','--static-only']
RID='resource1234'

@pytest.fixture
def controlled(tmp_path,monkeypatch):
    monkeypatch.setattr(deployment,'ROOT',tmp_path)
    monkeypatch.setattr(cli,'authority',lambda:pytest.fail('Independent path must not use Web Studio publisher'))
    calls=[];credentials=[];witness=[]
    server={'uuid':'server1234','name':'Server','ip':'8.8.8.8','is_usable':True,'is_reachable':True}
    project={'uuid':'project1234','name':'Project'}
    environment={'uuid':'environment1234','name':'website-harness'}
    inventory={'servers':[server],'projects':[project]}
    envs=[{'uuid':'mailenv1234','name':'mail'}, {'uuid':'hubenv1234','name':'testnet-hubs'}, environment]
    class Client:
        url='https://controller.example';management_transport='HTTPS';item=None
        def services(self):return [self.item.copy()] if self.item else []
        def request(self,method,path,body=None,**kw):
            calls.append((method,path))
            if method=='GET':
                if path=='/projects/project1234/environment1234':return environment|{'id':42}
                if path=='/servers/server1234':return server
                if path=='/servers/server1234/resources':return [{'uuid':RID}] if self.item else []
                if path=='/services/'+RID:return self.item.copy()
            if method=='POST' and path=='/services':
                assert self.item is None and body['server_uuid']==server['uuid'] and body['environment_uuid']==environment['uuid']
                assert body['urls'][0]['url'].endswith(':80') and body['instant_deploy'] is False
                spec=json.loads(base64.b64decode(body['docker_compose_raw']));assert set(spec)=={'services'} and set(spec['services'])=={'web'} and spec['services']['web']['image']==deployment.NGINX
                self.item={'uuid':RID,'name':body['name'],'description':body['description'],'environment_id':42,'status':'exited','applications':[{'name':'web','uuid':'web12345678','status':'exited'}]}
                return {'uuid':RID}
            if method=='POST' and path=='/services/'+RID+'/start':self.item['status']='running';self.item['applications'][0]['status']='running';return {}
            if method=='POST' and path=='/services/'+RID+'/stop?docker_cleanup=false':self.item['status']='exited';return {}
            raise AssertionError((method,path))
    client=Client()
    def registered(path,network,host,tag):
        credentials.append((path,network,host,tag));return client.url,'synthetic-token',{},7,network
    def construct(url,token,*,registered_controller):
        assert (url,token,registered_controller)==(client.url,'synthetic-token',True);return client
    monkeypatch.setattr(deployment,'registered_controller',registered)
    monkeypatch.setattr(deployment,'Coolify',construct)
    monkeypatch.setattr(deployment,'discover',lambda c:inventory)
    monkeypatch.setattr(deployment,'environments',lambda *a:envs)
    monkeypatch.setattr(deployment,'verify_project',lambda c,r:r)
    monkeypatch.setattr(deployment,'verify_server',lambda c,r:r)
    monkeypatch.setattr(deployment,'ipv4',lambda host:'8.8.8.8')
    monkeypatch.setattr(deployment.socket,'getaddrinfo',lambda *a,**k:[(2,1,6,'',('8.8.8.8',443))])
    # Artifact generation and remote HTTPS are separate previously accepted
    # gates; here exercise identity, journaling and real create/start routing.
    monkeypatch.setattr(deployment,'fixture',lambda root,target:root.mkdir(parents=True))
    monkeypatch.setattr(deployment,'artifact',lambda root,site,owner:({'index.html':b'witness'},{'owner':owner,'receipt_id':'a'*32,'artifact_digest':'b'*64}))
    monkeypatch.setattr(deployment,'compose',lambda *a,**k:{'services':{'web':{},'cms':{}}})
    def observe(c,j,r,timeout,**kwargs):
        assert c.item['status']=='running';witness.append(j.data['target']['domain']);return {'cms_digest':'c'*64,'instance':'d'*32}
    monkeypatch.setattr(deployment,'observe_release',observe)
    return SimpleNamespace(calls=calls,credentials=credentials,witness=witness,envs=envs,client=client)


def reports(root):return [json.loads(p.read_text()) for p in (root/deployment.REPORTS).glob('*/report.json')]


def test_identity_push_without_any_site_or_receipt(tmp_path,controlled):
    assert cli.main(BASE)==0
    r,=reports(tmp_path)
    assert r['status']=='PASS' and r['stage']=='static-running' and not r['stopped']
    assert set(r['gates'])=={'static'}
    assert r['website_environment']['disposition']=='reused' and r['placement']['environment_name']=='website-harness'
    assert r['resource']==RID and r['network']=='testnet' and r['controller']=='coolify-b'
    assert controlled.credentials==[(tmp_path/'runtime/state','testnet','coolify-b',r['run_id'])]
    assert controlled.witness==[r['target']['domain']]
    assert [(m,p) for m,p in controlled.calls if m!='GET']==[('POST','/services'),('POST','/services/'+RID+'/start')]
    assert controlled.client.item['status']=='running'
    assert not (tmp_path/'runtime/websites').exists()
    assert 'synthetic-token' not in json.dumps(r)


def test_duplicate_dedicated_environment_refuses_before_service_create(tmp_path,controlled,capsys):
    controlled.envs.append({'uuid':'environment5678','name':'website-harness'})
    assert cli.main(BASE)==1
    r,=reports(tmp_path);assert r['error']=='WEBSITE_ENVIRONMENT_AMBIGUOUS'
    assert all(m=='GET' for m,p in controlled.calls)


def test_cannot_override_dedicated_environment(tmp_path,controlled):
    with pytest.raises(SystemExit) as exc:
        cli.main(BASE+['--environment-uuid','mailenv1234'])
    assert exc.value.code==2 and not controlled.calls


def test_create_dedicated_environment_then_push(tmp_path,controlled,monkeypatch):
    from tools.mother.common import deployment_validator_admission_executor as transport
    env=controlled.envs.pop()
    controlled.client._controller=object();controlled.client._opener=object()
    def http(controller,method,path,*,body,timeout,max_response_bytes,opener):
        assert controller is controlled.client._controller and opener is controlled.client._opener
        assert (method,path,body)==('POST','/api/v1/projects/project1234/environments',{'name':'website-harness'})
        r,=reports(tmp_path);assert r['website_environment']['disposition']=='create-intent'
        controlled.calls.append((method,path));controlled.envs.append(env)
        return {'status':201,'payload':{'uuid':env['uuid']},'response_sha256':'a'*64}
    monkeypatch.setattr(transport,'_http',http)
    assert cli.main(BASE)==0
    r,=reports(tmp_path);assert r['website_environment']['disposition']=='created'
    assert [(m,p) for m,p in controlled.calls if m!='GET']==[('POST','/api/v1/projects/project1234/environments'),('POST','/services'),('POST','/services/'+RID+'/start')]
    assert r['placement']['environment_name']=='website-harness'


def test_environment_create_uncertain_not_retried(tmp_path,controlled,monkeypatch):
    from tools.mother.common import deployment_validator_admission_executor as transport
    controlled.envs.pop();controlled.client._controller=object();controlled.client._opener=object();calls=[]
    def http(*args,**kwargs):calls.append(args);raise TimeoutError('uncertain')
    monkeypatch.setattr(transport,'_http',http)
    assert cli.main(BASE)==1
    r,=reports(tmp_path);assert r['error']=='WEBSITE_ENVIRONMENT_CREATE_OUTCOME_UNCERTAIN'
    assert len(calls)==1 and not any(m!='GET' for m,p in controlled.calls)


def test_lifecycle_option_reuses_campaign(tmp_path,controlled,monkeypatch):
    invoked=[]
    def run(c,j,t,server,domain_suffix,**kw):invoked.append((c,j.data['network'],t,kw));j.set(status='PASS',stage='complete')
    monkeypatch.setattr(deployment,'staged_push',run)
    assert cli.main(BASE[:-1]+['--exercise-lifecycle'])==0
    assert invoked==[(controlled.client,'testnet',360,{'static_only':False,'lifecycle':True})]


def test_unknown_create_not_retried(tmp_path,controlled,monkeypatch):
    orig=controlled.client.request
    def request(method,path,*a,**kw):
        if (method,path)==('POST','/services'):
            controlled.calls.append((method,path));raise TimeoutError('uncertain')
        return orig(method,path,*a,**kw)
    monkeypatch.setattr(controlled.client,'request',request)
    assert cli.main(BASE)==1
    r,=reports(tmp_path);assert r['create_intent'] and 'resource' not in r and not r.get('start_intent')
    assert controlled.calls.count(('POST','/services'))==1


def test_requires_exact_identity_and_confirmation(controlled):
    for command in (BASE[:-2],BASE[:5]+['--confirm'],BASE+['--from-receipt','a'*32],['push','--controller','coolify-b','--confirm','--admit-disposable']):
        with pytest.raises(SystemExit) as exc:cli.main(command)
        assert exc.value.code==2
    assert not controlled.calls and not controlled.credentials


def test_status_and_cleanup_only_existing_run(tmp_path,controlled,monkeypatch):
    assert cli.main(BASE)==0
    r,=reports(tmp_path);tag=r['run_id'];controlled.calls.clear()
    monkeypatch.setattr(deployment,'inspect_simple',lambda *a:{'https_verified':True})
    assert cli.main(['status','--run-id',tag])==0
    assert all(m=='GET' for m,p in controlled.calls)
    controlled.calls.clear()
    assert cli.main(['cleanup','--run-id',tag,'--confirm'])==0
    assert [(m,p) for m,p in controlled.calls if m!='GET']==[('POST','/services/'+RID+'/stop?docker_cleanup=false')]
    assert controlled.client.item['status']=='exited'


def test_environment_creation_actual_loopback_http(tmp_path,monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from urllib.request import build_opener, ProxyHandler
    from tools.mother.common.coolify_state import CoolifyController, _RejectRedirects
    calls=[];envs=[];token='synthetic-token-never-real'
    env={'uuid':'environment1234','name':'website-harness'}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            calls.append((self.path,self.headers.get('Authorization'),body));envs.append(env)
            raw=json.dumps({'uuid':env['uuid']}).encode()
            self.send_response(201);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    url=f'http://127.0.0.1:{server.server_port}'
    client=SimpleNamespace(_controller=CoolifyController('testnet','coolify-b',url,token,True,'','observe-only'),_opener=build_opener(ProxyHandler({}),_RejectRedirects()))
    monkeypatch.setattr(deployment,'environments',lambda *a:envs)
    j=deployment.Journal(tmp_path/'report.json',{})
    try:
        assert deployment.dedicated_environment(client,'project1234',[],j,30)==env
        assert deployment.dedicated_environment(client,'project1234',[],j,30)==env
        assert calls==[('/api/v1/projects/project1234/environments','Bearer '+token,{'name':'website-harness'})]
        assert token not in j.path.read_text()
    finally:
        server.shutdown();server.server_close();thread.join(3)
