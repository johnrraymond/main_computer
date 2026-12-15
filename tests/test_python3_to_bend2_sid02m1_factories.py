"""SID02M1 qualification: behavioral oracles and emission, not Bend execution."""
import sys
import textwrap
import types

import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError

SOURCE = '''
from __future__ import annotations
from dataclasses import dataclass, field, replace
import threading
EVENTS = []
VALUE = 17

def first():
    EVENTS.append('first')
    return []

def second():
    EVENTS.append('second')
    return {}

def explicit():
    EVENTS.append('explicit')
    return []

def explode():
    EVENTS.append('explode')
    raise ValueError('factory failure')

@dataclass
class Record:
    a: list = field(default_factory=first)
    b: dict = field(default_factory=second)
    c: int = field(default_factory=lambda: VALUE)
    lock: threading.RLock = field(default_factory=threading.RLock)
    condition: threading.Condition = field(default_factory=lambda: threading.Condition(threading.RLock()))

@dataclass
class Failing:
    a: list = field(default_factory=explode)
    b: dict = field(default_factory=second)

def main():
    VALUE = 99
    a = Record(a=explicit())
    b = Record()
    c = Record(**{'a': a.a, 'b': a.b, 'c': None})
    d = Record(*[a.a, a.b])
    e = replace(a)
    try:
        Failing()
    except ValueError:
        EVENTS.append('caught')
    try:
        Record(**{'unknown': 1})
    except TypeError:
        EVENTS.append('badargs')
    return (a.a is not b.a, a.b is not b.b, a.lock is not b.lock,
            a.condition is not b.condition, c.a is a.a, c.b is a.b,
            c.c is None, d.a is a.a, e.lock is a.lock, a.c, d.c, EVENTS)
'''
EXPECTED = (True, True, True, True, True, True, True, True, True, 17, 17,
            ['explicit', 'second', 'first', 'second', 'explode', 'caught', 'badargs'])


def oracle(source, name):
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    try:
        exec(compile(textwrap.dedent(source), name, 'exec'), mod.__dict__)
        return mod.main()
    finally:
        del sys.modules[name]


def test_factory_order_identity_and_errors_oracle():
    assert oracle(SOURCE, '_sid02m1_oracle') == EXPECTED


def test_factory_order_identity_and_errors_emission():
    code = Compiler(SOURCE, 'entry.py').compile(entry=True)
    for marker in ('call_bind', 'object:builtins.object', 'rlock', 'condition', 'record_replace', 'getg:entry.VALUE'):
        assert marker in code


def test_factory_defining_module_and_alias(tmp_path):
    (tmp_path / 'records.py').write_text('''from __future__ import annotations
from dataclasses import dataclass, field
from threading import RLock as Guard
VALUE = 7
@dataclass
class R:
    a: int = field(default_factory=lambda: VALUE)
    lock: Guard = field(default_factory=Guard)
''')
    source = '''from records import R
VALUE = 99
def main():
    a = R()
    b = R()
    return (a.a, b.a, a.lock is not b.lock)
'''
    code = Compiler(source, 'entry.py', project_root=tmp_path).compile(entry=True)
    assert 'getg:records.VALUE' in code
    assert 'getg:entry.VALUE' not in code
    assert 'rlock' in code


@pytest.mark.parametrize('factory', ['lambda required: required', 'list()', 'unknown', 'lambda: (x := 1)'])
def test_dynamic_or_unsupported_factory_refused(factory):
    source = f'''from __future__ import annotations
from dataclasses import dataclass, field
@dataclass
class R:
    a: list = field(default_factory={factory})
def main():
    r = R()
    return r.a
'''
    with pytest.raises(TranslationError):
        Compiler(source, 'entry.py').compile(entry=True)


def test_class_local_factory_refused():
    source = '''from __future__ import annotations
from dataclasses import dataclass, field
def make(): return []
@dataclass
class R:
    def make(self): return []
    a: list = field(default_factory=make)
def main():
    r = R()
    return r.a
'''
    with pytest.raises(TranslationError, match='class-local factory'):
        Compiler(source, 'entry.py').compile(entry=True)


def test_native_argument_binder_preserves_marker(native_store):
    c = native_store
    marker = c('object:builtins.object')
    key = c('text', 'value')
    row = c('tuple', ','.join((key, c('text', 'A'), c('true'), marker)))
    descriptor = c('tuple', row)
    pos, kw = c('list'), c('dict')
    missing = c('call_bind', ','.join((pos, kw, descriptor)))
    zero = c('integer', '0')
    default = c('index', missing + ',' + zero)
    assert c('flag', c('is', default + ',' + marker)) == '1'
    explicit = c('none')
    c('itemset', ','.join((kw, key, explicit)))
    bound = c('call_bind', ','.join((pos, kw, descriptor)))
    actual = c('index', bound + ',' + zero)
    assert c('flag', c('is', actual + ',' + marker)) == '0'
    assert c('probe', actual) == 'OK:N;'


# Reuse the established C runtime fixture; no alternative implementation.
from test_python3_to_bend2_service_objects import native_store  # noqa: E402,F401
