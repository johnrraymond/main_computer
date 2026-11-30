import hashlib
import ssl
import threading
from contextlib import ExitStack

import pytest

from tools import mcel_worker_employment_acceptance as r03
from tools.slh_seh_lab import resident_transport_probe as probe


@pytest.mark.parametrize('flags', [['--network','testnet'], ['--network','mainnet','--authorize-paid-work'],
    ['--network','mainnet','--resident-org'], ['--network','mainnet','--model-probe-only'],
    ['--network','mainnet','--authorize-worker-offer'], ['--network','mainnet','--restore-resident-marketplace','a'*24]])
def test_transport_mode_is_nonspending_only(flags):
    with pytest.raises(SystemExit):
        r03.parse(flags + ['--resident-transport-probe-only'])


def test_transport_mode_parses():
    a = r03.parse(['--network','mainnet','--resident-transport-probe-only'])
    assert a.resident_transport_probe_only and not a.authorize_paid_work and not a.authorize_worker_offer


@pytest.mark.parametrize('host,expected_conclusion', [
    ('127.0.0.1','PRIMARY_TLS_VERIFIED'),
    ('127.0.0.2','CONFIGURED_LISTENER_REACHABLE_LOOPBACK_TARGET_FAILED')])
def test_real_primary_tls_differential(tmp_path,host,expected_conclusion):
    import socket
    from main_computer.slh.authenticator import generate_identity
    from main_computer.slh.managed_gateway import transport_identity
    from main_computer.slh.seh_transport import SLHSEHConnector
    from main_computer.seh.relay import SEHRelay
    if host != '127.0.0.1':
        with socket.socket() as test:
            try: test.bind((host,0))
            except OSError: pytest.skip('Secondary loopback address unavailable')
    tls,pin = transport_identity(tmp_path)
    key,public = generate_identity()
    with ExitStack() as stack:
        listener = stack.enter_context(socket.socket())
        listener.bind((host,0)); listener.listen(8); listener.settimeout(.2)
        port = listener.getsockname()[1]
        stop = threading.Event()
        def serve():
            while not stop.is_set():
                try: conn,_ = listener.accept()
                except socket.timeout: continue
                except OSError: return
                with conn:
                    conn.settimeout(2)
                    try:
                        with tls.wrap_socket(conn,server_side=True) as secured:
                            secured.recv(1)
                    except OSError: pass
        t = threading.Thread(target=serve,daemon=True); t.start()
        stack.callback(t.join,3); stack.callback(stop.set)
        relay = SEHRelay(slh_public_key=public,host='127.0.0.1',port=0).start(); stack.callback(relay.stop)
        uri=f'ws://127.0.0.1:{relay.port}'
        tunnel=SLHSEHConnector(seh_url=uri,identity_private_key=key,gateway_port=port,allow_lab=True).connect()
        stack.callback(tunnel.stop)
        evidence=probe.compare({'host':host,'worker_port':port},bytes.fromhex(pin),uri,timeout=3,allow_lab=True)
        assert evidence['configured_listener']['status']=='PASS'
        assert evidence['conclusion']==expected_conclusion
        assert evidence['primary_seh']['adapter_events']
        assert tunnel._running.is_set()
        if host=='127.0.0.2':
            assert evidence['connector_loopback_target']['status']=='FAIL'
            assert evidence['primary_seh']['status']=='FAIL'
        else:
            assert evidence['primary_seh']['status']=='PASS'
        mismatch=probe.tls_probe(host,port,b'\0'*32,timeout=3)
        assert mismatch['status']=='FAIL' and mismatch['reason']=='SLH_TLS_PIN_MISMATCH'


@pytest.mark.parametrize('host', ['127.0.0.2', '0.0.0.0', '127.0.0.1'])
@pytest.mark.parametrize('canonical', [False, True])
def test_gateway_supervisor_routes_to_bound_worker_listener(tmp_path, monkeypatch, host, canonical):
    """Real gateway, supervisor, relay and end-to-end pinned TLS."""
    import socket
    import time
    import base64
    from main_computer.slh.authenticator import generate_identity, sign_object
    from main_computer.slh.authority import SLHAuthority
    from main_computer.slh.managed_gateway import SLHManagedGateway
    from main_computer.slh.seh_autoconnect import SEHConnectionSettings, write_seh_settings
    from main_computer.seh.relay import SEHRelay
    from tools.slh_seh_connector import service_identity

    with socket.socket() as test:
        try: test.bind((host, 0))
        except OSError: pytest.skip('Test listener address unavailable')
    state = tmp_path / 'slh'
    _, public_b64 = service_identity(state, create=True)
    authority = SLHAuthority(state)
    key, public = generate_identity()
    statement = {'version': 1, 'action': 'slh.admin.bootstrap', 'admin_id': 'owner',
                 'device_id': 'owner-device', 'public_key': public}
    authority.bootstrap({**statement, 'proof': sign_object(key, statement),
                         'bootstrap_secret': (state / 'bootstrap.secret').read_text(),
                         'admin_name': 'Owner'}, loopback=True)
    relay = SEHRelay(slh_public_key=base64.b64decode(public_b64).decode('ascii'),
                     host='127.0.0.1', port=0).start()
    gateway = SLHManagedGateway(authority, host=host, port=0, allow_seh=True)
    settings = SEHConnectionSettings(True, f'ws://127.0.0.1:{relay.port}', True, .15)
    try:
        if canonical:
            monkeypatch.setattr('main_computer.slh.seh_canonical_connection.resolve_canonical_connection',
                                lambda directory: settings)
        else:
            write_seh_settings(state, settings)
        gateway.start_background()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if gateway.seh_connection is not None and gateway.seh_connection.connected and relay.tunnel_ready:
                break
            time.sleep(.05)
        else:
            pytest.fail('Gateway or relay did not become ready')
        evidence = probe.compare({'host': host, 'worker_port': gateway.port},
                                 bytes.fromhex(gateway.fingerprint), settings.seh_url, timeout=3, allow_lab=True)
        assert evidence['conclusion'] == 'PRIMARY_TLS_VERIFIED', evidence
        assert evidence['configured_listener']['status'] == 'PASS'
        assert evidence['primary_seh']['status'] == 'PASS'
        assert evidence['connector_loopback_target']['status'] == ('FAIL' if host == '127.0.0.2' else 'PASS')
        assert gateway.seh_connection.connected
        wrong_pin = probe.primary_probe(settings.seh_url, b'\0' * 32, timeout=3, allow_lab=True)
        assert wrong_pin['reason'] == 'SLH_TLS_PIN_MISMATCH'
    finally:
        gateway.stop()
        relay.stop()
