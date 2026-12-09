"""Stable Hub law linkage regressions. No external network, FDB, or kernel required."""
from pathlib import Path
import ast
import shutil
import pytest
from tools.python3_to_bend2.proof_stable_hub import inventory, pinned_ast, SPEC, COVERAGE, SYSTEMATIC
from tools.python3_to_bend2.proof_gate import bundle_content
from tools.python3_to_bend2.proof_system import ProofError

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module')
def prepared():return inventory(ROOT)


def test_actual_source_arithmetic_is_linked_and_nonvacuous(prepared):
    lean,negative,work,meta=prepared
    assert len(meta['arithmetic_laws'])==12
    assert len(meta['arithmetic_projections'])==26
    assert all(r['admitted_samples']>0 and r['counterexample'] is None for r in meta['arithmetic_laws'])
    by_name={r['name']:r for r in meta['arithmetic_projections']}
    assert by_name['reserve_available']['projected_expression']=='a - m'
    assert by_name['org_sender_delta']['projected_expression']=='0 - m'
    assert by_name['org_recipient_delta']['projected_expression']=='m'
    assert by_name['direct_held']['projected_expression']=='h'
    assert by_name['held_available']['projected_expression']=='a'
    assert '#print axioms all_laws' in lean
    assert '(law_precondition :' in lean and '(h :' not in lean
    assert 'sorry' not in lean
    assert len(negative)==3 and all(m['counterexample'] is not None for _,_,m in negative)


def test_existing_proof_pipeline_accepts_all_positive_books(prepared):
    _,_,work,meta=prepared
    assert len(meta['decision_contracts'])==35
    assert len(meta['lifecycle_laws'])==5
    assert len(work)==12
    for name,source,expectation in work:
        book,samples,laws,files=bundle_content(source)
        assert files['PROOF.bend'] and files['execution.bend'] and samples
        if expectation=='valid':
            assert all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws),name
        else:
            assert any(l['counterexamples'] for l in laws),name


def test_lifecycle_laws_bind_actual_status_updates(prepared):
    meta=prepared[3]
    assert {r['written_status'] for r in meta['lifecycle_laws']}=={'released','charged','claimed','batched','settled'}
    assert all(r['observation'] and r['scope']=='SAME_COMMITTED_RECORD_READ_ON_RETRY' for r in meta['lifecycle_laws'])
    assert any(not r['reviewed_boolean_decision'] for r in meta['decision_and_update_census'])
    assert meta['production_promotion'] is False


def test_source_drift_is_refused_without_repinning(tmp_path,prepared):
    for rel in prepared[3]['input_sha256']:
        target=tmp_path/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,target)
    assert inventory(tmp_path)[3]['input_sha256']==prepared[3]['input_sha256']
    p=tmp_path/'main_computer/stable_hub_worker_sessions.py'
    s=p.read_text(encoding='utf-8');old='available_credit_wei=available - amount,'
    # Mutate only the first actual occurrence; both relevant methods are pinned.
    assert old in s;p.write_text(s.replace(old,'available_credit_wei=available + amount,',1),encoding='utf-8')
    with pytest.raises(ProofError,match='review required: source context drift'):
        inventory(tmp_path)


def test_fingerprint_is_independent_of_location_and_formatting():
    assert pinned_ast(ast.parse('def f(x):\n return x+1').body[0])==pinned_ast(ast.parse('\n\ndef f(x):\n    return x + 1\n').body[0])
    assert pinned_ast(ast.parse('def f(x):\n return x+1').body[0])!=pinned_ast(ast.parse('def f(x):\n return x-1').body[0])
