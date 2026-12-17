"""Native numeric abs, including the exact integer and finite binary64 domains."""
import struct
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store


def test_abs_source_lowering():
    source = '''def identity_matches(actual, expected):
    return abs(actual - expected) <= 0.01
'''
    code = Compiler(source, 'abs_fixture.py').compile(cases=[('identity_matches', [1.0, 1.005])])
    assert 'Service.raw("abs",' in code


@pytest.mark.parametrize('expr', ['abs()', 'abs(1, 2)', 'abs(x=1)', 'abs(*[1])'])
def test_invalid_arity_refused(expr):
    with pytest.raises(TranslationError):
        Compiler('def f():\n    return '+expr+'\n', 'abs_fixture.py').compile(cases=[('f', [])])


def test_reserved_builtin():
    # The service compiler reserves module-level builtin names consistently.
    with pytest.raises(TranslationError, match='reserved module binding abs'):
        Compiler('def abs(x):\n    return x+1\n', 'abs_fixture.py')


def test_native_abs(native_store):
    c = native_store
    def check(ref, expected):
        assert c('probe', c('abs', ref)) == expected
    for x in (0, 1, -1, -(2**63), 2**63, -(10**255), 10**255, -10**100):
        check(c('integer', str(x)), f'OK:I{abs(x)};')
    for x in (False, True):
        check(c('true' if x else 'false'), f'OK:I{int(x)};')
    for x in (-0.0, 0.0, -1.25, 1.25, -5e-324, -1e308):
        check(c('float_bits', struct.pack('>d', x).hex()), 'OK:F'+struct.pack('>d', abs(x)).hex()+';')
    for x in (3+4j, -3-4j, 0j, 1e308+1e-308j, 1e-300+0j):
        check(c('complex_bits', struct.pack('>dd', x.real, x.imag).hex()), 'OK:F'+struct.pack('>d', abs(x)).hex()+';')
    huge = c('complex_bits', struct.pack('>dd', 1.7e308, 1.7e308).hex())
    assert c('probe', c('abs', huge)).startswith('ERR:OverflowError:')
    for ref in (c('none'), c('text','-3'), c('list')):
        assert c('probe', c('abs', ref)).startswith('ERR:TypeError:')
