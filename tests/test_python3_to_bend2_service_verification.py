"""Real source generation, SMT cross-check, and fail-closed orchestration.
Lean/CBMC/Docker are not simulated as actual verification evidence.
"""
import ctypes
from ctypes.util import find_library
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools.python3_to_bend2 import service_verification as v
from tools.python3_to_bend2 import service_ledger_proof as p
from tools.python3_to_bend2 import service_ledger_cbmc as cb
from tools.python3_to_bend2.production_policy import compile_candidate
from tools.python3_to_bend2.runnable_seh import CONTEXT_PINS
from tools.python3_to_bend2.syntax import TranslationError
from tools.python3_to_bend2.proof_system import ProofError

ROOT=Path(__file__).resolve().parents[1]
ARGS=SimpleNamespace(wsl=False,lean='auto',cbmc='cbmc',bend='bend',docker='docker',timeout=30)
IMAGE='sha256:'+'a'*64


@pytest.fixture
def candidate(tmp_path):
    folder=tmp_path/'old';folder.mkdir()
    context=folder/'candidate';record=compile_candidate(ROOT,context)
    (context/'Dockerfile').write_bytes(v.REPLACEMENT_RECIPE.encode())
    binary=folder/'seh-native.bin';binary.write_bytes(b'\x7fELFtest-fixture-not-a-real-executable')
    digest=v.sha(binary)
    rows=[]
    for name in v.SMOKE_CASES:
        result={str(i):i for i in range(40 if name=='regression' else 1)}
        rows.append({'name':name,'status':'VERIFIED','candidate':{'status':'PASS','result':result},'reference':{'status':'PASS','result':result}})
    report={'schema':'py3-bend2.native-seh-candidate.v1','backend':'seh-policy','status':'NATIVE_SEH_CANDIDATE_VERIFIED','source_integrity':'PASS','cleanup_errors':[],'production_promotion':False,'policy_kernel':{'status':'KERNEL_VERIFIED'},'smoke_cases':rows,'binary_file':binary.name,'binary_sha256':digest,'image_id':IMAGE,'policy_linkage':record,'policy_artifact':{'binary_file':binary.name,'binary_sha256':digest,'image_id':IMAGE,'proof_sha256':v.sha(context/'PROOF.bend'),'service_sha256':v.sha(context/'service.bend'),'dockerfile_sha256':v.sha(context/'Dockerfile')}}
    path=folder/'report.json';path.write_text(json.dumps(report),encoding='utf-8')
    return path,context,report


def test_exact_source_and_harness(candidate,tmp_path):
    _,context,_=candidate
    record=p.generate(context,tmp_path/'ledger')
    assert record['limits']==dict(zip(p.LIMIT_NAMES,(64,16,8,2097152,8388608)))
    assert len(record['obligations'])==13
    for name,digest in record['files'].items():assert v.sha(tmp_path/'ledger'/name)==digest
    code=(tmp_path/'ledger'/'Ledger.lean').read_text()
    assert 'theorem ledger_reachable_safe' in code and 'sorry' not in code and 'axiom ' not in code
    source=(tmp_path/'ledger'/'ledger.c').read_text()
    assert source in (tmp_path/'ledger'/'ledger_harness.c').read_text()
    assert source in (context/'parity_effects.c').read_text()
    if shutil.which('cc'):
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsyntax-only',str(tmp_path/'ledger'/'ledger_harness.c')],check=True)


def solve(smt):
    name=find_library('z3')
    if not name:pytest.skip('independent local libz3 unavailable')
    lib=ctypes.CDLL(name)
    lib.Z3_mk_config.restype=ctypes.c_void_p
    lib.Z3_mk_context.argtypes=[ctypes.c_void_p];lib.Z3_mk_context.restype=ctypes.c_void_p
    lib.Z3_eval_smtlib2_string.argtypes=[ctypes.c_void_p,ctypes.c_char_p];lib.Z3_eval_smtlib2_string.restype=ctypes.c_char_p
    lib.Z3_del_context.argtypes=[ctypes.c_void_p];lib.Z3_del_config.argtypes=[ctypes.c_void_p]
    cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg);lib.Z3_del_config(cfg)
    try:return lib.Z3_eval_smtlib2_string(ctx,smt.encode()).decode().strip()
    finally:lib.Z3_del_context(ctx)


@pytest.mark.parametrize('name',list(p.semantics(dict(zip(p.LIMIT_NAMES,(64,16,8,2097152,8388608))))[0]))
def test_every_arithmetic_obligation_has_no_smt_counterexample(name):
    limits=dict(zip(p.LIMIT_NAMES,(64,16,8,2097152,8388608)))
    rows,_,_=p.semantics(limits)
    assert solve(p.smt(rows[name]))=='unsat'
    # Nonvacuity: every antecedent has at least one state. The solver must
    # reject a deliberately false postcondition instead of proving anything.
    assert solve(p.smt({**rows[name],'post':'0 == 1'}))=='sat'


def test_concrete_guard_mutation_refused(candidate,tmp_path):
    _,context,_=candidate
    file=context/'parity_effects.c';file.write_text(file.read_text().replace('pending>=PARITY_MAX_PENDING','pending>PARITY_MAX_PENDING'),encoding='utf-8')
    with pytest.raises(TranslationError,match='source drift'):p.generate(context,tmp_path/'ledger')


def test_reconstruct_prior(candidate,tmp_path):
    path,_,saved=candidate
    _,record,evidence=v.replay_context(ROOT,path,tmp_path/'new')
    assert evidence['binary_sha256']==saved['binary_sha256']
    assert evidence['regenerated_context_sha256']==record['files']
    assert evidence['prior_smokes']=='HISTORICAL_NOT_RERUN'


@pytest.mark.parametrize('kind',['binary','code','dockerfile','smoke','inventory'])
def test_bad_evidence_refused(candidate,tmp_path,kind):
    path,context,report=candidate
    if kind=='binary':(path.parent/'seh-native.bin').write_bytes(b'\x7fELFdifferent')
    elif kind=='code':(context/'service.bend').write_text('invalid',encoding='utf-8')
    elif kind=='dockerfile':(context/'Dockerfile').write_text('FROM scratch',encoding='utf-8')
    elif kind=='smoke':report['smoke_cases'][1]['candidate']['result']={};path.write_text(json.dumps(report),encoding='utf-8')
    else:report['policy_linkage']['files'].pop('PROOF.bend');path.write_text(json.dumps(report),encoding='utf-8')
    with pytest.raises((ProofError,TranslationError)):v.replay_context(ROOT,path,tmp_path/'new')


@pytest.mark.parametrize('output,exit,expected',[
    ("SEH_LEAN_VERSION=Lean (version 4.34.0, x)\n'SEHLedger.ledger_reachable_safe' depends on axioms: [propext, Classical.choice, Quot.sound]\nSEH_LEDGER_LEAN_VERIFIED\n",0,'KERNEL_VERIFIED_ABSTRACT_LEDGER'),
    ("SEH_LEAN_VERSION=Lean (version 4.34.0, x)\n'SEHLedger.ledger_reachable_safe' depends on axioms: [sorryAx]\nSEH_LEDGER_LEAN_VERIFIED\n",0,'FAILED_OR_UNAVAILABLE'),
    ('SEH_LEDGER_LEAN_VERIFIED\n',0,'FAILED_OR_UNAVAILABLE'),
    ("SEH_LEAN_VERSION=Lean (version 4.34.0, x)\n'SEHLedger.ledger_reachable_safe' does not depend on any axioms\nSEH_LEDGER_LEAN_VERIFIED\n",1,'FAILED_OR_UNAVAILABLE')])
def test_lean_verdict_requires_kernel_output(tmp_path,monkeypatch,output,exit,expected):
    file=tmp_path/'Ledger.lean';file.write_text('test')
    monkeypatch.setattr(v.subprocess,'run',lambda *a,**k:subprocess.CompletedProcess([],exit,output.encode(),b''))
    assert v.lean_check(file,ARGS)['status']==expected


def test_cbmc_unavailable_and_missing_properties(tmp_path,monkeypatch):
    file=tmp_path/'test.c';file.write_text('test')
    monkeypatch.setattr(cb.subprocess,'run',lambda *a,**k:subprocess.CompletedProcess([],127,b'',b'CBMC_NOT_FOUND'))
    assert cb.check(file,tmp_path,ARGS)['status']=='UNAVAILABLE'
    monkeypatch.setattr(cb.subprocess,'run',lambda *a,**k:subprocess.CompletedProcess([],0,b'[{"cProverStatus":"success"}]',b''))
    assert cb.check(file,tmp_path,ARGS)['status']=='FAILED_OR_INCOMPLETE'


def test_image_bytes_are_extracted_not_executed(tmp_path,monkeypatch):
    fake=Mock(token='abc');fake.cleanup.return_value=[]
    data=b'\x7fELFfixture'
    def call(*args,**kwargs):
        if args[0]=='cp':Path(args[2]).write_bytes(data)
        return SimpleNamespace(stdout=IMAGE)
    fake.call.side_effect=call;monkeypatch.setattr(v,'Docker',lambda *a:fake)
    assert v.image_identity(IMAGE,hashlib.sha256(data).hexdigest(),tmp_path,ARGS)['status']=='VERIFIED_ARTIFACT_IDENTITY_ONLY'
    assert not any(c.args[0] in ('run','start','exec') for c in fake.call.call_args_list)
    assert v.image_identity(IMAGE,'0'*64,tmp_path,ARGS)['status']=='FAILED'


def test_no_partial_evidence_promotes_service(candidate,tmp_path,monkeypatch):
    path,_,_=candidate
    monkeypatch.setattr(v,'lean_check',lambda *a:{'status':'KERNEL_VERIFIED_ABSTRACT_LEDGER'})
    monkeypatch.setattr(v,'cbmc_check',lambda *a:{'status':'VERIFIED_CONCRETE_SERIAL_LEDGER'})
    monkeypatch.setattr(v.native,'preflight',lambda *a,**k:SimpleNamespace(ready=True,detail='bend 2.0.40'))
    monkeypatch.setattr(v,'_run_verdict',lambda *a:subprocess.CompletedProcess([],0,'ALL PROOFS CHECK\n',''))
    monkeypatch.setattr(v,'image_identity',lambda *a:{'status':'VERIFIED_ARTIFACT_IDENTITY_ONLY'})
    report=v.verify(ROOT,path,tmp_path/'verify',ARGS)
    assert report.get('source_integrity')=='PASS',report.get('error')
    assert report['gate']=='NOT_VERIFIED' and report['production_promotion'] is False
    assert all(row['status']=='NOT_ESTABLISHED' for row in report['obligations'].values())
