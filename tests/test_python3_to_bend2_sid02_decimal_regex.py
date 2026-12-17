"""Fullmatch-only noncapturing decimal-run grammar, with Python 3.12 Unicode parity."""
import re
import unicodedata

import pytest
from tools.python3_to_bend2.service_objects import Compiler, reviewed_fullmatch_regex
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

PATTERN = r'S-1-\d+(?:-\d+){2,}'


def test_source():
    for pattern in (PATTERN, r'ID:\d+(?:-\d+){1,}', r'A/\d+(?:-\d+){999,}'):
        assert reviewed_fullmatch_regex(pattern)
        assert 'regex_fullmatch' in Compiler(f'import re\ndef f(x):return re.fullmatch({pattern!r},x)', 'fixture.py').compile(cases=[])
    for pattern in (PATTERN.encode(), r'S-1-\d+(-\d+){2,}', r'S-1-\d+(?:-\d+){0,}', r'S-1-\d+(?:-\d+){1000,}', PATTERN+'$', r'S-1-\d+(?:-\d+){2,3}'):
        assert not reviewed_fullmatch_regex(pattern)
        with pytest.raises(TranslationError):
            Compiler(f'import re\ndef f(x):return re.fullmatch({pattern!r},x)', 'fixture.py').compile(cases=[])
    for method, args in [('match', ',x'), ('search', ',x'), ('compile', '')]:
        with pytest.raises(TranslationError):
            Compiler(f'import re\ndef f(x):return re.{method}({PATTERN!r}{args})', 'fixture.py').compile(cases=[])


def test_native_decimal_runs(native_store):
    c = native_store
    def op(cmd,*args): return c(cmd, ','.join(args))
    def result(cmd,*args): return c('probe', op(cmd,*args))
    def value(s): return c('text_hex', s.encode().hex())
    def check(pattern, samples):
        p = value(pattern)
        for s in samples:
            expected = re.fullmatch(pattern,s)
            r = op('regex_fullmatch',p,value(s))
            assert result('isnone',r) == ('OK:B0;' if expected else 'OK:B1;'), (pattern,s)
            assert result('truth',r) == ('OK:B1;' if expected else 'OK:B0;'), (pattern,s)
            if expected:
                assert result('regex_group',r,c('integer','0')) == c('probe',value(s))
                assert result('regex_group',r,c('integer','1')).startswith('ERR:IndexError:')
    samples = ['', 'S-1-5-21-0', 'S-1-5-21-0-000', 'S-1-5-21', 'S-1-5-21-', 'S-1--5-21-0', 'S-2-5-21-0', 's-1-5-21-0', 'S-1-5-21-0\n', 'S-1-5-21-0\0', 'S-1-5-21-0\0abc', 'S-1-5-21-0 ', 'S-1-²-21-0', 'S-1-½-21-0', 'S-1-一-21-0']
    # Every decimal block plus nondecimal neighbors in the pinned Unicode database.
    if unicodedata.unidata_version == '15.1.0':
        for cp in range(0x110000):
            if unicodedata.category(chr(cp))=='Nd' and unicodedata.decimal(chr(cp))==0:
                samples.extend('S-1-'+chr(cp+j)+'-21-0' for j in range(-1,11) if 0<=cp+j<0x110000)
    else:
        samples += ['S-1-١-２-३','S-1-𝟡-２-३']
    check(PATTERN,samples)
    check(r'ID:\d+(?:-\d+){1,}', ['ID:1-2','ID:1','ID:1-2-3','ID:١-２','ID:1-'])
    check(r'X\d+(?:-\d+){3,}', ['X1-2-3','X1-2-3-4','X1-2-3-4-5'])
    assert result('regex_fullmatch',value(PATTERN),c('bytes',b'S-1-5-21-0'.hex())).startswith('ERR:TypeError:')
    assert result('regex_compile',value(PATTERN)).startswith('ERR:ValueError:')
    assert result('regex_fullmatch',value(r'S-1-\d+(?:-\d+){0,}'),value('S-1-5')).startswith('ERR:ValueError:')
