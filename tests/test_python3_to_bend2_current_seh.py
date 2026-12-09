from pathlib import Path
import shutil
import pytest
from tools import seh_lifetime_certify as lifetime
from tools.python3_to_bend2 import proof_current_seh as current
from tools.python3_to_bend2.proof_stateful import linked_candidate
from tools.python3_to_bend2.proof_system import ProofError,parse,python_evidence,emit
from tools.python3_to_bend2.proof_stable_hub import inventory as stable

ROOT=Path(__file__).resolve().parents[1]


def test_current_policy_and_coverage():
    work,meta=current.inventory(ROOT)
    assert len(work)==78 and meta['coverage']['coverage_laws']==375
    assert meta['policy']['native_evidence_transferred'] is False
    assert len(parse(work[0][1]).laws)==21
    assert 'send_target_owner_refusal' in {x['name'] for x in meta['coverage']['decisions']}
    for _,source,expected in work:
        book=parse(source);_,laws=python_evidence(source,book)
        assert all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws) if expected=='valid' else any(l['counterexamples'] for l in laws)
        assert emit(book)
    assert all('#print axioms '+n in meta['allocator_source'] for n in lifetime.ALLOC_THEOREMS)


def test_current_systematic():
    work,meta=current.inventory(ROOT,True)
    s=meta['systematic']
    assert s['conditional_sites']==s['linked_conditional_sites']==91
    assert s['new_laws']==878 and s['mutation_counts']['COUNTEREXAMPLE_FOUND']==769
    assert len(work)==860
    for _,source,expected in work:
        book=parse(source);_,laws=python_evidence(source,book)
        assert all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws) if expected=='valid' else any(l['counterexamples'] for l in laws)


def test_pins_and_historical_separation(tmp_path):
    with pytest.raises(ProofError,match='source drift'):linked_candidate(ROOT)
    for rel in (*lifetime.REVIEWED,*current.SPEC_PINS):
        p=tmp_path/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,p)
    current.reviewed_policy(tmp_path)
    p=tmp_path/lifetime.RELAY;p.write_bytes(p.read_bytes().replace(b'_stream_sequence += 1',b'_stream_sequence += 0'))
    with pytest.raises(RuntimeError,match='source changed'):current.reviewed_policy(tmp_path)
    shutil.copyfile(ROOT/lifetime.RELAY,p)
    p=tmp_path/next(iter(current.SPEC_PINS));p.write_bytes(p.read_bytes()+b'\n')
    with pytest.raises(ProofError,match='specification drift'):current.reviewed_policy(tmp_path)


def test_stable_hub_inventory_still_linked():
    lean,negative,work,meta=stable(ROOT)
    assert len(meta['arithmetic_laws'])==12 and len(negative)==3 and len(work)==12
    for _,source,expected in work:
        _,laws=python_evidence(source,parse(source))
        assert all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws) if expected=='valid' else any(l['counterexamples'] for l in laws)
