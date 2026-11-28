"""Host proof generation and fail-closed accounting; mock verdicts only for gates."""
from pathlib import Path
import pytest
from tools.python3_to_bend2.proof_seh_systematic import inventory, systematic_result
from tools.python3_to_bend2.proof_gate import bundle_content
from tools.python3_to_bend2.proof_stateful import SOURCE_FILES, SOURCE_SHA

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module')
def campaign():
    work,prov=inventory(ROOT)
    cases={}
    for name,source,expectation in work:
        _,_,laws,files=bundle_content(source)
        assert files['PROOF.bend'].count('\nlaw ')==len(laws)
        assert all(l['nonvacuity_observed'] for l in laws)
        assert any(l['counterexamples'] for l in laws)==(expectation=='false')
        cases[name]={'name':name,'laws':laws,'status':'VERIFIED_SUBSET' if expectation=='valid' else 'VERIFIED_REJECTION',
            'kernel':'KERNEL_VERIFIED' if expectation=='valid' else 'PROOF_REJECTED','native_execution':'VERIFIED' if expectation=='valid' else 'NOT_RUN',
            'checker':{'exit':1,'stdout':'','stderr':f"SOME PROOFS FAIL\nError:\n- expected : False{{}}\n- observed : True{{}}\nLocation: pyproof_{laws[0]['name']}\n"} if expectation=='false' else {'exit':0,'stdout':'ALL PROOFS CHECK\n','stderr':''}}
    return work,prov,cases


def test_full_condition_census_and_mutation_inventory(campaign):
    work,p,_=campaign
    assert p['conditional_sites']==p['linked_conditional_sites']==86
    assert all(not row['missing'] for row in p['source_census'])
    assert p['mutation_counts']['COUNTEREXAMPLE_FOUND']>=500
    assert p['mutation_counts']['UNSUPPORTED_PROJECTION']>0
    assert len({(r['module'],r['mutated_module_ast_sha256']) for r in p['mutations']})==len(p['mutations'])
    assert p['new_laws']>=800
    assert p['baseline']['baseline']['python_source_sha256']==dict(zip(SOURCE_FILES,SOURCE_SHA))
    assert p['universal_concurrency']=='NOT_PROVED'
    updates=[r for r in p['decision_and_update_evidence'] if r['scope']=='FINITE_NONNEGATIVE_UPDATE_RELATION']
    assert len(updates)==9
    assert p['serial_budget_evidence']['laws']==216
    assert any(r['operator']=='delete_update' and r['status']=='COUNTEREXAMPLE_FOUND' for r in p['mutations'])
    assert any(r['operator']=='remove_context_manager' and r['status']=='UNSUPPORTED_PROJECTION' for r in p['mutations'])


def test_gate_needs_real_verdict_and_explicit_counterexample(campaign):
    w,p,c=campaign
    out=systematic_result(w,p,c,True)
    assert out['gate']=='VERIFIED_PROJECTED_SUBSET'
    assert out['kernel_rejected']==p['mutation_counts']['COUNTEREXAMPLE_FOUND']
    assert out['unsupported']>0 and out['whole_service_proof']=='NOT_ESTABLISHED'
    assert out['arbitrary_bug_detection']=='NOT_ESTABLISHED'
    assert systematic_result(w,p,c,False)['gate']=='NOT_VERIFIED'
    name=next(n for n in c if n.startswith('seh_sys_mut_'))
    broken=dict(c);broken[name]=dict(c[name],kernel='NOT_RUN',status='SOURCE_REJECTED')
    failed=systematic_result(w,p,broken,True)
    assert failed['gate']=='NOT_VERIFIED' and failed['kernel_rejected']==out['kernel_rejected']-1
    broken[name]=dict(c[name],checker={'exit':1,'stderr':'SOME PROOFS FAIL\n- expected : Nat\n- observed : Bool\n'})
    assert systematic_result(w,p,broken,True)['gate']=='NOT_VERIFIED'
    broken[name]=dict(c[name],laws=[])
    assert systematic_result(w,p,broken,True)['gate']=='NOT_VERIFIED'
