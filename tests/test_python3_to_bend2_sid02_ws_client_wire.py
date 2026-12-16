"""Connected-socket WebSocket client transport (not public connect lowering)."""
import base64
import hashlib
import socket
import time

import pytest
from test_python3_to_bend2_service_objects import native_store


def exact(sock,n):
    buf=b''
    while len(buf)<n:
        block=sock.recv(n-len(buf))
        assert block
        buf+=block
    return buf


def frame(sock):
    a,b=exact(sock,2)
    assert b&128, 'client frames must be masked'
    n=b&127
    if n==126:n=int.from_bytes(exact(sock,2),'big')
    elif n==127:n=int.from_bytes(exact(sock,8),'big')
    mask=exact(sock,4)
    return a,bytes(v^mask[i%4] for i,v in enumerate(exact(sock,n))),mask


def head(sock):
    buf=b''
    while not buf.endswith(b'\r\n\r\n'):
        buf+=exact(sock,1)
        assert len(buf)<8192
    return buf


def test_connected_websocket_client(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    def t(s):return c('text',s)
    def i(n):return c('integer',str(n))
    def poll(name,*args):
        deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            r=op(name,*args)
            if r!='n':return r
            time.sleep(.002)
        pytest.fail(name+' timed out')
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen();listener.settimeout(3)
        def connect():
            address=op('tuple',t('127.0.0.1'),i(listener.getsockname()[1]))
            raw=op('tcp_start',address,i(3));peer,_=listener.accept();peer.settimeout(3)
            assert poll('tcp_connect_poll',raw)==raw
            assert probe('ws_client_begin',raw,t('other.example'),t('/'),i(8192),c('false')).startswith('ERR:ValueError:')
            conn=op('ws_client_begin',raw,t('127.0.0.1'),t('/echo?x=1'),i(8192),c('false'))
            assert op('ws_client_poll',conn)=='n'
            request=head(peer)
            assert request.startswith(b'GET /echo?x=1 HTTP/1.1\r\n')
            key=next(x.split(b': ',1)[1] for x in request.split(b'\r\n') if x.startswith(b'Sec-WebSocket-Key: '))
            assert len(base64.b64decode(key,validate=True))==16
            accept=base64.b64encode(hashlib.sha1(key+b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
            return conn,peer,key,accept
        conn,peer,key,accept=connect()
        with peer:
            reply=b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+accept+b'\r\n\r\n'
            peer.sendall(reply[:30]);assert op('ws_client_poll',conn)=='n'
            peer.sendall(reply[30:]+b'\x81\x05hello')
            assert poll('ws_client_poll',conn)==conn
            assert c('probe',poll('ws_recv_poll',conn,i(-1)))=='OK:S5:hello'
            msg=c('bytes','0001ff');masks=[]
            for _ in range(2):
                send=op('ws_send_begin',conn,msg)
                assert c('probe',poll('ws_send_poll',send))=='OK:N;'
                a,body,mask=frame(peer);assert (a,body)==(0x82,b'\x00\x01\xff');masks.append(mask)
            assert masks[0]!=masks[1]
            peer.sendall(b'\x89\x01p');assert op('ws_recv_poll',conn,i(-1))=='n'
            assert frame(peer)[:2]==(0x8a,b'p')
            peer.sendall(b'\x01\x02he\x80\x03llo')
            assert c('probe',poll('ws_recv_poll',conn,i(-1)))=='OK:S5:hello'
            peer.sendall(b'\x81\x81abcdx')
            assert c('probe',poll('ws_recv_poll',conn,i(-1))).startswith('ERR:ConnectionClosedError:')
            assert frame(peer)[0]==0x88
        conn,peer,key2,accept=connect()
        with peer:
            assert key2!=key
            peer.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: bad\r\n\r\n')
            assert c('probe',poll('ws_client_poll',conn)).startswith('ERR:InvalidHandshake:')
            assert peer.recv(1)==b''
        conn,peer,_,accept=connect()
        with peer:
            peer.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+accept+b'\r\nSec-WebSocket-Extensions: permessage-deflate\r\n\r\n')
            assert c('probe',poll('ws_client_poll',conn)).startswith('ERR:InvalidHandshake:')


def test_handshake_exception_source():
    from tools.python3_to_bend2.service_objects import Compiler
    src='''from websockets.exceptions import InvalidHandshake, ConnectionClosed
def inspect(fn):
    try:
        return fn()
    except InvalidHandshake as exc:
        return isinstance(exc, InvalidHandshake)
    except ConnectionClosed as exc:
        return isinstance(exc, ConnectionClosed)
'''
    # Use an ordinary source callable to avoid relying on an unqualified
    # dynamic parameter invocation in the exception-only fixture.
    src=src.replace('def inspect(fn):','def fn():\n    raise ValueError("fixture")\ndef inspect():')
    code=Compiler(src,'fixture.py').compile(cases=[])
    for op in ('erris:InvalidHandshake','exception_is:InvalidHandshake','exception_is:ConnectionClosed,ConnectionClosedOK,ConnectionClosedError'):
        assert op in code


from test_python3_to_bend2_sid02k_tls import certificate_pair


def test_verified_tls_websocket_client(native_store,certificate_pair,monkeypatch):
    import ssl
    import threading
    c=native_store
    cert,key,_=certificate_pair
    monkeypatch.setenv('SSL_CERT_FILE',str(cert))
    def op(name,*refs):return c(name,','.join(refs))
    def probe(name,*refs):return c('probe',op(name,*refs))
    def t(s):return c('text',s)
    def i(n):return c('integer',str(n))
    def poll(name,*refs):
        until=time.monotonic()+5
        while time.monotonic()<until:
            r=op(name,*refs)
            if r!='n':return r
            time.sleep(.002)
        pytest.fail(name+' timed out')
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
    seen=[];errors=[]
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen();listener.settimeout(5)
        def serve():
            try:
                peer,_=listener.accept();peer.settimeout(5)
                with ctx.wrap_socket(peer,server_side=True) as tls:
                    req=head(tls);nonce=next(x.split(b': ',1)[1] for x in req.split(b'\r\n') if x.startswith(b'Sec-WebSocket-Key: '))
                    accept=base64.b64encode(hashlib.sha1(nonce+b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
                    tls.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+accept+b'\r\n\r\n'+b'\x82\x03abc')
                    seen.append(frame(tls)[:2]);seen.append(frame(tls)[:2])
            except Exception as exc:errors.append(exc)
        worker=threading.Thread(target=serve,daemon=True);worker.start()
        addr=op('tuple',t('127.0.0.1'),i(listener.getsockname()[1]));raw=op('tcp_start',addr,i(5));assert poll('tcp_connect_poll',raw)==raw
        tls=op('tls_wrap_socket',op('tls_default_context'),raw,t('localhost'),c('false'))
        assert poll('tls_wrap_poll',tls)==tls
        assert probe('ws_client_begin',tls,t('other.example'),t('/'),i(8192),c('true')).startswith('ERR:ValueError:')
        assert probe('ws_client_begin',tls,t('localhost'),t('/'),i(8192),c('false')).startswith('ERR:ValueError:')
        conn=op('ws_client_begin',tls,t('localhost'),t('/'),i(8192),c('true'))
        assert poll('ws_client_poll',conn)==conn
        assert c('probe',poll('ws_recv_poll',conn,i(-1)))=='OK:Y3:616263'
        send=op('ws_send_begin',conn,c('bytes','0001ff'));assert c('probe',poll('ws_send_poll',send))=='OK:N;'
        send=op('ws_send_begin',conn,c('text_hex','c3a9'));assert c('probe',poll('ws_send_poll',send))=='OK:N;'
        worker.join(5);assert not worker.is_alive() and not errors
        assert seen==[(0x82,b'\x00\x01\xff'),(0x81,'é'.encode())]
        op('ws_shutdown',conn)
