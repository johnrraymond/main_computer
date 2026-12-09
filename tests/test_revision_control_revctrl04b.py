"""Development-only live acceptance: scope before functionality, fail closed."""
from __future__ import annotations
import json
import io
from pathlib import Path
from types import SimpleNamespace
from email.message import Message
import pytest
from tools import revision_control_live_acceptance as live
from main_computer import viewport_routes_revision_service as routes
from main_computer.hardened_ingress import admit, issue_assertion, AssertionVerifier, HEADER


class FakeEndpoint:
    def __init__(self, root, **overrides):
        self.identity={'ok':True,'schema':'revctrl.development-runtime.v1', 'source_root':str(root),'runtime_root':str(root),'pid':321,**overrides}
        self.events=[]
    def login(self):self.events.append(('login',));return 'fixture-session'
    def revoke(self,cookie):self.events.append(('revoke',cookie))
    def direct_denied(self,path):self.events.append(('direct',path));return True
    def req(self,path,*,method='GET',body=None,cookie=None):
        self.events.append((method,path,bool(cookie)))
        if not cookie:return 401,{},b'{}'
        if path==live.IDENTITY:return 200,{},json.dumps(self.identity).encode()
        if path.startswith('/applications/'):return 200,{},b'McelRevisionControlBootstrap'
        return 200,{},json.dumps({'ok':True,'namespace':live.API}).encode()


@pytest.fixture
def checkout(tmp_path,monkeypatch):
    root=tmp_path/'development';root.mkdir();(root/'main_computer').mkdir();monkeypatch.chdir(root);monkeypatch.setattr(live,'ROOT',root)
    return root


def read_report(root):return json.loads((root/'runtime/reports/revision-control/REVCTRL-04-live.json').read_text())


def test_development_only_success(checkout,monkeypatch):
    ep=FakeEndpoint(checkout);monkeypatch.setattr(live,'DevelopmentEndpoint',lambda:ep)
    # Inherited installer environment is irrelevant to the fixed origin.
    monkeypatch.setenv('MAIN_COMPUTER_INSTALLATION_MODE','debug');monkeypatch.setenv('MAIN_COMPUTER_PRIMARY_OWNER','debug')
    assert live.HOST=='dev.main-computer.localhost' and live.PORT==8875 and live.BACKEND==8765
    assert live.main([])==0
    report=read_report(checkout);assert report['scope']=='development-checkout' and report['status']=='PASS_PARTIAL' and report['checks']['development_root']=='PASS'
    assert ep.events[:2]==[('login',),('GET',live.IDENTITY,True)]
    assert ep.events[-1]==('revoke','fixture-session') and report['checks']['session_revocation']=='PASS'
    assert ('direct',live.IDENTITY) in ep.events and ('direct',live.API+'/version') in ep.events
    assert report['checks']['scheduler_editor_group']=='NOT_REQUESTED' and report['checks']['live_gitea_publication']=='NOT_REQUESTED'


@pytest.mark.parametrize('field',['source_root','runtime_root'])
def test_foreign_root_stops_before_functional_probes(checkout,monkeypatch,field):
    foreign=checkout.parent/'.main-computer-tools/installs/managed-debug'
    ep=FakeEndpoint(checkout,**{field:str(foreign)});monkeypatch.setattr(live,'DevelopmentEndpoint',lambda:ep)
    assert live.main([])==2
    report=read_report(checkout);error=json.loads(report['error']);assert error['code']=='SOURCE_ROOT_MISMATCH' and error['field']==field
    assert error['expected']==str(checkout) and error['observed']==str(foreign)
    assert ep.events==[('login',),('GET',live.IDENTITY,True),('revoke','fixture-session')]
    assert not foreign.exists()


def test_installer_mode_argument_rejected(checkout,monkeypatch):
    monkeypatch.setattr(live,'DevelopmentEndpoint',lambda:pytest.fail('network selected'))
    with pytest.raises(SystemExit) as e:live.main(['--mode','debug'])
    assert e.value.code==2


def test_managed_checkout_refused_without_report_write(checkout,monkeypatch):
    (checkout/'main-computer-install.json').write_text('{}')
    monkeypatch.setattr(live,'DevelopmentEndpoint',lambda:pytest.fail('network selected'))
    assert live.main([])==2 and not (checkout/'runtime').exists()


def test_process_change_refused_before_fixture_write(checkout,monkeypatch):
    ep=FakeEndpoint(checkout);monkeypatch.setattr(live,'DevelopmentEndpoint',lambda:ep)
    def fake_fixture(ep,call,args,report):
        ep.identity['pid']=322
        call('POST',live.API+'/projects',{})
    original=ep.req
    def req(path,**kw):
        if path==live.API+'/group-scheduler':
            ep.events.append(('scheduler',));return 200,{},b'{"ok":true,"configured":true,"status":{"state":"running","pid":321}}'
        return original(path,**kw)
    monkeypatch.setattr(ep,'req',req);monkeypatch.setattr(live,'fixture',fake_fixture)
    assert live.main(['--fixture-root',str(checkout.parent/'fixture'),'--confirm-fixture-writes'])==2
    assert json.loads(read_report(checkout)['error'])['code']=='DEVELOPMENT_PROCESS_CHANGED'
    assert not any(event[0]=='POST' for event in ep.events)


def test_runtime_identity_signed_read_only_without_registry(checkout,monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','1')
    monkeypatch.setattr(routes,'scope_config',lambda server:pytest.fail('registry instantiated'))
    key=b'fixture-key-32-bytes-xxxxxxxxxxxx';verifier=AssertionVerifier(SimpleNamespace(key=key,sessions=SimpleNamespace(valid=lambda t:t=='valid')))
    server=SimpleNamespace(debug_root=checkout,mc_gateway_verifier=verifier)
    def invoke(method='GET',path=live.IDENTITY,signed=True):
        out=[];headers=Message();headers['Host']='dev.main-computer.localhost:8875';body=b'{}' if method=='POST' else b''
        if method=='POST':headers['Content-Length']=str(len(body))
        if signed:headers[HEADER]=issue_assertion(key,session='valid',method=method,path=path,body=body,host=headers['Host'])
        h=SimpleNamespace(server=server,path=path,headers=headers,rfile=io.BytesIO(body),_send_json=lambda payload,status=200:out.append((status,payload)))
        if admit(h,method):assert routes.handle_if_revision(h,method)
        return out[0]
    assert invoke(signed=False)[0]==401
    status,v=invoke();assert status==200 and v['runtime_root']==str(checkout) and v['source_root']==str(Path(routes.__file__).resolve().parents[1]) and v['pid']>0
    assert invoke('POST')[0]==405 and invoke(path=live.IDENTITY+'?root=other')[0]==400
    assert not (checkout/'runtime').exists()


def test_primary_auth_state_only(checkout,monkeypatch):
    state=checkout/'auth';state.mkdir();cert=state/'tls-cert-localhost.pem';cert.write_text('fixture');proof=checkout/'proof.json';proof.write_text('{}')
    calls=[];monkeypatch.setattr(live,'base_state',lambda:state)
    monkeypatch.setattr(live,'proof_file_path',lambda root: calls.append(root) or proof)
    monkeypatch.setattr(live.ssl,'create_default_context',lambda **kw: calls.append(kw) or object())
    ep=live.DevelopmentEndpoint();assert ep.cert==cert and ep.proof==proof and calls==[state,{'cafile':str(cert)}]
