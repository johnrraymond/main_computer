from pathlib import Path
from types import SimpleNamespace
import subprocess
import pytest
from tools.python3_to_bend2 import proof_effects_lean as e


def test_current_source_and_actual_mutation_counterexamples():
    positive, controls, errors = e.evaluate(e.ROOT, e.read_sources(e.ROOT))
    assert not errors
    assert {k:len(v) for k,v in positive.items()} == {'routing':32,'writer':24,'hold':15,'atomic':3,'payout':6}
    assert all(r['matches'] for rows in positive.values() for r in rows)
    assert len(controls)==8
    assert all(c['status']=='COUNTEREXAMPLE_OBSERVED' and c['counterexamples'] for c in controls.values())
    assert any(x['name']=='atomic_conflicting_holds' for x in controls['transaction_bypass']['counterexamples'])
    assert all(r['actual']!=r['expected'] for c in controls.values() for r in c['counterexamples'])
    text,names=e.witness_book(positive, controls)
    assert len(names)==80+sum(len(c['counterexamples']) for c in controls.values())
    assert 'native_decide' not in text
    assert 'sorry' not in text


@pytest.mark.parametrize('mutant', ['wrong_destination','lost_shared_release','missing_hold_record','transaction_bypass','wallet_double_payout'])
def test_regressed_production_observed_without_source_pin(mutant):
    _,family,rel,old,new=next(m for m in e.MUTANTS if m[0]==mutant)
    source=e.read_sources(e.ROOT)[rel]
    assert source.count(old)==1
    with e.loaded(rel,source.replace(old,new,1),e.ROOT) as m:
        rows=e.FAMILIES[family][1](m,e.ROOT)
    assert any(not r['matches'] for r in rows)


def test_prior_laws_and_explicit_lean_counterexamples():
    books,meta=e.prior_books(e.ROOT)
    assert len(meta['arithmetic_laws'])==12
    assert len(books['Allocator'][1])==6
    text,names=books['ArithmeticCounterexamples']
    assert len(names)==3 and text.count('by decide')==3 and text.count('∃')==3


@pytest.mark.parametrize('output,rc,err,ok',[
    ("'X.a' does not depend on any axioms\n",0,'',True),
    ("'X.a' depends on axioms: [propext, Quot.sound]\n",0,'',True),
    ("'X.a' depends on axioms: [sorryAx]\n",0,'',False),
    ("'X.a' depends on axioms: [untrusted]\n",0,'',False),
    ('',0,'',False),
    ("'X.a' does not depend on any axioms\nwarning: incomplete\n",0,'',False),
    ("'X.a' does not depend on any axioms\n",1,'',False),
    ("'X.a' does not depend on any axioms\n",0,'unexpected',False),
])
def test_kernel_verdict_requires_exact_axiom_inventory(monkeypatch,tmp_path,output,rc,err,ok):
    p=tmp_path/'X.lean';p.write_text('example : True := by trivial')
    def fake(cmd,**kwargs):
        if cmd[-1]=='--version':return subprocess.CompletedProcess(cmd,0,'Lean (version 4.34.0, release)\n','')
        return subprocess.CompletedProcess(cmd,rc,output,err)
    monkeypatch.setattr(e.subprocess,'run',fake)
    assert (e.kernel(p,['X.a'],10)['status']=='KERNEL_OK')==ok


def test_source_only_cannot_certify(tmp_path):
    r=e.run(e.ROOT,tmp_path/'evidence',source_only=True)
    assert r['status']=='SOURCE_ONLY_PREPARED'
    assert not r['implementation_violations'] and not r['unresolved_mutants']
    assert r['whole_service_proof']=='NOT_ESTABLISHED'
    assert r['source_integrity']=='PASS'
    assert 'witness_kernel' not in r


def test_source_defect_blocks_gate_and_keeps_witness(monkeypatch,tmp_path):
    sources=e.read_sources(e.ROOT)
    _,_,rel,old,new=next(m for m in e.MUTANTS if m[0]=='missing_hold_record')
    sources[rel]=sources[rel].replace(old,new,1)
    monkeypatch.setattr(e,'read_sources',lambda root:sources.copy())
    r=e.run(e.ROOT,tmp_path/'evidence',source_only=True)
    assert r['status']=='NOT_OK'
    assert any(x['family']=='hold' for x in r['implementation_violations'])
    assert 'missing_hold_record' in r['unresolved_mutants']


def test_cli_routes_to_docker(monkeypatch):
    from tools.python3_to_bend2 import docker_toolchain as docker
    called=[]
    monkeypatch.setattr(docker,'route_campaign',lambda module,argv:called.append((module,argv)) or 7)
    assert e.main([])==7
    assert called==[('proof_effects_lean',[])]
    assert docker.selection(e.ROOT,'module',['proof_effects_lean'])==('proof_effects_lean',[])
