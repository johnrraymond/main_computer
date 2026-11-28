from pathlib import Path
import json
import subprocess
from unittest.mock import patch
import pytest
from tools.python3_to_bend2.proof_gate import bundle_content, make_bundle, verify_bundle, run_case, main, digest
from tools.python3_to_bend2.proof_stateful import inventory, linked_candidate, extract_native_guards, EXAMPLE, SERVICE_SHA
from tools.python3_to_bend2.proof_system import ProofError
from tools.python3_to_bend2.native_execution import Preflight

ROOT=Path(__file__).resolve().parents[1]
STATE=EXAMPLE.read_text(encoding='utf-8')
FINITE=(EXAMPLE.parent/'finite_resources.py').read_text(encoding='utf-8')

@pytest.mark.parametrize('source, count, finite_count, samples',[(STATE,16,22,1114),(FINITE,6,18,1024)])
def test_structured_correspondence(source,count,finite_count,samples):
    book,observations,laws,files=bundle_content(source)
    assert len(observations)==samples and len(laws)==count
    assert all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws)
    finite=json.loads(files['finite_correspondence.json'])
    assert len(finite)==finite_count
    assert all(x['vectors']==2**len(x['truth_table'][0][0]) for x in finite)
    for row in finite:
        assert 'law '+row['law']+':' in files['PROOF.bend']
    assert files['execution.bend'].startswith(files['PROOF.bend'])
    assert files['execution.bend'].count('IO.print(')==samples
    assert '@unsafe' not in files['PROOF.bend'] and 'foreign' not in files['PROOF.bend']
    assert json.loads(files['product_mapping.json'])['projection_samples']==samples
    assert 'ProofRun.batch_0()' in files['execution.bend']

@pytest.mark.parametrize('mode',['stateful','seh-stateful','seh','complete'])
def test_inventory_controls(mode,monkeypatch):
    monkeypatch.chdir(ROOT)
    work,prov=inventory(mode)
    for name,source,expected in work:
        # The systematic suite checks every new case independently.
        if name.startswith('seh_sys_'):
            assert prov['inventory'][name]['source_sha256']==digest(source)
            continue
        if expected=='unsupported':
            with pytest.raises(ProofError):bundle_content(source)
        else:
            _,_,laws,_=bundle_content(source)
            assert any(l['counterexamples'] for l in laws)==(expected=='false')
        assert prov['inventory'][name]['source_sha256']==digest(source)
    if mode=='complete':
        assert sum(n.startswith('seh_sys_') for n,_,_ in work)==len(work)-91
        assert prov['systematic']['linked_conditional_sites']==86
    else:
        assert len(work)=={'stateful':7,'seh-stateful':3,'seh':4}[mode]

@pytest.mark.parametrize('source',[
    STATE.replace('    live: bool','    live: bool = True',1),
    STATE.replace('    live: bool','    live: bool\n    def exploit(self):\n        return 0',1),
    STATE.replace('    return not s.verified or s.live','    return s.__class__',1),
    STATE.replace('    return not s.verified or s.live','    return valid(s)',1),
    STATE.replace('def valid(s: Slot)', 'def valid(s: Slot = Slot(False, False))',1),
    STATE.replace('    return not s.verified or s.live','    s.live = False\n    return True',1),
    STATE.replace('from tools.python3_to_bend2.proof_system import Nat','from os import path\nfrom tools.python3_to_bend2.proof_system import Nat',1),
    STATE.replace('class Slot:', 'class Slot(object):',1),
    STATE.replace('    live: bool','    live: list',1),
    STATE.replace('def valid(s: Slot)', 'def valid(project_s: Slot)',1),
    STATE.replace('    return not s.verified or s.live','    return Slot(False, False)',1),
    STATE.replace('    return not s.verified or s.live','    return (lambda: True)()',1),
])
def test_fail_closed_structured_ast(source):
    with pytest.raises(ProofError):bundle_content(source)

def test_reconstruct_all_correspondence_files(tmp_path):
    folder=tmp_path/'case'; _,_,_,manifest=make_bundle(STATE,folder)
    verify_bundle(folder,manifest)
    f=folder/'finite_correspondence.json'; f.write_bytes(f.read_bytes()+b' ')
    manifest[f.name]=digest(f.read_bytes())
    with pytest.raises(ProofError,match='bundle mismatch'):verify_bundle(folder,manifest)


def test_actual_candidate_linkage_and_refusal_on_source_drift(tmp_path,monkeypatch):
    monkeypatch.chdir(ROOT)
    ledger,record=linked_candidate(ROOT)
    assert record['generated_sha256']==SERVICE_SHA and len(record['runtime_lf_sha256'])==5
    assert record['deployed_binary_correspondence']=='NOT_ESTABLISHED'
    assert extract_native_guards(ledger)[0]=='total_limit_hit or pending_limit_hit or (is_admin and admin_limit_hit)'
    with pytest.raises(ProofError):extract_native_guards(ledger.replace('pending>=PARITY_MAX_PENDING','pending>PARITY_MAX_PENDING'))
    for p in record['python_source_sha256']:
        f=tmp_path/p; f.parent.mkdir(parents=True,exist_ok=True); f.write_bytes((ROOT/p).read_bytes())
    f=tmp_path/'main_computer/seh/relay.py'; f.write_bytes(f.read_bytes()+b'\n')
    with pytest.raises(ProofError,match='source drift'):linked_candidate(tmp_path)


def cp(code=0,stdout='',stderr=''):
    return subprocess.CompletedProcess([],code,stdout,stderr)


def test_finite_semantics_needs_real_verdict_and_native(tmp_path):
    _,samples,_,_=bundle_content(FINITE)
    output='\n'.join(str(x[2]) for x in samples)+'\n'
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(stdout='ALL PROOFS CHECK')),patch('tools.python3_to_bend2.proof_gate._run_native',return_value=(cp(stdout=output),'a'*64)):
        row=run_case('x',FINITE,tmp_path/'x',bend='bend',wsl=False,timeout=1,ready=True)
    assert row['status']=='VERIFIED_SUBSET' and row['finite_correspondence']['status']=='KERNEL_VERIFIED'
    assert row['translation_semantic_proof']=='NOT_ESTABLISHED'
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(stdout='ALL PROOFS CHECK')):
        row=run_case('negative',FINITE,tmp_path/'negative',bend='bend',wsl=False,timeout=1,ready=True,expected='false')
    assert row['status']=='NEGATIVE_CONTROL_FAILED'


def test_unavailable_kernel_and_full_gate(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    with patch('tools.python3_to_bend2.proof_gate.native.preflight',return_value=Preflight(False,'NO_BEND')):
        assert main(['stateful'])==2
    report=json.loads(next(tmp_path.rglob('report.json')).read_text())
    assert report['stateful_verified_laws']==0 and report['finite_correspondence_verified_laws']==0
    assert report['gate']=='NOT_VERIFIED' and report['whole_service_proof']=='NOT_ESTABLISHED'
    assert all(s=='UNVERIFIED' for s in report['seh_proof_obligations'].values())
