"""Disposable, standalone Odysseus install/auth smoke. No MC service changes."""
import argparse
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import uuid

REPO = 'https://github.com/odysseus-dev/odysseus.git'
SERVICES = {'odysseus', 'chromadb', 'searxng', 'ntfy'}
OVERRIDE = '''services:
  chromadb:
    ports: !reset []
  searxng:
    ports: !reset []
  ntfy:
    ports: !reset []
'''

class Blocked(Exception):
    pass


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def clean_env():
    # Do not forward MC/API credentials or Compose project overrides.
    allowed = {'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'HOME', 'USERPROFILE',
               'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA', 'TEMP', 'TMP', 'TMPDIR',
               'DOCKER_CONFIG', 'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY',
               'ALL_PROXY', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'LANG', 'LC_ALL'}
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


def discover_compose(run, explicit=None):
    """Select a working Compose command without changing the Docker installation."""
    candidates = []
    if explicit:
        candidates.append([explicit])
    else:
        candidates.append(['docker', 'compose'])
        standalone = shutil.which('docker-compose')
        if standalone:
            candidates.append([standalone])
        if os.name == 'nt':
            roots = [Path(os.environ.get('DOCKER_CONFIG') or (Path.home() / '.docker')) / 'cli-plugins']
            for key, relative in (
                ('ProgramFiles', 'Docker/Docker/resources/bin'),
                ('ProgramFiles', 'Docker/Docker/resources/cli-plugins'),
                ('ProgramFiles', 'Docker/cli-plugins'),
                ('LOCALAPPDATA', 'Programs/DockerDesktop/resources/bin'),
                ('LOCALAPPDATA', 'Programs/DockerDesktop/resources/cli-plugins'),
            ):
                if os.environ.get(key):
                    roots.append(Path(os.environ[key]) / relative)
            for root in roots:
                exe = root / 'docker-compose.exe'
                if exe.is_file():
                    candidates.append([str(exe)])
    failures = []
    seen = set()
    for command in candidates:
        key = tuple(command)
        if key in seen:
            continue
        seen.add(key)
        try:
            version = run(command + ['version']).strip()
        except RuntimeError as exc:
            failures.append(str(exc))
            continue
        return command, version
    raise Blocked('No working Docker Compose executable found. '
                  'Install or repair Compose, or pass --compose-exe PATH. '
                  'Probe failures: ' + '; '.join(failures))


def validate_config(config, checkout, port):
    services = config['services']
    require(set(services) == SERVICES, 'unexpected Compose service set')
    for name, service in services.items():
        require(not any(service.get(k) for k in ('privileged', 'devices', 'container_name', 'volumes_from', 'pid', 'ipc', 'network_mode', 'env_file')), 'unexpected host integration: ' + name)
        for mount in service.get('volumes', []):
            require(isinstance(mount, dict), 'unresolved mount')
            if mount.get('type') == 'bind':
                require(Path(mount['source']).resolve().is_relative_to(checkout.resolve()), 'mount outside smoke checkout')
            else:
                require(mount.get('type') == 'volume', 'unexpected mount type')
        ports = service.get('ports', [])
        if name == 'odysseus':
            require(len(ports) == 1 and ports[0].get('host_ip') == '127.0.0.1' and str(ports[0].get('published')) == str(port) and str(ports[0].get('target')) == '7000', 'unexpected application port binding')
        else:
            require(not ports, 'auxiliary host port exposed: ' + name)
    for resource in ('volumes', 'networks'):
        for spec in config.get(resource, {}).values():
            require(not spec.get('external') and not spec.get('driver_opts'), 'external or custom resource')
            require(spec.get('name', '').startswith(config['name'] + '_'), 'resource not scoped to smoke project')
    require(config['name'].startswith('mc-odysseus-smoke-'), 'unexpected project')
    auth = services['odysseus']['environment']
    require(auth.get('AUTH_ENABLED') == 'true' and auth.get('LOCALHOST_BYPASS') == 'false', 'authentication configuration unsafe')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, path, payload=None, headers=None):
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(self.base + path, data=data, headers={'Content-Type': 'application/json', 'Origin': self.base, **(headers or {})})
        try:
            response = self.opener.open(req, timeout=8)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            raw = response.read(2_000_000)
            try:
                body = json.loads(raw)
            except ValueError:
                body = raw.decode(errors='replace')
            return response.status, body, response.headers


def auth_smoke(base, password, mark, restart, ready):
    anonymous = Client(base)
    client = Client(base)
    def denied(c):
        return c.call('/api/auth/users')[0] in (401, 403)
    require(denied(anonymous), 'anonymous admin API was not denied')
    mark('anonymous-denied')
    code, _, _ = anonymous.call('/api/auth/login', {'username': 'admin', 'password': 'wrong-' + password})
    require(code == 401, f'wrong password returned {code}')
    mark('wrong-password-denied')
    code, body, headers = client.call('/api/auth/login', {'username': 'admin', 'password': password, 'remember': True})
    require(code == 200 and isinstance(body, dict) and body.get('ok') is True and body.get('username') == 'admin', f'login failed HTTP {code}')
    mark('login')
    cookies = headers.get_all('Set-Cookie', [])
    cookie = next((v for v in cookies if v.startswith('odysseus_session=')), '').lower()
    require('httponly' in cookie and 'samesite=lax' in cookie and 'max-age=' in cookie, 'session cookie attributes missing')
    mark('persistent-httponly-cookie')
    def verify_admin():
        code, body, _ = client.call('/api/auth/users')
        require(code == 200 and isinstance(body, dict) and isinstance(body.get('users'), (list, dict)), f'authenticated admin endpoint returned {code}')
    verify_admin()
    mark('authenticated-admin-read')
    restart()
    ready()
    verify_admin()
    mark('session-survives-container-restart')
    token = next(c.value for c in client.jar if c.name == 'odysseus_session')
    require(client.call('/api/auth/logout', {})[0] == 200, 'logout failed')
    require(denied(client), 'logged-out client still authorized')
    require(Client(base).call('/api/auth/users', headers={'Cookie': 'odysseus_session=' + token})[0] in (401, 403), 'revoked token still authorized')
    mark('logout-and-token-revocation')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--port', type=int, default=17011)
    parser.add_argument('--compose-exe', help='Path to an existing standalone Compose executable')
    parser.add_argument('--timeout', type=int, default=300, help='HTTP readiness timeout in seconds')
    args = parser.parse_args(argv)
    if not 1024 <= args.port <= 65535 or args.timeout < 1:
        parser.error('invalid port or timeout')
    root = args.root.resolve()
    run_id = uuid.uuid4().hex[:12]
    project = 'mc-odysseus-smoke-' + run_id
    checkout = root / 'runtime' / 'odysseus_smoke' / run_id
    report = root / 'runtime' / 'reports' / 'odysseus_smoke' / (run_id + '.json')
    report.parent.mkdir(parents=True, exist_ok=True)
    result = {'status': 'RUNNING', 'project': project, 'checks': [], 'checkout': str(checkout), 'url': f'http://127.0.0.1:{args.port}'}
    password = 'Smoke!' + secrets.token_hex(20)
    env = clean_env()
    env.update(ODYSSEUS_IMAGE=project + ':local', APP_PORT=str(args.port), APP_BIND='127.0.0.1', AUTH_ENABLED='true', LOCALHOST_BYPASS='false', ODYSSEUS_ADMIN_USER='admin', ODYSSEUS_ADMIN_PASSWORD=password, SECURE_COOKIES='false', ALLOWED_ORIGINS=result['url'])
    def persist():
        report.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    def mark(name, status='PASS', detail=None):
        item = {'name': name, 'status': status}
        if detail:
            item['detail'] = detail
        result['checks'].append(item)
        print('ODYSSEUS_SMOKE', name, status, detail or '', flush=True)
        persist()
    def run(cmd, cwd=root, timeout=180, capture=True):
        try:
            p = subprocess.run(cmd, cwd=cwd, env=env, text=True, encoding='utf-8', errors='replace', capture_output=capture, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f'{cmd[0]} execution failed: {type(exc).__name__}') from None
        if p.returncode:
            detail = (p.stderr or '')[-1500:].replace(password, '[REDACTED]')
            raise RuntimeError(f'{cmd[0]} exit {p.returncode}: {detail}')
        return p.stdout or ''
    compose = []
    def dc(*parts, timeout=180, capture=True):
        return run(compose + list(parts), cwd=checkout, timeout=timeout, capture=capture)
    def ready():
        deadline = time.monotonic() + args.timeout
        client = Client(result['url'])
        while time.monotonic() < deadline:
            try:
                code, body, _ = client.call('/api/auth/status')
                if code == 200 and isinstance(body, dict):
                    return
            except (OSError, urllib.error.URLError):
                pass
            time.sleep(2)
        raise RuntimeError('Odysseus auth endpoint readiness timeout')
    attempted = False
    stage = 'prerequisites'
    try:
        if not shutil.which('git') or not shutil.which('docker'):
            raise Blocked('Git and Docker CLI are required')
        try:
            run(['docker', 'info', '--format', '{{.ServerVersion}}'])
            prefix, version = discover_compose(run, args.compose_exe)
            compose = prefix + ['-p', project, '-f', 'docker-compose.yml', '-f', 'smoke.override.yml']
            result['compose_command'] = prefix
            result['compose_version'] = version
        except RuntimeError as exc:
            raise Blocked(str(exc)) from None
        mark(stage, detail=version)
        stage = 'clone-main'
        checkout.parent.mkdir(parents=True, exist_ok=True)
        run(['git', 'clone', '--depth', '1', '--branch', 'main', REPO, str(checkout)], timeout=300)
        result['commit'] = run(['git', 'rev-parse', 'HEAD'], cwd=checkout).strip()
        mark(stage)
        stage = 'isolated-compose-config'
        (checkout / 'smoke.override.yml').write_text(OVERRIDE, encoding='utf-8')
        (checkout / '.env').write_text('', encoding='utf-8')
        validate_config(json.loads(dc('config', '--format', 'json')), checkout, args.port)
        mark(stage)
        stage = 'build-and-start'
        attempted = True
        print('ODYSSEUS_SMOKE build-and-start BEGIN', flush=True)
        dc('up', '-d', '--build', timeout=3600, capture=False)
        mark(stage)
        stage = 'http-readiness'
        ready()
        shell = Client(result['url'])
        code, body, headers = shell.call('/')
        if code in (301, 302, 303, 307, 308):
            location = headers.get('Location', '')
            require(location.startswith('/') and not location.startswith('//'), 'unexpected shell redirect')
            code, body, _ = shell.call(location)
        require(code == 200 and isinstance(body, str) and '<html' in body.lower(), 'HTML shell not served')
        mark(stage)
        stage = 'service-state'
        raw = dc('ps', '--format', 'json').strip()
        states = json.loads(raw) if raw.startswith('[') else [json.loads(line) for line in raw.splitlines()]
        require({s['Service'] for s in states if s.get('State') == 'running'} == SERVICES, 'not all four services running')
        require(any(s['Service'] == 'searxng' and s.get('Health') == 'healthy' for s in states), 'search service not healthy')
        mark(stage)
        stage = 'authentication'
        auth_smoke(result['url'], password, mark, lambda: dc('restart', 'odysseus'), ready)
        mark('model-inference', 'NOT_RUN', 'No Ollama access or GPU work requested by install smoke')
        result['status'] = 'PASS_INSTALL_AUTH'
    except Blocked as exc:
        mark(stage, 'BLOCKED', str(exc))
        result['status'] = 'BLOCKED'
    except (Exception, KeyboardInterrupt) as exc:
        mark(stage, 'FAIL', str(exc).replace(password, '[REDACTED]') or type(exc).__name__)
        result['status'] = 'FAIL'
    finally:
        if attempted:
            try:
                # Remove only this randomly named project's containers and volumes.
                dc('down', '--volumes', '--remove-orphans', timeout=180)
                mark('cleanup')
            except Exception as exc:
                mark('cleanup', 'FAIL', str(exc).replace(password, '[REDACTED]'))
                result['status'] = 'FAIL_CLEANUP'
        persist()
    print('ODYSSEUS_SMOKE', result['status'], report, flush=True)
    return 0 if result['status'] == 'PASS_INSTALL_AUTH' else 2 if result['status'] == 'BLOCKED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
