"""BC02B real loopback HTTP contract and stateful fixture tests, not live engines."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from urllib.request import Request
from urllib.error import HTTPError
import pytest
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02b_driver as driver
from tools import backend_completeness_bc02c as bc

R=b.Registry()

@pytest.mark.parametrize('eid',R.endpoints)
@pytest.mark.parametrize('mode',['mock','stub'])
def test_every_callable_route_positive_and_denials(eid,mode):
    e=R.endpoints[eid]
    with b.isolated_server(mode,R) as (s,u):
        exchanges,n,before,after=driver.protocol_case(s,u,e)
        assert n==0
        if mode=='stub': assert before==after and exchanges['valid']['status']==501
        else: assert exchanges['valid']['response']['mode']=='mock'

@pytest.mark.parametrize('eid',sorted(driver.SUPPORTED))
def test_full_mock_scenario_uses_observed_effects(eid):
    d=driver.Driver();result=d.run_case(R.endpoints[eid],R.cases[eid],'mock')
    assert bc.evaluate(R.endpoints[eid],R.cases[eid],result,'mock')
    assert bc.retained_evidence(result,b.ROOT)
    # Demonstrate that the actual scenario observation is still checked.
    changed=deepcopy(result);key=next(iter(changed['observations']));changed['observations'][key]['value']='wrong'
    with pytest.raises(bc.ContractError,match='ORACLE_MISMATCH'): bc.evaluate(R.endpoints[eid],R.cases[eid],changed,'mock')


def test_registry_exact_and_route_precedence():
    assert len(R.inventory())==192
    assert sum(e['internal'] for e in R.endpoints.values())==6
    assert sum(e['conditional_only'] for e in R.endpoints.values())==4
    assert {x['live_status'] for x in R.inventory()}=={'STUBBED_NOT_MOUNTED'}
    for e in R.endpoints.values(): assert R.resolve(e['method'],b.path_fixture(e))[0]['id']==e['id']
    for path in ('/api/backend/v1/sessions/../internal','/api/backend/v1/sessions/%2fetc','/api/backend/v1/sessions/unknown/path'):
        with pytest.raises(b.Problem) as exc: R.resolve('GET',path)
        assert exc.value.status==404


def test_live_mode_not_callable():
    with pytest.raises(ValueError): b.ContractSurface('live')
    d=driver.Driver()
    assert d.run_case(R.endpoints['E01'],R.cases['E01'],'live')=={'driver_status':'BLOCKED'}
    assert d.run_case(R.endpoints['E29'],R.cases['E29'],'mock')=={'driver_status':'BLOCKED'}


def test_concurrent_replay_and_conflicting_payload():
    with b.isolated_server('mock',R) as (s,u):
        def submit(_): return driver.data(b.Client(s,u).invoke('E01',key='same'))['job']
        with ThreadPoolExecutor(max_workers=4) as pool: jobs=list(pool.map(submit,range(8)))
        assert len({j['job_id'] for j in jobs})==1
        assert len({j['intention_id'] for j in jobs})==1
        assert len(s.store.list('alice','job'))==2 # one seeded plus one submitted
        c=b.Client(s,u);before=s.store.observation();spec=b.job_spec();spec['parameters']={'increment':2}
        conflict=c.invoke('E01',{'spec':spec},key='same');assert conflict['status']==409 and conflict['problem']['code']=='IDEMPOTENCY_CONFLICT'
        assert before==s.store.observation()
        outsider=b.Client(s,u,'bob').invoke('E13',{},driver.path(R,'E13',job_id=jobs[0]['job_id']))
        assert outsider['status']==404


def test_lifecycle_only_job_not_fabricated_completed():
    with b.isolated_server('mock',R) as (s,u):
        c=b.Client(s,u);x=c.invoke('E17');j=driver.data(x)['job'];assert x['response']['mock_coverage']=='lifecycle_only'
        assert driver.data(c.invoke('E13',{},driver.path(R,'E13',job_id=j['job_id'])))['job']==j
        assert j['state']=='queued' and j['receipt'] is None
        with pytest.raises(b.Problem) as exc:s.store.advance_job('alice',j['job_id'])
        assert exc.value.status==501


def test_shape_only_has_explicit_provenance_and_no_effect():
    with b.isolated_server('mock',R) as (s,u):
        c=b.Client(s,u);before=s.store.observation();x=c.invoke('E29')
        assert x['response']['mock_coverage']=='shape_only'
        after=s.store.observation();assert before['records']==after['records'] and before['receipts']==after['receipts'] and before['effects']==after['effects']


def test_origin_and_nonlocal_host_rejected():
    with b.isolated_server('mock',R) as (s,u):
        target=u+R.endpoints['E42']['path']+'?capability=fixture';token=s.token('alice');before=s.store.observation()
        for headers in ({'Origin':'https://example.invalid'},{'Host':'not-local.invalid'}):
            with pytest.raises(HTTPError) as exc: b.LOCAL_OPENER.open(Request(target,headers={'Authorization':'Bearer '+token,**headers}),timeout=5)
            assert exc.value.code==403
        assert before==s.store.observation()


def test_bounded_json_and_duplicate_keys_and_unknown_fields():
    with b.isolated_server('mock',R) as (s,u):
        target=u+R.endpoints['P09']['path'];token=s.token('alice');before=s.store.observation()
        for payload in (b'{"name":"a","name":"b"}',b'{"name":"a","unknown":1}',b'{"name":true}'):
            req=Request(target,data=payload,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','Idempotency-Key':'fixture'},method='POST')
            with pytest.raises(HTTPError) as exc: b.LOCAL_OPENER.open(req,timeout=5)
            assert exc.value.code==422
        assert before==s.store.observation()


def test_mock_token_not_accepted_by_another_fixture():
    with b.isolated_server('mock',R) as (s,u), b.isolated_server('mock',R) as (other,url):
        req=Request(url+R.endpoints['E42']['path']+'?capability=fixture',headers={'Authorization':'Bearer '+s.token('alice')})
        with pytest.raises(HTTPError) as exc: b.LOCAL_OPENER.open(req,timeout=5)
        assert exc.value.code==401


def test_terminal_job_receipt_immutable():
    with b.isolated_server('mock',R) as (s,u):
        c=b.Client(s,u);j=driver.data(c.invoke('E01'))['job'];s.store.advance_job('alice',j['job_id']);before=s.store.observation();s.store.advance_job('alice',j['job_id']);assert before==s.store.observation()
        current=driver.data(c.invoke('E13',{},driver.path(R,'E13',job_id=j['job_id'])))['job'];assert current['state']=='succeeded'
        assert c.invoke('E10',{'expected_version':current['version'],'reason':'fixture'},driver.path(R,'E10',job_id=j['job_id']))['status']==409
        assert before==s.store.observation()


def test_no_get_side_effects_and_no_unknown_job():
    with b.isolated_server('mock',R) as (s,u):
        c=b.Client(s,u);before=s.store.observation();assert c.invoke('E13',{},driver.path(R,'E13',job_id='absent'))['status']==404
        for _ in range(2): assert c.invoke('S01',{'limit':10})['status']==200
        assert before==s.store.observation()


def test_stub_driver_observes_zero_effects_and_receipts():
    d=driver.Driver();e=R.endpoints['S22'];result=d.run_case(e,R.cases[e['id']],'stub');assert bc.evaluate(e,R.cases[e['id']],result,'stub')
    assert result['protocol']['forbidden']['status']==403
