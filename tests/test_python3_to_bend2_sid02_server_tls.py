"""Source lowering and real native C wire qualification, not full Bend execution."""
import ast
import http.client
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store
from test_python3_to_bend2_sid02k_tls import certificate_pair

SOURCE = '''import ssl, threading
from http.server import ThreadingHTTPServer
class Service(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    handshake_timeout = 3.0
    limit = 128
    def configure(self, context):
        self.ctx = context
        self.slots = threading.BoundedSemaphore(self.limit)
    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise
    def process_request_thread(self, request, address):
        try:
            request.settimeout(self.handshake_timeout)
            secure = self.ctx.wrap_socket(request, server_side=True, do_handshake_on_connect=False)
            secure.do_handshake()
            super().process_request_thread(secure, address)
        finally:
            self.slots.release()
'''


def test_linked_server_configuration(tmp_path):
    code=Compiler(SOURCE,'entry.py',project_root=tmp_path).compile(cases=[])
    for op in ('tls_server_wrap','tls_server_handshake_poll','bounded_semaphore',
               'task_lock_try','task_lock_release','__so_class_constant_Service.limit',
               '__so_class_constant_Service.handshake_timeout','http_linked_listen'):
        assert op in code,op
    exclusive=Compiler(SOURCE.replace('allow_reuse_address = True','allow_reuse_address = False'),'entry.py',project_root=tmp_path).compile(cases=[])
    assert 'http_linked_listen_policy' in exclusive
    for old,new in [('allow_reuse_address = True','allow_reuse_address = 1'),
                    ('allow_reuse_address = True','allow_reuse_port = True'),
                    ('daemon_threads = True','daemon_threads = False'),
                    ('limit = 128','request_queue_size = 128'),
                    ('do_handshake_on_connect=False','do_handshake_on_connect=True')]:
        with pytest.raises(TranslationError):
            Compiler(SOURCE.replace(old,new),'entry.py',project_root=tmp_path).compile(cases=[])


def test_actual_server_class_source(tmp_path):
    path=Path(__file__).resolve().parents[1]/'main_computer/slh/organization_service.py'
    if not path.is_file():pytest.skip('application snapshot not present')
    cls=next(x for x in ast.parse(path.read_text(encoding='utf8')).body
             if isinstance(x,ast.ClassDef) and x.name=='OrganizationHTTPServer')
    source='import ssl, threading\nfrom http.server import ThreadingHTTPServer\n'+ast.unparse(cls)+'\n'
    code=Compiler(source,'entry.py',project_root=tmp_path).compile(cases=[])
    for op in ('tls_server_wrap','tls_server_handshake_poll','bounded_semaphore','task_lock_try'):
        assert op in code


def test_native_bounded_semaphore(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame');other=op('frame')
    s=op('bounded_semaphore',c('integer','2'))
    assert probe('task_lock_try',s,root)=='OK:B1;'
    assert probe('task_lock_try',s,root)=='OK:B1;'
    assert probe('task_lock_try',s,other)=='OK:B0;'
    assert op('lock_poll',s,other)=='n'
    assert probe('task_lock_release',s,other)=='OK:N;'
    assert probe('lock_poll',s,root)=='OK:N;'
    assert probe('task_lock_release',s,root)=='OK:N;'
    assert probe('task_lock_release',s,other)=='OK:N;'
    assert probe('task_lock_release',s,other).startswith('ERR:ValueError:')
    zero=op('bounded_semaphore',c('integer','0'))
    assert probe('task_lock_try',zero,root)=='OK:B0;'
    assert probe('task_lock_release',zero,root).startswith('ERR:ValueError:')


def test_native_deferred_tls_http(native_store,certificate_pair):
    c=native_store;cert,key,_=certificate_pair
    def op(name,*refs):return c(name,','.join(refs))
    def probe(name,*refs):return c('probe',op(name,*refs))
    def integer(n):return c('integer',str(n))
    def text(s):return c('text',str(s))
    def poll(name,*refs):
        deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            result=op(name,*refs)
            if result!='n':return result
            time.sleep(.002)
        raise AssertionError('poll timeout: '+name)
    ctx=op('tls_context',integer(17))
    assert probe('tls_load_chain',ctx,text(cert),text(key))=='OK:N;'
    root=op('frame');cb=op('callback:fixture',root)
    listener=op('http_linked_listen',text('127.0.0.1'),integer(0),cb,cb,*map(integer,[16,16,16,65536,2097152,8000,15000,20000]))
    port=int(probe('index',op('ws_sockname',listener),integer(1))[4:-1])
    def accept(timeout):
        wire=poll('ws_accept_poll',listener)
        wrapper=op('object:fixture.Socket');op('attrset:wire',wrapper,wire)
        assert probe('http_socket_bind',wire,wrapper)=='OK:N;'
        assert probe('http_timeout_set',wire,timeout)=='OK:N;'
        secure=op('tls_server_wrap',ctx,wrapper,op('true'))
        assert secure.startswith('v') and secure!=wrapper
        assert probe('attr:wire',wrapper)=='OK:N;'
        assert op('http_socket_object',wire)==secure
        return wire,secure
    def client():
        context=ssl.create_default_context(cafile=str(cert))
        conn=http.client.HTTPSConnection('localhost',port,context=context,timeout=3)
        try:
            conn.request('POST','/fixture',body=b'hello',headers={'Content-Type':'application/octet-stream'})
            response=conn.getresponse()
            return response.status,response.read()
        finally:conn.close()
    stalled=socket.create_connection(('127.0.0.1',port),timeout=2)
    try:
        wire1,secure1=accept(integer(1))
        assert op('tls_server_handshake_poll',secure1)=='n'
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(client)
            wire2,secure2=accept(integer(2))
            assert c('probe',poll('tls_server_handshake_poll',secure2))=='OK:N;'
            req=poll('http_request_poll',wire2)
            assert probe('attr:path',req)=='OK:S8:/fixture'
            assert c('probe',poll('http_read_poll',wire2,integer(5)))=='OK:Y5:68656c6c6f'
            assert probe('http_response',wire2,integer(200),text('OK'))=='OK:N;'
            assert probe('http_response_header',wire2,text('Content-Length'),text('2'))=='OK:N;'
            assert c('probe',poll('http_end_headers_poll',wire2))=='OK:N;'
            assert c('probe',poll('http_write_poll',wire2,c('bytes','6f6b')))=='OK:I2;'
            assert future.result(timeout=4)==(200,b'ok')
            assert probe('http_socket_close',wire2)=='OK:N;'
        assert c('probe',poll('tls_server_handshake_poll',secure1)).startswith('ERR:TimeoutError:')
        assert stalled.recv(100)==b''
        with socket.create_connection(('127.0.0.1',port),timeout=2) as plain:
            wire3,secure3=accept(integer(1))
            plain.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n\r\n')
            assert c('probe',poll('tls_server_handshake_poll',secure3)).startswith('ERR:OSError:')
            try:
                assert plain.recv(100)==b''
            except ConnectionResetError:
                pass  # Closing with unread plaintext may reset TCP.
    finally:
        stalled.close();op('http_shutdown',listener)


RECORD = '''from __future__ import annotations
from dataclasses import dataclass, fields, InitVar
@dataclass(frozen=True)
class Record:
    first: int
    extra: InitVar[int]
    second: str = 'x'
    def __post_init__(self, extra):
        pass

def inspect(record):
    return tuple(f.name for f in fields(record))
def run():
    record = Record(1,2)
    a = fields(Record)
    b = fields(record)
    return (inspect(record), a[0] is b[0])
'''


def test_record_field_name_reflection(monkeypatch):
    import sys, types
    module=types.ModuleType('sid02_record_fixture')
    monkeypatch.setitem(sys.modules, module.__name__, module)
    ns=module.__dict__
    exec(RECORD,ns)
    assert ns['run']()==(('first','second'),True)
    code=Compiler(RECORD,'record_fixture.py').compile(cases=[])
    assert 'record_fields_schema:record_fixture.Record' in code
    assert 'record_fields_instance' in code


def test_native_record_field_identity(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame');k1=c('text','first');k2=c('text','second')
    one=c('integer','1');two=c('integer','2');zero=c('integer','0')
    record=op('record:fixture.Record',k1,one,k2,two)
    a=op('record_fields_schema:fixture.Record',root,k1,k2)
    b=op('record_fields_instance',root,record)
    assert probe('len',a)=='OK:I2;'
    assert probe('is',a,b)=='OK:B0;'
    f1=op('index',a,zero);f2=op('index',b,zero)
    assert probe('is',f1,f2)=='OK:B1;'
    assert probe('attr:name',f1)=='OK:S5:first'
    assert probe('attr:name',op('index',b,one))=='OK:S6:second'
    assert probe('attr:default',f1).startswith('ERR:AttributeError:')
    assert probe('record_fields_instance',root,one).startswith('ERR:TypeError:')
    assert probe('record_fields_schema:fixture.Record',root,k2,k1).startswith('ERR:RuntimeError:')
