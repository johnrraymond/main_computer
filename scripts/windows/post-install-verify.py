"""Read-only installed-product checks, plus one disposable, revoked auth session.

Never starts services, installs packages, repairs ACLs, or submits paid work.
This is a baseline installation diagnostic, not a complete release certificate.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import time
from http.cookies import SimpleCookie
from datetime import datetime, timezone
from uuid import uuid4

MANIFEST = 'scripts/windows/post-install-manifest.json'
LAUNCHER = 'runtime/start_stop/main-computer-launcher.json'
INSTALL_MANIFEST = 'runtime/main-computer-install.json'
REQUIRED = frozenset({
    'pyproject.toml', 'requirements.txt', 'start_v2.bat', 'stop_v2.bat',
    'main_computer/bootstrap/cli.py', 'main_computer/bootstrap/install_root.py', 'main_computer/bootstrap/upgrade.py', 'tools/install_upgrade_recovery.py', 'main_computer/auth_bootstrap.py',
    'main_computer/bootstrap/install_data_contract.py', 'main_computer/install_data_contract.json',
    'main_computer/bootstrap/user_file_lifecycle.py', 'main_computer/install_user_file_contract.json',
    'main_computer/bootstrap/install_migrations.py', 'main_computer/bootstrap/install_state_migrations.py', 'main_computer/navigation_receipt_migrations.py', 'main_computer/mcel_navigation_receipts.py',
    'main_computer/auth_windows_acl.py', 'main_computer/hardened_ingress.py',
    'main_computer/onlyoffice_deployment.py', 'main_computer/mcel_applications_shell_host.py',
    'main_computer/auth_hostnames.py', 'main_computer/slh/storage.py',
    'tools/mcel_functional_auth.py', 'scripts/main-computer-start-stop.ps1',
    'scripts/windows/post-install-verify.py', 'scripts/windows/verify-main-computer-installation.ps1',
    'main_computer/bootstrap/installed_verification.py', 'main_computer/bootstrap/data_recovery.py',
    'main_computer/gateway_domains.py',
    'main_computer/auth_bootstrap_service.py',
    'main_computer/auth_bootstrap_service_deployment.py',
    'main_computer/onlyoffice_secure_runtime.py',
    'main_computer/viewport_routes_onlyoffice.py',
    'main_computer/viewport_server.py',
    'main_computer/heartbeat.py',
    'main_computer/service_supervisor.py',
    'main_computer/app_control.py',
    'main_computer/web/applications/scripts/mcel-onlyoffice-port.js',
    'tools/mcel_gateway_domains.py',
    'tools/mcel_onlyoffice_deployment.py',
    'docker-compose.onlyoffice.yml',
    'scripts/open-main-computer-browser.ps1',
    'deploy/onlyoffice-hardened-nginx.conf',
    'deploy/onlyoffice-editor-host.html',
    'deploy/onlyoffice-editor-host.js',
    'deploy/onlyoffice-workbook-capabilities.js',
    'deploy/onlyoffice-workbook-plugin/config.json',
    'deploy/onlyoffice-workbook-plugin/index.html',
    'deploy/onlyoffice-workbook-plugin/probe.js',
    'docker-compose.onlyoffice.hardened.yml',
})
MODES = {'unleashed': 8765, 'debug': 28865, 'safe': 38865}
AUTH = '/api/auth/bootstrap/'
COOKIE = '__Host-MC-Session'
IDENTITIES = '/api/applications/slh/identities'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read_json(path):
    with path.open(encoding='utf-8-sig') as f:
        return json.load(f)


def safe_file(root, rel):
    path = root / rel
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('MISSING_OR_EXTERNAL_FILE:' + rel)
    return path


def verify_manifest(root, expected=None):
    path = safe_file(root, MANIFEST)
    digest = sha(path)
    if expected and digest != expected.lower():
        raise ValueError('WRONG_INSTALLER_MANIFEST')
    m = read_json(path)
    if (m.get('schema') != 'mc.post-install-manifest.v1' or
            not isinstance(m.get('version'), str) or not m['version'] or
            not re.fullmatch(r'[0-9a-f]{32}', str(m.get('build_id', ''))) or
            not isinstance(m.get('files'), dict) or set(m['files']) != REQUIRED):
        raise ValueError('INVALID_INSTALLER_MANIFEST')
    for rel, expected_hash in sorted(m['files'].items()):
        if not isinstance(expected_hash, str) or not re.fullmatch(r'[0-9a-f]{64}', expected_hash):
            raise ValueError('INVALID_HASH:' + rel)
        if sha(safe_file(root, rel)) != expected_hash:
            raise ValueError('FILE_HASH_MISMATCH:' + rel)
    return {'version': m['version'], 'build_id': m['build_id'],
            'manifest_sha256': digest, 'critical_files': len(REQUIRED)}


def verify_launcher(root):
    data = read_json(safe_file(root, LAUNCHER))
    if (data.get('schema_version') != 1 or data.get('tree_kind') != 'installed' or
            Path(data.get('install_root', '')).resolve() != root.resolve() or
            data.get('mode') not in MODES or data.get('container_runtime') not in ('docker', 'podman')):
        raise ValueError('INVALID_INSTALLED_LAUNCHER')
    python = Path(data['venv_python']).resolve()
    if python != Path(sys.executable).resolve() or not python.is_file() or sys.prefix == sys.base_prefix:
        raise ValueError('NOT_INSTALLED_VENV')
    return data


def verify_install_record(root, launcher):
    record = read_json(safe_file(root, INSTALL_MANIFEST))
    require(record.get('mode') == launcher['mode'] and
            record.get('container_runtime') == launcher['container_runtime'] and
            record.get('runtime_profile') == launcher.get('runtime_profile') and
            Path(record.get('install_root', '')).resolve() == root.resolve() and
            Path(record.get('venv_python', '')).resolve() == Path(sys.executable).resolve() and
            Path(record.get('launcher_context', '')).resolve() == (root / LAUNCHER).resolve(),
            'INSTALL_RECORD_LAUNCHER_MISMATCH')
    return record


def pip_check(root):
    p = subprocess.run([sys.executable, '-I', '-m', 'pip', 'check'], cwd=root,
                       capture_output=True, timeout=90, check=False)
    if p.returncode != 0:
        raise ValueError('PIP_CHECK_FAILED')
    p = subprocess.run([sys.executable, '-I', '-c',
                        'import importlib.util; print(importlib.util.find_spec("main_computer").origin)'],
                       cwd=root, capture_output=True, text=True, timeout=20, check=False)
    if p.returncode or Path(p.stdout.strip()).resolve() != (root / 'main_computer/__init__.py').resolve():
        raise ValueError('PYTHON_PACKAGE_NOT_FROM_INSTALL_ROOT')


class LocalTLS(http.client.HTTPSConnection):
    def connect(self):
        sock = socket.create_connection(('127.0.0.1', self.port), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def domain_tls_context(state):
    """Select the installation's certificate from the Windows trusted roots.

    Different gateway domains can have identical certificate subjects. OpenSSL's
    default trust selection need not choose the correct self-signed certificate.
    Trust only the exact provisioned certificate, and only if Windows already
    trusts that certificate for TLS server authentication. No trust-store writes.
    """
    cert = Path(state) / 'tls-cert-localhost.pem'
    require(cert.is_file() and not cert.is_symlink(), 'GATEWAY_TLS_CERT_MISSING')
    try:
        pem = cert.read_text(encoding='ascii')
        require(re.fullmatch(r'\s*-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----\s*', pem),
                'GATEWAY_TLS_CERT_INVALID')
        der = ssl.PEM_cert_to_DER_cert(pem.strip())
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError('GATEWAY_TLS_CERT_INVALID') from exc
    require(any(data == der and encoding == 'x509_asn' and
                (trust is True or '1.3.6.1.5.5.7.3.1' in trust)
                for data, encoding, trust in ssl.enum_certificates('ROOT')),
            'GATEWAY_TLS_CERT_NOT_TRUSTED_BY_WINDOWS')
    # Load the same bytes just checked, not a second read of the path. With
    # cadata supplied, create_default_context does not import default roots.
    context = ssl.create_default_context(cadata=pem)
    require(context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname,
            'GATEWAY_TLS_VERIFICATION_DISABLED')
    return context


def request(host, path, *, context, cookie=None, body=None):
    from main_computer.gateway_domains import gateway_port_for_host
    port = gateway_port_for_host(host)
    conn = LocalTLS(host, port, context=context, timeout=12)
    headers = {'Accept': 'application/json' if path.startswith('/api/') else 'text/html'}
    if cookie:
        headers['Cookie'] = cookie
    if body is not None:
        headers.update({'Origin': f'https://{host}:{port}', 'Content-Type': 'application/json'})
    try:
        conn.request('POST' if body is not None else 'GET', path,
                     body=json.dumps(body).encode() if body is not None else None, headers=headers)
        res = conn.getresponse()
        payload = res.read(2 * 1024 * 1024 + 1)
        if len(payload) > 2 * 1024 * 1024:
            raise ValueError('HTTP_RESPONSE_TOO_LARGE')
        return res.status, res.headers, payload
    finally:
        conn.close()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def json_response(response):
    require(response[0] == 200, 'HTTP_STATUS_' + str(response[0]))
    value = json.loads(response[2])
    require(isinstance(value, dict), 'INVALID_JSON_RESPONSE')
    return value


def wait_worker_shell(host, cookie, *, send, readiness_seconds=120, clock=time.monotonic, sleep=time.sleep):
    # Read-only readiness probe. Never retry authentication or weaken the
    # canonical marker check. Refuse access-denied and unexpected statuses.
    start = clock()
    while True:
        r = send(host, '/applications/worker', cookie=cookie)
        if (r[0] == 200 and b'data-mcel-shell-canonical-promoted="true"' in r[2] and
                b'id="mcel-shell-frame"' in r[2]):
            return
        require(r[0] not in (401, 403), 'WORKER_SHELL_ACCESS_DENIED')
        require(r[0] in (200, 502, 503, 504), 'WORKER_SHELL_UNEXPECTED_STATUS')
        elapsed = clock() - start
        require(elapsed < readiness_seconds, 'WORKER_CANONICAL_SHELL_UNAVAILABLE')
        print(f'MC POST INSTALL WAIT worker-shell elapsed={elapsed:.1f}s status={r[0]}', flush=True)
        sleep(min(5, readiness_seconds - elapsed))


def auth_checks(host, proof, check, *, send, sign=None, readiness_seconds=0):
    """All traffic fixed to loopback. Never return or persist credentials."""
    if sign is None:
        from tools.mcel_functional_auth import proof_signature as sign
    cookie = None
    try:
        session = json_response(send(host, AUTH + 'session'))
        require(session.get('ok') is True and session.get('authenticated') is False and
                session.get('proof_available') is True, 'ANONYMOUS_SESSION_OR_PROOF_INVALID')
        check('trusted-https-and-proof', True)
        require(send(host, IDENTITIES)[0] in (401, 403), 'ANONYMOUS_API_NOT_DENIED')
        check('anonymous-denied', True)
        challenge = json_response(send(host, AUTH + 'challenge'))
        response = send(host, AUTH + 'verify', body=sign(proof, challenge))
        # Capture any issued token before assertions so failure can still revoke it.
        cookies = SimpleCookie()
        for raw in response[1].get_all('Set-Cookie', []):
            cookies.load(raw)
        if COOKIE in cookies and cookies[COOKIE].value:
            c = cookies[COOKIE]
            cookie = f'{COOKIE}={c.value}'
        require(json_response(response).get('authenticated') is True and cookie, 'AUTHENTICATION_FAILED')
        require(c['secure'] and c['httponly'] and c['samesite'].lower() == 'strict' and
                c['path'] == '/' and not c['domain'], 'UNSAFE_SESSION_COOKIE')
        check('authentication-and-cookie', True)
        require(json_response(send(host, AUTH + 'session', cookie=cookie)).get('authenticated') is True,
                'SESSION_NOT_AUTHENTICATED')
        check('authenticated-session', True)
        wait_worker_shell(host, cookie, send=send, readiness_seconds=readiness_seconds)
        check('canonical-worker-shell', True)
        r = json_response(send(host, IDENTITIES, cookie=cookie))
        require(r.get('schema') == 'mcel.slh.identities.v4b' and r.get('state') == 'AVAILABLE' and
                isinstance(r.get('identities'), list), 'PROTECTED_IDENTITY_API_UNAVAILABLE')
        check('protected-backend-api', True)
    finally:
        if cookie:
            try:
                require(json_response(send(host, AUTH + 'logout', cookie=cookie, body={})).get('authenticated') is False,
                        'LOGOUT_FAILED')
                require(json_response(send(host, AUTH + 'session', cookie=cookie)).get('authenticated') is False,
                        'REVOKED_COOKIE_STILL_AUTHENTICATED')
                require(send(host, IDENTITIES, cookie=cookie)[0] in (401, 403), 'REVOKED_COOKIE_API_NOT_DENIED')
            except Exception:
                check('disposable-session-revoked', False, 'CLEANUP_FAILED')
                raise
            else:
                check('disposable-session-revoked', True)


def run(root, expected=None):
    checks = {}
    result = {'schema': 'mc.post-install-verification.v1', 'status': 'FAIL',
              'scope': 'installed-baseline', 'checks': checks, 'financial_replay': False,
              'release_approval': False, 'started_at': datetime.now(timezone.utc).isoformat()}
    stage = 'platform'

    def check(name, passed, reason=None):
        checks[name] = {'status': 'PASS' if passed else 'FAIL'}
        if reason:
            checks[name]['reason'] = reason
        print('MC POST INSTALL', name, checks[name]['status'], reason or '', flush=True)

    try:
        require(os.name == 'nt', 'WINDOWS_REQUIRED')
        check(stage, True)
        stage = 'critical-file-integrity'
        result.update(verify_manifest(root, expected))
        check(stage, True)
        stage = 'installed-launcher'
        launch = verify_launcher(root)
        result['mode'] = launch['mode']
        check(stage, True)
        stage = 'installation-record'
        verify_install_record(root, launch)
        check(stage, True)
        stage = 'install-migrations'
        from main_computer.bootstrap.install_state_migrations import validate_installed
        receipt = validate_installed(root)
        result['migration_stores'] = len(receipt['stores'])
        check(stage, True)
        stage = 'python-dependencies'
        pip_check(root)
        check(stage, True)
        # Use the installed implementation only after the entry-point integrity checks.
        sys.path.insert(0, str(root))
        stage = 'selected-container-runtime'
        from main_computer.container_runtime import resolve_container_runtime
        # Do not allow inherited developer overrides to substitute a different runtime.
        env = {k: v for k, v in os.environ.items() if not k.startswith(('MAIN_COMPUTER_DOCKER', 'MAIN_COMPUTER_CONTAINER'))}
        env['MAIN_COMPUTER_CONTAINER_RUNTIME'] = launch['container_runtime']
        env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env.get('PATH', '')
        env.pop('PODMAN_COMPOSE_PROVIDER', None)
        provider = Path(sys.executable).parent / 'podman-compose.exe'
        if launch['container_runtime'] == 'podman' and provider.is_file():
            env['PODMAN_COMPOSE_PROVIDER'] = str(provider)
        from functools import partial
        runtime = resolve_container_runtime(environ=env, cwd=root, runner=partial(subprocess.run, env=env))
        require(runtime.runtime == launch['container_runtime'], 'WRONG_CONTAINER_RUNTIME')
        p = subprocess.run([*runtime.container_command, 'info'], env=env, cwd=root, capture_output=True, timeout=30)
        require(p.returncode == 0, 'CONTAINER_RUNTIME_UNAVAILABLE')
        check(stage, True)
        stage = 'registered-installation'
        from main_computer.onlyoffice_deployment import state_path, read_policy, lane_for, verify_source
        state = state_path(root)
        policy = read_policy(state)
        require(policy and policy.get('mode') == 'hardened' and lane_for(policy, root) == launch['mode'],
                'INSTALLATION_NOT_REGISTERED_FOR_HARDENED_HTTPS')
        verify_source(policy, root)
        from main_computer.gateway_domains import domain
        require(policy.get('gateway_domain') == domain(launch['mode']).name and
                set(policy['roots']) == {launch['mode']}, 'INSTALLATION_GATEWAY_DOMAIN_MISMATCH')
        result['gateway_domain'] = policy['gateway_domain']
        result['gateway_port'] = domain(launch['mode']).gateway_port
        check(stage, True)
        stage = 'authentication-file-acl'
        from main_computer.auth_bootstrap import proof_file_path, _sid
        from main_computer.auth_windows_acl import already_private
        proof = proof_file_path(state)
        require(proof.is_file() and not proof.is_symlink() and already_private(proof, _sid(), directory=False),
                'AUTH_PROOF_MISSING_OR_ACL_NOT_PRIVATE')
        check(stage, True)
        stage = 'https-authenticated-operation'
        context = domain_tls_context(state)
        auth_checks(f"{launch['mode']}.main-computer.localhost", proof, check,
                    send=partial(request, context=context), readiness_seconds=120)
        check(stage, True)
        stage = 'direct-backend-denial'
        conn = http.client.HTTPConnection('127.0.0.1', MODES[launch['mode']], timeout=10)
        try:
            conn.request('GET', IDENTITIES)
            r = conn.getresponse()
            require(r.status in (401, 403), 'DIRECT_BACKEND_NOT_DENIED')
        finally:
            conn.close()
        check(stage, True)
        result['status'] = 'PASS'
    except Exception as exc:
        # Only our bounded reason codes (not HTTP bodies, proof or cookie values).
        reason = type(exc).__name__
        if isinstance(exc, (ValueError, RuntimeError)):
            message = str(exc)
            if re.fullmatch(r'[A-Z0-9_]+', message) or any(message == prefix + rel for prefix in ('FILE_HASH_MISMATCH:', 'MISSING_OR_EXTERNAL_FILE:', 'INVALID_HASH:') for rel in REQUIRED | {MANIFEST, LAUNCHER, INSTALL_MANIFEST}):
                reason = message
        check(stage, False, reason)
    for name in ('platform', 'critical-file-integrity', 'installed-launcher',
                 'installation-record', 'install-migrations', 'python-dependencies', 'selected-container-runtime',
                 'registered-installation', 'authentication-file-acl', 'trusted-https-and-proof',
                 'anonymous-denied', 'authentication-and-cookie', 'authenticated-session',
                 'canonical-worker-shell', 'protected-backend-api', 'disposable-session-revoked',
                 'https-authenticated-operation', 'direct-backend-denial'):
        if name not in checks:
            checks[name] = {'status': 'NOT_RUN'}
    result['finished_at'] = datetime.now(timezone.utc).isoformat()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--expected-manifest-sha256')
    parser.add_argument('--report-path', type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    report_dir = root / 'runtime/reports/post-install-verification'
    report = args.report_path or report_dir / (uuid4().hex + '.json')
    if not report.resolve().is_relative_to(report_dir.resolve()) or report.exists():
        parser.error('report must be a new file under the installed post-install-verification directory')
    print('MC POST INSTALL report=' + str(report), flush=True)
    result = run(root, args.expected_manifest_sha256)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print('MC POST INSTALL', result['status'], 'report=' + str(report), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
