"""Native isolated bindings, not production admission or mock effects."""
import pytest
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as c
from tools import backend_completeness_bc02d as d
from tools import backend_completeness_bc02d_driver as driver
R=b.Registry()

@pytest.mark.parametrize('eid',sorted(driver.SUPPORTED-d.GAME))
def test_native_scenario(eid):
    result=driver.Driver().run_case(R.endpoints[eid],R.cases[eid],'live')
    assert c.evaluate(R.endpoints[eid],R.cases[eid],result,'live')
    assert c.retained_evidence(result,b.ROOT)

def test_complete_catalog_never_claims_admission():
    rows=d.catalog(R)
    assert len(rows)==192 and {x['endpoint_id'] for x in rows}==set(R.endpoints)
    assert sum(x['status']=='BOUND_UNVERIFIED' for x in rows)==14
    assert sum(x['status']=='DEFERRED_CONDITIONAL' for x in rows)==4
    assert all(x['production_status']=='NOT_MOUNTED' and x['admission_status']=='NOT_ADMITTED' for x in rows)
    assert all(x['next_requirement'] and x['acceptance_scenario'] for x in rows)
    assert all(x['native_binding']['source_sha256'] for x in rows if x['native_binding'])

def test_unbound_no_mock_fallback():
    with d.disposable(R) as (a,s,u):
        client=b.Client(s,u);before=a.observe()
        x=client.invoke('E01')
        assert x['status']==501 and x['problem']['code']=='CAPABILITY_NOT_IMPLEMENTED'
        assert a.observe()==before
        assert client.invoke('E114',{'scope':'backend'})['status']==200
    assert driver.Driver().run_case(R.endpoints['E114'],R.cases['E114'],'live')['driver_status']=='BLOCKED'

def test_artifact_modified_after_grant_rejected():
    with d.disposable(R) as (a,s,u):
        sc=driver.Scenario(a,s,u);r,f=sc.artifact('v1',b'abc');f.write_bytes(b'xyz')
        x=sc.call('E30',{'source':r,'version':'v1'})
        assert x['status']==409

def test_upload_replay_conflicting_digest_denied():
    with d.disposable(R) as (a,s,u):
        sc=driver.Scenario(a,s,u);r=sc.stage();path=sc.path('S09',upload_id=r['id'])
        assert sc.call('S09',path=path,binary=b'abc',key='same')['status']==200
        before=a.observe()
        assert sc.call('S09',path=path,binary=b'xyz',key='same')['status']==409
        assert before==a.observe()

def test_synthetic_internal_principal_cannot_use_incumbent():
    with d.disposable(R) as (a,s,u):
        client=b.Client(s,u,'internal');before=a.observe()
        eid=next(e['id'] for e in R.endpoints.values() if e['internal'])
        assert client.invoke(eid)['status']==403
        assert a.observe()==before

def test_incumbent_explicit_injection_required():
    with pytest.raises(ValueError): b.ContractSurface('incumbent')
    assert driver.Driver().run_case(R.endpoints['E30'],R.cases['E30'],'mock')['driver_status']=='BLOCKED'
