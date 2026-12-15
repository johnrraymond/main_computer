"""Shared common-library capability consolidation (bounded native domain)."""
import os, json, pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE='''from __future__ import annotations
from copy import deepcopy
from typing import Protocol
from os import environ, urandom
import hmac, secrets, json, time
from pathlib import Path
class Backend(Protocol):
    name: str
    def status(self) -> dict: ...
def main(data, stream):
    a=deepcopy(data)
    a.insert(-1, 3)
    json.dump(a, stream, sort_keys=True, separators=(',',':'))
    return (environ.get('X'), environ.get('X','fallback'), urandom(4), time.perf_counter(), secrets.randbelow(2**70), secrets.choice(a), hmac.compare_digest(b'a', b'b'), Path('a/b').as_posix())
'''

def test_source():
    code=Compiler(SOURCE,'entry.py').compile(cases=[])
    for marker in ('deepcopy_builtin','list_insert','jsondump_file:an','environment','os_urandom','monotonic_seconds','secret_randbelow','secret_choice','secret_compare_digest','path_as_posix'):
        assert marker in code,marker

@pytest.mark.parametrize('src',[
    'from __future__ import annotations\nfrom typing import Protocol\nclass P(Protocol):\n    x: int=1\n',
    'import copy\ndef f(x):return copy.deepcopy(x,{})\n',
    'import json\ndef f(x,s):return json.dump(x,s,default=lambda v: None)\n',
])
def test_unsupported_forms(src):
    with pytest.raises(TranslationError):Compiler(src,'entry.py').compile(cases=[])

@pytest.fixture(scope='module')
def store(tmp_path_factory):
    return native_store.__wrapped__(tmp_path_factory.mktemp('sid02bulk'))

def test_native_graph(store):
    c=store
    def op(name,*args):return c(name,','.join(args))
    def i(x):return c('integer',str(x))
    def val(r):return c('probe',r)
    a=op('list',i(7));graph=op('list',a,a);op('append',a,graph)
    clone=op('deepcopy_builtin',graph);assert clone!=graph
    v=op('index',clone,i(0));assert v!=a and v==op('index',clone,i(1))
    assert op('index',v,i(1))==clone
    op('itemset',v,i(0),i(8));assert val(op('index',a,i(0)))=='OK:I7;'
    immutable=op('tuple',i(1),i(2));assert op('deepcopy_builtin',immutable)==immutable
    original=op('bytearray_construct',c('bytes','0001ff'));copied=op('deepcopy_builtin',original);assert copied!=original
    assert val(op('deepcopy_builtin',op('lock'))).startswith('ERR:TypeError:')
    items=op('list',i(1),i(2));op('list_insert',items,i(-99),i(3));op('list_insert',items,i(99),i(4));op('list_insert',items,i(-1),i(5));assert val(items)=='OK:L[I3;I1;I2;I5;I4;]'
    assert val(op('path_as_posix',op('path',c('text','a/b'))))=='OK:S3:a/b'

def test_native_common(store, tmp_path, monkeypatch):
    c=store
    def op(name,*args):return c(name,','.join(args))
    def i(x):return c('integer',str(x))
    def val(r):return c('probe',r)
    for n in (1,2,1000,2**70+11,10**200):
        for _ in range(5):
            result=val(op('secret_randbelow',i(n)));assert 0<=int(result[4:-1])<n,result
    assert val(op('secret_randbelow',i(0))).startswith('ERR:ValueError:')
    assert val(op('secret_randbelow',i(-1))).startswith('ERR:ValueError:')
    assert val(op('secret_choice',op('list'))).startswith('ERR:IndexError:')
    assert val(op('secret_choice',op('tuple',i(7))))=='OK:I7;'
    assert val(op('secret_choice',c('bytes','ff')))=='OK:I255;'
    assert val(op('os_urandom',i(32))).startswith('OK:Y32:')
    assert val(op('os_urandom',i(-1))).startswith('ERR:ValueError:')
    assert val(op('secret_compare_digest',c('bytes','abcd'),c('bytes','abcd')))=='OK:B1;'
    assert val(op('secret_compare_digest',c('bytes','abcd'),c('bytes','abce')))=='OK:B0;'
    monkeypatch.setenv('SID02BULK_ENV','present')
    env=op('environment');key=c('text','SID02BULK_ENV');assert val(op('get',env,key))=='OK:S7:present'
    monkeypatch.delenv('SID02BULK_ENV');assert val(op('get',env,key))=='OK:N;'
    p=tmp_path/'result.json';fd=op('os_open',c('text',str(p)),i(os.O_CREAT|os.O_EXCL|os.O_WRONLY),i(0o600));f=op('os_fdopen',fd,c('text','w'),c('text','ascii'))
    obj=op('jsonloads',c('text','{"z":2,"a":[1,true]}'))
    assert val(op('jsondump_file:an',f,obj,i(0),c('true'),c('true')))=='OK:N;'
    assert val(op('file_close',f))=='OK:N;'
    assert p.read_text()==json.dumps({'z':2,'a':[1,True]},sort_keys=True,separators=(',',':'))
    assert val(op('jsondump_file:an',f,obj,i(0),c('true'),c('true'))).startswith('ERR:ValueError:')
