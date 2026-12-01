"""Shared language/runtime additions; source checks are not native proof."""
import pytest
from tools.python3_to_bend2 import translate,translate_project,TranslationError
from tools.python3_to_bend2.value_iteration_gate import run,CASES
from tools.python3_to_bend2.value_module import translate_module
from tools.python3_to_bend2.value_match import match_structure_violations
from tools.python3_to_bend2.module_state import lower


def test_value_iteration_full_fixture(tmp_path):
    row=run(tmp_path/'iteration',source_only=True)
    assert row['status']=='EMITTED' and row['native_matches']==0
    assert row['cases']==len(CASES)==33
    assert row['oracle'][:6]==['OK:I100;','OK:I100;','OK:I103;','OK:I3;','OK:I0;','ERR:TypeError']
    code=(tmp_path/'iteration/program.bend').read_text()
    assert not match_structure_violations(code)
    assert 'DFBreak{' in code and 'DI.dict_add(' in code
    assert 'DI.view(' in code and 'Process.run(' not in code


@pytest.mark.parametrize('source',[
    'def f(xs):\n    for x in xs:\n        xs.append(x)\n    return xs\n',
    'def f(xs):\n    return [x+y for x in xs for y in xs]\n',
    'def f(d):\n    return d.items()\n',
])
def test_iteration_refuses_unimplemented_domains(source):
    with pytest.raises(TranslationError):translate_module(source)


def test_runtime_initialization_once_in_source_order(monkeypatch):
    from pathlib import PurePosixPath
    import os
    source='''import os
from pathlib import PurePosixPath as P
BASE=os.getenv("MC_SHC_TEST_BASE","a/b")
TARGET=str(P(BASE)/"child")
def child()->str:
    return TARGET
def main()->str:
    return child()+child()
'''
    code=translate(source,show_return=True)
    assert 'PyHost.scalar_text' in code and 'PyModuleState' in code
    calls=[]
    def getenv(key,default):
        calls.append(key);return 'test/base'
    monkeypatch.setattr(os,'getenv',getenv)
    transformed={};exec(lower(source,'fixture.py'),transformed)
    assert transformed['main']()==str(PurePosixPath('test/base')/'child')*2
    assert calls==['MC_SHC_TEST_BASE']


def test_linked_initializer(tmp_path):
    (tmp_path/'lib.py').write_text('import os\nBASE=os.getenv("MC_SHC_TEST_BASE","a/b")\ndef child()->str:\n    return BASE\n')
    p=tmp_path/'entry.py';p.write_text('from lib import child\ndef main()->str:\n    return child()\n')
    assert 'PyModuleState' in translate_project(p,tmp_path,show_return=True)


def test_initializer_cannot_see_later_host_import():
    source='''BASE=os.getenv("MC_SHC_TEST_BASE","a/b")
import os
def main()->str:
    return BASE
'''
    with pytest.raises(TranslationError):translate(source)
