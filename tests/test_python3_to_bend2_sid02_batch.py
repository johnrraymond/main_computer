"""Closed-world immediate map consumer and explicit callback boundaries."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError


def test_immediate_map_set():
    source = 'def f(values):\n    return set(map(str, values))\n'
    code = Compiler(source, 'fixture.py').compile(cases=[])
    assert 'str' in code and 'set' in code
    with pytest.raises(TranslationError):
        Compiler('def f(values):\n    return map(str, values)\n', 'fixture.py').compile(cases=[])


def test_optional_callable_field():
    source = '''from __future__ import annotations
from typing import Any, Callable
class Service:
    def __init__(self, provider: Callable[[], Any] | None = None):
        self.provider = provider
    def status(self):
        if self.provider is None:
            return 'unavailable'
        return self.provider()
def main():
    print(Service(lambda: 'ready').status())
'''
    code = Compiler(source, 'fixture.py').compile(service_entry=True)
    assert 'SOCallback.call0' in code


def test_map_with_generator_runtime():
    source = 'def g():\n    yield 1\ndef f(values):\n    return set(map(str, values))\n'
    c = Compiler(source, 'fixture.py')
    c.compile(cases=[])
    assert c.generator_runtime


@pytest.mark.parametrize('expression', ['ValueError', 'ValueError()'])
def test_empty_valueerror(expression):
    source = 'def f():\n    try:\n        raise '+expression+'\n    except ValueError as exc:\n        return (str(exc), exc.args)\n'
    code = Compiler(source, 'fixture.py').compile(cases=[])
    assert 'source_error:ValueError' in code


@pytest.mark.parametrize('name', ['min','max'])
def test_variadic_numeric_extrema(name):
    source = 'def f(a,b,c,d):\n    return '+name+'(a,b,c,d)\n'
    code = Compiler(source, 'fixture.py').compile(cases=[])
    assert code.count('"'+name+'"') == 3
