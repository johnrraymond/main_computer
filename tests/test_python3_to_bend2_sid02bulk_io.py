"""Shared scoped files, default named diagnostics, and source attributes."""
import os
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

SRC='''from pathlib import Path
import logging
class Item:
    def __init__(self):
        self.field = 1
    def method(self):
        return 1
    @property
    def absent(self):
        raise AttributeError('absent')
    @property
    def broken(self):
        raise ValueError('broken')
def main(p):
    with Path(p).open('xb') as stream:
        stream.write(b'hello')
    with Path(p).open('a', encoding='utf-8') as stream:
        stream.write(' world')
    with open(p, mode='r', encoding='ascii') as stream:
        text=stream.read()
    logging.getLogger(__name__).warning('%s', text)
    logging.getLogger('worker').debug('not emitted')
    a=Item()
    return (hasattr(a,'field'),hasattr(a,'method'),hasattr(a,'missing'),hasattr(a,'absent'))
def bad():
    return hasattr(Item(),'broken')
'''

def test_source():
    code=Compiler(SRC,'entry.py').compile(cases=[])
    for part in ('path_open_mode','open_mode','file_close','file_write','file_read','log_default:warning','log_default:debug','erris:AttributeError','isclass:'):
        assert part in code,part
    ns={};exec(SRC,ns);a=ns['Item']()
    assert hasattr(a,'field') and hasattr(a,'method') and not hasattr(a,'missing') and not hasattr(a,'absent')
    with pytest.raises(ValueError):ns['bad']()

@pytest.mark.parametrize('src',[
    'from pathlib import Path\ndef f():return Path("x").open("w")',
    'def f(p):\n with open(p,"r+") as f: pass',
    'def f(p):\n with open(p,"rb",encoding="ascii") as f: pass',
    'def f(p):\n with open(p,"r",encoding="utf-16") as f: pass',
    'import logging\ndef f():return logging.getLogger("a")',
    'import logging\ndef f():logging.getLogger("a").addHandler(None)',
    'def f(x,y):return hasattr(x,y)',
    'def f(x):return hasattr(x,"__class__")',
])
def test_fail_closed(src):
    with pytest.raises(TranslationError):Compiler(src,'entry.py').compile(cases=[])

@pytest.fixture(scope='module')
def store(tmp_path_factory):
    return native_store.__wrapped__(tmp_path_factory.mktemp('sid02io'))

def test_native_file_modes(store,tmp_path):
    c=store
    def op(name,*args):return c(name,','.join(args))
    def val(r):return c('probe',r)
    def text(s):return c('text',s)
    p=tmp_path/'data';path=op('path',text(str(p)));none=c('none')
    f=op('path_open_mode',path,text('xb'),none)
    assert val(op('file_write',f,c('bytes','0061ff')))=='OK:I3;'
    assert val(op('file_close',f))=='OK:N;'
    assert p.read_bytes()==b'\x00a\xff'
    assert val(op('path_open_mode',path,text('xb'),none)).startswith('ERR:FileExistsError:')
    assert p.read_bytes()==b'\x00a\xff'
    f=op('path_open_mode',path,text('ab'),none);op('file_write',f,c('bytes','62'));op('file_close',f)
    assert p.read_bytes()==b'\x00a\xffb'
    f=op('open_mode',text(str(p)),text('w'),text('ascii'))
    assert val(op('file_write',f,text('abc')))=='OK:I3;';op('file_close',f)
    assert p.read_bytes()==b'abc'
    f=op('open_mode',text(str(p)),text('r'),text('ascii'));assert val(op('file_read',f))=='OK:S3:abc';op('file_close',f)
    assert val(op('path_open_mode',text(str(p)),text('r'),none)).startswith('ERR:TypeError:')
    assert val(op('open_mode',text(str(tmp_path)),text('w'),none)).startswith('ERR:')
    if os.name=='posix':
        fifo=tmp_path/'pipe';os.mkfifo(fifo)
        assert val(op('open_mode',text(str(fifo)),text('r'),none)).startswith('ERR:OSError:')

def test_native_logger(store,capfd):
    c=store
    def op(name,*args):return c(name,','.join(args))
    name=c('text','worker');fmt=c('text','state=%s count=%d');word=c('text','ready');number=c('integer','3')
    assert c('probe',op('log_default:debug',name,fmt,word,number))=='OK:N;'
    assert c('probe',op('log_default:warning',name,fmt,word,number))=='OK:N;'
    assert c('probe',op('log_default:error',name,c('text','100% done')))=='OK:N;'
    assert capfd.readouterr().err=='state=ready count=3\n100% done\n'

TCP_SRC='''import socket
class Other:
    def close(self): return 17
    def recv(self, size): return size

def f(port):
    with socket.create_connection(('127.0.0.1',port),timeout=2) as sock:
        sock.settimeout(1)
        sock.sendall(b'hello')
        return sock.recv(8)
def other():
    return Other().close(),Other().recv(8)
'''

def test_tcp_source():
    code=Compiler(TCP_SRC,'entry.py').compile(cases=[])
    for marker in ('tcp_start','tcp_connect_poll','tcp_settimeout','tcp_sendall_poll','tcp_recv_poll','tcp_close','tcp_is','isclass:'):
        assert marker in code,marker
    with pytest.raises(TranslationError):
        Compiler("import socket\ndef f(): return socket.create_connection(('127.0.0.1',1))",'entry.py').compile(cases=[])


def test_native_tcp(store):
    import socket, threading, time
    c=store
    def op(name,*args):return c(name,','.join(args))
    def val(r):return c('probe',r)
    def i(n):return c('integer',str(n))
    def text(s):return c('text',s)
    def poll(name,*args):
        until=time.monotonic()+4
        while time.monotonic()<until:
            r=op(name,*args)
            if r!='n':return r
            time.sleep(.005)
        pytest.fail('native TCP operation did not complete')
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(4)
        port=listener.getsockname()[1];errors=[]
        def peer():
            try:
                with listener.accept()[0] as conn:
                    conn.settimeout(3)
                    data=b''
                    while len(data)<5:data+=conn.recv(5-len(data))
                    assert data==b'hello';conn.sendall(b'world');conn.shutdown(socket.SHUT_WR)
            except BaseException as exc:errors.append(exc)
        t=threading.Thread(target=peer,daemon=True);t.start()
        addr=op('tuple',text('127.0.0.1'),i(port));conn=op('tcp_start',addr,i(2));assert poll('tcp_connect_poll',conn)==conn
        assert val(op('tcp_is',conn))=='OK:B1;'
        assert val(op('is_ws_connection',conn))=='OK:B0;'
        assert val(op('tcp_settimeout',conn,i(1)))=='OK:N;'
        assert val(poll('tcp_sendall_poll',conn,c('bytes','68656c6c6f')))=='OK:N;'
        received=b''
        while len(received)<5:
            r=val(poll('tcp_recv_poll',conn,i(5-len(received))));assert r.startswith('OK:Y'),r
            received+=bytes.fromhex(r.split(':',2)[2])
        assert received==b'world'
        assert val(poll('tcp_recv_poll',conn,i(5)))=='OK:Y0:'
        assert val(op('tcp_close',conn))=='OK:N;'
        assert val(op('tcp_close',conn))=='OK:N;'
        assert val(op('tcp_recv_poll',conn,i(1))).startswith('ERR:OSError:')
        t.join(4);assert not t.is_alive() and not errors,errors
    # Unsupported resolver and invalid port must not initiate a connection.
    assert val(op('tcp_start',op('tuple',text('example.invalid'),i(80)),i(1))).startswith('ERR:ValueError:')
    assert val(op('tcp_start',op('tuple',text('127.0.0.1'),i(0)),i(1))).startswith('ERR:ValueError:')
