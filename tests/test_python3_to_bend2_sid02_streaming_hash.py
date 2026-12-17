"""Streaming SHA-256 source lowering and native differential tests."""
import hashlib
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store

@pytest.mark.parametrize('ctor',['hashlib.sha256()','hashlib.sha256(b"start")'])
def test_source(ctor):
    src=f'''import hashlib
def f(data):
    digest = {ctor}
    digest.update(data)
    return (digest.digest(),digest.hexdigest())
'''
    code=Compiler(src,'fixture.py').compile(cases=[])
    for token in ('sha256_state_new','sha256_state_update','sha256_state_digest','sha256_state_hexdigest'):
        assert token in code

def test_source_dispatch():
    src='''import hashlib
class Other:
    def update(self,x): return x

def f(x):
    h=hashlib.sha256()
    h.update(x)
    return h.hexdigest()

def g(x): return Other().update(x)
'''
    code=Compiler(src,'fixture.py').compile(cases=[])
    assert 'sha256_state_update' in code
    assert 'sha256_state_hexdigest' in code

def test_native(native_store):
    c=native_store
    def op(cmd,*refs):return c(cmd,','.join(refs))
    def probe(ref):return c('probe',ref)
    def b(x):return c('bytes',x.hex())
    for initial in (b'', b'prefix\x00', bytes(range(256))):
        actual=op('sha256_state_new',b(initial));expected=hashlib.sha256(initial)
        for chunk in (b'',b'abc', bytes(range(256))*1024, b'last\x00'):
            for _ in range(2):
                assert probe(op('sha256_state_digest',actual))==probe(b(expected.digest()))
                assert probe(op('sha256_state_hexdigest',actual))==probe(c('text',expected.hexdigest()))
            assert probe(op('sha256_state_update',actual,b(chunk)))=='OK:N;'
            expected.update(chunk)
        assert probe(op('sha256_state_hexdigest',actual))==probe(c('text',expected.hexdigest()))
        assert probe(op('sha256_state_update',actual,c('text','invalid'))).startswith('ERR:TypeError:')
        assert probe(op('sha256_state_hexdigest',actual))==probe(c('text',expected.hexdigest()))
    assert probe(op('sha256_state_new',c('text','invalid'))).startswith('ERR:TypeError:')
