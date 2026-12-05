"""Regression for independently trusted, same-subject gateway certificates."""
import importlib.util
import ssl
import socket
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

spec = importlib.util.spec_from_file_location('post_install_domain_tls', Path(__file__).resolve().parents[1] / 'scripts/windows/post-install-verify.py')
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)

SERVER_AUTH = '1.3.6.1.5.5.7.3.1'


def certificate(root, host):
    root.mkdir()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Main Computer Authentication Bootstrap')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256()))
    certpath = root / 'tls-cert-localhost.pem'
    keypath = root / 'tls-key-localhost.pem'
    certpath.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    keypath.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return certpath, keypath, cert.public_bytes(serialization.Encoding.DER)


@pytest.fixture(scope='module')
def certs(tmp_path_factory):
    root = tmp_path_factory.mktemp('domain-certs')
    return {name: certificate(root / name, name + '.main-computer.localhost') for name in ('debug', 'safe', 'unleashed')}


def roots(monkeypatch, entries):
    def enum(store):
        assert store == 'ROOT'
        return entries
    monkeypatch.setattr(ssl, 'enum_certificates', enum, raising=False)


def probe(cert, context, host):
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(str(cert[0]), str(cert[1]))
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        listener.settimeout(5)
        port = listener.getsockname()[1]
        errors = []
        client_rejected = False
        def server():
            accepted = False
            try:
                with listener.accept()[0] as raw:
                    accepted = True
                    raw.settimeout(5)
                    with server_context.wrap_socket(raw, server_side=True) as conn:
                        conn.sendall(b'OK')
            except Exception as exc:
                errors.append((accepted, exc))
        thread = threading.Thread(target=server, daemon=True)
        thread.start()
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=5) as raw:
                with context.wrap_socket(raw, server_hostname=host) as tls:
                    assert tls.getpeercert(binary_form=True) == cert[2]
                    assert tls.recv(2) == b'OK'
        except ssl.SSLCertVerificationError:
            client_rejected = True
            raise
        finally:
            thread.join(6)
            assert not thread.is_alive()
            # Windows can reset the server socket instead of delivering a TLS
            # alert when the client rejects the certificate. Accept either
            # transport outcome only after the client independently refused TLS.
            unexpected = [exc for accepted, exc in errors if not (
                accepted and client_rejected
                and isinstance(exc, (ssl.SSLError, ConnectionResetError))
            )]
            assert not unexpected


@pytest.mark.parametrize('name', ['debug', 'safe', 'unleashed'])
def test_domain_uses_exact_windows_trusted_certificate(monkeypatch, certs, name):
    roots(monkeypatch, [(c[2], 'x509_asn', frozenset({SERVER_AUTH})) for c in certs.values()])
    cert = certs[name]
    context = V.domain_tls_context(cert[0].parent)
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    probe(cert, context, name + '.main-computer.localhost')


@pytest.mark.parametrize('trust', [frozenset(), frozenset({'1.3.6.1.5.5.7.3.2'})])
def test_trust_for_another_purpose_refused(monkeypatch, certs, trust):
    cert = certs['debug']
    roots(monkeypatch, [(cert[2], 'x509_asn', trust)])
    with pytest.raises(ValueError, match='GATEWAY_TLS_CERT_NOT_TRUSTED_BY_WINDOWS'):
        V.domain_tls_context(cert[0].parent)


def test_missing_windows_trust_refused_even_for_same_subject(monkeypatch, certs):
    roots(monkeypatch, [(certs['safe'][2], 'x509_asn', True)])
    with pytest.raises(ValueError, match='GATEWAY_TLS_CERT_NOT_TRUSTED_BY_WINDOWS'):
        V.domain_tls_context(certs['debug'][0].parent)


def test_wrong_peer_refused_even_when_windows_trusts_both(monkeypatch, certs):
    roots(monkeypatch, [(c[2], 'x509_asn', True) for c in certs.values()])
    context = V.domain_tls_context(certs['debug'][0].parent)
    with pytest.raises(ssl.SSLCertVerificationError):
        probe(certs['safe'], context, 'safe.main-computer.localhost')


def test_wrong_hostname_refused(monkeypatch, certs):
    roots(monkeypatch, [(certs['debug'][2], 'x509_asn', True)])
    context = V.domain_tls_context(certs['debug'][0].parent)
    with pytest.raises(ssl.SSLCertVerificationError):
        probe(certs['debug'], context, 'safe.main-computer.localhost')


def test_missing_certificate_refused(tmp_path):
    with pytest.raises(ValueError, match='GATEWAY_TLS_CERT_MISSING'):
        V.domain_tls_context(tmp_path)


def test_bundle_refused(tmp_path, certs):
    (tmp_path / 'tls-cert-localhost.pem').write_bytes(certs['debug'][0].read_bytes() + certs['safe'][0].read_bytes())
    with pytest.raises(ValueError, match='GATEWAY_TLS_CERT_INVALID'):
        V.domain_tls_context(tmp_path)


def test_request_uses_supplied_context_and_domain_port(monkeypatch):
    from email.message import Message
    seen = {}
    context = object()
    class Response:
        status = 200
        headers = Message()
        def read(self, size): return b'{}'
    class Connection:
        def __init__(self, host, port, **kw): seen.update(host=host, port=port, **kw)
        def request(self, method, path, **kw): seen.update(method=method, path=path, **kw)
        def getresponse(self): return Response()
        def close(self): seen['closed'] = True
    monkeypatch.setattr(V, 'LocalTLS', Connection)
    assert V.request('debug.main-computer.localhost', '/api/auth/bootstrap/verify', context=context, body={})[0] == 200
    assert seen['context'] is context and seen['port'] == 28875 and seen['closed']
    assert seen['headers']['Origin'] == 'https://debug.main-computer.localhost:28875'


def test_negative_probe_preserves_client_rejection_on_server_reset(monkeypatch, certs):
    roots(monkeypatch, [(certs['debug'][2], 'x509_asn', True)])
    context = V.domain_tls_context(certs['debug'][0].parent)
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    original = ssl.SSLContext.wrap_socket
    seen = []

    def reset_after_rejection(self, *args, **kwargs):
        try:
            return original(self, *args, **kwargs)
        except (ssl.SSLError, ConnectionResetError):
            if kwargs.get('server_side'):
                seen.append(True)
                raise ConnectionResetError(10054, 'peer rejected TLS')
            raise

    monkeypatch.setattr(ssl.SSLContext, 'wrap_socket', reset_after_rejection)
    with pytest.raises(ssl.SSLCertVerificationError):
        probe(certs['debug'], context, 'safe.main-computer.localhost')
    assert seen == [True]


def test_positive_probe_does_not_ignore_server_reset(monkeypatch, certs):
    roots(monkeypatch, [(certs['debug'][2], 'x509_asn', True)])
    context = V.domain_tls_context(certs['debug'][0].parent)
    original = ssl.SSLSocket.sendall

    def reset_after_send(self, *args, **kwargs):
        original(self, *args, **kwargs)
        if self.server_side:
            raise ConnectionResetError(10054, 'unexpected reset after successful TLS')

    monkeypatch.setattr(ssl.SSLSocket, 'sendall', reset_after_send)
    with pytest.raises(AssertionError, match='ConnectionResetError'):
        probe(certs['debug'], context, 'debug.main-computer.localhost')
