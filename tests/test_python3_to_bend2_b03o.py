"""B03O native primitive and source-lowering checks (not production certification)."""
import os
import socket
import time
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store
from test_python3_to_bend2_b03ijk import wire


def test_keccak_checksum(native_store):
    c,probe,text,num=wire(native_store)
    for data,expected in [(b'', 'c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470'),(b'abc','4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45')]:
        assert probe('eth_keccak_bytes',native_store('bytes',data.hex()))=='OK:Y32:'+expected
        assert probe('eth_keccak_text',text(data.decode()))=='OK:Y32:'+expected
    for expected in ('0x52908400098527886E0F7030069857D2E4169EE7','0x8617E340B3D01FA5F11F306F4090FD50E238070D','0xde709f2102306220921060314715629080e2fb77','0x27b1fdb04752bbc536007a920d24acb045561c26','0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed'):
        assert probe('eth_checksum',text(expected.lower()))=='OK:S42:'+expected
    assert probe('eth_checksum',text('0xzz')).startswith('ERR:ValueError:')


def test_text_tempfile(native_store,tmp_path):
    c,probe,text,num=wire(native_store)
    f=c('tempfile_text',c('path',text(str(tmp_path))),text('.b03o-'),text('.tmp'))
    name=c('attr:name',f);path=probe('str',name).split(':',2)[-1]
    assert path.startswith(str(tmp_path)+'/.b03o-') and path.endswith('.tmp')
    assert os.stat(path).st_mode&0o777==0o600
    assert probe('file_write',f,text('line\n'))=='OK:I5;'
    assert probe('file_flush',f)=='OK:N;'
    assert probe('file_fsync',f)=='OK:N;'
    assert probe('file_close',f)=='OK:N;'
    assert open(path,'rb').read()==b'line\n'
    os.unlink(path)


def test_source_emission():
    src='''from __future__ import annotations
import fdb, tempfile
from pathlib import Path

def hashcase():
    try:
        from eth_utils import keccak
    except ImportError as exc:
        raise RuntimeError("missing") from exc
    return keccak(text="abc").hex()

def tmpcase(path):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=Path(path), prefix=".t-", suffix=".tmp", delete=False) as f:
        return f.write("abc")

def txcase(db):
    @fdb.transactional
    def read(tr, key):
        return key
    return read(db, b"x")
'''
    code=Compiler(src,'b03o.py').compile(cases=[])
    assert all(x in code for x in ('eth_keccak_text','tempfile_text','SOFdb.invoke2','SOCallback.call2(context,cb,tr,extra)','SOFdb.retry2','SOFdb.transaction_run2(context,cb,tr,extra)'))
    with pytest.raises(TranslationError):Compiler(src.replace('raise RuntimeError("missing") from exc','pass'),'b03o.py').compile(cases=[])
    with pytest.raises(TranslationError):Compiler(src.replace('read(db, b"x")','read(db)'),'b03o.py').compile(cases=[])


def test_deferred_socket(native_store):
    c,probe,text,num=wire(native_store)
    root=c('frame');cb=c('callback:fixture',root)
    srv=c('http_linked_listen',text('127.0.0.1'),num(0),cb,cb,*map(num,[16,16,16,65536,2097152,8000,15000,20000]))
    addr=probe('ws_sockname',srv)
    port=int(addr.rsplit('I',1)[1].split(';')[0]);q=c('queue',num(1))
    def connect():
        peer=socket.create_connection(('127.0.0.1',port),timeout=1);conn=c('ws_accept_poll',srv)
        assert conn!='n' and not conn.startswith('e')
        wrap=c('object:fixture.Socket');c('attrset:wire',wrap,conn);assert probe('http_socket_bind',conn,wrap)=='OK:N;'
        return peer,conn,wrap
    peer,conn,wrap=connect()
    peer2,conn2,wrap2=connect()
    try:
        assert probe('put_nowait',q,wrap)=='OK:N;'
        assert probe('put_nowait',q,wrap2).startswith('ERR:Full:')
        assert probe('http_admission_finish',conn)=='OK:N;'
        assert probe('http_admission_finish',conn2).startswith('ERR:RuntimeError:')
        assert c('get_nowait',q)==wrap
        assert probe('http_timeout_set',conn,num(0))=='OK:N;'
        assert probe('http_socket_recv_poll',conn,num(8192)).startswith('ERR:BlockingIOError:')
        peer.sendall(b'hello\0')
        for _ in range(100):
            got=probe('http_socket_recv_poll',conn,num(8192))
            if got.startswith('OK:Y'):break
            time.sleep(.001)
        assert got=='OK:Y6:68656c6c6f00'
        assert probe('http_timeout_set',conn,num(1))=='OK:N;'
        assert probe('http_socket_sendall_poll',conn,native_store('bytes',b'503 reply'.hex()))=='OK:N;'
        assert peer.recv(100)==b'503 reply'
        assert probe('http_socket_shutdown',conn,num(1))=='OK:N;'
        assert peer.recv(100)==b''
        assert probe('http_socket_close',conn)=='OK:N;'
        assert probe('task_done',q)=='OK:N;'
    finally:
        peer.close();peer2.close();c('http_shutdown',srv)


def test_length_bearing_text(native_store):
    import random
    c,probe,text,num=wire(native_store)
    rng=random.Random(303)
    samples=[b'',b'\0',b'a\0b',b'\xe2\x82',b'\xe2\x82A',b'\xed\xa0\x80',b'\xf4\x90\x80\x80',b'\xc0\xaf','\u2000π\0😀\u3000'.encode()]
    samples += [rng.randbytes(rng.randrange(1,30)) for _ in range(256)]
    for raw in samples:
        ref=native_store('bytes',raw.hex());v=c('decode_utf8_replace',ref);expected=raw.decode('utf8','replace')
        encoded=expected.encode('utf8');assert probe('encode',v)==f'OK:Y{len(encoded)}:{encoded.hex()}'
        assert probe('len',v)==f'OK:I{len(expected)};'
        assert probe('isinstance:str',v)=='OK:B1;'
        assert probe('isexact:str',v)=='OK:B1;'
        trimmed=expected.strip().encode('utf8');assert probe('encode',c('strip',v))==f'OK:Y{len(trimmed)}:{trimmed.hex()}'
        try:raw.decode('utf8')
        except UnicodeDecodeError:assert probe('decode',ref).startswith('ERR:UnicodeDecodeError:')
        else:assert probe('encode',c('decode',ref))==f'OK:Y{len(raw)}:{raw.hex()}'
    sep=native_store('text_hex','00');items=c('list');c('append',items,text('one'));c('append',items,text('two'))
    joined=c('str_join',sep,items);assert probe('encode',joined)=='OK:Y7:6f6e650074776f'
    mixed=c('add',text('prefix:'),c('decode_utf8_replace',native_store('bytes','ff00')))
    error=c('error:RuntimeError',mixed);caught=c('catch',error)
    assert probe('encode',c('str',caught))=='OK:Y11:7072656669783aefbfbd00'
    assert probe('encode_ascii',mixed).startswith('ERR:UnicodeEncodeError:')
    assert probe('encode_ascii',sep)=='OK:Y1:00'
    assert probe('decode_ascii',native_store('bytes','ff')).startswith('ERR:UnicodeDecodeError:')
    assert probe('encode_latin1_replace',native_store('text_hex','c3a9e282ac'))=='OK:Y2:e93f'


def test_text_source():
    from tools.python3_to_bend2.b03o_capabilities import PROBE,CASES
    code=Compiler(PROBE,'b03o-text.py').compile(cases=CASES)
    assert all(k in code for k in ('text_hex','decode_utf8_replace','str_join','encode_ascii','encode_latin1_replace'))


def test_legacy_eth_signing(native_store):
    import hashlib,hmac,runpy
    from pathlib import Path
    from cryptography.hazmat.primitives.asymmetric import ec,utils
    from cryptography.hazmat.primitives import hashes
    oracle=runpy.run_path(str(Path(__file__).resolve().parents[1]/'main_computer/multisession_key_signing.py'))
    keccak=oracle['keccak256'];order=oracle['_SECP256K1_N'];point_mul=oracle['_point_multiply'];generator=oracle['_SECP256K1_G']
    def rlp(x):
        if isinstance(x,int):x=x.to_bytes((x.bit_length()+7)//8,'big')
        if isinstance(x,list):raw=b''.join(map(rlp,x));base=192
        else:
            raw=x;base=128
            if len(raw)==1 and raw[0]<128:return raw
        n=len(raw)
        if n<=55:return bytes([base+n])+raw
        length=n.to_bytes((n.bit_length()+7)//8,'big');return bytes([base+55+len(length)])+length+raw
    def sign_ref(tx,key):
        fields=[tx['nonce'],tx['gasPrice'],tx['gas'],bytes.fromhex(tx['to'][2:]),tx['value'],bytes.fromhex(tx['data'][2:])]
        digest=keccak(rlp(fields+[tx['chainId'],0,0]));z=int.from_bytes(digest,'big');secret=int.from_bytes(key,'big')
        def mac(k,m):return hmac.new(k,m,hashlib.sha256).digest()
        K=b'\0'*32;V=b'\1'*32;material=key+(z%order).to_bytes(32,'big')
        K=mac(K,V+b'\0'+material);V=mac(K,V);K=mac(K,V+b'\1'+material);V=mac(K,V);V=mac(K,V)
        nonce=int.from_bytes(V,'big');assert 0<nonce<order
        x,y=point_mul(nonce,generator);r=x%order;s=(pow(nonce,-1,order)*(z+r*secret))%order;parity=y&1
        if s>order//2:s=order-s;parity^=1
        pub=ec.derive_private_key(secret,ec.SECP256K1()).public_key()
        pub.verify(utils.encode_dss_signature(r,s),digest,ec.ECDSA(utils.Prehashed(hashes.SHA256())))
        return rlp(fields+[35+2*tx['chainId']+parity,r,s])
    c,probe,text,num=wire(native_store)
    def address(raw):
        a=c('eth_account_from_key',text(raw));return probe('attr:address',a).split(':',2)[-1]
    def checksum(addr):return probe('eth_checksum',text(addr)).split(':',2)[-1]
    def dict_ref(tx):return c('dict',*[r for k,v in tx.items() for r in (text(k),num(v) if isinstance(v,int) else text(v))])
    sample={'nonce':9,'gasPrice':20_000_000_000,'gas':21000,'to':'0x'+'35'*20,'value':10**18,'data':'0x','chainId':1}
    for i in range(8):
        key=bytes.fromhex('46'*32) if i==0 else (i*23123+1).to_bytes(32,'big');keystr='0x'+key.hex()
        expected_address=oracle['private_key_to_address'](int.from_bytes(key,'big'))
        assert address(keystr)==checksum(expected_address)
        tx=sample.copy()
        if i:tx.update(nonce=i*19,chainId=11155111+i,gas=21000+i*100,gasPrice=10**20+i,value=2**200+i,data='0x'+bytes(range(i*40)).hex() if i<7 else '0x'+'ab'*310,to=checksum('0x'+'a1'*20))
        expected=sign_ref(tx,key);actual=c('eth_account_sign_legacy',dict_ref(tx),text(keystr))
        assert probe('attr:raw_transaction',actual)==f'OK:Y{len(expected)}:{expected.hex()}'
        if not i:
            # Published EIP-155 example's signature prefix and known address.
            assert expected.hex().startswith('f86c098504a817c800825208943535353535353535353535353535353535353535880de0b6b3a76400008025a028ef61340bd939bc2195fe537567866003e1a15d3c71ff63e1590620aa636276')
            assert expected_address=='0x9d8a62f656a8d1615c1294fd71e9cfb3e4855a4f'
    assert probe('eth_account_from_key',text('0x'+'00'*32)).startswith('ERR:ValueError:')
    assert probe('eth_account_sign_legacy',dict_ref(dict(sample,nonce=-1)),text('0x'+'46'*32)).startswith('ERR:ValueError:')
    assert probe('eth_account_sign_legacy',dict_ref(dict(sample,gas=2**256)),text('0x'+'46'*32)).startswith('ERR:ValueError:')
    assert probe('eth_account_sign_legacy',dict_ref(dict(sample,chainId=0)),text('0x'+'46'*32)).startswith('ERR:ValueError:')


def test_eth_source():
    code=Compiler('''def f(k):
    try:
        from eth_account import Account
    except ImportError:
        raise RuntimeError("missing")
    a=Account.from_key(k).address
    tx=Account.sign_transaction({"nonce":9,"gasPrice":20000000000,"gas":21000,"to":"0x3535353535353535353535353535353535353535","value":1000000000000000000,"data":"0x","chainId":1},k)
    return (a,getattr(tx,"raw_transaction",None))
''','eth.py').compile(cases=[])
    assert 'eth_account_from_key' in code and 'eth_account_sign_legacy' in code
