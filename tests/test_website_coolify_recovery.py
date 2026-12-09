"""Explicit recovery of the existing failed static gate; no live host calls."""
import base64
import json
from types import SimpleNamespace
import pytest
from tools import web_studio_ws09d2a as h
from tools import website_coolify_acceptance as cli

TAG='8d2c29342dd9494b';RID='ywzk41cmlefyaouy6uu7doxr'
TARGET={'site':'ws09d2-'+TAG,'domain':'https://ws09d2-'+TAG+'.8.8.8.8.sslip.io/','server_ip':'8.8.8.8'}

@pytest.fixture
def recovery(tmp_path,monkeypatch):
    spec,release=h.static_spec(TARGET)
    data={'run_id':TAG,'profile':'static','target':TARGET,'placement':{'environment_name':h.WEBSITE_ENVIRONMENT,'environment_id':23},'create_intent':True,'start_intent':True,'initial_release':release,'resource':RID,'status':'FAIL','stage':'reconcile-static-release','error':'HTTPS_RELEASE_VERIFICATION_TIMEOUT','gates':{'static':{'status':'FAIL'}},'checks':{}}
    j=h.Journal(tmp_path/'report.json',data)
    item={'uuid':RID,'name':TARGET['site'],'description':'WS09D2A API disposable '+TARGET['site'],'environment_id':23,'docker_compose_raw':base64.b64encode(json.dumps(spec).encode()).decode()}
    snapshot={'resource':RID,'status':'exited','components':[{'name':'web','status':'exited'}]}
    calls=[];control={'fail_start':False,'fail_observe':False}
    def request(c,method,path,*a,**kw):
        calls.append((method,path))
        if method=='GET':return item
        assert method=='POST' and path=='/services/'+RID+'/start'
        assert json.loads(j.path.read_text())['recovery_start_intent'] is True
        if control['fail_start']:raise h.Refused('START_UNCERTAIN')
        snapshot['status']=snapshot['components'][0]['status']='running'
        return {}
    def observe(*a,**kw):
        if control['fail_observe']:raise h.Refused('HTTPS_RELEASE_VERIFICATION_TIMEOUT')
        return {'https_verified':True}
    monkeypatch.setattr(h,'owned',lambda *a:RID)
    monkeypatch.setattr(h,'api_call',request)
    monkeypatch.setattr(h,'service_snapshot',lambda *a:snapshot)
    monkeypatch.setattr(h,'observe_release',observe)
    return SimpleNamespace(j=j,item=item,snapshot=snapshot,calls=calls,control=control)


def test_existing_resource_started_once_then_observed(recovery):
    r=recovery;h.recover_static(object(),r.j,30);h.recover_static(object(),r.j,30)
    assert [x for x in r.calls if x[0]!='GET']==[('POST','/services/'+RID+'/start')]
    assert r.j.data['status']=='PASS' and r.j.data['gates']['static']['status']=='PASS'
    assert r.j.data['recovery_start_acknowledged'] is True


def test_uncertain_start_never_replayed(recovery):
    r=recovery;r.control['fail_start']=True
    with pytest.raises(h.Refused,match='START_UNCERTAIN'):h.recover_static(object(),r.j,30)
    assert r.j.data['recovery_start_intent'] and not r.j.data.get('recovery_start_acknowledged')
    r.control['fail_observe']=True
    with pytest.raises(h.Refused,match='RECOVERY_STOPPED_REQUIRES_NEW_FAILED_ACTIVITY_ID'):h.recover_static(object(),r.j,30)
    assert len([x for x in r.calls if x[0]!='GET'])==1


def test_running_resource_observe_only(recovery):
    r=recovery;r.snapshot['status']=r.snapshot['components'][0]['status']='running'
    h.recover_static(object(),r.j,30)
    assert all(x[0]=='GET' for x in r.calls)


@pytest.mark.parametrize('key,value',[('profile','cms'),('deleted',True),('gates',{'static':{},'runtime':{}})])
def test_refuses_foreign_or_retired_run(recovery,key,value):
    r=recovery;r.j.set(**{key:value})
    with pytest.raises(h.Refused):h.recover_static(object(),r.j,30)
    assert not r.calls


def test_refuses_changed_compose(recovery):
    r=recovery;r.item['docker_compose_raw']='{"services":{"web":{"image":"other"}}}'
    with pytest.raises(h.Refused,match='STATIC_COMPOSE_CHANGED'):h.recover_static(object(),r.j,30)
    assert all(x[0]=='GET' for x in r.calls)


def test_cli_admission(monkeypatch):
    calls=[];monkeypatch.setattr(h,'main',lambda args:calls.append(args) or 0)
    with pytest.raises(SystemExit):cli.main(['retry-start','--run-id',TAG])
    assert not calls
    assert cli.main(['retry-start','--run-id',TAG,'--confirm'])==0
    assert calls==[['retry-start','--run-id',TAG,'--admit-disposable','--timeout','360']]


def test_interrupted_poll_can_recover_after_operator_confirmation(recovery):
    r=recovery;r.j.set(error='KeyboardInterrupt')
    h.recover_static(object(),r.j,30)
    assert r.j.data['status']=='PASS'


def test_actual_interrupted_incomplete_journal(recovery):
    r=recovery
    r.j.set(status='INCOMPLETE',error=None,gates={},checks={'controller-resource-identity':'PASS'},last_operator_error='STATIC_RECOVERY_NOT_ADMITTED')
    h.recover_static(object(),r.j,30)
    assert r.j.data['status']=='PASS' and r.j.data['last_operator_error'] is None
    assert [x for x in r.calls if x[0]!='GET']==[('POST','/services/'+RID+'/start')]


@pytest.mark.parametrize('overrides',[{'checks':{}},{'stage':'coolify-api-start'},{'error':'OTHER_FAILURE'},{'start_intent':False},{'create_intent':False}])
def test_interrupted_recovery_requires_exact_admission(recovery,overrides):
    r=recovery
    r.j.set(status='INCOMPLETE',error=None,gates={},checks={'controller-resource-identity':'PASS'})
    r.j.set(**overrides)
    with pytest.raises(h.Refused,match='STATIC_RECOVERY_NOT_ADMITTED'):h.recover_static(object(),r.j,30)
    assert not r.calls


def test_actual_second_recovery_after_capacity_restored(recovery):
    r=recovery
    r.j.set(status='INCOMPLETE',error=None,checks={'controller-resource-identity':'PASS'},recovery_start_intent=True,recovery_start_acknowledged=True,gates={})
    with pytest.raises(h.Refused,match='RECOVERY_STOPPED_REQUIRES_NEW_FAILED_ACTIVITY_ID'):
        h.recover_static(object(),r.j,30)
    assert all(m=='GET' for m,p in r.calls)
    r.control['fail_observe']=True
    with pytest.raises(h.Refused,match='HTTPS_RELEASE_VERIFICATION_TIMEOUT'):
        h.recover_static(object(),r.j,30,failed_activity_id=550)
    assert r.j.data['recovery_failed_activity_id']==550
    assert r.j.data['recovery_start_acknowledged'] is True
    r.snapshot['status']=r.snapshot['components'][0]['status']='exited'
    with pytest.raises(h.Refused,match='FAILED_ACTIVITY_ALREADY_CONSUMED'):
        h.recover_static(object(),r.j,30,failed_activity_id=550)
    assert len([x for x in r.calls if x[0]=='POST'])==1
    r.control['fail_observe']=False
    h.recover_static(object(),r.j,30,failed_activity_id=551)
    assert len([x for x in r.calls if x[0]=='POST'])==2
    assert r.j.data['status']=='PASS'


def test_operator_activity_cannot_override_uncertain_start(recovery):
    r=recovery;r.j.set(recovery_start_intent=True,recovery_start_acknowledged=False)
    with pytest.raises(h.Refused,match='FAILED_ACTIVITY_RETRY_NOT_ADMITTED'):
        h.recover_static(object(),r.j,30,failed_activity_id=550)
    assert all(m=='GET' for m,p in r.calls)


def test_cli_failed_activity_forwarded(monkeypatch):
    calls=[];monkeypatch.setattr(h,'main',lambda args:calls.append(args) or 0)
    assert cli.main(['retry-start','--run-id',TAG,'--confirm','--failed-activity-id','550'])==0
    assert calls[0][-2:]==['--failed-activity-id','550']


def test_quiet_console_retains_full_trace(tmp_path,capsys,monkeypatch):
    clock=[0];monkeypatch.setattr(h.time,'monotonic',lambda:clock[0])
    j=h.Journal(tmp_path/'report.json',{'stage':'reconcile-static-release'})
    t=h.Trace(j)
    for i in range(21):
        clock[0]=i
        t.emit('api-request',method='GET',endpoint='/services/'+RID)
        t.emit('service-state',status='exited',components=[{'name':'web','status':'exited'}])
        t.emit('https-failure',code='TLS_CERTIFICATE_UNVERIFIED')
        t.emit('runtime-pending',code='TLS_CERTIFICATE_UNVERIFIED')
    out=capsys.readouterr().out
    assert out.count('WEBSITE STATE')==2 and out.count('WEBSITE PROBLEM')==1 and 'api-request' not in out
    assert len(t.path.read_text().splitlines())==84


def test_static_sustained_exit_fails_before_https(tmp_path,monkeypatch):
    clock=[0];monkeypatch.setattr(h.time,'monotonic',lambda:clock[0]);monkeypatch.setattr(h.time,'sleep',lambda n:clock.__setitem__(0,clock[0]+n))
    j=h.Journal(tmp_path/'report.json',{'resource':RID,'target':TARGET})
    monkeypatch.setattr(h,'owned',lambda *a:RID)
    def state(*a):return {'status':'starting:unhealthy' if clock[0]==0 else 'exited','components':[{'name':'web','status':'exited'}]}
    monkeypatch.setattr(h,'service_snapshot',state);monkeypatch.setattr(h,'collect_logs',lambda *a,**k:[])
    calls=[]
    with pytest.raises(h.Refused,match='STATIC_STARTUP_NOT_RUNNING'):
        h.observe_release(object(),j,{'profile':'static'},360,verifier=lambda *a:calls.append(clock[0]))
    assert calls==[0] and clock[0]==12
