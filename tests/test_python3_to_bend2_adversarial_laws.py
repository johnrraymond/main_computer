from tools.python3_to_bend2 import proof_adversarial_lean as a
from tools.python3_to_bend2 import proof_effects_lean as e
import pytest

@pytest.fixture(scope='module')
def evaluation():
    return a.evaluate(a.ROOT,a.sources(a.ROOT))


def test_no_harness_errors_and_exact_obligation_inventory(evaluation):
    production,controls,errors=evaluation
    assert not errors
    assert {k:len(v) for k,v in production.items()}==a.EXPECTED_COUNTS
    assert len(controls)==33
    assert all(c['status']=='COUNTEREXAMPLE_OBSERVED' for c in controls.values())
    for c in controls.values():
        assert c['counterexamples']
        for row in c['counterexamples']:
            baseline=next(r for r in production[c['family']] if r['name']==row['name'])
            assert baseline['matches'] and baseline['expected']==row['expected']
            assert row['actual']!=row['expected']


def test_retry_is_bound_to_original_reservation_or_reported(evaluation):
    production,_,_=evaluation
    r=next(r for r in production['charge'] if r['name']=='reserved_foreign_hold_replay')
    assert r['expected'][0]==1
    assert r['actual'][1:]==r['expected'][1:] # no duplicate debit in this history
    assert r['matches'] and r['actual'][0]==1


def test_source_census_does_not_claim_closure():
    i=a.inventory(a.ROOT)
    assert a.R in i['files'] and a.H in i['files'] and a.K in i['files'] and a.A in i['files']
    assert i['unreviewed']>0 and i['semantic_closure']=='NOT_ESTABLISHED'
    assert any(r['name']=='spend_request_credit' and r['coverage']=='PARTIAL_WITNESSES' for r in i['functions'])


def test_source_only_preserves_all_results_and_never_certifies(tmp_path):
    r=a.run(a.ROOT,tmp_path/'evidence',source_only=True)
    assert r['source_integrity']=='PASS'
    assert r['prior_status']=='SOURCE_ONLY_PREPARED'
    assert not r['kernel_certified'] and 'witness_kernel' not in r
    assert r['whole_service_proof']=='NOT_ESTABLISHED'
    assert not r['observation_errors'] and not r['unresolved_mutants']
    assert r['status']==('IMPLEMENTATION_VIOLATIONS_DETECTED' if r['implementation_violations'] else 'SOURCE_ONLY_PREPARED')
    if r['implementation_violations']:
        assert 'theorem violation_' in (tmp_path/'evidence/AdversarialWitnesses.lean').read_text()


def test_cli_routes_to_certified_docker(monkeypatch):
    from tools.python3_to_bend2 import docker_toolchain as d
    seen=[]
    monkeypatch.setattr(d,'route_campaign',lambda module,argv:seen.append((module,argv)) or 7)
    assert a.main([])==7
    assert seen==[('proof_adversarial_lean',[])]
    assert d.selection(a.ROOT,'module',['proof_adversarial_lean'])==('proof_adversarial_lean',[])
