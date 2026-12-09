import json
from pathlib import Path
import pytest
from tools import backend_completeness_bc01e as e
from tools import backend_completeness as bc

def test_complete_approved_scope(tmp_path):
    r=e.build_catalog(tmp_path); s=r['summary']
    assert s['registered']==75 and s['executable']==64 and s['planned_only']==11 and s['weaknesses']==80
    assert s['composition_contracts']==7 and s['executable_compositions']==7
    assert not r['production_changes'] and not r['promotion_authorized'] and not r['weakness_closure_authorized']
    assert all(x['contract']['required_checks'] for x in r['candidates'])
    assert all(x['closure']=='NOT_AUTHORIZED' and x['description'] for x in r['weaknesses'])
    assert all(set(x['members'])<={y['id'] for y in r['candidates']} for x in r['compositions'])

def test_planned_contracts_are_not_runnable(tmp_path):
    r=e.build_catalog(tmp_path); p=e.choose(r)
    assert sum(x['decision']=='RUN' for x in p)==64
    assert sum(x['decision']=='PROBE_NOT_IMPLEMENTED' for x in p)==11
    assert e.choose(r,['supabase'])==[{'id':'supabase','decision':'PROBE_NOT_IMPLEMENTED'}]
    with pytest.raises(ValueError): e.choose(r,['unknown'])

def write_run(root,rid,status,checks):
    p=root/'runtime/reports/backend-discovery/BC01D'/rid/'report.json'; p.parent.mkdir(parents=True)
    p.write_text(json.dumps({'schema':'mc.backend-completeness.bc01d.v1','run_id':rid,'mode':'qualify','candidates':{'ray':{'status':status,'checks':{k:{'status':v} for k,v in checks.items()},'images':{},'scope':'test'}}}))

def test_history_never_overrides_latest_failure(tmp_path):
    good={k:'PASS' for k in e.existing_checks('ray')}
    write_run(tmp_path,'20261207T010000Z-a','PASS',good)
    write_run(tmp_path,'20261207T020000Z-b','FAIL',{**good,'named_actor':'FAIL'})
    r=e.build_catalog(tmp_path); ray=next(x for x in r['candidates'] if x['id']=='ray')
    assert ray['local_pass_observed'] and ray['catalog_state']=='LOCAL_FAIL'
    assert next(x for x in e.choose(r) if x['id']=='ray')['decision']=='RUN'

def test_current_pass_skip_and_explicit_retest(tmp_path):
    write_run(tmp_path,'20261207T010000Z-a','PASS',{k:'PASS' for k in e.existing_checks('ray')})
    r=e.build_catalog(tmp_path)
    assert next(x for x in e.choose(r) if x['id']=='ray')['decision']=='RETAIN_CURRENT_PASS'
    assert e.choose(r,['ray'])==[{'id':'ray','decision':'RUN'}]
    assert next(x for x in e.choose(r,all_cases=True) if x['id']=='ray')['decision']=='RUN'

def test_partial_pass_is_not_complete(tmp_path):
    write_run(tmp_path,'20261207T010000Z-a','PASS',{'remote_task':'PASS','cleanup':'PASS'})
    r=e.build_catalog(tmp_path); assert next(x for x in r['candidates'] if x['id']=='ray')['catalog_state']=='LOCAL_PASS_PARTIAL_OR_OLDER_CONTRACT'

def test_composition_inventory(tmp_path):
    r=e.build_catalog(tmp_path); plan=e.choose(r,compositions=True)
    assert len(plan)==7 and sum(x['decision']=='RUN' for x in plan)==7
    assert e.choose(r,['comp07'],compositions=True)[0]['decision']=='RUN'

def test_guard_low_host_free_never_calls_docker(monkeypatch):
    monkeypatch.setattr(e.d.Lab,'disk',lambda self: (_ for _ in ()).throw(bc.Blocked('HOST_DISK_RESERVE')))
    monkeypatch.setattr(bc,'docker',lambda *a,**kw:pytest.fail('unexpected docker call'))
    with pytest.raises(bc.Blocked,match='HOST_DISK_RESERVE'): e.guard_c('nats',True,20,4)

def test_guard_block_is_not_false_pass(tmp_path,monkeypatch):
    monkeypatch.setattr(e,'guard_c',lambda *a: (_ for _ in ()).throw(bc.Blocked('DOCKER_DISK_RESERVE')))
    monkeypatch.setattr(e.c,'run_candidate',lambda *a: pytest.fail('unsafe run'))
    obs=e.run_one(tmp_path,'redis',False,20,4)
    assert obs['stop'] and obs['status']=='BLOCKED'
    assert json.loads((tmp_path/obs['report']).read_text())['candidates']['redis']['checks']['cleanup']['status']=='NOT_RUN'

def test_sweep_dispatch_records_canonical_reports(tmp_path,monkeypatch):
    monkeypatch.setattr(e,'guard_c',lambda *a:None)
    def fake(name,pull,publish,extended):
        assert extended and not pull
        r={'candidate':name,'status':'PASS','checks':{k:{'status':'PASS'} for k in e.existing_checks(name)},'images':{},'scope':'unit fixture'}; publish(r); return r
    monkeypatch.setattr(e.c,'run_candidate',fake)
    obs=e.run_one(tmp_path,'nats',True,20,4)
    assert obs['status']=='PASS' and not obs['stop']
    r=e.build_catalog(tmp_path); assert next(x for x in r['candidates'] if x['id']=='nats')['catalog_state']=='LOCAL_PASS_CURRENT_CONTRACT'

def test_unimplemented_explicit_sweep_not_success(tmp_path,monkeypatch):
    monkeypatch.setattr(bc,'ROOT',tmp_path)
    monkeypatch.setattr(e,'run_one',lambda *a:pytest.fail('unexpected probe'))
    assert e.main(['sweep','--candidate','supabase'])==1
    p=next((tmp_path/'runtime/reports/backend-discovery/BC01E').glob('*/sweep.json'))
    r=json.loads(p.read_text()); assert r['status']=='INCOMPLETE' and r['not_implemented']==['supabase']
