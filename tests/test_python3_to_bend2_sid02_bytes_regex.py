"""Byte-aware fullmatch over the existing reviewed native regex domain."""
import re
import pytest
from tools.python3_to_bend2.service_objects import Compiler, reviewed_fullmatch_regex
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store


def test_source():
    source = r'''import re
def matches(value):
    match = re.fullmatch(rb'[A-Za-z0-9_-]{64}\n', value)
    return match.group(0) if match else None
'''
    code = Compiler(source, 'fixture.py').compile(cases=[])
    assert 'regex_fullmatch' in code and 'regex_group' in code
    assert reviewed_fullmatch_regex(rb'[A-Za-z0-9_-]{64}\n')
    for pattern in (b'\xff', b'a\x00', rb'(a)', rb'a|b', rb'\d+'):
        assert not reviewed_fullmatch_regex(pattern)
        with pytest.raises(TranslationError):
            Compiler(f'import re\ndef f(x):return re.fullmatch({pattern!r},x)', 'fixture.py').compile(cases=[])


def test_native_bytes_and_text(native_store):
    c = native_store
    def op(cmd,*args): return c(cmd, ','.join(args))
    def probe(cmd,*args): return c('probe', op(cmd,*args))
    def value(x): return c('bytes',x.hex()) if isinstance(x,bytes) else c('text',x)
    def check(pattern, samples):
        p = value(pattern)
        for sample in samples:
            expected = re.fullmatch(pattern,sample)
            result = op('regex_fullmatch',p,value(sample))
            assert probe('isnone',result) == ('OK:B0;' if expected else 'OK:B1;'), (pattern,sample)
            assert probe('truth',result) == ('OK:B1;' if expected else 'OK:B0;')
            if expected:
                group = expected.group(0)
                assert probe('regex_group',result,c('integer','0')) == (f'OK:Y{len(group)}:{group.hex()}' if isinstance(group,bytes) else f'OK:S{len(group)}:{group}')
                assert probe('regex_group',result,c('integer','1')).startswith('ERR:IndexError:')
    key = b'Ab_-09'*10+b'1234'
    assert len(key)==64
    check(rb'[A-Za-z0-9_-]{64}\n', [key+b'\n',key,key+b'\r\n',key+b'\n\n',key+b'\n\0',key[:15]+b'\x00'+key[16:]+b'\n',key[:63]+b'\xff\n',key[:-1]+b'!\n',key+b'0\n',b'\n',b''])
    check(rb'a*', [b'',b'a',b'aaaa',b'a\0',b'\xff'])
    check(rb'a\r\t\n\Z', [b'a\r\t\n',b'a\r\t',b'a\r\t\n\n'])
    check(r'a\r\t\n\Z', ['a\r\t\n','a\r\t','a\r\t\n\n'])
    check(rb'\\n', [b'\\n',b'\n'])
    assert probe('regex_fullmatch',value(rb'a'),value('a')).startswith('ERR:TypeError:')
    assert probe('regex_fullmatch',value('a'),value(b'a')).startswith('ERR:TypeError:')
    assert probe('regex_fullmatch',value(b'a\0b'),value(b'a')).startswith('ERR:ValueError:')
    b = op('bytearray_construct', value(b'a'))
    result = op('regex_fullmatch',value(b'a'),b)
    assert probe('regex_group',result,c('integer','0'))=='OK:Y1:61'
