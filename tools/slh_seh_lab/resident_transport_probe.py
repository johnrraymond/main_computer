"""Non-spending pinned TLS differential for the resident primary Worker path.

No enrollment, marketplace activation, credentials sent to the Worker listener,
new tunnel, model invocation, or financial operation. A TLS success is not a
claim that the subsequent WebSocket/Worker authentication has succeeded.
"""
from __future__ import annotations

import hashlib
import secrets
import socket
import ssl
import time

from tools import mcel_worker_employment_acceptance as r03


def tls_probe(host, port, expected, *, timeout=10):
    evidence = {'status': 'FAIL', 'stage': 'tcp_connect'}
    started = time.monotonic()
    raw = secure = None
    try:
        raw = socket.create_connection((host, port), timeout=timeout)
        evidence.update(stage='tls_handshake', local_port=raw.getsockname()[1])
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        secure = ctx.wrap_socket(raw, server_hostname=host)
        evidence['stage'] = 'certificate_pin'
        if hashlib.sha256(secure.getpeercert(binary_form=True)).digest() != expected:
            evidence['reason'] = 'SLH_TLS_PIN_MISMATCH'
            return evidence
        evidence.update(status='PASS', stage='pin_verified', tls_version=secure.version())
    except OSError as exc:
        evidence['error_class'] = type(exc).__name__
        if isinstance(exc.errno, int):
            evidence['errno'] = exc.errno
        reason = getattr(exc, 'reason', None)
        if isinstance(reason, str) and reason.isupper() and reason.replace('_', '').isalnum() and len(reason) <= 64:
            evidence['ssl_reason'] = reason
    finally:
        if secure is not None:
            secure.close()
        if raw is not None:
            raw.close()
        evidence['elapsed_seconds'] = round(time.monotonic() - started, 3)
    return evidence


def primary_probe(uri, expected, *, timeout=10, allow_lab=False):
    from main_computer.slh.seh_transport import SEHLocalClientAdapter
    adapter = SEHLocalClientAdapter(uri, allow_lab=allow_lab)
    try:
        result = tls_probe('127.0.0.1', adapter.server_address[1], expected, timeout=timeout)
        port = result.get('local_port')
        # Collect close events after the TLS probe closes its own TCP socket.
        # The adapter is unique to this probe; no unrelated streams are read.
        deadline = time.monotonic() + 3
        events = []
        while isinstance(port, int):
            events = adapter.diagnostics_for_ports([port])
            if any(row['event'] == 'adapter_handler_finished' for row in events) or time.monotonic() >= deadline:
                break
            time.sleep(.05)
        result['adapter_events'] = events
        result['adapter_events_complete'] = any(row['event'] == 'adapter_handler_finished' for row in events)
        with adapter.stats_lock:
            result['downstream_bytes'] = adapter.bytes_forwarded
        return result
    finally:
        adapter.stop()


def compare(config, expected, uri, *, timeout=10, allow_lab=False):
    host = config['host']
    direct_host = '127.0.0.1' if host == '0.0.0.0' else host
    port = config['worker_port']
    direct = tls_probe(direct_host, port, expected, timeout=timeout)
    loopback = direct.copy() if direct_host == '127.0.0.1' else tls_probe('127.0.0.1', port, expected, timeout=timeout)
    primary = primary_probe(uri, expected, timeout=timeout, allow_lab=allow_lab)
    if primary['status'] == 'PASS':
        conclusion = 'PRIMARY_TLS_VERIFIED'
    elif direct['status'] == 'PASS' and loopback['status'] != 'PASS' and direct_host != '127.0.0.1':
        conclusion = 'CONFIGURED_LISTENER_REACHABLE_LOOPBACK_TARGET_FAILED'
    elif loopback['status'] == 'PASS':
        conclusion = 'LOOPBACK_TLS_VERIFIED_PRIMARY_PATH_FAILED'
    else:
        conclusion = 'LOCAL_AND_PRIMARY_TLS_NOT_VERIFIED'
    return {'configured_bind_host': host, 'worker_port': port, 'configured_listener': direct,
            'connector_loopback_target': loopback, 'primary_seh': primary, 'conclusion': conclusion}


def run():
    from main_computer.slh.organization_state import read_config
    from main_computer.slh.seh_canonical_connection import resolve_canonical_connection
    from main_computer.slh.storage import slh_state_dir
    from tools.slh_seh_lab.dual_employment import relay_observation
    report = {'schema':'mcel.worker.employment.acceptance.v1','run_id':secrets.token_hex(12),
              'network':'mainnet','scope':'resident-primary-worker-tls-only','checks':{},
              'paid_submission_attempted':False,'r03_complete':False,
              'limitations':['TLS and certificate pin only; no WebSocket upgrade or Worker authorization.',
                             'No marketplace activation, enrollment, or financial operation.']}
    def probe():
        state = slh_state_dir()
        config = read_config(state)
        r03.require(config['enabled'] and config['configured'] and config['workers_enabled'] and config['seh_enabled'],
                    'RESIDENT_WORKER_SERVICE_NOT_ENABLED','BLOCKED')
        cert = state / 'managed-tls-cert.pem'
        r03.require(cert.is_file() and not cert.is_symlink(),'RESIDENT_TLS_PIN_UNAVAILABLE','BLOCKED')
        expected = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text(encoding='ascii'))).digest()
        uri = resolve_canonical_connection(state).seh_url
        r03.require(uri.startswith('wss://'),'CANONICAL_WSS_REQUIRED','BLOCKED')
        health = {}
        report['relay_preflight'] = health
        status = relay_observation(uri,'/readyz',evidence=health)
        r03.require(status.get('slh_connected') is True,'PRIMARY_SEH_NOT_CONNECTED','BLOCKED')
        report['transport_probe'] = evidence = compare(config, expected, uri)
        r03.require(evidence['primary_seh']['status'] == 'PASS', evidence['conclusion'])
        return {'tls_pin_verified':True}
    ok = r03.gate(report,'resident_primary_worker_tls',probe)
    report['status'] = 'PASS_RESIDENT_TLS_ONLY' if ok else report['checks']['resident_primary_worker_tls']['status']
    return report
