"""Gateway failure attribution and real Git planning diagnostics (no push)."""
import io
import json
import time
from types import SimpleNamespace
import http.client
import pytest
from main_computer import auth_bootstrap as gateway
from main_computer.revision_publication_diagnostics import trace_request, traces, stage, count
from test_revision_control_main02a import checkout
from test_revision_control_main02b import change, intent, unlock
from test_revision_control_main02c import local, payload
from test_revision_service_revctrl02b1 import git

@pytest.mark.parametrize('exception,reason', [(TimeoutError('secret token'), 'timeout'), (http.client.RemoteDisconnected('secret token'),'remote_disconnected'), (ConnectionRefusedError('secret token'),'connection_refused')])
def test_gateway_reports_actual_exception_and_phase(monkeypatch, exception, reason):
    monkeypatch.setattr(gateway,'HARDENED',False)
    captured=[]
    class Connection:
        def __init__(self,*args,timeout):self.timeout=timeout
        def request(self,*args,**kwargs):pass
        def getresponse(self):raise exception
        def close(self):pass
    monkeypatch.setattr(gateway.http.client,'HTTPConnection',Connection)
    class Headers(dict):
        def get_all(self,key,default):return [self[key]] if key in self else default
    h=SimpleNamespace(path='/api/revision/intents',server=SimpleNamespace(backend_port=8765),headers=Headers({'Content-Length':'2'}),rfile=io.BytesIO(b'{}'),_authorized=lambda:True)
    h._backend_unavailable=lambda method: captured.append(h._revision_gateway_failure)
    gateway.BootstrapHandler._proxy(h,'POST')
    assert captured[0].startswith('v1;phase=backend_response_headers;reason='+reason+';elapsed_ms=')
    assert captured[0].endswith(';timeout_s=10') and 'secret' not in captured[0]
    assert h._revision_gateway_failure is None

def test_live_trace_reports_active_stage(tmp_path):
    b={'kind':'publish_revision','expected_version':3};start=time.time()
    with trace_request(tmp_path,b):
        with stage('scanner.synthetic_wait'):
            count('test_items',7)
            deadline=time.monotonic()+6
            while time.monotonic()<deadline:
                r=traces(tmp_path,b,start)
                if r and r[0]['active_stages']:break
                time.sleep(.1)
            assert r[0]['active_stages'][0]['stage']=='scanner.synthetic_wait'
            assert r[0]['status']=='running' and r[0]['counts']['test_items']==7
    r=traces(tmp_path,b,start)[0]
    assert r['status']=='completed' and not r['active_stages'] and r['stages']['scanner.synthetic_wait']['seconds']>=1
    assert traces(tmp_path,{'expected_version':4},start)==[]

def test_real_planning_timing(local):
    s,root,p,remote,state=local;change(root,'diagnostic witness\n');p=unlock(s,p);b=payload(s,p)
    before=git(remote,'rev-parse','HEAD');start=time.time()
    plan=intent(s,p,b)
    body=dict(kind='publish_revision',project_id=p['id'],**b)
    rows=traces(s.state_root,body,start);assert len(rows)==1,rows
    r=rows[0];assert r['status']=='completed' and r['counts']['outgoing_commits']>=1
    for name in ('api.publication_plan','planner.repository_admission','planner.gitea_identity_and_policy','git.ls-remote','git.outgoing_rev_list','planner.persist_plan'):
        assert r['stages'][name]['calls']>=1,name
    assert plan['evidence']['content_inspection']=='not_performed_by_revision_control' and git(remote,'rev-parse','HEAD')==before
    assert not any(k.startswith('scanner.') for k in r['stages'])
    assert 'diagnostic witness' not in json.dumps(r) and 'secret' not in json.dumps(r)

def test_runner_retains_gateway_failure_and_backend_evidence(tmp_path,monkeypatch,capsys):
    import tools.revision_main02b_live_acceptance as runner
    monkeypatch.setattr(runner,'ROOT',tmp_path)
    monkeypatch.setattr(runner,'verify_checkout',lambda root:None)
    monkeypatch.setattr(runner,'verify_runtime',lambda *args:{'pid':123})
    body={'kind':'publish_revision','project_id':'a'*32,'expected_version':3,'remote':'local-gitea'}
    class Endpoint:
        def login(self):return 'test-session-secret'
        def revoke(self,cookie):pass
        def req(self,path,**kwargs):
            with trace_request(tmp_path/'runtime/revision-service',kwargs['body']):
                with stage('scanner.total'):count('commits_checked',1)
            return 502,{'X-MC-Revision-Gateway':'v1;phase=backend_response_headers;reason=timeout;elapsed_ms=60010;timeout_s=60','Set-Cookie':'secret-token'},b'{"ok":false,"error":"MC_BACKEND_UNAVAILABLE"}'
    monkeypatch.setattr(runner,'DevelopmentEndpoint',Endpoint)
    def exercise(call,*args,**kwargs):return call('POST',runner.API+'/intents',body)
    monkeypatch.setattr(runner,'exercise',exercise)
    assert runner.main(['--confirm-lock-cycle'],remote='local-gitea',tranche='TEST')==2
    r=json.loads(capsys.readouterr().out);diag=r['planning_diagnostics'][0]
    assert r['error']=='MC_BACKEND_UNAVAILABLE (HTTP 502)'
    assert diag['gateway_failure'].endswith('timeout_s=60') and diag['backend_traces'][0]['counts']['commits_checked']==1
    assert 'secret' not in json.dumps(r)
