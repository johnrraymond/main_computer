"""Bounded native public WebSocket opening and loopback TLS qualification."""
import base64
import hashlib
import socket
import ssl
import threading
import time
import pytest
from test_python3_to_bend2_service_objects import native_store
from test_python3_to_bend2_sid02k_tls import certificate_pair
from test_python3_to_bend2_sid02_ws_client_wire import head, frame
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from tools.python3_to_bend2.native_scalar import assets


def test_public_client_source():
    code=Compiler('''def open_connection(uri):
    from websockets.sync.client import connect
    return connect(uri, open_timeout=8, max_size=2105344, max_queue=4, compression=None)
''','fixture.py').compile(cases=[])
    assert '"ws_open_start"' in code and '"ws_open_poll"' in code
    assert 'SOWs.open_client(' in code and 'SOWs.pump_start(' in code
    c=assets(code)['native_scalar_effects.c']
    assert b'so_ws_open_worker' in c and b'#include "service_ws_open.h"' not in c
    with pytest.raises(TranslationError):
        Compiler('''from websockets.sync.client import connect
def f():
    return connect("wss://localhost", max_queue=4)
''','fixture.py').compile(cases=[])


def test_public_open_wire(native_store,certificate_pair,monkeypatch):
    c=native_store;cert,key,_=certificate_pair
    monkeypatch.setenv('SSL_CERT_FILE',str(cert))
    def op(name,*refs):return c(name,','.join(refs))
    def t(s):return c('text',s)
    def i(n):return c('integer',str(n))
    def start(uri,timeout=3,queue=4):return op('ws_open_start',t(uri),c('float_bits',__import__('struct').pack('>d',timeout).hex()),i(8192),i(queue),c('none'))
    def poll(name,*refs):
        until=time.monotonic()+5
        while time.monotonic()<until:
            r=op(name,*refs)
            if r!='n':return r
            time.sleep(.002)
        pytest.fail(name+' timed out')
    def probe(ref):return c('probe',ref)
    for uri in ('ws://example.com/','wss://localhost/#fragment','wss://user@localhost/'):
        assert probe(start(uri)).startswith('ERR:ValueError:')
    assert probe(start('wss://localhost/',queue=5)).startswith('ERR:ValueError:')
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
    seen=[];errors=[]
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen();listener.settimeout(5)
        def server():
            try:
                peer,_=listener.accept();peer.settimeout(5)
                with ctx.wrap_socket(peer,server_side=True) as tls:
                    req=head(tls);seen.append(req)
                    nonce=next(x.split(b': ',1)[1] for x in req.split(b'\r\n') if x.startswith(b'Sec-WebSocket-Key: '))
                    accept=base64.b64encode(hashlib.sha1(nonce+b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
                    tls.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+accept+b'\r\n\r\n'+b'\x81\x02ok')
                    seen.append(frame(tls)[:2]);a,b,_=frame(tls);assert a==0x88;tls.sendall(b'\x88'+bytes([len(b)])+b)
            except Exception as e:errors.append(e)
        th=threading.Thread(target=server,daemon=True);th.start()
        conn=poll('ws_open_poll',start(f'wss://localhost:{listener.getsockname()[1]}/echo?x=1'))
        assert not conn.startswith('e'),probe(conn)
        assert probe(op('ws_pump_begin',conn))=='OK:B1;'
        until=time.monotonic()+3
        while time.monotonic()<until:
            op('ws_pump_poll',conn);r=op('ws_recv_poll',conn,i(-1))
            if r!='n':break
            time.sleep(.002)
        else:pytest.fail('receive pump timed out')
        assert probe(r)=='OK:S2:ok'
        assert probe(poll('ws_send_poll',op('ws_send_begin',conn,t('hello'))))=='OK:N;'
        assert probe(op('ws_close_begin',conn,i(1000),t('')))=='OK:N;'
        assert probe(poll('ws_pump_poll',conn))=='OK:N;'
        assert probe(op('ws_pump_done',conn))=='OK:N;'
        th.join(5);assert not th.is_alive() and not errors,errors
        assert seen[0].startswith(b'GET /echo?x=1 HTTP/1.1\r\nHost: localhost:')
        assert seen[1]==(0x81,b'hello')
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen();listener.settimeout(3)
        ticket=start(f'ws://localhost:{listener.getsockname()[1]}/',.15)
        peer,_=listener.accept()
        with peer:
            before=time.monotonic();r=poll('ws_open_poll',ticket)
            assert probe(r).startswith('ERR:TimeoutError:')
            assert time.monotonic()-before<1.0
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen();listener.settimeout(3)
        def wrong_host_server():
            peer,_=listener.accept();peer.settimeout(3)
            with peer:
                try:ctx.wrap_socket(peer,server_side=True).close()
                except ssl.SSLError:pass
        th=threading.Thread(target=wrong_host_server,daemon=True);th.start()
        r=poll('ws_open_poll',start(f'wss://127.0.0.1:{listener.getsockname()[1]}/'))
        assert probe(r).startswith('ERR:SSLError:')
        th.join(4);assert not th.is_alive()


def test_suspending_context_exit_gc_roots():
    source='''from websockets.sync.client import connect
import time
class Manager:
    def __enter__(self): return self
    def __exit__(self, typ, exc, tb):
        time.sleep(1)
        return False
def main():
    with Manager():
        raise ValueError('body')
'''
    # Ensure the websocket runtime is actually emitted so the cooperative
    # GC entry instrumentation runs, including the suspending context exit.
    source=source.replace('def main():','def open_connection(uri):\n    return connect(uri, max_queue=4, compression=None)\ndef main():')
    code=Compiler(source,'fixture.py').compile(service_entry=True)
    assert 'Service.raw("gc_pin",' in code
    assert code.count('Service.raw("gc_pin",')==code.count('Service.raw("gc_unpin",')


def test_deep_declaration_order():
    from tools.python3_to_bend2.declaration_order import reorder_bend_declarations
    # Root-first order forces a traversal deeper than CPython's stack limit.
    source='\n\n'.join(f'def f{i}() -> IO(Unit):\n  f{i+1}()' for i in range(2200))+'\n\ndef f2200() -> IO(Unit):\n  IO.pure(Unit,Unit{})\n'
    code=reorder_bend_declarations(source)
    assert code.index('def f2200(')<code.index('def f2199(')<code.index('def f0(')
    assert '@unsafe' not in code
    cyc=reorder_bend_declarations('def a() -> IO(Unit):\n  b()\n\ndef b() -> IO(Unit):\n  a()\n')
    assert '@unsafe def a(' in cyc and '@unsafe def b(' in cyc
