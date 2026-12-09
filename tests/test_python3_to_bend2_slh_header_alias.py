"""Public HTTP header methods crossing the compiler's synthetic class boundary."""
import ast
from email.message import Message
from pathlib import Path
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store

ROOT = Path(__file__).resolve().parents[1]


def test_header_alias_native_differential(native_store):
    c = native_store
    def txt(value): return c('text', value)
    def call(cmd,*args): return c(cmd, ','.join(args))
    def probe(ref): return c('probe',ref)
    rows = [('Host','127.0.0.1'),('X-Test','first'),('x-test','second'),('Content-Length','3'),('content-length','4')]
    oracle = Message()
    for k,v in rows: oracle[k]=v
    pairs = [call('tuple',txt(k),txt(v)) for k,v in rows]
    backing = call('list',*pairs)
    obj = c('object:main_computer.stable_hub._Py3HTTPHeaders')
    call('attrset:rows',obj,backing)
    frame=c('frame');call('put:headers',frame,obj);alias=c('get:headers',frame)
    assert alias==obj
    items=call('items',alias)
    assert items!=backing
    it=call('iter',items)
    for k,v in oracle.items():
        assert probe(call('next',it))==f'OK:T[S{len(k)}:{k}S{len(v)}:{v}]'
    assert call('next',it)=='n'
    call('append',items,pairs[0]);assert probe(call('len',backing))=='OK:I5;'
    for name in ['HOST','x-test','CONTENT-LENGTH','not-present']:
        fallback=txt('fallback')
        got=call('get',alias,txt(name),fallback)
        expected=oracle.get(name,'fallback')
        assert probe(got)==f'OK:S{len(expected)}:{expected}'
        for op in ('get_all','url_get_all'):
            default=c('list');got=call(op,alias,txt(name),default)
            expected=oracle.get_all(name,[])
            if not expected: assert got==default
            else: assert probe(got)=='OK:L['+''.join(f'S{len(v)}:{v}' for v in expected)+']'
    assert probe(call('get',alias,txt('missing')))=='OK:N;'
    assert probe(call('url_get_all',alias,txt('missing'),c('none')))=='OK:N;'
    assert probe(call('len',call('url_get_all',alias,txt('Content-Length'),c('list'))))=='OK:I2;'
    outbound=c('object:native.url.headers');call('attrset:rows',outbound,backing)
    assert probe(call('get',outbound,txt('Host'),c('none')))=='OK:S9:127.0.0.1'
    d=call('dict',txt('a'),txt('b'));assert probe(call('get',d,txt('a'),c('none')))=='OK:S1:b'
    unknown=c('object:fixture.NotHTTPHeaders');call('attrset:rows',unknown,backing)
    with pytest.raises(AssertionError): call('items',unknown)
    bad=c('object:fixture._Py3HTTPHeaders');call('attrset:rows',bad,call('list',txt('invalid row')))
    assert probe(call('items',bad)).startswith('ERR:TypeError:')
    assert probe(call('url_get_all',bad,txt('x'),c('none'))).startswith('ERR:TypeError:')


def test_header_alias_lowering_contract(tmp_path):
    fix=ROOT/'tests/fixtures/python3_to_bend2'
    for name in ('http_linked_handler.py','http_linked_server.py'):
        (tmp_path/name).write_text((fix/name).read_text())
    path=tmp_path/'http_linked_handler.py'
    source=path.read_text().replace('from http_linked_server import AdmissionServer','from http_linked_server import AdmissionServer\nfrom header_helper import header_count')
    source=source.replace('        self.parsed = ok','        assert header_count(self.headers) >= 0\n        self.parsed = ok')
    (tmp_path/'header_helper.py').write_text('import urllib.request\ndef header_count(headers):\n    return len(headers.items()) + len(headers.get_all("X-Test", [])) + len(headers.get("Host", ""))\n')
    path.write_text(source)
    code=Compiler(source,str(path),module_name="http_linked_handler",project_root=tmp_path).compile(entry=True)
    assert 'object:http_linked_handler._Py3HTTPHeaders' in code
    for token in ('"items"','"get"','"url_get_all"'):
        assert token in code,token
    tree=ast.parse((ROOT/'main_computer/hub_resource_limits.py').read_text())
    functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    for function,method in [('validate_http_headers','items'),('http_content_length','get_all')]:
        assert any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr==method and isinstance(n.func.value,ast.Name) and n.func.value.id=='headers' for n in ast.walk(functions[function]))
