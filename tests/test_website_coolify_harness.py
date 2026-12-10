"""Website harness contract with real HTTP on loopback; no remote changes."""
import ast
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from pathlib import Path
import sys
import urllib.error
import zipfile
import pytest
from main_computer import website_coolify_harness as h
from tools import website_harness_integration as integration

TOKEN='synthetic-token-not-real'
RID='resource1234';AID='application1234'

@pytest.fixture
def server():
    calls=[]; routes={}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def handle_request(self):
            n=int(self.headers.get('Content-Length',0));raw=self.rfile.read(n) if n else b''
            calls.append((self.command,self.path,self.headers.get('Authorization'),raw))
            status,data,headers=routes.get((self.command,self.path),(404,{'message':'Resource not found'},{}))
            payload=json.dumps(data).encode();self.send_response(status)
            self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(payload)))
            for k,v in headers.items():self.send_header(k,v)
            self.end_headers();self.wfile.write(payload)
        do_GET=do_POST=do_PATCH=do_DELETE=handle_request
    httpd=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=Thread(target=httpd.serve_forever,daemon=True);thread.start()
    c=h.Coolify(f'http://127.0.0.1:{httpd.server_port}',TOKEN,registered_controller=True)
    try:yield c,routes,calls
    finally:httpd.shutdown();httpd.server_close();thread.join(3)


def test_observer_and_existing_http_executor_real_transport(server):
    c,routes,calls=server
    routes['GET','/api/v1/services']=(200,[{'uuid':RID}],{})
    routes['PATCH','/api/v1/services/'+RID]=(200,{'uuid':RID},{})
    routes['POST','/api/v1/services/'+RID+'/restart?latest=false']=(400,{'message':'Service is not running','token':TOKEN},{})
    assert c.services()==[{'uuid':RID}]
    assert c.request('PATCH','/services/'+RID,{'docker_compose_raw':'witness'})=={'uuid':RID}
    with pytest.raises(h.WebsiteCoolifyError) as caught:c.request('POST','/services/'+RID+'/restart?latest=false')
    e=caught.value;assert e.code=='WEBSITE_COOLIFY_HTTP_400' and e.evidence['classification']=='container-not-running'
    assert TOKEN not in json.dumps(e.evidence)
    assert [x[0] for x in calls]==['GET','PATCH','POST']
    assert all(x[2]=='Bearer '+TOKEN for x in calls)
    assert json.loads(calls[1][3])=={'docker_compose_raw':'witness'}


def test_redirect_refused_and_no_mutation_replay(server):
    c,routes,calls=server;routes['POST','/api/v1/services']=(307,{}, {'Location':c.url+'/api/v1/services/other'})
    with pytest.raises(h.WebsiteCoolifyError):c.request('POST','/services',{'name':'test'})
    assert len(calls)==1
    for method,path in [('POST','/servers/12345678/exec'),('GET','https://evil.example/services'),('DELETE','/services/'+RID),('POST','/services/'+RID+'/start?force=true')]:
        with pytest.raises(h.WebsiteCoolifyError):c.request(method,path)
    assert len(calls)==1


def test_log_channels_preserve_classification_and_safe_trace(server):
    c,routes,calls=server
    p1='/api/v1/services/'+RID+'/applications/'+AID+'/logs?lines=100&show_timestamps=false'
    p2='/api/v1/applications/'+AID+'/logs?lines=100'
    p3='/api/v1/services/'+RID+'/logs?sub_service_name=web&lines=100&show_timestamps=false'
    routes['GET',p1]=(400,{'message':'Container is not running','private':TOKEN},{})
    routes['GET',p2]=(404,{'message':'Container not found'},{})
    routes['GET',p3]=(200,{'logs':'Traceback (most recent call last):\n  File "<string>", line 25, in <module>\nRuntimeError: '+TOKEN},{})
    item={'uuid':RID,'status':'exited','applications':[{'uuid':AID,'name':'web','status':'exited'}]}
    report=h.diagnostics(c,item)
    assert [x['classification'] for x in report['log_attempts']]==['container-not-running','container-not-found','ok-logs']
    assert report['startup_log_evidence']['exception_types']==['RuntimeError']
    assert report['startup_log_evidence']['startup_frame_lines']==[25]
    assert TOKEN not in json.dumps(report) and report['root_cause']=='NOT_ESTABLISHED'
    assert len(calls)==3 and all(x[0]=='GET' for x in calls)
    item['applications'].append(item['applications'][0])
    with pytest.raises(h.WebsiteCoolifyError):h.diagnostics(c,item)
    assert len(calls)==3


def test_mother_registration_exact_network(monkeypatch,tmp_path):
    from types import SimpleNamespace
    raw={'networks':{'testnet':{'coolify':{'mutation_authority':'observe-only','controllers':{'coolify-b':{'url':'http://example.com','api_token':TOKEN,'enabled':True}}}}}}
    monkeypatch.setattr(h,'read_private_state',lambda *a,**k:SimpleNamespace(canonical_object_bytes=json.dumps(raw).encode(),binding=SimpleNamespace(generation=33)))
    # The real Mother resolver requires its actual dataclass; use a controlled
    # seam only for the verified document object, not for the token resolver.
    monkeypatch.setattr(h.mother,'_document',lambda verified:json.loads(verified.canonical_object_bytes))
    assert h.registered_controller(tmp_path,'testnet','coolify-b','test')[1:]==(TOKEN,{},33,'testnet')
    with pytest.raises(h.WebsiteCoolifyError):h.registered_controller(tmp_path,'mainnet','coolify-b','test')
    raw['networks']['testnet']['coolify']['controllers']['coolify-b']['enabled']=False
    with pytest.raises(h.WebsiteCoolifyError):h.registered_controller(tmp_path,'testnet','coolify-b','test')


def test_status_preserves_coolify_excluded_health_suffix():
    for value in ('running:unknown:excluded','running:healthy:excluded','running:unknown','exited','starting:unhealthy'):
        assert h.safe_status(value)==value
    for value in ('running:unknown:excluded:foreign','running:secret','not-running',None):
        assert h.safe_status(value)=='unknown'


def test_safe_failure_receipts():
    import ssl
    assert h.failure_evidence(ssl.SSLCertVerificationError('private'))=={'code':'WEBSITE_TLS_CERTIFICATE_UNVERIFIED'}
    assert h.failure_evidence(ValueError('Website container exited before verification'))['code']=='CONTAINER_EXITED'
    assert h.failure_evidence(ValueError('Saved Compose declaration differs from admitted release'))['code']=='COMPOSE_DIGEST_MISMATCH'
    assert TOKEN not in json.dumps(h.failure_evidence(ValueError(TOKEN)))

# Source-shape fixture, NOT a copy of the installed D3 source or a claim of
# full production-route acceptance. The builder refuses any other shape.
API='''from main_computer.mcel_email_coolify import registered_controller, inventory, select, verify_project, verify_server, environments
from main_computer.mcel_email_rfc import Coolify, UUID
def context(): pass
def target(): pass
def spec(): pass
def payload(): pass
def owned(): pass
def observed_spec(): pass
def verify(client,target,receipt):
    item=owned(client,target,receipt['remote_owner'],receipt.get('resource_uuid'))
    require(observed_spec(item)==receipt['compose_digest'],'Saved Compose declaration differs from admitted release')
    return item['uuid']
'''
PUB='''def _observe_remote(root,project,receipt,files=None):
    try:
        receipt['resource_uuid']=api.verify(client,target,receipt)
        receipt.update(verified=True,command_completed=True,remote_state='complete',action='verified_remote_runtime')
    except Exception:
        refused=files is not None and not receipt.get('remote_intent')
    _save_receipt(root,receipt)
    return receipt
'''
TEST='''def test_live_canonical_coolify():
    from tools.web_studio_ws09d2a import target_for, selection, wait
    def reconcile(r):
        def observe():
            v=ok(ROOT,'reconcile',site,receipt_id=r['receipt_id'])['receipt'];return v if v['verified'] else None
        return wait(observe,360,'CANONICAL_RELEASE_NOT_VERIFIED')
'''


def test_integration_only_three_files_and_no_source_mutation(tmp_path):
    for rel,source in zip(integration.FILES,(API,PUB,TEST)):
        p=tmp_path/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(source,encoding='utf-8')
    out=tmp_path/'patch.zip';hashes=integration.build(tmp_path,out)
    out.with_suffix('.source.json').write_text(json.dumps(hashes),encoding='utf-8')
    assert integration.check(tmp_path,out)==hashes
    with zipfile.ZipFile(out) as z:
        assert set(z.namelist())==set(integration.FILES) and z.testzip() is None
        api=z.read(integration.API).decode();assert 'mcel_email' not in api and 'website_coolify_harness' in api
        assert 'verification_error' in z.read(integration.PUB).decode()
        assert 'WS09D3 OBSERVE' in z.read(integration.TEST).decode()
    for rel,source in zip(integration.FILES,(API,PUB,TEST)):
        assert (tmp_path/rel).read_text()==source
    (tmp_path/integration.PUB).write_text(PUB.replace('except Exception:', 'except ValueError:'))
    with pytest.raises(ValueError):integration.check(tmp_path,out)
    with pytest.raises(ValueError):integration.build(tmp_path,tmp_path/'refused.zip')
    assert not (tmp_path/'refused.zip').exists()


def test_source_no_application_dependency():
    tree=ast.parse(Path(h.__file__).read_text(encoding='utf-8'))
    modules=[n.module for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)]
    assert not any('mcel_email' in (m or '') for m in modules)
    assert not any(isinstance(n,ast.Import) and any(x.name in ('paramiko','subprocess') for x in n.names) for n in ast.walk(tree))
