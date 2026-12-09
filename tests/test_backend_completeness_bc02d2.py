"""BC02D2 native execution and negative contract acceptance, no Docker."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d2 as d
from tools.backend_completeness_bc02d2_driver import Driver, native, inventory
R=b.Registry()

@pytest.mark.parametrize('eid',sorted(d.NEW))
def test_native_execution_scenario(eid):
    e=R.endpoints[eid];case=R.cases[eid];result=Driver().run_case(e,case,'live')
    assert bc.evaluate(e,case,result,'live')
    assert bc.retained_evidence(result,b.ROOT)

def test_claim_committed_before_dispatch_and_unknown_never_replayed(tmp_path,monkeypatch):
    from main_computer.conductor import ConductorService
    eng=d.Engine(tmp_path/'execution');job=eng.submit('alice','intent',{'test':'claim'});id=job['job_id'];called=[]
    def crash(self,**kwargs):
        called.append(1)
        with d.closing(eng.connect()) as c:assert c.execute('SELECT claimed FROM jobs WHERE id=?',(id,)).fetchone()[0]==1
        raise RuntimeError('simulated dispatch loss before native start')
    monkeypatch.setattr(ConductorService,'run_due',crash)
    now=datetime.now(timezone.utc)+timedelta(minutes=1)
    with pytest.raises(RuntimeError):eng.tick(now)
    restarted=d.Engine(tmp_path/'execution');assert restarted.tick(now)==[]
    state=restarted.get('alice',id);assert state['state']=='reconciling' and state['version']>job['version']
    with pytest.raises(b.Problem) as err:restarted.recover('alice',id,state['version'])
    assert err.value.status==409 and len(called)==1 and native(tmp_path,id)['effects']==[]

def test_changed_script_never_executes(tmp_path):
    eng=d.Engine(tmp_path/'execution');j=eng.submit('alice','intent',{'test':'pin'});id=j['job_id'];p=eng.root/id/'fixture.py';p.write_bytes(b'print("changed")')
    with pytest.raises(b.Problem) as err:eng.tick(datetime.now(timezone.utc)+timedelta(minutes=1))
    assert err.value.status==409 and native(tmp_path,id)['effects']==[]

def test_changed_artifact_does_not_rewrite_receipt(tmp_path):
    eng=d.Engine(tmp_path/'execution');j=eng.submit('alice','intent',{'test':'receipt'});id=j['job_id'];eng.tick(datetime.now(timezone.utc)+timedelta(minutes=1));rec=eng.get('alice',id,'receipt');(eng.root/id/'output.bin').write_bytes(b'changed')
    with pytest.raises(b.Problem) as err:eng.get('alice',id,'receipt')
    assert err.value.status==409
    with d.closing(eng.connect()) as c:assert json.loads(c.execute('SELECT receipt FROM jobs WHERE id=?',(id,)).fetchone()[0])==rec

def test_unimplemented_controls_remain_unavailable(tmp_path):
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);before=inventory(tmp_path)
        for eid in ['E03','E04','E05','E06','E07','E08','E09','E10','E11','E15','S03','S04','S05','S22']:
            x=c.invoke(eid,principal='internal' if R.endpoints[eid]['internal'] else 'alice')
            assert x['status'] in {403,501},(eid,x)
        assert before==inventory(tmp_path)

def test_catalog_all_contracts_and_no_production_admission():
    rows=d.catalog_rows(R);assert len(rows)==192
    assert sum(x['native_binding'] is not None for x in rows)==14+len(d.NEW)
    assert all(x['production_status']=='NOT_MOUNTED' and x['admission_status']=='NOT_ADMITTED' for x in rows)
    assert all(x['acceptance_status'] in {'BLOCKED','DEFERRED_CONDITIONAL'} for x in rows)
