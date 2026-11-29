import base64
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from tools.python3_to_bend2.proof_foundations import inventory, mathematical_rejection, EXAMPLES, SPECS
from tools.python3_to_bend2.proof_gate import bundle_content, make_bundle, verify_bundle, run_case, digest, main
from tools.python3_to_bend2.proof_linked import envelope, unpack, snapshot, LinkedLowerer
from tools.python3_to_bend2.proof_transitions import TransitionSpec, generate, load_spec
from tools.python3_to_bend2.proof_system import ProofError
from tools.python3_to_bend2.proof_artifact import verify as verify_artifact, run_retained
from tools.python3_to_bend2.proof_services import service_readiness
from tools.python3_to_bend2.native_execution import Preflight

WORK,META=inventory()


@pytest.mark.parametrize('name,source,expect',WORK,ids=[w[0] for w in WORK])
def test_foundation_cases(name,source,expect):
    if expect=='unsupported':
        with pytest.raises(ProofError): bundle_content(source)
        return
    book,samples,laws,files=bundle_content(source)
    assert bool([l for l in laws if l['counterexamples']])==(expect=='false')
    assert all(l['nonvacuity_observed'] for l in laws)
    assert files['execution.bend'].startswith(files['PROOF.bend'])
    assert '@unsafe' not in files['PROOF.bend']
    if name=='foundations_linked':
        assert len(laws)==9
        assert len(json.loads(files['finite_correspondence.json']))==3
        meta=json.loads(files['operational_mapping.json'])
        assert meta['module_order']==['objects','linked_entry']
        features={f for fn in meta['functions'] for f in fn['features']}
        assert {'object_construction','object_field','object_write','method_dispatch','component_call','context_manager','nested_collection','local_list_iteration','inductive_range_fold'}<=features
        assert meta['original_python_comparisons']==100
        assert 'def pyproof_count_items' in files['PROOF.bend']
        assert book.functions[-1].recursive
    if name=='foundations_transitions':
        assert len(laws)==23
        assert len(json.loads(files['finite_correspondence.json']))==12
        assert all({m['base_law'],m['closure_law']}<={l['name'] for l in laws} for m in META['transition_systems'])


def test_linked_source_roundtrip(tmp_path):
    s=WORK[0][1]; mods,entry=unpack(s)
    for k,v in mods.items(): (tmp_path/(k+'.py')).write_text(v,encoding='utf-8')
    assert snapshot(tmp_path,entry+'.py')==s
    folder=tmp_path/'bundle'; _,_,_,manifest=make_bundle(s,folder)
    verify_bundle(folder,manifest)
    (folder/'linked_modules.json').write_text('{}')
    with pytest.raises(ProofError,match='bundle mismatch'): verify_bundle(folder,manifest)
    (tmp_path/'objects.py').write_text(mods['objects'].replace('self.value += amount','self.value += 1'))
    assert snapshot(tmp_path,entry+'.py')!=s


def test_alias_import_and_distinct_names():
    mods,entry=unpack(WORK[0][1]); src=mods[entry]
    mods[entry]=src.replace('from objects import Cell, Lease, add_to','from objects import Cell as Box, Lease, add_to').replace('Cell(','Box(')
    _,_,laws,_=bundle_content(envelope(mods,entry))
    assert not any(l['counterexamples'] for l in laws)


def test_cycle_refused():
    mods,entry=unpack(WORK[0][1]); mods['objects']='from linked_entry import alias_credit\n'+mods['objects']
    with pytest.raises(ProofError,match='cyclic'): LinkedLowerer(envelope(mods,entry))


def test_private_hook_refused():
    mods,entry=unpack(WORK[0][1]); mods['objects']=mods['objects'].replace('    def add(self, amount: Nat):','    def __getattribute__(self, amount: Nat):')
    with pytest.raises(ProofError): LinkedLowerer(envelope(mods,entry))


def test_initializer_not_skipped(tmp_path):
    package=tmp_path/'pkg'; package.mkdir(); (package/'__init__.py').write_text('x=1\n'); (package/'entry.py').write_text('')
    with pytest.raises(ProofError,match='effectful package initializer'): snapshot(tmp_path,'pkg/entry.py')


def test_induction_not_unrolled():
    l=LinkedLowerer(WORK[0][1]); text=l.lower(); orig=l.linker.original(); env={};exec(text,env)
    for n in (0,17,64,256): assert orig['count_items'](n)==env['count_items'](n)==n


def test_transition_spec_signature_and_external_fields(tmp_path):
    from dataclasses import asdict, replace
    source=(EXAMPLES/'transitions.py').read_text()
    spec=SPECS[0]; path=tmp_path/'spec.json'; path.write_text(json.dumps(asdict(spec)))
    assert load_spec(path)==spec
    src,meta=generate(source,spec); assert meta['step_vectors']==32 and meta['history_induction'].startswith('META_THEOREM')
    _,_,laws,_=bundle_content(src)
    assert all(not l['counterexamples'] for l in laws)
    for bad in (replace(spec,initial=(False,)),replace(spec,next_state=('next_right','missing')),replace(spec,external_inputs=('missing',)),replace(spec,state=('right','left'))):
        with pytest.raises(ProofError): generate(source,bad)


def test_negative_requires_actual_named_contradiction():
    c={'expectation':'false','status':'VERIFIED_REJECTION','kernel':'PROOF_REJECTED','laws':[{'name':'lawname','counterexamples':[[False]]}], 'checker':{'stderr':'SOME PROOFS FAIL\n- expected : False{}\n- observed : True{}\nLocation: pyproof_lawname\n'}}
    assert mathematical_rejection(c)
    c['checker']['stderr']='SOME PROOFS FAIL\nError: expected token'
    assert not mathematical_rejection(c)


def test_retained_wsl_binary_transfer(tmp_path):
    path=tmp_path/'execution.bend'; path.write_text('test')
    binary=b'ELF-test'; h=digest(binary); encoded=base64.b64encode(binary).decode()
    result=subprocess.CompletedProcess([],0,'ok\n',f'PROOF_COMPILER_SHA256={"0"*64}\nPROOF_EXECUTABLE_SHA256={h}\nPROOF_EXECUTABLE_BASE64={encoded}\n')
    with patch('tools.python3_to_bend2.proof_artifact.native._wsl',return_value=result):
        observed,actual=run_retained(path,'bend',True,10)
    assert actual==h and (tmp_path/'proof-probe.bin').read_bytes()==binary
    assert encoded not in observed.stderr
    (tmp_path/'proof-probe.bin').unlink(); result.stderr=result.stderr.replace(h,'f'*64)
    with patch('tools.python3_to_bend2.proof_artifact.native._wsl',return_value=result), pytest.raises(ProofError,match='hash mismatch'):
        run_retained(path,'bend',True,10)


def test_artifact_wiring_with_mocked_toolchain(tmp_path):
    source=WORK[0][1]; _,samples,_,_=bundle_content(source); expected='\n'.join(str(v) for _,_,v,_ in samples)+'\n'
    def retained(path,*args):
        data=b'mock executable, not real native proof'; (path.parent/'proof-probe.bin').write_bytes(data)
        return subprocess.CompletedProcess([],0,expected,'PROOF_COMPILER_SHA256='+'0'*64+'\n'),digest(data)
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=subprocess.CompletedProcess([],0,'ALL PROOFS CHECK\n','')),patch('tools.python3_to_bend2.proof_artifact.run_retained',side_effect=retained):
        case=run_case('fixture',source,tmp_path/'case',bend='bend',wsl=False,timeout=10,ready=True,retain_native=True)
    assert case['status']=='VERIFIED_SUBSET' and case['native_executable_retained']
    record=verify_artifact(tmp_path/'case',case['artifact'],case)
    assert record['production_promotion'] is False and record['translator_semantic_preservation']=='NOT_PROVED'
    (tmp_path/'case'/'proof-probe.bin').write_bytes(b'changed')
    with pytest.raises(ProofError,match='binary hash mismatch'): verify_artifact(tmp_path/'case',case['artifact'],case)


def test_real_service_readiness_is_not_certification():
    r=service_readiness(Path(__file__).resolve().parents[1]); assert r['gate']=='NOT_VERIFIED'
    assert set(r['services'])=={'seh','stable_hub'}
    for s in r['services'].values():
        assert s['status']=='NOT_VERIFIED' and s['production_promotion'] is False
        assert s['module_count'] and s['standalone_emissions'] and s['source_sha256']
        assert all(x['contract']=='NOT_CERTIFIED' for x in s['external_dependencies'].values())


def test_missing_native_toolchain_fails_closed(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    with patch('tools.python3_to_bend2.proof_gate.native.preflight',return_value=Preflight(False,'BEND_EXECUTABLE_NOT_FOUND')):
        code=main(['linked','--root',str(EXAMPLES),'--entry','linked_entry.py'])
    assert code==2
    r=json.loads(next(tmp_path.glob('runtime/reports/python3_to_bend2_proof/*/report.json')).read_text())
    assert r['cases'][0]['status']=='NATIVE_TOOLCHAIN_UNAVAILABLE' and r['gate']=='NOT_VERIFIED'
