from pathlib import Path
import json
import subprocess
from unittest.mock import patch

import pytest

from tools.python3_to_bend2.proof_system import parse, emit, python_evidence, native_runner, ProofError, assume, prove, OutsideDomain
from tools.python3_to_bend2.proof_gate import EXAMPLE, controls, make_bundle, verify_bundle, verdict, run_case, main, digest
from tools.python3_to_bend2.native_execution import Preflight

SOURCE = EXAMPLE.read_text(encoding='utf-8')


def cp(code=0, stdout='', stderr=''):
    return subprocess.CompletedProcess([],code,stdout,stderr)


def test_executable_python_and_ir():
    b=parse(SOURCE)
    samples,laws=python_evidence(SOURCE,b)
    assert len(samples)==68 and len(laws)==6
    assert sum(x['passed_samples'] for x in laws)==43
    assert all(x['nonvacuity_observed'] and not x['counterexamples'] and not x['universal_python_proof'] for x in laws)
    assert sum(f.recursive for f in b.functions)==1


def test_laws_reference_emitted_functions_and_induction():
    code=emit(parse(SOURCE))
    assert code.count('\nlaw ')==6
    assert '%pyproof_zero_identity(pred_value)' in code
    assert '%pyproof_recursive_identity(pred_value)' in code
    assert 'pyproof_choose(False{}, v_original, v_updated) == v_original : Nat' in code
    assert 'Bool.or(Bool.not(' in code
    assert '@unsafe' not in code and '?TODO' not in code
    assert 'import Base' in code and code.count('import ')==1


def test_native_runner_uses_same_code_and_no_expected_outputs():
    b=parse(SOURCE); code=emit(b); samples,_=python_evidence(SOURCE,b)
    run=native_runner(code,samples)
    assert run.startswith(code)
    assert run.count('IO.print(')==len(samples)
    assert 'IO.print(Nat.show(pyproof_copy_count(12n)))' in run
    assert 'IO.print("' not in run


@pytest.mark.parametrize('case', [x for x in controls(SOURCE) if x[2]=='false'],ids=lambda x:x[0])
def test_false_controls_are_well_formed_and_falsified(case):
    name,source,expected=case
    b=parse(source); _,laws=python_evidence(source,b)
    assert any(x['counterexamples'] for x in laws)
    assert emit(b)!=emit(parse(SOURCE))


@pytest.mark.parametrize('case', [x for x in controls(SOURCE) if x[2]=='unsupported'],ids=lambda x:x[0])
def test_unsupported_controls_refused_before_execution(case):
    with pytest.raises(ProofError): parse(case[1])


@pytest.mark.parametrize('s',[
    'import os\n'+SOURCE,
    SOURCE.replace('return authenticated and slot_available','return 1'),
    SOURCE.replace('return n + 0','return n - 1'),
    SOURCE.replace('return n + 0','return -1'),
    SOURCE.replace('return n + 0','return 257'),
    SOURCE.replace('return n + 0','return abs(n)'),
    SOURCE.replace('return n + 0','return copy_count(n)'),
    SOURCE.replace('return n + 0','return add_zero(n)'),
    SOURCE.replace('return n + 0','return 0 if n else n'),
    SOURCE.replace('return authenticated and slot_available','return authenticated or 1'),
    SOURCE.replace('def admit(authenticated: bool, slot_available: bool)','def admit(authenticated: bool, slot_available: bool = True)'),
    SOURCE.replace('@theorem(induction="n")','@theorem(induction="x")'),
    SOURCE.replace('prove(add_zero(n) == n)','prove(n == n)'),
    SOURCE.replace('prove(add_zero(n) == n)','assume(True)\n    prove(add_zero(n) == n)'),
    SOURCE.replace('def admit(', 'def bool_eq('),
    SOURCE.replace('def admit(', 'def main('),
    SOURCE+'\nprint("untrusted")\n',
])
def test_rejects_outside_subset(s):
    with pytest.raises((ProofError,SyntaxError)): parse(s)


@pytest.mark.parametrize('res,expected',[
    (cp(stdout='ALL PROOFS CHECK\n'),'KERNEL_VERIFIED'),
    (cp(stdout='ALL PROOFS CHECK\nUse --verdict for mathematical validity.'),'CHECK_FAILED_OR_UNAVAILABLE'),
    (cp(stdout='prefix ALL PROOFS CHECK'),'CHECK_FAILED_OR_UNAVAILABLE'),
    (cp(stdout='ALL PROOFS CHECK',stderr='warning'),'CHECK_FAILED_OR_UNAVAILABLE'),
    (cp(1,stderr='SOME PROOFS FAIL\nExpected: True; Observed: False'),'PROOF_REJECTED'),
    (cp(1,stderr='SOME PROOFS FAIL\nExpected: True; kernel mismatch'),'CHECK_FAILED_OR_UNAVAILABLE'),
    (cp(1,stderr='SOME PROOFS FAIL\nError: foreign effects'),'CHECK_FAILED_OR_UNAVAILABLE'),
    (cp(127,stderr='Lean not found'),'CHECK_FAILED_OR_UNAVAILABLE'),
    (cp(1,stdout='ALL PROOFS CHECK'),'CHECK_FAILED_OR_UNAVAILABLE'),
])
def test_verdict_strict(res,expected):
    assert verdict(res)==expected


def test_bundle_reconstruction_and_tamper_detection(tmp_path):
    p=tmp_path/'case'; _,_,_,manifest=make_bundle(SOURCE,p)
    verify_bundle(p,manifest)
    original=(p/'PROOF.bend').read_bytes()
    (p/'PROOF.bend').write_bytes(original+b'\n')
    # Even replacing the manifest hash cannot make the noncanonical proof pass.
    manifest['PROOF.bend']=digest(original+b'\n')
    with pytest.raises(ProofError,match='bundle mismatch'): verify_bundle(p,manifest)


def test_missing_kernel_never_certifies(tmp_path):
    e=run_case('x',SOURCE,tmp_path/'x',bend='bend',wsl=False,timeout=1,ready=False)
    assert e['status']=='NATIVE_TOOLCHAIN_UNAVAILABLE' and e['kernel']=='NOT_RUN'


def test_gate_requires_kernel_and_native(tmp_path):
    samples,_=python_evidence(SOURCE,parse(SOURCE))
    output='\n'.join(str(x[2]) for x in samples)+'\n'
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(stdout='ALL PROOFS CHECK')), patch('tools.python3_to_bend2.proof_gate._run_native',return_value=(cp(stdout=output),'a'*64)):
        e=run_case('x',SOURCE,tmp_path/'x',bend='bend',wsl=False,timeout=1,ready=True)
        assert e['status']=='VERIFIED_SUBSET' and e['translation_semantic_proof']=='NOT_ESTABLISHED'
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(stdout='ALL PROOFS CHECK')), patch('tools.python3_to_bend2.proof_gate._run_native',return_value=(cp(stdout='wrong'),'a'*64)):
        e=run_case('x',SOURCE,tmp_path/'y',bend='bend',wsl=False,timeout=1,ready=True)
        assert e['status']=='NATIVE_DIFFERENTIAL_FAILED'


def test_false_law_not_prematurely_rejected_by_python(tmp_path):
    source=controls(SOURCE)[1][1]
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(1,stderr='SOME PROOFS FAIL\nExpected: True; Observed: False')) as check:
        e=run_case('negative',source,tmp_path/'negative',bend='bend',wsl=False,timeout=1,ready=True,expected='false')
        assert check.call_count==1 and e['status']=='VERIFIED_REJECTION'
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(stdout='ALL PROOFS CHECK')):
        e=run_case('negative',source,tmp_path/'negative2',bend='bend',wsl=False,timeout=1,ready=True,expected='false')
        assert e['status']=='NEGATIVE_CONTROL_FAILED'


def test_vacuity_never_certifies(tmp_path):
    s=SOURCE.replace('assume(not authenticated)','assume(False)',1)
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(stdout='ALL PROOFS CHECK')):
        e=run_case('x',s,tmp_path/'x',bend='bend',wsl=False,timeout=1,ready=True)
        assert e['status']=='PYTHON_CONTRACT_FAILED_OR_VACUOUS'


def test_report_retains_unverified_seh_obligations(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    with patch('tools.python3_to_bend2.proof_gate.native.preflight',return_value=Preflight(False,'NO_BEND')):
        assert main(['smoke'])==2
    report=json.loads(next(tmp_path.rglob('report.json')).read_text())
    assert len(report['cases'])==7
    assert report['gate']=='NOT_VERIFIED' and report['production_promotion'] is False
    assert set(report['seh_proof_obligations'].values())=={'UNVERIFIED'}


def test_python_proof_runtime():
    assume(True); prove(True)
    with pytest.raises(OutsideDomain): assume(False)
    with pytest.raises(AssertionError): prove(False)
    with pytest.raises(ProofError): assume(1)


def test_real_seh_predicate_extraction():
    from tools.python3_to_bend2.proof_seh import extract
    s,provenance=extract(Path(__file__).resolve().parents[1])
    b=parse(s); samples,laws=python_evidence(s,b)
    assert len(samples)==32 and len(laws)==6
    assert all(x['nonvacuity_observed'] and not x['counterexamples'] for x in laws)
    assert provenance['scope']=='LOCKED_PREDICATE_ONLY'
    assert 'native ledger correspondence' in provenance['not_certified']
    assert len(provenance['source_sha256'])==64
    assert 'law pyproof_missing_tunnel_refuses' in emit(b)


def test_changed_seh_guard_is_not_silently_replaced(tmp_path):
    from tools.python3_to_bend2.proof_seh import extract,RELAY
    real=Path(__file__).resolve().parents[1]/RELAY
    dest=tmp_path/RELAY; dest.parent.mkdir(parents=True)
    dest.write_text(real.read_text(encoding='utf-8').replace('>= MAX_ADMIN_CLIENTS','> MAX_ADMIN_CLIENTS',1),encoding='utf-8')
    with pytest.raises(ProofError,match='guard changed'): extract(tmp_path)


WSL_WARNING = "wsl: Failed to start the systemd user session for 'test'. See journalctl for more details."


def test_wsl_version_warning_does_not_mask_version_mismatch():
    from tools.python3_to_bend2.proof_gate import version_ready
    assert version_ready(Preflight(True, 'bend 2.0.40\n\n'+WSL_WARNING),wsl=True)
    assert not version_ready(Preflight(True, 'bend 2.0.39\n'+WSL_WARNING),wsl=True)
    assert not version_ready(Preflight(False, 'bend 2.0.40\n'+WSL_WARNING),wsl=True)
    assert not version_ready(Preflight(True, 'bend 2.0.40\n'+WSL_WARNING),wsl=False)
    assert not version_ready(Preflight(True, 'bend 2.0.40\nunknown warning'),wsl=True)


@pytest.mark.parametrize('res', [cp(stdout='ALL PROOFS CHECK\n'+WSL_WARNING+'\n'), cp(stdout='ALL PROOFS CHECK\n',stderr=WSL_WARNING+'\n')])
def test_known_wsl_warning_does_not_mask_kernel_verdict(res):
    assert verdict(res,wsl=True)=='KERNEL_VERIFIED'
    assert verdict(res,wsl=False)=='CHECK_FAILED_OR_UNAVAILABLE'
    assert verdict(cp(1,stdout=res.stdout,stderr=res.stderr),wsl=True)!='KERNEL_VERIFIED'
    assert verdict(cp(stdout=res.stdout,stderr=res.stderr+'\nunknown warning'),wsl=True)!='KERNEL_VERIFIED'


@pytest.mark.parametrize('expected',['valid','false'])
def test_kernel_infrastructure_failure_is_not_mathematical_rejection(tmp_path,expected):
    error='Error: BendTT infrastructure: the kernel did not build (lean: Executable not found in $PATH: "lean"); --verdict needs Lean v4.34.0'
    source=SOURCE if expected=='valid' else controls(SOURCE)[1][1]
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(1,stderr=error)), patch('tools.python3_to_bend2.proof_gate._run_native') as run:
        e=run_case('x',source,tmp_path/'x',bend='bend',wsl=True,timeout=1,ready=True,expected=expected)
        assert e['kernel']=='KERNEL_INFRASTRUCTURE_FAILURE'
        assert e['status']=='KERNEL_TOOLCHAIN_UNAVAILABLE'
        assert e['checker']['stderr']==error
        run.assert_not_called()


def test_native_wsl_warning_retained_but_excluded_from_output_comparison(tmp_path):
    samples,_=python_evidence(SOURCE,parse(SOURCE))
    expected='\n'.join(str(x[2]) for x in samples)+'\n'
    output=expected+WSL_WARNING+'\n'
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(stdout='ALL PROOFS CHECK',stderr=WSL_WARNING)), patch('tools.python3_to_bend2.proof_gate._run_native',return_value=(cp(stdout=output),'a'*64)):
        e=run_case('x',SOURCE,tmp_path/'x',bend='bend',wsl=True,timeout=1,ready=True)
        assert e['status']=='VERIFIED_SUBSET'
        assert e['native_result']['stdout']==output
        assert e['expected_output_sha256']==e['actual_output_sha256']



def test_kernel_crash_is_not_mislabeled_missing_toolchain(tmp_path):
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(1,stderr='Error: BendTT infrastructure: kernel terminated by SIGSEGV')):
        e=run_case('x',SOURCE,tmp_path/'x',bend='bend',wsl=True,timeout=1,ready=True)
        assert e['status']=='KERNEL_INFRASTRUCTURE_FAILURE'
