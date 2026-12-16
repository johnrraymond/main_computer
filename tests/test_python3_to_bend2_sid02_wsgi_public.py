"""Public WSGI source linkage and native wire primitives (not Bend execution)."""
import socket
import time
from pathlib import Path

import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

BASE = '''import socket
from wsgiref.simple_server import WSGIServer
class Exclusive(WSGIServer):
    allow_reuse_address=False
    allow_reuse_port=False
    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()
'''
ENTRY = '''from base import Exclusive
from socketserver import ThreadingMixIn
from wsgiref.simple_server import make_server
class Concurrent(ThreadingMixIn, Exclusive):
    daemon_threads=True
    block_on_close=False
    def setup_environ(self):
        super().setup_environ()
        self.base_environ['wsgi.multithread']=True
class App:
    def wsgi_app(self, environ, start_response):
        data=environ['wsgi.input'].read(3)
        write=start_response('200 OK',[('Content-Length','3')])
        write(data[:1])
        return [data[1:]]
def main():
    app=App()
    with make_server('127.0.0.1',0,app.wsgi_app,server_class=Concurrent) as server:
        return server.server_port
'''


def test_linked_wsgi_source(tmp_path):
    (tmp_path/'base.py').write_text(BASE)
    c=Compiler(ENTRY,'entry.py',project_root=tmp_path)
    code=c.compile(cases=[])
    assert c.module.base_classes['Concurrent']==('base','Exclusive')
    assert c.module.http_kinds['Concurrent']=='wsgi_server'
    assert c.module.class_constants['Concurrent']['_wsgi_multithread'].value is True
    assert 'process_request' in c.module.classes['Concurrent']
    for op in ('http_linked_listen_policy','SOHttpLinked.spawn','http_wsgi_read_poll',
               'http_wsgi_environ','http_wsgi_validate_response','http_wsgi_stage_response',
               'http_wsgi_write_poll','http_wsgi_finish','http_wsgi_application',
               'SOCallback.call2','http_shutdown'):
        assert op in code,op
    assert 'SO_EXCLUSIVEADDRUSE' not in code
    for old,new in [('daemon_threads=True','daemon_threads=False'),
                    ('block_on_close=False','block_on_close=True'),
                    ('ThreadingMixIn, Exclusive','Exclusive, ThreadingMixIn'),
                    ('server_class=Concurrent','server_class=App')]:
        with pytest.raises(TranslationError):
            Compiler(ENTRY.replace(old,new),'entry.py',project_root=tmp_path).compile(cases=[])


def test_default_wsgi_source(tmp_path):
    source='''from wsgiref.simple_server import make_server
def app(environ, start_response):
    start_response('200 OK',[('Content-Length','0')])
    return []
def main():
    server=make_server('127.0.0.1',0,app)
    server.server_close()
'''
    c=Compiler(source,'entry.py',project_root=tmp_path)
    code=c.compile(cases=[])
    assert c.module.class_constants['_Py3WSGIDefault']['_wsgi_multithread'].value is False
    assert 'http_wsgi_application' in code
    with pytest.raises(TranslationError, match='direct WSGIServer constructor'):
        Compiler(source.replace('from wsgiref.simple_server import make_server','from wsgiref.simple_server import make_server, WSGIServer').replace("make_server('127.0.0.1',0,app)","WSGIServer(('127.0.0.1',0),app)"),'entry.py',project_root=tmp_path).compile(cases=[])


def test_native_wsgi_stream_lifecycle(native_store):
    c=native_store
    def op(name,*refs):return c(name,','.join(refs))
    def probe(name,*refs):return c('probe',op(name,*refs))
    def integer(n):return c('integer',str(n))
    def text(s):return c('text',s)
    def binary(b):return c('bytes',b.hex())
    def poll(name,*refs):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            result=op(name,*refs)
            if result!='n':return result
            time.sleep(.002)
        raise AssertionError(name+' timed out')
    root=op('frame');cb=op('callback:fixture',root)
    assert probe('http_wsgi_application',cb)=='OK:N;'
    assert probe('http_wsgi_application',integer(3)).startswith('ERR:TypeError:')
    listener=op('http_linked_listen_exclusive',text('127.0.0.1'),integer(0),cb,cb,*map(integer,[16,16,16,65536,2097152,8000,15000,20000]))
    port=int(probe('index',op('ws_sockname',listener),integer(1))[4:-1])
    def accept(method='POST',body=b'abc'):
        client=socket.create_connection(('127.0.0.1',port),timeout=2)
        wire=poll('ws_accept_poll',listener)
        client.sendall((f'{method} /fixture HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Length: {len(body)}\r\n\r\n').encode()+body)
        poll('http_request_poll',wire)
        return client,wire
    def headers(length):
        return op('list',op('tuple',text('Content-Length'),text(str(length))))
    def stage(wire,length):
        h=headers(length);status=text('200 OK')
        assert probe('http_wsgi_validate_response',wire,status,h)=='OK:N;'
        # Validation does not start or commit headers.
        assert probe('http_wsgi_validate_response',wire,status,h)=='OK:N;'
        assert probe('http_wsgi_stage_response',wire,status,h)=='OK:N;'
        assert c('probe',poll('http_end_headers_poll',wire))=='OK:N;'
    def receive(client):
        data=b''
        while True:
            b=client.recv(4096)
            if not b:return data
            data+=b
    try:
        client,wire=accept()
        try:
            assert c('probe',poll('http_wsgi_read_poll',wire,integer(1)))=='OK:Y1:61'
            assert c('probe',poll('http_wsgi_read_poll',wire,integer(100)))=='OK:Y2:6263'
            assert c('probe',poll('http_wsgi_read_poll',wire,integer(-1)))=='OK:Y0:'
            stage(wire,3)
            assert c('probe',poll('http_wsgi_write_poll',wire,binary(b'a')))=='OK:N;'
            assert c('probe',poll('http_wsgi_write_poll',wire,binary(b'bc')))=='OK:N;'
            assert probe('http_wsgi_finish',wire)=='OK:B0;'
            received=receive(client)
            assert received.endswith(b'\r\n\r\nabc') and b'Connection: close\r\n' in received
        finally:client.close()
        client,wire=accept('HEAD',b'')
        try:
            stage(wire,3)
            assert c('probe',poll('http_wsgi_write_poll',wire,binary(b'abc')))=='OK:N;'
            assert probe('http_wsgi_finish',wire)=='OK:B0;'
            assert receive(client).endswith(b'\r\n\r\n')
        finally:client.close()
        client,wire=accept('GET',b'')
        try:
            assert probe('http_wsgi_abort',wire,integer(400))=='OK:N;'
            assert receive(client).startswith(b'HTTP/1.1 400 Bad Request\r\n')
        finally:client.close()
        client,wire=accept('GET',b'')
        try:
            stage(wire,3)
            assert probe('http_wsgi_abort',wire,integer(500))=='OK:N;'
            got=receive(client)
            assert got.startswith(b'HTTP/1.1 200 OK\r\n') and b'500 Internal' not in got
        finally:client.close()
        client,wire=accept('GET',b'')
        try:
            stage(wire,3)
            assert probe('http_wsgi_finish',wire).startswith('ERR:ValueError:')
            assert receive(client).endswith(b'\r\n\r\n')
        finally:client.close()
    finally:op('http_shutdown',listener)
