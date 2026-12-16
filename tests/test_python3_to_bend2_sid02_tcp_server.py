"""Restricted linked TCP server: source emission and native loopback ABI."""
import socket
import time
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import threading
import socketserver as ss
class Handler(ss.BaseRequestHandler):
    def handle(self):
        peer = self.request.getpeername()
        local = self.request.getsockname()
        self.request.sendall(self.request.recv(3))
class Server(ss.ThreadingTCPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self):
        super().__init__(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=self.serve_forever, daemon=True)
        self.thread.start()
    def stop(self):
        self.shutdown()
        self.server_close()
        self.thread.join()
def main():
    server=Server()
    server.stop()
'''


def test_tcp_linked_source(tmp_path):
    compiler = Compiler(SOURCE, 'entry.py', project_root=tmp_path)
    code = compiler.compile(cases=[])
    assert compiler.module.http_kinds['Handler'] == 'tcp_handler'
    assert compiler.module.http_kinds['Server'] == 'tcp_server'
    for op in ('http_raw_listen_policy', 'http_raw_serve_begin', 'http_raw_serve_done', 'http_raw_shutdown_poll', 'http_raw_server_close', 'http_socket_peer', 'http_socket_local', 'http_socket_recv_poll', 'http_socket_sendall_poll', 'SOHttpLinked.spawn', 'SOWs.finish_kind'):
        assert op in code, op
    direct = SOURCE.replace('import socketserver as ss', 'from socketserver import BaseRequestHandler as B, ThreadingTCPServer as T').replace('ss.BaseRequestHandler', 'B').replace('ss.ThreadingTCPServer', 'T')
    assert 'http_raw_listen_policy' in Compiler(direct, 'entry.py', project_root=tmp_path).compile(cases=[])
    with pytest.raises(TranslationError, match='shadowed socketserver'):
        Compiler(SOURCE.replace('class Handler(', 'ss = None\nclass Handler('), 'entry.py', project_root=tmp_path).compile(cases=[])
    with pytest.raises(TranslationError, match='TCP server configuration'):
        Compiler(SOURCE.replace('    daemon_threads=True', '    daemon_threads=True\n    request_queue_size=12'), 'entry.py', project_root=tmp_path).compile(cases=[])
    with pytest.raises(TranslationError, match='lifecycle override'):
        Compiler(SOURCE.replace('    def __init__(self):', '    def server_bind(self):\n        pass\n    def __init__(self):'), 'entry.py', project_root=tmp_path).compile(cases=[])


def test_native_tcp_server(native_store):
    c=native_store
    def op(name,*refs):return c(name,','.join(refs))
    def probe(name,*refs):return c('probe',op(name,*refs))
    def i(n):return c('integer',str(n))
    def t(s):return c('text',s)
    def number(ref,index):return int(probe('index',ref,i(index))[4:-1])
    def poll(name,*refs):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            result=op(name,*refs)
            if result!='n':return result
            time.sleep(.002)
        pytest.fail(name+' timed out')
    root=op('frame');cb=op('callback:fixture',root)
    limits=list(map(i,[16,16,16,65536,2097152,8000,15000,20000]))
    assert probe('http_raw_listen_policy',t('0.0.0.0'),i(0),cb,cb,*limits,c('false')).startswith('ERR:ValueError:')
    listener=op('http_raw_listen_policy',t('127.0.0.1'),i(0),cb,cb,*limits,c('false'))
    port=number(op('ws_sockname',listener),1)
    assert c.listener_reuse(listener)==0
    assert probe('http_raw_serve_begin',listener)=='OK:N;'
    with socket.create_connection(('127.0.0.1',port),timeout=3) as peer:
        conn=poll('ws_accept_poll',listener)
        assert number(op('http_socket_peer',conn),1)==peer.getsockname()[1]
        assert number(op('http_socket_local',conn),1)==port
        assert probe('http_socket_recv_poll',conn,i(3)).startswith('ERR:RuntimeError:')
        assert probe('ws_task_begin',conn)=='OK:N;'
        peer.sendall(b'abc')
        data=poll('http_socket_recv_poll',conn,i(3))
        assert probe('http_socket_sendall_poll',conn,data)=='OK:N;'
        assert peer.recv(3)==b'abc'
        assert op('http_raw_shutdown_poll',listener)=='n'
        assert c('probe',op('ws_accept_poll',listener))=='OK:N;'
        assert probe('http_raw_serve_done',listener)=='OK:N;'
        assert probe('http_raw_shutdown_poll',listener)=='OK:N;'
        assert probe('http_raw_server_close',listener)=='OK:N;'
        # Daemon connections are not closed by listener shutdown.
        peer.sendall(b'xyz')
        data=poll('http_socket_recv_poll',conn,i(3))
        assert probe('http_socket_sendall_poll',conn,data)=='OK:N;'
        assert peer.recv(3)==b'xyz'
        assert probe('http_socket_close',conn)=='OK:N;'
        assert peer.recv(1)==b''
        assert probe('ws_task_done',conn)=='OK:N;'
    # Stop requested before the serve task runs must not be lost.
    listener=op('http_raw_listen_policy',t('127.0.0.1'),i(0),cb,cb,*limits,c('false'))
    assert op('http_raw_shutdown_poll',listener)=='n'
    assert probe('http_raw_serve_begin',listener)=='OK:N;'
    assert c('probe',op('ws_accept_poll',listener))=='OK:N;'
    assert probe('http_raw_serve_done',listener)=='OK:N;'
    assert probe('http_raw_shutdown_poll',listener)=='OK:N;'
    assert probe('http_raw_server_close',listener)=='OK:N;'


def test_sleep_callable_default(tmp_path):
    source = """import time
def run(*, sleep=time.sleep):
    sleep(0.01)
def main():
    run()
"""
    code=Compiler(source, 'entry.py', project_root=tmp_path).compile(cases=[])
    for op in ('SOCallback.native_sleep','duration_deadline','sleep_poll','module_callback:'):
        assert op in code, op
