"""Regression checks for Bend 2 scrutinee form and binder ordering."""
from pathlib import Path
import re

import pytest

from tools.python3_to_bend2.value_match import (
    computed_matches, lower_value_matches, match_structure_violations,
)
from tools.python3_to_bend2.value_module import RUNTIME, translate_module
from tools.python3_to_bend2.value_module_gate import MODEL, model_cases

ROOT = Path(__file__).resolve().parents[1]


def test_entire_runtime_lifted():
    source = RUNTIME.read_text(encoding='utf8')
    old = computed_matches(source)
    assert len(old) == 24
    code = lower_value_matches(source)
    assert not computed_matches(code)
    assert len(re.findall(r'(?m)^(?:@unsafe )?def DMatchLift\.h\d+\(', code)) == 28
    assert not match_structure_violations(code)
    for _, subject in old:
        # All original tests are still present as arguments, rather than
        # being replaced by a constant, duplicated, or dropped.
        assert code.count(subject) == source.count(subject)
    assert lower_value_matches(code).strip() == code.strip()


def test_typed_nested_capture_and_lazy_branch():
    source = '''def D.test(+env: List<&2,DValue>,+v: DValue,unused: String) -> DResult:
  match D.truth(v):
    case True{}:
      match D.lookup(env,v):
        case Some{v}:
          DOk{v}
        case None{}:
          DOk{DNone{}}
    case False{}:
      DOk{v}
'''
    # The lookup signature belongs to the closed runtime; provide it here.
    source += '''\ndef D.lookup(env: List<&2,DValue>,key: DValue) -> Maybe<&2,DValue>:
  None{}
'''
    source += '''\ndef D.truth(v: DValue) -> Bool:
  True{}
'''
    code = lower_value_matches(source)
    assert not computed_matches(code)
    assert 'DMatchLift.h1(match_value_2: Maybe<&2,DValue>) -> DResult:' in code
    assert 'DMatchLift.h3(match_value_4: Bool,+env: List<&2,DValue>,+v: DValue) -> DResult:' in code
    assert 'case True{}:\n      DMatchLift.h1(D.lookup(env,v))\n    case False{}:\n      DOk{v}' in code
    assert code.count('D.lookup(env,v)') == 1
    assert 'DMatchLift.h3(D.truth(v),env,v)' in code
    assert 'unused: String' in code and 'unused)' not in code


def test_constructor_scrutinee_and_hygienic_names():
    source = '''def DMatchLift.h1(+match_value_2: DValue) -> DResult:
  match DOk{DList{[match_value_2]}}:
    case DOk{DList{xs}}:
      DOk{DList{xs}}
    case _:
      DErr{"TypeError","bad"}
'''
    code = lower_value_matches(source)
    assert not computed_matches(code)
    assert code.count('def DMatchLift.h1(') == 1
    assert 'DMatchLift.h2(DOk{DList{[match_value_2]}})' in code
    assert 'DMatchLift.h2(match_value_3: DResult)' in code


@pytest.mark.parametrize('source', [
    'def f(x: DValue) -> DResult:\n  match Unknown.call(x):\n    case _:\n      DOk{x}\n',
    'def f(x: DResult) -> DResult:\n  match x:\n    case Unknown{v}:\n      DOk{v}\n',
    'def f(x: DResult) -> DResult:\n  match x:\n    case DOk{a,b}:\n      DOk{a}\n',
])
def test_unknown_shapes_fail_closed(source):
    with pytest.raises(ValueError):
        lower_value_matches(source)


def test_actual_model_module_all_branches_lowered():
    path = ROOT / MODEL
    source = path.read_text(encoding='utf8')
    code = translate_module(source, MODEL, cases=model_cases())
    assert not computed_matches(code)
    assert len(re.findall(r'(?m)^(?:@unsafe )?def DMatchLift\.h\d+\(', code)) > 24
    assert not match_structure_violations(code)
    assert code.count('IO.write(D.probe(DExport.') == 59
    assert 'Process.run(' not in code
    assert code == translate_module(source, MODEL, cases=model_cases())


def test_nested_earlier_binder_actual_runtime_regression():
    # Exact pattern responsible for the native D.member failure.
    source = """def D.member(+value: DValue,receiver: DValue) -> DResult:
  match receiver:
    case DStr{s}:
      match value:
        case DStr{part}:
          DOk{DStr{s}}
        case _:
          DErr{"TypeError","string membership requires string"}
    case _:
      DOk{value}
"""
    assert not computed_matches(source)
    assert match_structure_violations(source) == [(4, 'match value:')]
    code = lower_value_matches(source)
    assert not match_structure_violations(code)
    assert 'case DStr{s}:\n      DMatchLift.h1(value,s)' in code
    assert 'def DMatchLift.h1(+match_value_2: DValue,s: String)' in code
    assert 'case DStr{part}:\n      DOk{DStr{s}}' in code
    assert lower_value_matches(code) == code


def test_reversed_multi_match_keeps_pattern_and_argument_order():
    source = """def f(a: DValue,b: Bool) -> DResult:
  match b a:
    case True{} DStr{s}:
      DOk{DStr{s}}
    case _ _:
      DOk{DNone{}}
"""
    assert match_structure_violations(source)
    code = lower_value_matches(source)
    assert not match_structure_violations(code)
    assert 'DMatchLift.h1(b,a)' in code
    assert 'def DMatchLift.h1(match_value_2: Bool,match_value_3: DValue)' in code
    assert 'match match_value_2 match_value_3:' in code
    assert 'case True{} DStr{s}:' in code


def test_repeated_shared_subject_preserves_original_value():
    source = """def f(+x: DValue) -> DResult:
  match x:
    case DStr{s}:
      match x:
        case DStr{t}:
          DOk{DStr{t}}
        case _:
          DOk{DNone{}}
    case _:
      DOk{DNone{}}
"""
    code = lower_value_matches(source)
    assert not match_structure_violations(code)
    assert 'DMatchLift.h3(x,x)' in code
    assert 'def DMatchLift.h3(+match_value_4: DValue,+x: DValue)' in code
    assert 'DMatchLift.h1(x)' in code
    # Never silently duplicate an affine/unshared value.
    with pytest.raises(ValueError,match='duplicate unshared subject'):
        lower_value_matches(source.replace('+x:', 'x:'))


def test_nested_field_and_shadowing_are_normalized():
    source = """def f(x: DValue,y: String) -> DResult:
  match x:
    case DStr{y}:
      match y:
        case SNil{}:
          DOk{DNone{}}
        case SCon{c,rest}:
          DOk{DStr{rest}}
    case _:
      DOk{DStr{y}}
"""
    code = lower_value_matches(source)
    assert not match_structure_violations(code)
    assert 'case DStr{y}:\n      DMatchLift.h1(y)' in code
    assert 'def DMatchLift.h1(match_value_2: String)' in code
    assert lower_value_matches(code) == code


def test_local_statement_before_match_is_not_silently_accepted():
    source = """def f(x: DValue) -> DResult:
  y = x
  match y:
    case _:
      DOk{DNone{}}
"""
    assert match_structure_violations(source)
    with pytest.raises(ValueError,match='unsupported multiline'):
        lower_value_matches(source)


def test_linearity_gate_detects_actual_kind_consumption():
    from tools.python3_to_bend2.value_match import value_linearity_violations
    source = RUNTIME.read_text(encoding='utf8')
    assert 'def D.is_type(v: DValue,+kind: U32)' in source
    old = source.replace('def D.is_type(v: DValue,+kind: U32)',
                         'def D.is_type(v: DValue,kind: U32)')
    errors = value_linearity_violations(lower_value_matches(old))
    assert [e[1:] for e in errors] == [('D.is_type','kind','U32',2)]
    assert not value_linearity_violations(lower_value_matches(source))


def test_linearity_gate_separates_cases_and_ignores_string_literals():
    from tools.python3_to_bend2.value_match import value_linearity_violations
    source = '''def f(b: Bool,x: DValue) -> DResult:
  match b:
    case True{}:
      DOk{x}
    case False{}:
      DErr{"x x","x"}
'''
    assert not value_linearity_violations(source)
    assert not value_linearity_violations(source.replace('DErr{"x x","x"}', 'DOk{x}'))


def test_linearity_gate_detects_pattern_field_reuse_and_shadowing():
    from tools.python3_to_bend2.value_match import value_linearity_violations
    source = '''def f(v: DValue,+x: String) -> DResult:
  match v:
    case DStr{x}:
      DOk{DStr{x ++ x}}
    case _:
      DOk{DStr{x ++ x}}
'''
    assert [e[1:] for e in value_linearity_violations(source)] == [('f','x','String',2)]
    assert not value_linearity_violations(source.replace('DStr{x}:','DStr{+x}:'))


def test_linearity_gate_counts_consumed_scrutinee():
    from tools.python3_to_bend2.value_match import value_linearity_violations
    source = '''def f(v: DValue) -> DResult:
  match v:
    case _:
      DOk{v}
'''
    assert [e[1:] for e in value_linearity_violations(source)] == [('f','v','DValue',2)]


def test_linearity_gate_checks_lifted_continuation_calls():
    from tools.python3_to_bend2.value_match import value_linearity_violations
    source = '''def f(x: DValue) -> DResult:
  match D.truth(x):
    case True{}:
      DOk{x}
    case False{}:
      DOk{DNone{}}
def D.truth(v: DValue) -> Bool:
  True{}
'''
    assert [e[1:] for e in value_linearity_violations(lower_value_matches(source))] == [('f','x','DValue',2)]
    assert not value_linearity_violations(lower_value_matches(source.replace('f(x:', 'f(+x:')))
