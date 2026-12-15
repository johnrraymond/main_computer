"""Differential tests for shared common-library lowering and native effects."""
import binascii
import csv
import html
import json
import math
import os
import re
import shlex
import shutil
import struct
import subprocess

import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.syntax import TranslationError
from tools.python3_to_bend2.service_objects_gate import oracle
from tools.python3_to_bend2.build import compile_native, unpack_native
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import csv, html, shlex, math, struct, binascii, re
from math import ceil as ceiling
from binascii import Error
from struct import error
from csv import Error as CSVError

def run():
    rows = list(csv.reader(['"a,b",c', 'x,"y""z"', '', ',']))
    try:
        struct.pack('>I', -1)
    except error:
        ok = True
    try:
        binascii.unhexlify('x1')
    except Error:
        invalid_hex = True
    try:
        list(csv.reader(['x\\ny']))
    except CSVError:
        invalid_csv = True
    return [rows, html.escape('<&>"'), html.escape("'", quote=False),
        shlex.split('a "b c"'), shlex.split('"a b" x', posix=False), shlex.quote("a'b"),
        ceiling(1.5), math.floor(-1.5), math.isfinite(2), math.fsum([1e16, 1., -1e16]),
        struct.unpack('>Q', struct.pack('>Q', 18446744073709551615))[0],
        binascii.hexlify(b'abc'), binascii.unhexlify('00ff'),
        re.search('ab', 'zab').group(0), re.match('ab', 'abcd').group(0),
        re.sub('ab', 'x', 'zabab'), ok, invalid_hex, invalid_csv]
'''


def test_common_source_emission():
    code = Compiler(SOURCE, 'common_fixture.py').compile(cases=[])
    for op in ('common_csv', 'common_html', 'common_split', 'common_quote',
               'common_math_ceil', 'common_math_floor', 'common_math_isfinite', 'common_math_fsum',
               'common_struct_pack8', 'common_struct_unpack8', 'common_hex', 'common_unhex',
               'common_regex_match', 'common_regex_search', 'common_regex_sub',
               'erris:CSVError', 'erris:StructError', 'erris:BinasciiError'):
        assert op in code
    a = assets(code)['native_scalar_effects.c']
    assert b'so_common_csv(' in a and b'#include "service_common.h"' not in a


@pytest.mark.parametrize('body', [
    "return csv.reader(['a'])", "return list(csv.reader(['a'], delimiter=';'))",
    "return shlex.split('a', comments=True)", "return struct.pack('<Q', 1)",
    "return re.search('(a|b)', 'a')", "return re.sub('a+', 'x', 'a')",
    "return re.sub('ab', r'\\1', 'ab')", "return math.sqrt(4)",
])
def test_unsupported_contracts_refused(body):
    with pytest.raises(TranslationError):
        Compiler('import csv, shlex, struct, re, math\ndef f():\n    '+body+'\n', 'common_fixture.py').compile(cases=[])


def test_native_common_libraries(native_store):
    c = native_store
    def op(name,*refs): return c(name, ','.join(refs))
    def value(x):
        if type(x) is float: return c('float_bits', struct.pack('>d',x).hex())
        if type(x) is int: return c('integer',str(x))
        if type(x) is list: return op('list',*(value(v) for v in x))
        return op('jsonloads',c('text',json.dumps(x,ensure_ascii=True)))
    def probe(ref): return op('probe',ref)
    def result(name,*refs): return probe(op(name,*refs))
    def eq(name,expected,*refs): assert result(name,*refs)==probe(value(expected)), (name,expected)
    # CSV, including default non-strict quote and line semantics.
    for lines in [[],[''],[','],['a,b'],['"a,b",c'],['"a""b",c'],[' a,"b"x'],['"a','b",c'],['"a\n','b",c'],['"a'],['a,'],['a,\r\n'],['\r\n'],['""'],['é,雪'],['"a,b"'],['a,,b'],['a,"b"']]:
        eq('common_csv',list(csv.reader(lines)),value(lines))
    assert result('common_csv',value(['a\nb'])).startswith('ERR:CSVError:')
    assert result('common_csv',value([1])).startswith('ERR:CSVError:')
    for s in ['', '<&>"\'','é & 雪','&amp;','hello\x00world']:
        for q in [True,False]: eq('common_html',html.escape(s,quote=q),value(s),value(q))
    for s in ['', 'abc', 'a b', "a'b", 'é', 'a\n', '$HOME', 'a\\b']:
        eq('common_quote',shlex.quote(s),value(s))
    for s in ['', 'a b', '"a b" c', "'a b' c", 'x"a b"', '"a"b', "''", 'a\\ b', 'a#b #x', '"x\\qy"', '"x\\\\y"', 'C:\\Users\\a "C:\\Program Files\\x"', 'é 雪']:
        for posix in (True,False):
            eq('common_split',shlex.split(s,posix=posix),value(s),value(posix))
    for s in ['"a','a\\']:
        assert result('common_split',value(s),value(True)).startswith('ERR:ValueError:')
    for x in [-1.5,1.5,-0.0,0,1,2**70,1e100]:
        for name,fn in [('ceil',math.ceil),('floor',math.floor),('isfinite',math.isfinite)]: eq('common_math_'+name,fn(x),value(x))
    for xs in [[],[1e16,1.,-1e16],[1e-100,1e100,-1e100], [0.1]*10, [2**53,1,-2**53],[-0.0], [1.0,2**-53,2**-54]]:
        eq('common_math_fsum',math.fsum(xs),value(xs))
    for sz,fmt in [(4,'>I'),(8,'>Q')]:
        for x in [0,1,2**(sz*8)-1,2**(sz*8-1)]:
            packed=op('common_struct_pack'+str(sz),value(x))
            assert probe(packed)==f'OK:Y{sz}:'+struct.pack(fmt,x).hex()
            assert result('index',op('common_struct_unpack'+str(sz),packed),value(0))==probe(value(x))
        for x in [-1,2**(sz*8)]: assert result('common_struct_pack'+str(sz),value(x)).startswith('ERR:StructError:')
    for data in [b'',b'abc',b'\x00\xff']:
        raw=op('common_unhex',value(data.hex()))
        assert probe(raw)==f'OK:Y{len(data)}:'+data.hex()
        assert result('common_hex',raw)==f'OK:Y{2*len(data)}:'+binascii.hexlify(data).hex()
    assert result('common_unhex',value('xz')).startswith('ERR:BinasciiError:')
    assert result('common_unhex',value('é')).startswith('ERR:ValueError:')
    assert result('common_csv',value(['a'*131073])).startswith('ERR:CSVError:')
    for pattern,text in [('ab','zab'),('[A-Z]+','xABCx'),('a+','aaa'),('a$','za\n'),('a\\Z','za\n'),('a*$','a\n')]:
        for name,fn in [('search',re.search),('match',re.match)]:
            r=op('common_regex_'+name,value(pattern),value(text)); expected=fn(pattern,text)
            if expected is None: assert probe(r)==probe(value(None))
            else: assert result('regex_group',r,value(0))==probe(value(expected.group(0)))
    eq('common_regex_sub','zxx',value('ab'),value('x'),value('zabab'))


def test_existing_factorial_normalizer_reused_in_mixed_math_module():
    compiler=Compiler('import math\ndef f(n):\n    return [math.factorial(n), math.ceil(1.25)]\n','mixed_math.py')
    code=compiler.compile(cases=[])
    assert '__py11_math_factorial' in compiler.modules['mixed_math'].functions
    assert 'common_math_ceil' in code


def test_native_bend_when_available(tmp_path):
    bend = shutil.which('bend')
    if not bend or os.name != 'posix': pytest.skip('POSIX Bend toolchain required')
    source=tmp_path/'common_fixture.py';source.write_text(SOURCE,encoding='utf8')
    cases=[('run',[])];expected=oracle(source,'',cases,tmp_path,30)
    code=Compiler(SOURCE,'common_fixture.py').compile(cases=cases)
    binary,_,_=unpack_native(compile_native(code,bend,False,300))
    exe=tmp_path/'program.bin';exe.write_bytes(binary);exe.chmod(0o700)
    proc=subprocess.run([str(exe)],cwd=tmp_path,capture_output=True,text=True,timeout=60)
    assert proc.returncode==0 and not proc.stderr
    assert proc.stdout.splitlines()==expected
