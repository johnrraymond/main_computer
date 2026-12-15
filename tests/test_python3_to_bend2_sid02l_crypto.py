"""Shared crypto source lowering and native OpenSSL/CPython interoperability."""
from datetime import datetime, timezone, timedelta
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from datetime import datetime, timezone, timedelta
import secrets
import base64
import hmac
import hashlib

def otp_primitives(key,data):
    return [base64.b32encode(data),base64.b32decode(data,casefold=False),hmac.new(key,data,hashlib.sha256).digest()]

def seal(key, nonce, data, aad):
    return AESGCM(key).encrypt(nonce, data, aad)

def open_sealed(key, nonce, data, aad):
    try:
        return AESGCM(key).decrypt(nonce, data, aad)
    except InvalidTag:
        return None

def new_secret():
    return secrets.token_bytes(32)

def certificate():
    key = ec.generate_private_key(ec.SECP256R1())
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=5))
            .not_valid_after(now+timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
            .sign(key,hashes.SHA256()))
    return [cert.public_bytes(serialization.Encoding.PEM),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())]

def parse(pem, keypem):
    cert = x509.load_pem_x509_certificate(pem)
    key = serialization.load_pem_private_key(keypem, password=None)
    return [cert.public_bytes(serialization.Encoding.DER), cert.not_valid_after_utc,
            isinstance(key,ec.EllipticCurvePrivateKey),isinstance(key.curve,ec.SECP256R1)]
'''

def test_crypto_source():
    code=Compiler(SOURCE,'crypto_fixture.py').compile(cases=[])
    for op in ('aead_new','aead_encrypt','aead_decrypt','erris:InvalidTag','secret_token_bytes',
               'x509_builder','x509_name_attr','x509_set:subject','x509_set:issuer','x509_set:public',
               'x509_set:serial','x509_serial','x509_set:before','x509_set:after','x509_basic',
               'x509_extension','x509_sign','x509_pem','x509_der','x509_load','attr:not_valid_after_utc',
               'crypto:private_pem','crypto:load_private','crypto:isprivate','crypto:curve','b32encode','b32decode','crypto:hmac_sha256_bytes'):
        assert op in code,op
    c=assets(code)['native_scalar_effects.c']
    assert b'so_aes_effect' in c and b'#include "service_crypto_extra.h"' not in c

@pytest.mark.parametrize('source',[
    'from cryptography import x509\ndef f():\n    return x509.SubjectAlternativeName([])\n',
    'from cryptography.hazmat.primitives import serialization\ndef f(raw):\n    return serialization.load_pem_private_key(raw,password=b"pw")\n',
    'from cryptography.hazmat.primitives import serialization\ndef f(k):\n    return k.private_bytes(serialization.Encoding.DER,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())\n',
])
def test_unadmitted_crypto(source):
    with pytest.raises(TranslationError): Compiler(source,'crypto_fixture.py').compile(cases=[])

def test_native_aead(native_store):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def b(x):return c('bytes',x.hex())
    def val(r):
        s=c('probe',r);assert s.startswith('OK:Y'),s
        return bytes.fromhex(s.split(':')[-1])
    root=op('frame');seen=set()
    for length in (16,24,32):
        key=bytes(range(length));ref=op('aead_new',b(key));op('put:aes',root,ref)
        assert op('flag',op('collect_quiescent',root))=='1'
        for nonce in (bytes(8),bytes(12),bytes(128)):
            for data in (b'',b'hello\x00\xff'):
                for aad in (None,b'',b'context\x00'):
                    nr,dr,ar=b(nonce),b(data),c('none') if aad is None else b(aad)
                    expected=AESGCM(key).encrypt(nonce,data,aad)
                    actual=val(op('aead_encrypt',ref,nr,dr,ar));assert actual==expected
                    assert val(op('aead_decrypt',ref,nr,b(expected),ar))==data
                    for dn,dd,da in ((b(bytes([1])+nonce[1:]),b(expected),ar),(nr,b(expected[:-1]+bytes([expected[-1]^1])),ar),(nr,b(expected),b(b'wrong'))):
                        r=op('aead_decrypt',ref,dn,dd,da)
                        assert c('probe',r).startswith('ERR:InvalidTag:')
                        assert c('probe',op('erris:InvalidTag',r))=='OK:B1;'
        assert c('probe',op('aead_decrypt',ref,b(bytes(12)),b(b'bad'),b(b''))).startswith('ERR:InvalidTag:')
        assert c('probe',op('aead_encrypt',ref,b(b'short'),b(b''),b(b''))).startswith('ERR:ValueError:')
    assert c('probe',op('aead_new',b(b'bad'))).startswith('ERR:ValueError:')
    import base64,hmac,hashlib
    for length in range(65):
        raw=bytes(range(length));encoded=base64.b32encode(raw)
        assert val(op('b32encode',b(raw)))==encoded
        assert val(op('b32decode',b(encoded)))==raw
        assert val(op('b32decode',c('text',encoded.decode('ascii'))))==raw
        assert val(op('crypto:hmac_sha256_bytes',b(raw),b(b'fixture\x00')))==hmac.new(raw,b'fixture\x00',hashlib.sha256).digest()
    for malformed in (b'INVALID',b'AA======'.lower(),b'AA=====A',b'AA======'[:-1],b'========',b'1A======'):
        with pytest.raises(ValueError):base64.b32decode(malformed)
        assert c('probe',op('b32decode',b(malformed))).startswith('ERR:BinasciiError:')
    for _ in range(32):
        v=val(op('secret_token_bytes',c('integer','32')));assert len(v)==32 and v not in seen;seen.add(v)
    assert op('flag',op('collect_quiescent',op('frame')))=='1'

def test_native_leaf_certificate_and_key(native_store,tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes,serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def b(x):return c('bytes',x.hex())
    def text(x):return c('text',x)
    def val(r):
        s=c('probe',r);assert s.startswith('OK:Y'),s
        return bytes.fromhex(s.split(':')[-1])
    def iserr(r,kind):assert c('probe',r).startswith('ERR:'+kind+':'),c('probe',r)
    def dt(t):return op('datetime_parse',text(t.isoformat()))
    now=datetime.now(timezone.utc).replace(microsecond=0)
    start,end=now-timedelta(minutes=5),now+timedelta(days=365)
    key=op('crypto:generate');pub=op('crypto:public',key)
    private=val(op('crypto:private_pem',key));assert private.startswith(b'-----BEGIN PRIVATE KEY-----')
    python_key=serialization.load_pem_private_key(private,password=None)
    assert isinstance(python_key.curve,ec.SECP256R1)
    loaded=op('crypto:load_private',b(private))
    assert c('probe',op('crypto:isprivate',loaded))=='OK:B1;'
    assert c('probe',op('crypto:curve',loaded))=='OK:B1;'
    assert val(op('crypto:der',op('crypto:public',loaded)))==python_key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    iserr(op('crypto:load_private',b(b'garbage')),'ValueError')
    encrypted=python_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.BestAvailableEncryption(b'fixture-password'))
    iserr(op('crypto:load_private',b(encrypted)),'ValueError')
    iserr(op('crypto:private_pem',pub),'TypeError')
    a=op('x509_name_attr',text('localhost'));ls=op('list');op('append',ls,a);name=op('x509_name',ls)
    builder=op('x509_builder');first=op('x509_set:subject',builder,name)
    # The original immutable builder can be reused; duplicate assignment cannot.
    assert op('x509_set:subject',builder,name) != first
    iserr(op('x509_set:subject',first,name),'ValueError')
    serial=op('x509_serial');s=c('probe',serial);number=int(s[4:-1]);assert 0<number<2**159
    leaf=first
    for field,arg in [('issuer',name),('public',pub),('serial',serial),('before',dt(start)),('after',dt(end))]:leaf=op('x509_set:'+field,leaf,arg)
    iserr(op('x509_set:serial',builder,c('integer',str(2**159))),'ValueError')
    basic=op('x509_basic',c('false'),c('none'));leaf=op('x509_extension',leaf,basic,c('true'))
    iserr(op('x509_basic',c('true'),c('none')),'NotImplementedError')
    iserr(op('x509_set:after',op('x509_set:before',builder,dt(end)),dt(start)),'ValueError')
    iserr(op('x509_sign',builder,key),'ValueError')
    iserr(op('x509_sign',leaf,op('crypto:generate')),'NotImplementedError')
    cert=op('x509_sign',leaf,key);pem=val(op('x509_pem',cert));der=val(op('x509_der',cert));parsed=x509.load_pem_x509_certificate(pem)
    assert parsed.public_bytes(serialization.Encoding.DER)==der
    assert parsed.subject==parsed.issuer==x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'localhost')])
    assert parsed.serial_number==number and parsed.not_valid_before_utc==start and parsed.not_valid_after_utc==end
    ext=parsed.extensions.get_extension_for_class(x509.BasicConstraints);assert ext.critical and not ext.value.ca and ext.value.path_length is None
    python_key.public_key().verify(parsed.signature,parsed.tbs_certificate_bytes,ec.ECDSA(hashes.SHA256()))
    loaded=op('x509_load',b(pem));assert val(op('x509_der',loaded))==der
    assert c('probe',op('eq',op('attr:not_valid_after_utc',loaded),dt(end)))=='OK:B1;'
    assert c('probe',op('gt',op('attr:not_valid_after_utc',loaded),dt(now)))=='OK:B1;'
    iserr(op('x509_load',b(b'garbage')),'ValueError')
    certfile,keyfile=tmp_path/'cert.pem',tmp_path/'key.pem';certfile.write_bytes(pem);keyfile.write_bytes(private)
    ctx=op('tls_context',c('integer','17'));assert c('probe',op('tls_load_chain',ctx,text(str(certfile)),text(str(keyfile))))=='OK:N;'
    root=op('frame');op('put:cert',root,cert);assert op('flag',op('collect_quiescent',root))=='1';assert val(op('x509_der',cert))==der
