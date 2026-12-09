"""Isolated website deployment ladder; no remote calls or controller credentials."""
import base64
import hashlib
import json
from pathlib import Path
import ssl
from types import SimpleNamespace
import pytest
from tools import web_studio_ws09d2a as h
from tools import website_coolify_acceptance as cli

SITE='ws09d2-'+'a'*16
TARGET={'site':SITE,'domain':'https://'+SITE+'.8.8.8.8.sslip.io/','server_ip':'8.8.8.8'}
PLACE={'server_uuid':'server1234','project_uuid':'project1234','environment_uuid':'environment1234','environment_name':'website-harness','environment_id':23}
BASE=['push','--network','testnet','--controller','coolify-b','--admit-disposable','--confirm']

def test_nginx_first_gate_has_no_cms_or_host_mounts():
    spec,release=h.static_spec(TARGET)
    assert set(spec)=={'services'} and set(spec['services'])=={'web'}
    web=spec['services']['web'];assert web['image']=='nginx:alpine' and web['expose']==['80']
    assert not any(k in web for k in ('environment','volumes','ports','privileged','build'))
    assert len(web['command'][2])<512 and SITE in web['command'][2]
    payload=h.create_payload(PLACE,TARGET,spec,80)
    assert payload['urls']==[{'name':'web','url':TARGET['domain'].rstrip('/')+':80'}]
    assert json.loads(base64.b64decode(payload['docker_compose_raw']))==spec
    assert not payload['instant_deploy'] and not payload['force_domain_override']
    # Compare expected exact content, independently of the Compose construction.
    html=('<!doctype html><html><head><title>Website harness</title></head><body><h1>Website harness</h1><p>'+SITE+'</p></body></html>\n').encode()
    assert release['index_sha256']==hashlib.sha256(html).hexdigest()
    with pytest.raises(h.Refused):h.static_spec(TARGET|{'site':'hub-site'})


def test_verified_static_content_and_tls_failure(monkeypatch):
    _,r=h.static_spec(TARGET)
    body=('<!doctype html><html><head><title>Website harness</title></head><body><h1>Website harness</h1><p>'+SITE+'</p></body></html>\n').encode()
    monkeypatch.setattr(h,'public_request',lambda *a:(200,body))
    assert h.inspect_simple(TARGET,r)['https_verified']
    monkeypatch.setattr(h,'public_request',lambda *a:(200,b'wrong site'))
    with pytest.raises(h.Refused,match='PUBLIC_HOMEPAGE_MISMATCH'):h.inspect_simple(TARGET,r)
    def tls(*a):raise ssl.SSLCertVerificationError(1,'untrusted')
    monkeypatch.setattr(h,'public_request',tls)
    assert h.inspect_simple(TARGET,r) is None


@pytest.fixture
def ladder(tmp_path,monkeypatch):
    monkeypatch.setattr(h,'ROOT',tmp_path)
    monkeypatch.setattr(h,'target_for',lambda client,server,site,suffix:TARGET|{'site':site,'domain':'https://'+site+'.8.8.8.8.sslip.io/'})
    j=h.Journal(tmp_path/h.REPORTS/('a'*16)/'report.json',{'schema':'ws09d2a.api.v2','run_id':'a'*16,'controller':'coolify-b','network':'testnet','generation':'33','origin_digest':'digest','management_transport':'HTTPS','status':'INCOMPLETE','stage':'inventory','checks':{},'transport':'COOLIFY_API_ONLY','placement':PLACE,'target':TARGET})
    calls=[];fail=set()
    def run(c,j,t,profile):
        calls.append((profile,j.data['run_id']));j.set(resource='resource'+j.data['run_id'])
        assert j.data['placement']==PLACE
        if profile in fail:raise h.Refused('TEST_GATE_FAILED')
        j.set(status='PASS',stage=profile+'-running')
    monkeypatch.setattr(h,'simple_release',run)
    monkeypatch.setattr(h,'push_website',lambda c,j,t:run(c,j,t,'cms'))
    monkeypatch.setattr(h,'campaign',lambda c,j,t:run(c,j,t,'cms-lifecycle'))
    return j,calls,fail

@pytest.mark.parametrize('failed,expected',[('static',['static']),('runtime',['static','runtime']),('cms',['static','runtime','cms'])])
def test_failed_gate_stops_before_next_remote_mutation(ladder,failed,expected):
    j,calls,fail=ladder;fail.add(failed)
    with pytest.raises(h.Refused,match='TEST_GATE_FAILED'):h.staged_push(object(),j,30,{},None)
    assert [p for p,_ in calls]==expected
    assert j.data['gates'][failed]['status']=='FAIL'
    assert j.data['gates'][failed]['error']=='TEST_GATE_FAILED'
    assert all(j.data['gates'][p]['status']=='PASS' for p in expected[:-1])


def test_ordered_success_and_separate_journals(ladder):
    j,calls,_=ladder;h.staged_push(object(),j,30,{},None)
    assert [p for p,_ in calls]==['static','runtime','cms']
    assert len(set(r for _,r in calls))==3
    assert j.data['status']=='PASS' and j.data['stage']=='gates-complete'
    for profile,tag in calls:
        assert j.data['gates'][profile]['run_id']==tag
        assert (h.ROOT/h.REPORTS/tag/'report.json').exists()


def test_default_cli_uses_ladder_and_optional_static_only(monkeypatch):
    calls=[];monkeypatch.setattr(h,'main',lambda command:calls.append(command) or 0)
    assert cli.main(BASE)==0 and calls[-1][0]=='ladder'
    assert cli.main(BASE+['--static-only'])==0 and calls[-1][0]=='static'
    assert cli.main(BASE+['--exercise-lifecycle'])==0 and calls[-1][0]=='ladder-lifecycle'
    assert all('--dedicated-website-environment' in a for a in calls)


def test_static_gate_no_second_create_after_timeout(tmp_path,monkeypatch):
    j=h.Journal(tmp_path/'report.json',{'target':TARGET,'placement':PLACE,'run_id':'a'*16,'checks':{}})
    calls=[];c=SimpleNamespace(services=lambda:[])
    def request(client,method,path,body=None,**kw):
        calls.append((method,path));return {'uuid':'resource1234'} if path=='/services' else {}
    monkeypatch.setattr(h,'api_call',request);monkeypatch.setattr(h,'owned',lambda *a:'resource1234')
    def timeout(*a,**kw):raise h.Refused('HTTPS_RELEASE_VERIFICATION_TIMEOUT')
    monkeypatch.setattr(h,'observe_release',timeout)
    with pytest.raises(h.Refused,match='HTTPS_RELEASE_VERIFICATION_TIMEOUT'):h.simple_release(c,j,30,'static')
    assert calls==[('POST','/services'),('POST','/services/resource1234/start')]
    assert j.data['create_intent'] and j.data['start_intent']
    assert j.data['profile']=='static' and j.data['resource']=='resource1234'


def test_static_poll_requires_running_web_and_verified_body(tmp_path,monkeypatch):
    _,release=h.static_spec(TARGET)
    j=h.Journal(tmp_path/'report.json',{'target':TARGET,'placement':PLACE,'resource':'resource1234'})
    monkeypatch.setattr(h,'owned',lambda *a:'resource1234')
    state={'status':'exited','components':[{'name':'web','status':'exited'}]}
    monkeypatch.setattr(h,'service_snapshot',lambda *a:state)
    monkeypatch.setattr(h,'collect_logs',lambda *a,**kw:[])
    html=('<!doctype html><html><head><title>Website harness</title></head><body><h1>Website harness</h1><p>'+SITE+'</p></body></html>\n').encode()
    monkeypatch.setattr(h,'public_request',lambda *a:(200,html))
    with pytest.raises(h.Refused,match='HTTPS_RELEASE_VERIFICATION_TIMEOUT'):
        h.observe_release(object(),j,release,0,verifier=h.inspect_simple)
    state['status']='running';state['components'][0]['status']='running'
    assert h.observe_release(object(),j,release,0,verifier=h.inspect_simple)['https_verified']
