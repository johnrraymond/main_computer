"""Website-only logging and failed-run read-only observation, controlled controller."""
import json
import ssl
from types import SimpleNamespace
import pytest
from tools import web_studio_ws09d2a as h
from main_computer.website_coolify_harness import WebsiteCoolifyError

RID='resource1234';SITE='ws09d2-'+'a'*16;SECRET='never-record-this-password'

class Client:
    def __init__(self):self.calls=[];self.state='exited';self.last_evidence={}
    def services(self):return [{'uuid':RID,'name':SITE}]
    def request(self,method,path,**kwargs):
        self.calls.append((method,path));assert method=='GET'
        if path=='/services/'+RID:
            return {'uuid':RID,'name':SITE,'description':'WS09D2A API disposable '+SITE,'environment_id':23,'status':self.state,'applications':[{'name':'web','uuid':'web12345678','status':self.state,'exit_code':1,'environment':SECRET},{'name':'cms','uuid':'cms12345678','status':'running:healthy'}]}
        if path=='/servers/server1234/resources':return [{'uuid':RID}]
        if '/applications/web12345678/logs' in path or 'sub_service_name=web' in path:
            raise WebsiteCoolifyError('WEBSITE_COOLIFY_HTTP_400',{'http_status':400,'classification':'container-not-running','private':SECRET})
        if '/applications/cms12345678/logs' in path:
            return {'logs':'Traceback (most recent call last):\nRuntimeError: CMS_NOT_READY '+SECRET}
        raise AssertionError(path)

@pytest.fixture
def run(tmp_path):
    j=h.Journal(tmp_path/'report.json',{'resource':RID,'target':{'site':SITE},'placement':{'environment_id':23,'server_uuid':'server1234','project_uuid':'project1234','environment_uuid':'environment1234'},'stage':'reconcile-first-release'})
    token=h._TRACE.set(h.Trace(j))
    try:yield j,Client()
    finally:h._TRACE.reset(token)

def events(j):return [json.loads(line) for line in (j.path.parent/'observations.jsonl').read_text().splitlines()]

def test_timeout_reports_tls_and_both_components(run,monkeypatch,capsys):
    j,c=run
    def tls(*a):raise ssl.SSLCertVerificationError(1,SECRET)
    monkeypatch.setattr(h,'_public_request',tls)
    with pytest.raises(h.Refused,match='HTTPS_RELEASE_VERIFICATION_TIMEOUT'):
        h.observe_release(c,j,{'receipt_id':'a'*32},0)
    rows=events(j);assert any(r['event']=='reconcile-poll' for r in rows)
    assert any(r['event']=='https-failure' and r['code']=='TLS_CERTIFICATE_UNVERIFIED' for r in rows)
    assert j.data['last_runtime_problem']['code']=='TLS_CERTIFICATE_UNVERIFIED'
    assert j.data['last_service_state']['components'][0]['status']=='exited'
    assert j.data['last_service_state']['components'][1]['status']=='running:healthy'
    assert j.data['component_log_evidence'][0]['attempts'][0]['classification']=='container-not-running'
    assert 'cms_not_ready' in j.data['component_log_evidence'][1]['attempts'][0]['symptoms']
    assert all(m=='GET' for m,p in c.calls)
    assert SECRET not in capsys.readouterr().out+j.path.read_text()+json.dumps(rows)


def test_running_logs_captured_before_timeout(run,monkeypatch):
    j,c=run;c.state='running'
    monkeypatch.setattr(h,'_public_request',lambda *a:(502,b'proxy error'))
    clock=[0];monkeypatch.setattr(h.time,'monotonic',lambda:clock[0]);monkeypatch.setattr(h.time,'sleep',lambda seconds:clock.__setitem__(0,clock[0]+seconds))
    with pytest.raises(h.Refused,match='HTTPS_RELEASE_VERIFICATION_TIMEOUT'):
        h.observe_release(c,j,{'receipt_id':'a'*32},3)
    rows=events(j);i=next(i for i,r in enumerate(rows) if r['event']=='reconcile-timeout')
    assert any(r['event']=='log-result' and r['component']=='cms' for r in rows[:i])
    assert [r['attempt'] for r in rows if r['event']=='reconcile-poll']==[1,2]
    assert all(m=='GET' for m,p in c.calls)


def test_status_observation_uses_original_identity_and_no_mutation(run,monkeypatch):
    j,c=run;root=j.path.parent/'repo';tag='a'*16
    j.set(schema='ws09d2a.api.v2',run_id=tag,controller='coolify-b',network='testnet',generation='33',origin_digest=h.digest('https://controller.example'),status='FAIL',initial_release={'receipt_id':'a'*32},error='HTTPS_RELEASE_VERIFICATION_TIMEOUT')
    dest=root/h.REPORTS/tag/'report.json';dest.parent.mkdir(parents=True);dest.write_bytes(j.path.read_bytes())
    monkeypatch.setattr(h,'ROOT',root);monkeypatch.setattr(h,'registered_controller',lambda *a:('https://controller.example',SECRET,{},33,'testnet'))
    c.url='https://controller.example';monkeypatch.setattr(h,'Coolify',lambda *a,**kw:c)
    monkeypatch.setattr(h,'_public_request',lambda *a:(503,b'unavailable'))
    assert h.main(['status','--run-id',tag])==0
    report=json.loads(dest.read_text());assert report['status']=='FAIL' and report['last_observation']['runtime']=='UNVERIFIED'
    assert report['last_observation']['service']['resource']==RID and all(m=='GET' for m,p in c.calls)
    assert SECRET not in dest.read_text()


def test_foreign_ownership_refuses_before_https_or_logs(run,monkeypatch):
    j,c=run;j.data['placement']['environment_id']=24
    monkeypatch.setattr(h,'_public_request',lambda *a:pytest.fail('foreign public request'))
    with pytest.raises(h.Refused,match='RESOURCE_ENVIRONMENT_MISMATCH'):h.observe_release(c,j,{},0)
    assert not any('/logs' in p for m,p in c.calls)
