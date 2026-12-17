"""Native signature descriptors and ordinary source methods coexist."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError

SOURCE = '''from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography import x509

class Store:
    def sign(self, device, challenge):
        return device + challenge
    def verify(self, method, path, raw, headers):
        return method + path

def source_calls():
    store = Store()
    return [store.sign('a', 'b'), store.verify('c', 'd', b'', {})]

def native_sign(key, data):
    return key.sign(data, ec.ECDSA(hashes.SHA256()))

def native_verify(key, signature, data):
    key.verify(signature, data, ec.ECDSA(hashes.SHA256()))

def certificate_sign(builder, key):
    return builder.sign(key, hashes.SHA256())
'''

def test_native_and_source_signature_dispatch():
    compiler = Compiler(SOURCE, 'signature_fixture.py')
    code = compiler.compile(cases=[('source_calls', [])])
    for op in ('crypto:sign', 'crypto:verify', 'x509_sign', 'isclass:signature_fixture.Store'):
        assert op in code
    for method in ('sign', 'verify'):
        assert compiler.label(compiler.module, 'Store.' + method) in code
    ns = {}
    exec(SOURCE, ns)
    assert ns['source_calls']() == ['ab', 'cd']

@pytest.mark.parametrize('source', [
    "def unsupported():\n    return Store().sign(b'x', ec.ECDSA(hashes.SHA256()))\n",
    "def unsupported():\n    store = Store()\n    return store.sign(b'x', ec.ECDSA(hashes.SHA256()))\n",
])
def test_native_algorithm_cannot_escape_into_known_source_receiver(source):
    with pytest.raises(TranslationError, match='native algorithm descriptor cannot be passed to a source receiver'):
        Compiler(SOURCE + '\n' + source, 'signature_fixture.py').compile(cases=[])


def test_unsupported_algorithm_still_rejected():
    with pytest.raises(TranslationError):
        Compiler(SOURCE.replace('ec.ECDSA(hashes.SHA256())', 'ec.ECDSA(hashes.SHA384())'), 'signature_fixture.py').compile(cases=[])
