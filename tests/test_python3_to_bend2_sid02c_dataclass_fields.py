"""SID02C: static dataclass field-key projection, not runtime Field objects."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError


def record_source(decorator='@dataclass(frozen=True)', fields='    alpha: int\n    beta: str = "x"\n', expr='set(cls.__dataclass_fields__)', method_body=None):
    body = method_body or f'        return {expr}\n'
    return ('from __future__ import annotations\nfrom dataclasses import dataclass, field\n'
            f'{decorator}\nclass Record:\n{fields}'
            '    @classmethod\n    def keys(cls):\n' + body +
            'def main():\n    return Record.keys()\n')


@pytest.mark.parametrize('decorator', ['@dataclass(frozen=True)', '@dataclass'])
@pytest.mark.parametrize('fields, expected', [
    ('    alpha: int\n    beta: str = "x"\n', {'alpha', 'beta'}),
    ('    items: list = field(default_factory=list)\n', {'items'}),
    ('', set()),
])
def test_projection_matches_python_and_existing_native_set_lowering(decorator, fields, expected):
    source = record_source(decorator, fields)
    namespace = {'__name__': 'builtins'}
    # Python's own dataclass implementation is the oracle. Its decorated
    # class need not be imported from or execute any application module.
    exec(compile(source, 'entry.py', 'exec'), namespace)
    assert namespace['main']() == expected
    reference = '{' + ', '.join(repr(k) for k in namespace['Record'].__dataclass_fields__) + '}' if expected else 'set()'
    actual = Compiler(source, 'entry.py').compile(entry=True)
    equivalent = Compiler(source.replace('set(cls.__dataclass_fields__)', reference), 'entry.py').compile(entry=True)
    assert actual == equivalent


def test_projection_keeps_extra_field_validation():
    source = record_source(method_body='        allowed = set(cls.__dataclass_fields__)\n        return set({"alpha": 1, "unexpected": 2}) - allowed\n')
    actual = Compiler(source, 'entry.py').compile(entry=True)
    equivalent = Compiler(source.replace('set(cls.__dataclass_fields__)', '{"alpha", "beta"}'), 'entry.py').compile(entry=True)
    assert actual == equivalent


@pytest.mark.parametrize('expr', ['cls.__dataclass_fields__', 'list(cls.__dataclass_fields__)', 'set(cls.__dataclass_fields__.values())', 'cls.__dataclass_fields__["alpha"]', 'set(cls.__dict__)', 'set(cls.__dataclass_fields__, 1)'])
def test_field_objects_and_other_class_metadata_do_not_escape(expr):
    with pytest.raises(TranslationError, match='class object escapes static classmethod'):
        Compiler(record_source(expr=expr), 'entry.py').compile(entry=True)


def test_non_dataclass_not_projected():
    source = record_source(decorator='', fields='')
    with pytest.raises(TranslationError, match='class object escapes static classmethod'):
        Compiler(source, 'entry.py').compile(entry=True)


def test_module_shadowed_set_not_projected():
    source = record_source().replace('@dataclass(frozen=True)', 'def set(x):\n    return x\n@dataclass(frozen=True)')
    with pytest.raises(TranslationError, match='duplicate or reserved module binding set|dataclass field-key projection requires builtin set'):
        Compiler(source, 'entry.py').compile(entry=True)


def test_local_shadowed_set_not_projected():
    source = record_source(method_body='        set = 1\n        return set(cls.__dataclass_fields__)\n')
    with pytest.raises(TranslationError, match='shadowed static binding|dataclass field-key projection requires builtin set'):
        Compiler(source, 'entry.py').compile(entry=True)


@pytest.mark.parametrize('body', [
    '        try:\n            raise ValueError("bad")\n        except ValueError as cls:\n            return set(cls.__dataclass_fields__)\n',
    '        import json as cls\n        return set(cls.__dataclass_fields__)\n',
    '        def cls():\n            return None\n        return set(cls.__dataclass_fields__)\n',
])
def test_receiver_rebinding_is_refused(body):
    with pytest.raises(TranslationError, match='classmethod receiver rebound'):
        Compiler(record_source(method_body=body), 'entry.py').compile(entry=True)


def test_field_projection_does_not_enable_nested_class_capture():
    source = record_source(method_body='        def nested():\n            return set(cls.__dataclass_fields__)\n        return nested()\n')
    with pytest.raises(TranslationError, match='class object escapes static classmethod'):
        Compiler(source, 'entry.py').compile(entry=True)
