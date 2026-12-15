"""Native SSLContext subset: source emission and actual OpenSSL context effects."""
import ssl
from datetime import datetime, timedelta, timezone
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import ssl
from ssl import PROTOCOL_TLS_SERVER, TLSVersion

def configure(cert, key):
    ctx = ssl.SSLContext(PROTOCOL_TLS_SERVER)
    ctx.minimum_version = TLSVersion.TLSv1_2
    try:
        ctx.load_cert_chain(certfile=cert, keyfile=key)
    except ssl.SSLError:
        return None
    return [isinstance(ctx, ssl.SSLContext), ctx.minimum_version,
            ctx.verify_mode, ctx.check_hostname, type(ctx).__name__]

def parse(pem):
    return ssl.PEM_cert_to_DER_cert(pem)

def default_client():
    ctx = ssl.create_default_context()
    return [ctx.verify_mode, ctx.check_hostname]
'''


def test_source_emission():
    code = Compiler(SOURCE, 'tls_fixture.py').compile(cases=[])
    for op in ('tls_context', 'tls_load_chain', 'tls_default_context', 'tls_pem_der',
               'attrset:minimum_version', 'isinstance:SSLContext', 'erris:SSLError'):
        assert op in code, op
    c = assets(code)['native_scalar_effects.c']
    assert b'so_tls_make' in c and b'#include "service_tls.h"' not in c


@pytest.mark.parametrize('source', [
    'import ssl\ndef f():\n    return ssl.create_default_context(cafile="foo")\n',
    'import ssl\ndef f(s):\n    c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)\n    return c.wrap_socket(s, server_side=True)\n',
    'import ssl\ndef f(c):\n    return c.load_cert_chain("c", "k", password="p")\n',
])
def test_unqualified_operations_rejected(source):
    with pytest.raises(TranslationError):
        Compiler(source, 'tls_fixture.py').compile(cases=[])


@pytest.fixture
def certificate_pair(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1))
            .sign(key, hashes.SHA256()))
    certfile, keyfile, wrongkey = [tmp_path/n for n in ('cert.pem', 'key.pem', 'wrong.pem')]
    certfile.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    for file, k in [(keyfile,key), (wrongkey,ec.generate_private_key(ec.SECP256R1()))]:
        file.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return certfile,keyfile,wrongkey


def test_native_tls_context_contract(native_store, certificate_pair):
    c = native_store
    cert,key,wrongkey = certificate_pair
    def op(name,*refs): return c(name,','.join(refs))
    def probe(name,*refs): return c('probe',op(name,*refs))
    def integer(n): return c('integer',str(n))
    def text(s): return c('text',str(s))
    ctx=op('tls_context',integer(17))
    assert probe('isinstance:SSLContext',ctx)=='OK:B1;'
    assert probe('attr:protocol',ctx)=='OK:I17;'
    assert probe('attr:minimum_version',ctx)=='OK:I771;'
    assert probe('attr:verify_mode',ctx)=='OK:I0;'
    assert probe('attr:check_hostname',ctx)=='OK:B0;'
    assert probe('attrset:minimum_version',ctx,integer(772))=='OK:N;'
    assert probe('attr:minimum_version',ctx)=='OK:I772;'
    assert probe('attrset:minimum_version',ctx,integer(769)).startswith('ERR:ValueError:')
    assert probe('attr:minimum_version',ctx)=='OK:I772;'
    assert probe('tls_load_chain',ctx,text(cert),text(key))=='OK:N;'
    err=op('tls_load_chain',ctx,text(cert),text(wrongkey))
    assert c('probe',err).startswith('ERR:SSLError:')
    assert probe('erris:OSError',err)=='OK:B1;'
    assert probe('tls_load_chain',ctx,text(cert),text(key.parent/'missing.pem')).startswith('ERR:SSLError:')
    assert probe('tls_load_chain',ctx,text(cert),text(key))=='OK:N;'
    pem=cert.read_text(); der=ssl.PEM_cert_to_DER_cert(pem)
    assert probe('tls_pem_der',text(pem))==f'OK:Y{len(der)}:'+der.hex()
    assert probe('tls_pem_der',text('invalid')).startswith('ERR:ValueError:')
    client=op('tls_default_context')
    assert probe('attr:verify_mode',client)=='OK:I2;'
    assert probe('attr:check_hostname',client)=='OK:B1;'
    assert probe('attrset:verify_mode',client,integer(0)).startswith('ERR:ValueError:')
    assert probe('attrset:check_hostname',client,c('false'))=='OK:N;'
    assert probe('attrset:verify_mode',client,integer(0))=='OK:N;'
    assert probe('attr:verify_mode',client)=='OK:I0;'
    assert probe('attr:check_hostname',client)=='OK:B0;'
    assert probe('attrset:check_hostname',client,c('true'))=='OK:N;'
    assert probe('attr:verify_mode',client)=='OK:I2;'
    assert probe('attr:check_hostname',client)=='OK:B1;'
    root=op('frame');op('put:tls',root,ctx)
    assert op('flag',op('collect_quiescent',root))=='1'
    assert probe('attr:minimum_version',ctx)=='OK:I772;'
    assert probe('tls_load_chain',ctx,text(cert),text(key))=='OK:N;'
    root=op('frame');assert op('flag',op('collect_quiescent',root))=='1'


def _openssl_handshake(server_ctx, client_ctx, hostname):
    """Test-only OpenSSL memory BIO connection. Not a runtime socket adapter."""
    import ctypes as c
    ssl_lib=c.CDLL('libssl.so.3')
    P=c.c_void_p; I=c.c_int; S=c.c_char_p
    def fn(name, restype, *args):
        f=getattr(ssl_lib,name);f.restype=restype;f.argtypes=list(args);return f
    new=fn('SSL_new',P,P);free=fn('SSL_free',None,P)
    pair=fn('BIO_new_bio_pair',I,c.POINTER(P),c.c_size_t,c.POINTER(P),c.c_size_t)
    set_bio=fn('SSL_set_bio',None,P,P,P)
    accept=fn('SSL_set_accept_state',None,P);connect=fn('SSL_set_connect_state',None,P)
    sethost=fn('SSL_set1_host',I,P,S)
    step=fn('SSL_do_handshake',I,P);error=fn('SSL_get_error',I,P,I)
    version=fn('SSL_get_version',S,P)
    server,client=new(server_ctx),new(client_ctx)
    assert server and client
    try:
        a,b=P(),P();assert pair(c.byref(a),0,c.byref(b),0)==1
        set_bio(server,a,a);set_bio(client,b,b);accept(server);connect(client)
        assert sethost(client,hostname.encode())==1
        done=[False,False]
        for _ in range(100):
            for i,conn in enumerate((client,server)):
                if done[i]:continue
                r=step(conn)
                if r==1:done[i]=True
                elif error(conn,r) not in (2,3):return None
            if all(done):return version(client).decode()
        raise AssertionError('in-memory TLS handshake did not converge')
    finally:
        free(client);free(server)


def test_actual_context_enforces_tls_version_and_identity(native_store,certificate_pair):
    import ctypes as c
    call=native_store;cert,key,wrongkey=certificate_pair
    def op(name,*refs):return call(name,','.join(refs))
    def integer(n):return call('integer',str(n))
    def text(s):return call('text',str(s))
    def probe(name,*refs):return call('probe',op(name,*refs))
    server=op('tls_context',integer(17));client=op('tls_default_context')
    assert probe('attrset:minimum_version',server,integer(772))=='OK:N;'
    assert probe('tls_load_chain',server,text(cert),text(key))=='OK:N;'
    assert probe('tls_load_chain',server,text(cert),text(wrongkey)).startswith('ERR:SSLError:')
    # Test-only trust anchor for the disposable certificate; production context
    # remains system-trust-only and does not expose this mutation.
    lib=c.CDLL('libssl.so.3');P=c.c_void_p
    trust=lib.SSL_CTX_load_verify_locations;trust.argtypes=[P,c.c_char_p,c.c_char_p];trust.restype=c.c_int
    server_ctx=call.tls_context(server);client_ctx=call.tls_context(client)
    assert trust(client_ctx,str(cert).encode(),None)==1
    assert _openssl_handshake(server_ctx,client_ctx,'localhost')=='TLSv1.3'
    assert _openssl_handshake(server_ctx,client_ctx,'wrong.invalid') is None
    # An unrelated context has no test trust anchor.
    untrusted=op('tls_default_context')
    assert _openssl_handshake(server_ctx,call.tls_context(untrusted),'localhost') is None
    # The actual server SSL_CTX refuses TLS 1.2 when configured for TLS 1.3.
    ctrl=lib.SSL_CTX_ctrl;ctrl.argtypes=[P,c.c_int,c.c_long,P];ctrl.restype=c.c_long
    assert ctrl(client_ctx,124,771,None)==1  # SET_MAX_PROTO_VERSION
    assert _openssl_handshake(server_ctx,client_ctx,'localhost') is None
