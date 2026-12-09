"""Native compiler/verification scenarios and scoped authority regressions."""
from copy import deepcopy
import pytest
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d6 as d
from tools.backend_completeness_bc02d6_driver import Driver,art,provision_app,inspect_record
from tools.backend_completeness_bc02d3_driver import data,inventory
R=b.Registry()

@pytest.mark.parametrize('eid',sorted(d.NEW))
def test_native_scenario(eid):
    result=Driver().run_case(R.endpoints[eid],R.cases[eid],'live')
    if result.get('driver_status')=='BLOCKED':pytest.skip(result['reason'])
    assert bc.evaluate(R.endpoints[eid],R.cases[eid],result,'live')
    assert bc.retained_evidence(result,b.ROOT)

def test_package_pin_and_replay_across_instances(tmp_path):
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u,timeout=120);x,req=provision_app(a,c);original=data(x)
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u,timeout=120);assert data(c.invoke('E98',req,key='author'))==original
        changed=deepcopy(d.package_spec());changed['files']['application.js']['sha256']='0'*64
        pin=art(c,changed);grant=a.provision('alice','compile-workspace',{'app_id':d.APP,'spec_sha256':pin['sha256']})
        bad={'spec':pin,'workspace':grant};before=inventory(tmp_path)
        assert c.invoke('E98',bad,key='author')['problem']['code']=='IDEMPOTENCY_CONFLICT'
        assert c.invoke('E98',bad,key='changed')['status']==409
        assert inventory(tmp_path)==before

def test_foreign_grant_and_evidence_scope(tmp_path):
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u,timeout=120);bob=b.Client(s,u,'bob');x=art(c,42);y=art(c,43);foreign=a.provision('bob','comparison-oracle',{'kind':'exact-integer'});before=inventory(tmp_path)
        assert c.invoke('E110',{'expected':x,'observed':y,'oracle':foreign})['status'] in (403,404,409)
        assert c.invoke('E109',{'target':x,'observations':[y],'scope':'production'})['status']==403
        assert bob.invoke('E109',{'target':x,'observations':[y],'scope':'isolated_disposable'})['status'] in (403,404,409)
        assert inventory(tmp_path)==before

def test_evidence_rejects_tampered_ref_and_replays(tmp_path):
    with d.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u,timeout=120);x=art(c,42);y=art(c,43);req={'target':x,'observations':[y],'scope':'isolated_disposable'};out=data(c.invoke('E109',req,key='capture'));assert data(c.invoke('E109',req,key='capture'))==out
        rec=inspect_record(c,out['evidence'],a.stores['alice'].db);assert rec['target']['sha256']==x['sha256'];assert rec['observations'][0]['sha256']==y['sha256']
        bad=deepcopy(req);bad['target']['sha256']='0'*64;before=inventory(tmp_path);assert c.invoke('E109',bad,key='tamper')['status']==409;assert inventory(tmp_path)==before

def test_materialization_refuses_occupied_workspace(tmp_path):
    root=tmp_path/'workspace';root.mkdir();marker=root/'retain';marker.write_bytes(b'untouched')
    with pytest.raises(b.Problem):
        with d.materialize(root,d.package_spec()):pytest.fail('occupied workspace admitted')
    assert marker.read_bytes()==b'untouched'

def test_catalog_preserves_deployment_boundary():
    rows=d.catalog_rows(R);assert len(rows)==192 and sum(bool(x['native_binding']) for x in rows)==57
    for row in rows:
        assert row['production_status']=='NOT_MOUNTED' and row['admission_status']=='NOT_ADMITTED'
        if row['endpoint_id'] in {'E101','E102','E103','E105','E106','E107','E111','E112','E113','E115','E116','E117','E118','E119','S24'}:assert not row['native_binding']
