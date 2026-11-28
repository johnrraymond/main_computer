"""Secure CLI-only restart: real TLS and signed ingress, disposable backend."""
import hashlib
import http.client
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from main_computer import startup_app_diagnostic as diagnostic
from main_computer.auth_bootstrap import BootstrapAuthority, BootstrapServer, generate_tls_certificate, provision
from main_computer.auth_bootstrap_service_deployment import RegisteredHandler
from main_computer.service_supervisor import ServiceSupervisor, CHILD_SPECS
from tools.mcel_onlyoffice_cutover import DEV, auth_cookie, request, running

ROOT = Path(__file__).resolve().parents[1]


def test_secure_supervisor_mismatch_refused_before_restart(tmp_path, monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_DEPLOYMENT_MANAGED', '1')
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE', '1')
    monkeypatch.setenv('MAIN_COMPUTER_CONTROL_PORT', '8765')
    monkeypatch.setenv('MAIN_COMPUTER_INSTALLATION_MODE', 'dev')
    supervisor = SimpleNamespace(environ=lambda: {**os.environ, 'MAIN_COMPUTER_HARDENED_CANDIDATE': '0'})
    monkeypatch.setattr(diagnostic, 'find_supervisor', lambda *_: supervisor)
    monkeypatch.setattr(diagnostic, 'enqueue_supervisor_action', lambda *a, **kw: pytest.fail('unsafe restart queued'))
    with pytest.raises(OSError, match='secure configuration differs'):
        diagnostic.restart_cli(tmp_path, 8765)
    supervisor.environ = lambda: dict(os.environ)
    diagnostic.require_matching_secure_supervisor(supervisor, 8765)
    with pytest.raises(OSError, match='CONTROL_PORT'):
        diagnostic.require_matching_secure_supervisor(supervisor, 28865)


def test_managed_fallback_never_runs_without_hardened_ingress(tmp_path, monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_DEPLOYMENT_MANAGED', '1')
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE', '0')
    monkeypatch.setattr(diagnostic.subprocess, 'Popen', lambda *a, **kw: pytest.fail('insecure fallback'))
    with pytest.raises(OSError, match='not hardened'):
        diagnostic.fallback(tmp_path, 8765)


def test_launcher_keeps_current_hardened_policy_authoritative():
    text = (ROOT / 'scripts/main-computer-start-stop.ps1').read_text(encoding='utf-8-sig')
    helper = text.split('function Invoke-MainComputerStartupAppDiagnostic', 1)[1].split('function Get-PidFromPayload', 1)[0]
    assert helper.index('Resolve-MainComputerLaunchContext') < helper.index('Test-MainComputerHardenedContext') < helper.index('Set-MainComputerLaunchEnvironment $launchContext')
    assert 'refusing CLI-only downgrade or lane change' in helper
    assert 'MAIN_COMPUTER_HARDENED_CANDIDATE' in helper
    assert 'MAIN_COMPUTER_CONTROL_PORT' in helper
    assert 'ONLYOFFICE_.*' in helper


def test_real_tls_session_and_direct_backend_denial_survive_app_restart(tmp_path, monkeypatch):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        backend = sock.getsockname()[1]
    for name, value in {'MAIN_COMPUTER_DEPLOYMENT_MANAGED': '1', 'MAIN_COMPUTER_HARDENED_CANDIDATE': '1',
                        'MAIN_COMPUTER_INSTALLATION_MODE': 'dev', 'MAIN_COMPUTER_PRIMARY_OWNER': 'dev',
                        'MAIN_COMPUTER_AUTH_BOOTSTRAP_ENABLED': '1', 'MAIN_COMPUTER_CONTROL_PORT': str(backend)}.items():
        monkeypatch.setenv(name, value)
    from main_computer import auth_bootstrap
    monkeypatch.setattr(auth_bootstrap, 'HARDENED', True)
    monkeypatch.setattr(auth_bootstrap, 'PRIMARY_OWNER', 'dev')
    monkeypatch.setattr(auth_bootstrap, 'HOST', DEV)
    state = tmp_path / 'auth'
    proof = provision(state)
    cert, key, _ = generate_tls_certificate(state)
    authority = BootstrapAuthority(state)
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (proof, cert, key, state / 'authority.json')}
    # Exercise real process replacement and real ingress verification, without
    # starting unrelated production services or touching the installed profile.
    script = '''
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from main_computer.auth_bootstrap import BootstrapAuthority
from main_computer.hardened_ingress import AssertionVerifier
from tools.mcel_onlyoffice_cutover import ProbeHandler
server = ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1])), ProbeHandler)
server.lane = 'dev'
server.mc_gateway_verifier = AssertionVerifier(BootstrapAuthority(Path(sys.argv[2])))
print('backend-ready', flush=True)
print('backend-stderr', file=sys.stderr, flush=True)
server.serve_forever()
'''
    app_spec = next(spec for spec in CHILD_SPECS if spec.name == 'app')
    processes = {}
    def factory(command, cwd, stdout, stderr):
        assert command[command.index('--port') + 1] == str(backend)
        stdout.parent.mkdir(parents=True, exist_ok=True)
        env = supervisor._child_env(app_spec)
        with stdout.open('wb') as out, stderr.open('wb') as err:
            process = subprocess.Popen([sys.executable, '-u', '-c', script, str(backend), str(state)], cwd=ROOT, env=env, stdout=out, stderr=err)
        processes[process.pid] = process
        return process
    def terminate(pid):
        process = processes[pid]
        process.terminate(); process.wait(timeout=10)
    supervisor = ServiceSupervisor(root=tmp_path, python_command=sys.executable, process_factory=factory, process_terminator=terminate, output_func=None)
    monkeypatch.setattr(supervisor, '_safe_restart_emit', lambda *a, **kw: None)
    monkeypatch.setattr(supervisor, '_emit', lambda *a, **kw: None)
    path = '/api/restart-probe'
    def ready(child):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            assert child.process.poll() is None, child.stderr_path.read_text()
            if 'backend-ready' in child.stdout_path.read_text():
                return
            time.sleep(.05)
        pytest.fail('backend did not become ready')
    def direct_denied():
        conn = http.client.HTTPConnection('127.0.0.1', backend, timeout=5)
        try:
            conn.request('GET', path)
            assert conn.getresponse().status == 401
        finally:
            conn.close()
    try:
        child = supervisor._start_child(app_spec); ready(child)
        with running(BootstrapServer(('127.0.0.1', 0), authority, cert=cert, key=key, isolated_backend_ports={'dev': backend})) as gateway:
            gateway.RequestHandlerClass = RegisteredHandler
            port = gateway.server_port
            cookie = auth_cookie(gateway, proof, cert)
            for action in ('restart', 'startup-app-diagnostic'):
                assert request(DEV, port, cert, path, cookie=cookie)[0] == 200
                assert request(DEV, port, cert, path)[0] == 401
                direct_denied()
                if action == 'startup-app-diagnostic':
                    terminate(child.process.pid)
                result = supervisor._handle_control_request({'action': action, 'target': 'app', 'parameters': {'attach_cli': True, 'supervisor_pid': os.getpid(), 'expires_at': time.time()+60}})
                assert result['ok'] and result['pid'] != child.process.pid
                child = supervisor._children['app']; ready(child)
                assert result['stdout'] == str(child.stdout_path) and result['stderr'] == str(child.stderr_path)
                assert request(DEV, port, cert, path, cookie=cookie)[0] == 200
                assert request(DEV, port, cert, path)[0] == 401
                direct_denied()
                # Detachment is a relay-only operation; verify the same child,
                # secure session and denied anonymous/direct HTTP after Ctrl+D.
                with monkeypatch.context() as relay_patch:
                    relay_patch.setattr(diagnostic, "is_launch_process", lambda *a: True)
                    assert diagnostic._relay_attempt(tmp_path, result, lambda: True) == 0
                assert child.process.poll() is None
                assert supervisor._children['app'] is child
                assert request(DEV, port, cert, path, cookie=cookie)[0] == 200
                assert request(DEV, port, cert, path)[0] == 401
                direct_denied()
                assert 'backend-stderr' in child.stderr_path.read_text()
                assert all(hashlib.sha256(p.read_bytes()).hexdigest() == h for p, h in hashes.items())
    finally:
        for process in processes.values():
            if process.poll() is None:
                terminate(process.pid)
