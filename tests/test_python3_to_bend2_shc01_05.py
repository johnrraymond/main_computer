"""Cumulative general compiler feature tests; native checks are separate."""
import pytest
from tools.python3_to_bend2 import translate, TranslationError
from tools.python3_to_bend2.compiler_semantics_gate import run, compare, CASES
from tools.python3_to_bend2.module_state import lower
from tools.python3_to_bend2.project import ProjectLinker


def test_feature_gate_emits_all_without_claiming_native(tmp_path):
    r=run(tmp_path/'features',source_only=True)
    assert r['status']=='SOURCE_EMISSION_PASS_NATIVE_NOT_REQUESTED'
    assert r['total']==len(CASES)==23 and r['native_matches']==0
    assert all(c['bend_sha256'] for c in r['cases'])


def test_module_state_transform_preserves_order_and_alias():
    source='''items=[1,2]
alias=items
base=2
scale=base*4
def add(n:int)->int:
    alias.append(n)
    return len(items)
def main()->int:
    return add(3)+len(alias)+scale
'''
    original={}; transformed={}
    exec(source,original)
    exec(lower(source,'fixture.py'),transformed)
    assert original['main']()==transformed['main']()==14


def test_package_mutable_from_import_refused(tmp_path):
    (tmp_path/'mod.py').write_text('items=[1,2]\n')
    p=tmp_path/'entry.py';p.write_text('from mod import items\ndef main()->int:\n    return len(items)\n')
    with pytest.raises(TranslationError): ProjectLinker(tmp_path,p).flatten()


@pytest.mark.parametrize('source',[
    'def f(x:int,/)->int:\n    return x\ndef main()->int:\n    return f(x=1)\n',
    'def f(x:int=1)->int:\n    return x\ndef main()->int:\n    return f(**{"x":2})\n',
    'import threading\ndef main()->int:\n    lock=threading.Lock()\n    with lock:\n        lock.release()\n    return 1\n',
    'import threading\ndef main()->int:\n    lock=threading.Lock()\n    alias=lock\n    with lock:\n        with alias:\n            return 1\n    return 0\n',
    'import json\ndef main()->str:\n    try:\n        return json.dumps(json.loads("{}"))\n    except ValueError:\n        return "bad"\n',
    'from dataclasses import dataclass\n@dataclass\nclass A:\n    x:list[int]=[1]\ndef main()->int:\n    return len(A().x)\n',
])
def test_unsupported_semantics_refuse(source):
    with pytest.raises(TranslationError): translate(source,'fixture.py',show_return=True)


def test_differential_never_accepts_wrong_result():
    ok={'exit':0,'stdout':'1\n','stderr':''}
    assert compare(ok,ok,False)
    assert not compare(ok,{**ok,'stdout':'2\n'},False)
    assert not compare(ok,{**ok,'exit':1},False)
    assert not compare(ok,{**ok,'stderr':'unexpected'},False)
