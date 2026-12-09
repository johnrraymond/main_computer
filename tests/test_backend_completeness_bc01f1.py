import json, subprocess, sys
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_bc01d as d


def test_client_failure_preserves_fixed_evidence_not_secret(monkeypatch):
    real = subprocess.run
    def run(args, **kwargs):
        return real([sys.executable,'-c',"raise AssertionError('LG_INTERRUPT_MISSING')"],**kwargs)
    monkeypatch.setattr(bc.subprocess,'run',run)
    details={}
    with pytest.raises(bc.Failed,match='^docker run exit 1$'):
        bc.docker(['run','-i','python','-c','private-fixture-code'],failure_details=details)
    assert details['exception_types']==['AssertionError']
    assert details['fixture_line_numbers']==[1]
    assert details['assertion_codes']==['LG_INTERRUPT_MISSING']
    assert 'private' not in json.dumps(details)


def test_fixed_signals_and_no_raw_paths_or_messages():
    r=bc.probe_failure_details('token=MY_SECRET','Traceback (most recent call last):\n  File "<string>", line 17, in <module>\n  File "/secret/path.py", line 42, in fn\nsqlite3.OperationalError: unable to open database file MY_SECRET',1)
    assert r['exception_types']==['OperationalError']
    assert r['fixture_line_numbers']==[17]
    assert r['signals']==['SQLITE_OPEN_FAILURE']
    assert 'MY_SECRET' not in json.dumps(r) and '/secret' not in json.dumps(r)


def test_unknown_error_is_not_echoed():
    r=bc.probe_failure_details('', 'CustomSecretException: SECRET', 1)
    assert r['exception_types']==[] and r['output_present']
    assert 'Secret' not in json.dumps(r)


def test_probe_details_recorded_on_failed_check(monkeypatch):
    monkeypatch.setattr(d.Lab,'start',lambda self:setattr(self,'touched',True))
    monkeypatch.setattr(d.Lab,'cleanup',lambda self:[])
    def docker(args,**kw):
        kw['failure_details'].update({'exit_code':1,'exception_types':['RayActorError']})
        raise bc.Failed('docker run exit 1')
    monkeypatch.setattr(bc,'docker',docker)
    def fn(l,step):
        step('remote_task',lambda:None)
        step('named_actor',lambda:l.run('sha256:x',['-c','synthetic'],entry='python'))
    monkeypatch.setitem(d.FUNCTIONS,'ray',fn)
    r=d.execute('ray',False,20,4,lambda _:None)
    assert r['qualification_revision']=='BC01F2'
    assert r['checks']['named_actor']['probe_diagnostic']['exception_types']==['RayActorError']
    assert r['checks']['independent_actor']['status']=='NOT_RUN'
    assert r['checks']['cleanup']['status']=='PASS' and r['status']=='FAIL'


def test_previous_retry_diagnostics_not_attached_to_later_check(monkeypatch):
    monkeypatch.setattr(d.Lab,'start',lambda self:setattr(self,'touched',True))
    monkeypatch.setattr(d.Lab,'cleanup',lambda self:[])
    def fn(l,step):
        step('remote_task',lambda:setattr(l,'probe_failure',{'exit_code':1}))
        def fail(): raise AssertionError('private')
        step('named_actor',fail)
    monkeypatch.setitem(d.FUNCTIONS,'ray',fn)
    r=d.execute('ray',False,20,4,lambda _:None)
    assert 'probe_diagnostic' not in r['checks']['named_actor']
    assert r['checks']['named_actor']['reason']=='AssertionError'


def test_coverage_preserves_structured_diagnostics(tmp_path):
    folder=tmp_path/'runtime/reports/backend-discovery/BC01D/run'; folder.mkdir(parents=True)
    detail={'exit_code':1,'exception_types':['OperationalError']}
    obs={'status':'FAIL','checks':{'interrupt_persist':{'status':'FAIL','reason':'docker run exit 1','probe_diagnostic':detail}},'images':{},'scope':'local'}
    (folder/'report.json').write_text(json.dumps({'schema':'mc.backend-completeness.bc01d.v1','run_id':'run','mode':'qualify','candidates':{'langgraph':obs}}))
    r=d.coverage(tmp_path)
    row=next(x for x in r['candidates'] if x['id']=='langgraph')
    assert row['latest_observation']['probe_diagnostics']=={'interrupt_persist':detail}


def test_successful_client_clears_earlier_failure(monkeypatch):
    lab=d.Lab({'images':{}},False,20,4)
    lab.probe_failure={'exit_code':1}
    monkeypatch.setattr(bc,'docker',lambda *a,**k:'BC01D_PASS')
    assert lab.run('sha256:x',['-c','synthetic'],entry='python')=='BC01D_PASS'
    assert lab.probe_failure is None
