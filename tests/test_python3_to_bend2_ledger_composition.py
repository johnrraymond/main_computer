"""Fail-closed evidence and Lean acceptance tests; no fake kernel PASS claim."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest
from tools.python3_to_bend2 import service_ledger_composition as c


def checker(name, omit=None, failure=None):
    descriptions=sorted(c.REQUIRED[name]-({omit} if omit else set()))
    props=[{'description':s,'status':'FAILURE' if s==failure else 'SUCCESS'} for s in descriptions]
    raw=json.dumps([{'result':props},{'cProverStatus':'success'}]).encode()
    return raw, {'status':'VERIFIED_LOCAL_C_OBLIGATION','exit':0,'prover_status':['success'],
        'failed_properties':[],'missing_required_properties':[],'rejection_reasons':[],
        'source_sha256':c.CASES[name],'checker_output_sha256':c.sha(raw),
        'property_count':len(props),'property_descriptions':descriptions}


@pytest.mark.parametrize('name',c.CASES)
def test_contract_inventory(name):
    raw,row=checker(name)
    assert c.verify_checker(raw,row,name)==len(c.REQUIRED[name])
    raw,row=checker(name,omit=next(iter(c.REQUIRED[name])))
    with pytest.raises(c.Refused,match='contract assertions missing'):
        c.verify_checker(raw,row,name)
    raw,row=checker(name,failure=next(iter(c.REQUIRED[name])))
    with pytest.raises(c.Refused,match='failed or malformed property'):
        c.verify_checker(raw,row,name)


def test_wrong_source_or_transcript():
    raw,row=checker('reserve')
    with pytest.raises(c.Refused,match='wrong harness'):
        c.verify_checker(raw,{**row,'source_sha256':c.CASES['release']},'reserve')
    with pytest.raises(c.Refused,match='transcript hash mismatch'):
        c.verify_checker(raw+b' ',row,'reserve')
    with pytest.raises(c.Refused,match='report disagree'):
        c.verify_checker(raw,{**row,'property_count':0},'reserve')


def test_bound_file(tmp_path):
    f=tmp_path/'output';f.write_bytes(b'a\r\nb\r\n')
    assert c.read_bound(f,c.sha(b'a\nb\n'),text_output=True)==b'a\nb\n'
    with pytest.raises(c.Refused,match='hash mismatch'):
        c.read_bound(f,c.sha(b'a\nb\n'))


def lean_log():
    return ('SEH_LEAN_VERSION=Lean (version 4.34.0, x86_64-unknown-linux-gnu, Release)\n'
        "'SEHLedger.ledger_reachable_safe' depends on axioms: [propext, Classical.choice, Quot.sound]\n"+
        ''.join(f"'SEHLedgerComposition.{t}' does not depend on any axioms\n" for t in c.THEOREMS)+
        'SEH_COMPOSITION_KERNEL_OK\n')


def test_lean_log_verdict():
    assert c.lean_verdict(0,lean_log(),'')['status']=='KERNEL_VERIFIED_CONTRACT_COMPOSITION'


@pytest.mark.parametrize('mutation',[
    lambda s:s.replace('4.34.0','4.33.0'),
    lambda s:s.replace('SEH_COMPOSITION_KERNEL_OK',''),
    lambda s:s.replace("'SEHLedger.ledger_reachable_safe'", "'Unrelated.theorem'"),
    lambda s:s.replace("'SEHLedgerComposition.effect_post'", "'Unrelated.theorem'"),
    lambda s:s.replace('does not depend on any axioms','depends on axioms: [sorryAx]',1),
    lambda s:s.replace('does not depend on any axioms','depends on axioms: [unsound_extra]',1),
    lambda s:s+'Composition.lean:12: warning: declaration uses sorry\n',
])
def test_bad_lean_log_refused(mutation):
    with pytest.raises(c.Refused):c.lean_verdict(0,mutation(lean_log()),'')


def test_no_report_is_fail_closed(tmp_path):
    assert c.main(['--project-root',str(tmp_path)])==2
    path=next((tmp_path/'runtime/reports/python3_to_bend2_ledger_composition').glob('*/report.json'))
    r=json.loads(path.read_text());assert r['gate']=='NOT_VERIFIED' and r['production_promotion'] is False


def test_actual_generated_service_calls(tmp_path):
    from tools.python3_to_bend2.production_policy import compile_candidate
    candidate=tmp_path/'candidate'
    compile_candidate(c.ROOT,candidate)
    text=(candidate/'parity_effects.c').read_text()
    ledger=text[text.index('struct parity_slot {'):text.index('static Term parity_port_run')]
    assert c.sha(ledger.encode())==c.SOURCE_SHA
    calls=c.call_sites((candidate/'service.bend').read_text())
    assert [(x['function'],x['operation']) for x in calls]==[
       ('ParityAdmission.note_kind','auth'),('ParityBudget.queued','uncharge'),
       ('ParityBudget.enqueue','charge'),('RelayClient.incoming','uncharge'),
       ('ParityAdmission.capacity','release'),('ParityAdmission.reserve','reserve')]


def test_lean_source_has_no_admitted_proof():
    text=Path(c.__file__).with_name('LedgerComposition.lean').read_text()
    assert '\nsorry' not in text and '\naxiom ' not in text and '\nopaque ' not in text
    assert all(f'#print axioms SEHLedgerComposition.{t}' in text for t in c.THEOREMS)
    assert 'SEHLedger.ledgerSafe (abstractState s)' in text


@pytest.mark.skipif(not shutil.which('lean'),reason='Lean unavailable; requires actual retained Ledger.lean')
def test_kernel_when_retained_abstract_available(tmp_path):
    reports=list((c.ROOT/'runtime/reports/python3_to_bend2_service_verification').glob('*/ledger/Ledger.lean'))
    source=next((f for f in reports if c.sha(f.read_bytes())==c.ABSTRACT_SHA),None)
    if source is None:pytest.skip('exact retained abstract proof unavailable')
    template=Path(c.__file__).with_name('LedgerComposition.lean').read_bytes()
    combined=source.read_bytes()+b'\n'+template.split(b'\n',1)[1]
    (tmp_path/'Composition.lean').write_bytes(combined)
    assert c.check_lean(combined,tmp_path,wsl=False,timeout=300)['status']=='KERNEL_VERIFIED_CONTRACT_COMPOSITION'


def test_reserved_identifier_and_selection_guards():
    text=Path(c.__file__).with_name('LedgerComposition.lean').read_text()
    import re
    assert not re.search(r'\bmatches\b',text)
    assert 'def slotMatches ' in text
    assert 'by_cases bad : n = 0 ∨ 80 < n' in text
    assert 'cases seen : (lookup id n xs).isSome with' in text
    assert 'first_some empty xs 0 k hf' in text


def test_failed_kernel_preserves_full_diagnostics(tmp_path,monkeypatch,capsys):
    from tools.python3_to_bend2 import native_execution
    # Includes the actual kind of Unicode term seen in the failing goal.
    stdout='SEH_LEAN_VERSION=Lean (version 4.34.0, Release)\nComposition.lean:330:4: error: unsolved goals\nx : Nat\n⊢ False\nlast line\n'
    stderr='additional diagnostic\n'
    monkeypatch.setattr(native_execution,'_wsl',lambda *a,**kw:subprocess.CompletedProcess([],1,stdout,stderr))
    monkeypatch.setattr(c,'check_evidence',lambda *a:(b'import Lean\n',{'property_count':277}))
    report=tmp_path/'input.json';report.write_text('{}')
    assert c.main(['--project-root',str(tmp_path),'--report',str(report),'--wsl'])==2
    path=next((tmp_path/'runtime/reports/python3_to_bend2_ledger_composition').glob('*/report.json'))
    r=json.loads(path.read_text());assert r['gate']=='NOT_VERIFIED'
    assert r['status']=='NOT_ESTABLISHED'
    assert r['lean_diagnostic']=={'exit':1,'stdout':stdout,'stderr':stderr}
    assert (path.parent/'lean.stdout.txt').read_text(encoding='utf-8')==stdout
    assert (path.parent/'lean.stderr.txt').read_text(encoding='utf-8')==stderr
    console=capsys.readouterr().out
    assert 'SEH_COMPOSE LEAN_STDOUT BEGIN' in console and 'SEH_COMPOSE LEAN_STDOUT END' in console
    assert r'\u22a2 False' in console and 'last line' in console and 'additional diagnostic' in console


def test_timeout_keeps_partial_checker_diagnostics(tmp_path,monkeypatch,capsys):
    from tools.python3_to_bend2 import native_execution
    def timeout(*a,**kw):
        raise subprocess.TimeoutExpired('lean',3,output='partial ⊢\n'.encode(),stderr=b'partial stderr\n')
    monkeypatch.setattr(native_execution,'_wsl',timeout)
    monkeypatch.setattr(c,'check_evidence',lambda *a:(b'import Lean\n',{'property_count':277}))
    report=tmp_path/'input.json';report.write_text('{}')
    assert c.main(['--project-root',str(tmp_path),'--report',str(report),'--wsl'])==2
    path=next((tmp_path/'runtime/reports/python3_to_bend2_ledger_composition').glob('*/report.json'))
    r=json.loads(path.read_text())
    assert r['lean_diagnostic']=={'exit':None,'stdout':'partial ⊢\n','stderr':'partial stderr\n'}
    assert r['gate']=='NOT_VERIFIED'
    assert r'partial \u22a2' in capsys.readouterr().out
