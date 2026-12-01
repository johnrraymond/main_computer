"""Source-only regression checks; native acceptance remains a separate gate."""
import ast
import hashlib
from pathlib import Path
import pytest
from tools.python3_to_bend2 import TranslationError
from tools.python3_to_bend2.value_module import Compiler, translate_module
from tools.python3_to_bend2.value_module_gate import CREDIT, MODEL, credit_cases, model_cases, run
from tools.python3_to_bend2.value_match import lower_value_matches, value_linearity_violations, match_structure_violations

ROOT=Path(__file__).resolve().parents[1]


def test_credit_units_entire_unchanged_module(tmp_path):
    source=ROOT/CREDIT
    before=source.read_bytes()
    row=run(source,CREDIT,tmp_path,source_only=True)
    code=(tmp_path/'program.bend').read_text(encoding='utf8')
    assert row['status']=='EMITTED' and row['native_matches']==0
    assert row['source_sha256']==hashlib.sha256(before).hexdigest()
    assert source.read_bytes()==before
    funcs={n.name for n in ast.parse(before).body if isinstance(n,ast.FunctionDef)}
    assert len(funcs)==10
    assert {c[0] for c in credit_cases()}==funcs
    assert len(row['oracle'])==len(credit_cases())==119
    assert not match_structure_violations(code)
    assert all('def DExport.'+name+'(' in code for name in funcs)
    assert 'DC.precision_shift(' in code and 'DC.half_even(' in code
    assert 'Process.run(' not in code and 'Python' not in code.split('def main()')[-1]
    expected={tuple([c[0],repr(c[1]),repr(c[2] if len(c)==3 else {})]):out for c,out in zip(credit_cases(),row['oracle'])}
    assert expected[('credit_decimal_text_to_wei',repr(('1e-19',)),repr({}))]=='OK:I1;'
    assert expected[('credit_decimal_text_to_wei',repr(('1e-19',)),repr({'round_up':False}))].startswith('ERR:CreditUnitError:')
    assert expected[('credit_wei_product',repr((2**96,2**96)),repr({}))]==f'OK:I{2**192};'


def test_previous_certified_model_emission_unchanged():
    # Fingerprint from the native 59/59 PASS acceptance (2026-11-30).
    code=translate_module((ROOT/MODEL).read_text(encoding='utf8'),MODEL,cases=model_cases())
    assert hashlib.sha256(code.encode()).hexdigest()=='46b7cf8d08a53a67a73b0aeab1faea08b9ae6e5cee5cbc2e00979af4fe1759dc'


def test_argument_binding_evaluation_order_and_definition_time_defaults():
    source='''BASE=7
def f(a,/,b=BASE,*,c=3):
    return a+b*c
def g():
    return f(2,c=10,b=5)
'''
    compiler=Compiler(source);compiler.scan()
    binder=compiler.bind(compiler.functions['f'],[None],['c','b'],compiler.tree)
    assert binder(['first','second','third'])==['first','third','second']
    assert compiler.bind(compiler.functions['f'],[None],[],compiler.tree)(['first'])==['first','DInt{PyPos{[7]}}','DInt{PyPos{[3]}}']
    code=translate_module(source,cases=[('f',[2],{'c':10,'b':5}),('g',[])])
    assert 'DN.binary(' in code
    assert not match_structure_violations(code)


@pytest.mark.parametrize('source',[
    'def f(a=[]):\n    return a\n',
    'def f(a,/,b=1):\n    return a\ndef g():\n    return f(a=1)\n',
    'def f(a,b=1):\n    return a\ndef g():\n    return f(1,2,b=3)\n',
    'def f(a,*,b):\n    return a\ndef g():\n    return f(1)\n',
    'def f(x):\n    try:\n        x=2\n        raise ValueError("bad")\n    except ValueError:\n        x=x+1\n    return x\n',
    'def f(x):\n    try:\n        x=2\n        raise ValueError("bad")\n    except ValueError:\n        y=4\n    return x\n',
    'def f():\n    try:\n        raise ValueError("bad")\n    except ValueError as e:\n        return str(e)\n',
    'from __future__ import annotations\nfrom decimal import Decimal,getcontext\ndef f():\n    return getcontext()\n',
    'from __future__ import annotations\nfrom decimal import Decimal\ndef f():\n    return [Decimal("1")]\n',
])
def test_new_unsupported_domains_fail_closed(source):
    with pytest.raises(TranslationError):translate_module(source)


def test_safe_handler_overwrite_and_cause_only_binding():
    source='''class E(ValueError):
    pass
def f(x):
    try:
        x=int(x)
    except ValueError:
        x=7
    return x
def g(x):
    try:
        return int(x)
    except ValueError as exc:
        raise E("invalid integer") from exc
'''
    code=translate_module(source,cases=[('f',['bad']),('g',['bad'])])
    assert 'DExport.f(' in code and 'DExport.g(' in code
    assert 'DN.int(' in code and 'invalid integer' in code
    assert not match_structure_violations(code)


def test_both_new_runtimes_pass_structural_normalization():
    from tools.python3_to_bend2.value_module import RUNTIME
    source=RUNTIME.read_text(encoding='utf8').replace('  DMatch{value: String}','  DMatch{value: String}\n  DDecimal{coefficient: PyInt, exponent: PyInt}\n  DDecimalSpecial{}')
    source+='\n'+RUNTIME.with_name('value_numeric.bend').read_text(encoding='utf8')+'\n'+RUNTIME.with_name('value_decimal.bend').read_text(encoding='utf8')
    normalized=lower_value_matches(source)
    assert not value_linearity_violations(normalized)
    assert not match_structure_violations(normalized)
