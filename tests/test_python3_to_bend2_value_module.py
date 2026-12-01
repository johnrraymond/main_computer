import ast
from pathlib import Path
import pytest
from tools.python3_to_bend2 import TranslationError
from tools.python3_to_bend2.value_module import translate_module
from tools.python3_to_bend2.value_module_gate import MODEL, model_cases, run, match

ROOT=Path(__file__).resolve().parents[1]

def test_complete_real_model_module(tmp_path):
    path=ROOT/MODEL
    row=run(path,MODEL,tmp_path,source_only=True)
    code=(tmp_path/'program.bend').read_text(encoding='utf8')
    assert row['status']=='EMITTED' and row['native_matches']==0
    assert len(row['oracle'])==len(model_cases())==59
    assert any(x.startswith('ERR:ModelContractError:') for x in row['oracle'])
    assert any(x.startswith('OK:') for x in row['oracle'])
    for node in ast.parse(path.read_text(encoding='utf8')).body:
        if isinstance(node,ast.FunctionDef): assert 'def DExport.'+node.name+'(' in code
    assert 'Process.run(' not in code

@pytest.mark.parametrize('source',[
    'def f(x):\n    x.append(2)\n    return x\n',
    'def f():\n    import os\n    return 2\n',
    'import re\nR=re.compile(r"(?=a)a")\ndef f(x):\n    return R.fullmatch(x)\n',
    'def f(x: unknown()):\n    return x\n',
    'def f(x):\n    try:\n        x=2\n        raise ValueError("x")\n    except ValueError:\n        x=x+1\n    return x\n',
])
def test_reject_unsupported(source):
    with pytest.raises(TranslationError):translate_module(source)

def test_native_domain_errors_never_match_application_errors():
    assert not match('ERR:TypeError','ERR:NativeDomainError:unsupported')
    assert not match('ERR:ModelContractError:expected','ERR:ModelContractError:wrong')


def test_nat_arithmetic_in_emitted_module(tmp_path):
    # Bend 2 no longer accepts untyped arithmetic in expression positions.
    # Exercise the full runtime after match normalization/declaration ordering.
    run(ROOT/MODEL, MODEL, tmp_path, source_only=True)
    code = (tmp_path/'program.bend').read_text(encoding='utf8')
    assert 'Nat.add(count,1n)' in code
    assert 'count+1n' not in code
    assert 'case 1n+p:' in code  # This is a pattern, not arithmetic.
