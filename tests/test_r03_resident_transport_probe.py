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
