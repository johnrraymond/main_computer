import ast
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from tools.python3_to_bend2.proof_operations import inventory, Lowerer
from tools.python3_to_bend2.proof_system import ProofError, parse, python_evidence
from tools.python3_to_bend2.proof_gate import bundle_content, make_bundle, verify_bundle, run_case, main, digest
from tools.python3_to_bend2.native_execution import Preflight
from tools.python3_to_bend2.proof_audit import census

WORK = inventory()
SOURCE = WORK[0][1]
IMPORTS = '''from tools.python3_to_bend2.proof_operations import operation
from tools.python3_to_bend2.proof_system import Nat, theorem, assume, prove
'''


def small(body, law='prove(f(flag, n) == n)'):
    import textwrap
    return IMPORTS+'\n@operation\ndef f(flag: bool, n: Nat) -> Nat:\n'+textwrap.indent(textwrap.dedent(body).strip(),'    ')+'\n\n@theorem\ndef check(flag: bool, n: Nat):\n    '+law+'\n'


def test_operation_bundle():
    b,s,l,f=bundle_content(SOURCE)
    assert len(l)==17 and all(not x['counterexamples'] and x['nonvacuity_observed'] for x in l)
    meta=json.loads(f['operational_mapping.json'])
    assert meta['original_python_comparisons']==466
    assert len(meta['functions'])==12
    assert meta['universal_python_semantic_preservation']=='NOT_PROVED'
    assert meta['concurrent_execution']=='UNSUPPORTED'
    features={x for m in meta['functions'] for x in m['features']}
    assert {'aliasing','collection_pop','collection_copy','bounded_range_loop','explicit_exception','exception_cleanup','subscript_assignment','loop_control','pure_call'}<=features
    assert len(json.loads(f['finite_correspondence.json']))==4
    assert '@unsafe' not in f['PROOF.bend']
    assert f['execution.bend'].startswith(f['PROOF.bend'])
    assert parse(f['projected.py'])==b


@pytest.mark.parametrize('name,source,expected',WORK[1:],ids=[r[0] for r in WORK[1:]])
def test_controls(name,source,expected):
    if expected=='unsupported':
        with pytest.raises(ProofError): bundle_content(source)
    else:
        _,_,laws,_=bundle_content(source)
        assert any(l['counterexamples'] for l in laws)
        assert all(l['nonvacuity_observed'] for l in laws)


@pytest.mark.parametrize('body',[
    '''
    q = [n]
    a = q
    a[0] = n + 1
    a[0] = n
    return q[0]
    ''',
    '''
    q = {'x': n}
    a = q.copy()
    q['x'] = 0
    return a.get('x', 0)
    ''',
    '''
    q = [n]
    if flag:
        q.append(1)
        q.pop(1)
    return q[0]
    ''',
    '''
    try:
        if flag:
            raise ValueError()
    except ValueError:
        n += 0
    else:
        n *= 1
    finally:
        n += 0
    return n
    ''',
    '''
    try:
        return n
    finally:
        n = 0
    ''',
    '''
    try:
        raise ValueError()
    finally:
        return n
    ''',
    '''
    try:
        try:
            raise RuntimeError()
        finally:
            n += 0
    except RuntimeError:
        return n
    ''',
    '''
    for i in range(0):
        n += 1
    else:
        n += 0
    return n
    ''',
    '''
    for i in range(2):
        try:
            if flag:
                break
            continue
        finally:
            n += 0
    return n
    ''',
    '''
    x = 0
    for i in range(2, 6, 2):
        x += i
    if x == 6:
        return n
    return 0
    ''',
    '''
    d = {}
    if flag:
        d['k'] = n
    if 'k' in d:
        return d['k']
    return n
    ''',
    '''
    if flag:
        return n
    n += 0
    return n
    ''',
    '''
    q = [n]
    removed = q.pop(0)
    return removed
    ''',
])
def test_original_vs_lowered_semantics(body):
    _,_,laws,_=bundle_content(small(body))
    assert not laws[0]['counterexamples']


@pytest.mark.parametrize('body',[
    'return open("unsafe")',
    'while flag:\n    pass\nreturn n',
    'return n - 1',
    'return n + flag',
    'q = [n]\nreturn q',
    'q = [n]\nreturn q[n]',
    'q = []\nreturn q[0]',
    'q = {}\nreturn q["x"]',
    'q = []\nq.append(q)\nreturn n',
    'for i in range(17):\n    pass\nreturn n',
    'for i in range(n):\n    pass\nreturn n',
    'raise ValueError()',
    'try:\n    raise ValueError()\nexcept Exception:\n    return n',
    'range = n\nreturn n',
    'x = f(flag,n)\nreturn x',
    'x = {}\nx.key = n\nreturn n',
    'with flag:\n    pass\nreturn n',
    'return True',
    'if flag:\n    return n',
    'global x\nreturn n',
    'if False:\n    import os\nreturn n',
    'x = n\n'+('x += x\n'*30)+'return x',
])
def test_refusal(body):
    with pytest.raises((ProofError,SyntaxError)): bundle_content(small(body))


def test_original_comparison_detects_lowering_error():
    source=small('return n')
    lo=Lowerer(source); lowered=lo.lower().replace('return n\n','return n + 1\n')
    book=parse(lowered); samples,laws=python_evidence(lowered,book)
    with pytest.raises(ProofError,match='original Python / operational IR mismatch'):
        lo.check_original(book,samples,laws)


def test_bundle_tampering(tmp_path):
    dest=tmp_path/'case'; _,_,_,manifest=make_bundle(SOURCE,dest)
    verify_bundle(dest,manifest)
    p=dest/'operational_mapping.json'; p.write_text('{}\n'); manifest[p.name]=digest(p.read_bytes())
    with pytest.raises(ProofError,match='bundle mismatch'): verify_bundle(dest,manifest)


def cp(code,stdout='',stderr=''):
    return subprocess.CompletedProcess([],code,stdout,stderr)


def test_gate_requires_native_and_kernel(tmp_path):
    entry=run_case('ops',SOURCE,tmp_path/'notready',bend='bend',wsl=False,timeout=1,ready=False)
    assert entry['status']=='NATIVE_TOOLCHAIN_UNAVAILABLE'
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(0,'ALL PROOFS CHECK\n')):
        with patch('tools.python3_to_bend2.proof_gate._run_native',return_value=(cp(0,'bad output\n'),'a'*64)):
            entry=run_case('ops',SOURCE,tmp_path/'wrong',bend='bend',wsl=False,timeout=1,ready=True)
    assert entry['status']=='NATIVE_DIFFERENTIAL_FAILED'


def test_mutation_must_reach_kernel(tmp_path):
    _,source,_=WORK[1]
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(1,stderr='SOME PROOFS FAIL\nError: expected n observed 1')):
        result=run_case('ops',source,tmp_path/'mut',bend='bend',wsl=False,timeout=1,ready=True,expected='false')
    assert result['status']=='VERIFIED_REJECTION'
    with patch('tools.python3_to_bend2.proof_gate._run_verdict',return_value=cp(1,stderr='BendTT infrastructure: kernel unavailable')):
        result=run_case('ops',source,tmp_path/'infra',bend='bend',wsl=False,timeout=1,ready=True,expected='false')
    assert result['status']!='VERIFIED_REJECTION'


def test_no_toolchain_cli_does_not_run_seh_campaign(tmp_path,monkeypatch,capsys):
    monkeypatch.chdir(tmp_path)
    with patch('tools.python3_to_bend2.proof_gate.native.preflight',return_value=Preflight(False,'missing')):
        assert main(['operations'])==2
    out=capsys.readouterr().out
    assert 'PY_BEND_OPERATIONS_PROGRESS 12/12' in out
    assert 'PY_BEND_OPERATIONS_GATE NOT_VERIFIED' in out
    assert 'seh_sys_mut' not in out


def test_census_no_import_execution(tmp_path):
    p=tmp_path/'pkg'; p.mkdir()
    (p/'__init__.py').write_text('raise RuntimeError()\n')
    (p/'entry.py').write_text('from . import worker\nimport json\nasync def run():\n    await worker.send()\n')
    (p/'worker.py').write_text('import pkg.entry\nasync def send():\n    pass\n')
    r=census(tmp_path,p/'entry.py')
    assert r['status']=='STATIC_CENSUS_COMPLETE' and r['module_count']==3
    assert r['counts']['await']==1 and r['counts']['raise']==1
    assert 'json' in r['external_imports'] and r['proof_status']=='NOT_ESTABLISHED'
    assert r['translation_status']=='NOT_RUN'
    assert census(tmp_path,p/'entry.py',max_modules=1)['status']=='PARTIAL'
    with pytest.raises(ValueError): census(p,tmp_path/'outside.py')
