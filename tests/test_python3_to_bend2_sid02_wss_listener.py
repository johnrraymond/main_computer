"""Native WSS listener qualification: source lowering and local wire tests."""
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store
from test_python3_to_bend2_sid02k_tls import certificate_pair

SOURCE = '''from websockets.sync.server import serve
class Fixture:
    def handler(self, ws): pass
    def f(self, ctx):
        with serve(self.handler, "127.0.0.1", 0, ssl=ctx, compression=None, max_queue=4, open_timeout=8) as server:
            server.serve_forever()
'''


def test_source():
    assert '"ws_listen_tls"' in Compiler(SOURCE,'wss.py').compile(cases=[])
    assert '"ws_listen_extended"' in Compiler(SOURCE.replace('ssl=ctx','ssl=None'),'ws.py').compile(cases=[])
    with pytest.raises(TranslationError):
        Compiler(SOURCE.replace('compression=None','compression="deflate"'),'wss.py').compile(cases=[])


def test_native_secure_listener(native_store,certificate_pair):
    connect=pytest.importorskip('websockets.sync.client').connect
    cert,key,_=certificate_pair
    c=native_store
    def op(name,*refs):return c(name,','.join(refs))
    def probe(name,*refs):return c('probe',op(name,*refs))
    def i(n):return c('integer',str(n))
    def t(s):return c('text',str(s))
    def poll(name,*refs):
        end=time.monotonic()+4
        while time.monotonic()<end:
            r=op(name,*refs)
            if r!='n':return r
            time.sleep(.002)
        pytest.fail('timeout: '+name)
    nil=op('none')
    ctx=op('tls_context',i(17))
    args=[t('127.0.0.1'),i(0),i(262144),nil,nil,i(4),i(2),i(20),i(1)]
    assert probe('ws_listen_tls',*args,nil).startswith('ERR:TypeError:')
    assert probe('ws_listen_tls',*args,ctx).startswith('ERR:SSLError:')
    assert probe('ws_listen_tls',*args,op('tls_context',i(16))).startswith('ERR:TypeError:')
    assert probe('tls_load_chain',ctx,t(cert),t(key))=='OK:N;'
    server=op('ws_listen_tls',*args,ctx)
    port=int(probe('index',op('ws_sockname',server),i(1))[4:-1])
    large=b'x'*131072
    def client():
        trusted=ssl.create_default_context(cafile=str(cert))
        with connect(f'wss://localhost:{port}/echo',ssl=trusted,open_timeout=3,close_timeout=1) as ws:
            ws.send('hello')
            return ws.recv(timeout=3),ws.recv(timeout=3)
    stalled=socket.create_connection(('127.0.0.1',port),timeout=2)
    try:
        idle=poll('ws_accept_poll',server)
        assert op('ws_request_poll',idle)=='n'
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(client)
            conn=poll('ws_accept_poll',server)
            req=poll('ws_request_poll',conn)
            assert probe('attr:path',req)=='OK:S5:/echo'
            assert probe('ws_upgrade',conn)=='OK:N;'
            assert probe('ws_pump_begin',conn)=='OK:B1;'
            end=time.monotonic()+3
            while time.monotonic()<end:
                op('ws_pump_poll',conn)
                message=op('ws_recv_poll',conn,i(-1))
                if message!='n':break
                time.sleep(.002)
            assert c('probe',message)=='OK:S5:hello'
            send=op('ws_send_begin',conn,message)
            assert c('probe',poll('ws_send_poll',send))=='OK:N;'
            # Force the encrypted send path to retain a frame over nonblocking retries.
            assert c.set_send_buffer(conn,4096)
            binary=c('bytes',large.hex())
            send=op('ws_send_begin',conn,binary)
            assert c('probe',poll('ws_send_poll',send))=='OK:N;'
            # Drive the peer's normal WebSocket close handshake.
            end=time.monotonic()+3
            while not future.done() and time.monotonic()<end:
                op('ws_pump_poll',conn)
                time.sleep(.002)
            assert future.result(timeout=4)==('hello',large)
            op('ws_shutdown',conn);op('ws_pump_done',conn)
        assert c('probe',poll('ws_request_poll',idle)).startswith('ERR:ConnectionClosedError:')
        assert stalled.recv(1)==b''
        with socket.create_connection(('127.0.0.1',port),timeout=2) as plain:
            conn=poll('ws_accept_poll',server)
            plain.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n\r\n')
            assert c('probe',poll('ws_request_poll',conn)).startswith('ERR:ConnectionClosedError:')
            try:
                assert not plain.recv(4096).startswith(b'HTTP/')
            except ConnectionResetError:pass
    finally:
        stalled.close();op('ws_shutdown',server)
