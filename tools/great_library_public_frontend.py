"""GLR06C: launch the existing public React UI with a disposable signed catalogue.
No real wallets, production services, persistent databases, or remote deployments.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

from tools import great_library_runtime_smoke as smoke
from tools.great_library_compose import Stack
from tools.great_library_runtime_publication import Client, asset

REPO = Path(__file__).resolve().parents[1]
CONTENT = b'GLR06C free reading fixture. <script>literal text, not markup</script>'
PREVIEW = b'GLR06C restricted preview.'


def seed(client):
    from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message
    key = secrets.randbelow(2**255 - 1) + 1
    address = private_key_to_address(key)
    scope = client.call('GET', '/auth/scope')
    smoke.require(scope['network_scope'] == 'disposable-test', 'Refusing non-disposable runtime')
    challenge = client.call('POST', '/auth/challenge', {'wallet_address': address})
    payload = json.loads(challenge['message'])
    smoke.require(all(payload.get(k) == v for k, v in scope.items()) and payload['wallet_address'] == address
                  and payload['purpose'] == 'authenticate-great-library', 'Challenge scope mismatch')
    token = client.call('POST', '/auth/verify', {'challenge_id': challenge['challenge_id'],
                        'signature': sign_personal_message(challenge['message'], key)})['access_token']
    result = {}
    try:
        client.call('PUT', '/authors/me', {'display_name': 'GLR06C Test Author'}, token=token)
        for mode in ('free', 'restricted', 'draft'):
            pid, eid = str(uuid.uuid4()), str(uuid.uuid4())
            title = 'GLR06C ' + mode.capitalize() + ' Book'
            client.call('POST', '/publications', {'publication_id': pid, 'title': title,
                        'description': 'Disposable catalogue fixture', 'collection': 'GLR06C'}, token=token)
            draft = client.call('POST', f'/publications/{pid}/editions', {'edition_id': eid,
                                'access_mode': 'restricted' if mode == 'restricted' else 'free',
                                'assets': [asset('content', CONTENT if mode == 'free' else b'Non-public fixture'),
                                           asset('preview', PREVIEW)]}, token=token)
            if mode != 'draft':
                signed = json.loads(draft['message'])
                smoke.require(all(signed.get(k) == v for k, v in scope.items()) and
                              signed['publication_id'] == pid and signed['edition_id'] == eid and
                              signed['wallet_address'] == address and signed['purpose'] == 'publish-great-library-edition',
                              'Publication signature scope mismatch')
                client.call('POST', f'/editions/{eid}/publish', {'signature': sign_personal_message(draft['message'], key)}, token=token)
            result[mode] = {'publication_id': pid, 'edition_id': eid, 'title': title}
    finally:
        client.call('POST', '/auth/logout', token=token)
    return result


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def check_proxy(base, fixtures):
    prefix = '/glr-api/v1'
    status, catalogue = smoke.get(base, prefix + '/publications?q=GLR06C&limit=24&offset=0')
    expected = {fixtures[x]['publication_id'] for x in ('free', 'restricted')}
    smoke.require(status == 200 and {item['publication_id'] for item in catalogue['items']} == expected,
                  'Catalogue must show exactly two published fixtures')
    for mode in ('free', 'restricted'):
        item = fixtures[mode]
        status, detail = smoke.get(base, prefix + '/publications/' + item['publication_id'])
        smoke.require(status == 200 and detail['latest_edition_id'] == item['edition_id'] and detail['access_mode'] == mode,
                      'Publication detail mismatch')
        assets_path = prefix + '/editions/' + item['edition_id'] + '/assets'
        status, metadata = smoke.get(base, assets_path)
        smoke.require(status == 200 and {a['role'] for a in metadata['items']} ==
                      ({'content', 'preview'} if mode == 'free' else {'preview'}), 'Public asset metadata mismatch')
        role, expected_bytes = ('content', CONTENT) if mode == 'free' else ('preview', PREVIEW)
        with smoke.HTTP.open(base + assets_path + '/' + role, timeout=10) as response:
            smoke.require(response.read(1024) == expected_bytes and
                          'attachment' in response.headers.get('Content-Disposition', '') and
                          response.headers.get('X-Content-Type-Options') == 'nosniff', 'Content or download isolation mismatch')
        if mode == 'restricted':
            smoke.require(smoke.get(base, assets_path + '/content')[0] == 403, 'Restricted content exposed')
    smoke.require(smoke.get(base, prefix + '/publications/' + fixtures['draft']['publication_id'])[0] == 404, 'Draft exposed')
    smoke.require(smoke.get(base, prefix + '/auth/challenge')[0] == 404, 'Proxy exposed non-public route')
    try:
        with smoke.HTTP.open(Request(base + prefix + '/publications', method='POST'), timeout=5):
            raise RuntimeError('Proxy accepted a write')
    except HTTPError as exc:
        with exc:
            smoke.require(exc.code == 405, 'Unexpected write refusal')
    return {'published': 2, 'draft_hidden': True, 'restricted_content_denied': True, 'writes_denied': True}


class FrontendStartupError(RuntimeError):
    """Terminal compiler or child-process failure, not a readiness retry."""


def frontend_probe(base):
    # CRA distinguishes browser navigation from API/proxy requests by Accept.
    page = '/books'
    req = Request(base + page, headers={'Accept': 'text/html,application/xhtml+xml'})
    try:
        with smoke.HTTP.open(req, timeout=10) as response:
            smoke.require(response.status == 200 and response.headers.get_content_type() == 'text/html'
                          and b'id="root"' in response.read(2_000_000),
                          'GET /books: expected React HTML shell')
    except HTTPError as exc:
        with exc:
            raise RuntimeError(f'GET /books (Accept: text/html): HTTP {exc.code}') from exc
    route = '/glr-api/v1/publications?limit=4&offset=0'
    status, body = smoke.get(base, route)
    smoke.require(status == 200, f'GET {route}: HTTP {status}')
    smoke.require(isinstance(body, dict) and isinstance(body.get('items'), list)
                  and len(body['items']) == 2, f'GET {route}: expected two publications')
    return {'page': page, 'page_status': 200, 'catalogue': route, 'catalogue_status': status}


def wait_frontend(process, log_path, base, timeout):
    deadline = time.monotonic() + timeout
    next_progress = 0
    while True:
        exit_code = process.poll()
        if exit_code is not None:
            raise FrontendStartupError(f'React server exited with code {exit_code}; see {log_path}')
        output = log_path.read_text(encoding='utf-8', errors='replace')
        if 'Failed to compile' in output:
            raise FrontendStartupError(f'React compilation failed; see {log_path}')
        if 'Compiled successfully' in output or 'Compiled with warnings' in output:
            try:
                return frontend_probe(base)
            except Exception as exc:
                last = str(exc)
        else:
            last = 'React bundle has not compiled'
        now = time.monotonic()
        if now >= deadline:
            raise RuntimeError(f'Frontend readiness timed out: {last}; see {log_path}')
        if now >= next_progress:
            print(f'GLR06C frontend-ready WAIT {last}; log={log_path}', flush=True)
            next_progress = now + 10
        time.sleep(min(.5, deadline - now))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=240)
    parser.add_argument('--build-timeout', type=int, default=900)
    parser.add_argument('--check-only', action='store_true', help='Close after HTTP acceptance instead of keeping the site open')
    args = parser.parse_args(argv)
    if min(args.timeout, args.build_timeout) < 1:
        parser.error('Positive timeouts required')
    run = uuid.uuid4().hex
    directory = REPO / 'runtime/reports/great_library_runtime' / run
    directory.mkdir(parents=True)
    report = {'schema': 'mc.glr06c.public.v1', 'status': 'FAIL', 'checks': {}, 'not_run': ['automated_browser_ui', 'author_portal', 'commerce', 'production_deployment']}
    stack = process = None
    log = None
    def check(name, fn):
        print('GLR06C ' + name + ' BEGIN', flush=True)
        try:
            value = fn()
        except Exception as exc:
            report['checks'][name] = {'status': 'FAIL', 'reason': str(exc)}
            print('GLR06C ' + name + ' FAIL ' + str(exc), flush=True)
            raise
        report['checks'][name] = {'status': 'PASS'}
        print('GLR06C ' + name + ' PASS', flush=True)
        return value
    def save():
        (directory / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    try:
        from tools.great_library_source import source_checkout
        external, runtime = check('source-checkout', lambda: source_checkout(REPO))
        report['source_checkout'] = str(external)
        frontend = external / 'react-frontend'
        start = frontend / 'node_modules/react-scripts/scripts/start.js'
        node = shutil.which('node')
        smoke.require(node and start.is_file(), 'Install compatible Node and frontend dependencies first (npm install --legacy-peer-deps in react-frontend)')
        manifest = smoke.read_manifest(runtime)
        from main_computer.container_runtime import podman_command_cwd, resolve_container_runtime
        engine = resolve_container_runtime(cwd=REPO, require_compose=True)
        cwd = podman_command_cwd(REPO) if engine.runtime == 'podman' else REPO
        # Reuse the already qualified GLR04 disposable deployment authority.
        stack = Stack(engine, runtime, 'mc-glr04-' + run, cwd, build_timeout=args.build_timeout)
        check('compose-start', stack.up)
        backend = stack.base()
        smoke.verify_http(backend, manifest, check, args.timeout)
        fixtures = check('signed-fixtures', lambda: seed(Client(backend)))
        frontend_port = port()
        base = f'http://127.0.0.1:{frontend_port}'
        env = dict(os.environ)
        env.update({'HOST': '127.0.0.1', 'PORT': str(frontend_port), 'BROWSER': 'none', 'CI': 'true',
                    'GLR_DEV_API': backend, 'HTTPS': 'false', 'DANGEROUSLY_DISABLE_HOST_CHECK': 'false'})
        if '--openssl-legacy-provider' not in env.get('NODE_OPTIONS', ''):
            env['NODE_OPTIONS'] = (env.get('NODE_OPTIONS', '') + ' --openssl-legacy-provider').strip()
        log = (directory / 'frontend.log').open('wb')
        process = subprocess.Popen([node, str(start)], cwd=frontend, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        log_path = directory / 'frontend.log'
        report['frontend'] = {'base': base, 'log': str(log_path), 'backend': backend}
        save()
        print(f'GLR06C frontend-start {base}/books log={log_path}', flush=True)
        report['frontend']['readiness'] = check('frontend-ready', lambda: wait_frontend(process, log_path, base, args.timeout))
        report['evidence'] = check('public-http-contract', lambda: check_proxy(base, fixtures))
        report.update({'status': 'PASS_PUBLIC_HTTP', 'site': base, 'fixtures': fixtures})
        save()
        print('GLR06C PASS_PUBLIC_HTTP ' + base + '/books', flush=True)
        print('Browser UI not yet certified. Free and restricted test books are available.', flush=True)
        if not args.check_only:
            print('Open the site; press Ctrl+C here to stop and remove disposable resources.', flush=True)
            while process.poll() is None:
                time.sleep(1)
            raise RuntimeError('React server exited unexpectedly')
    except KeyboardInterrupt:
        if report['status'] != 'PASS_PUBLIC_HTTP':
            report['reason'] = 'Interrupted before acceptance completed'
    except Exception as exc:
        report.update({'status': 'FAIL', 'reason': str(exc)})
        print('GLR06C FAIL ' + str(exc), flush=True)
    finally:
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=15)
            except Exception as exc:
                report.update({'status': 'FAIL', 'frontend_cleanup_error': str(exc)})
        if log is not None:
            log.close()
        if stack is not None:
            try:
                check('compose-cleanup', stack.cleanup)
            except Exception:
                report['status'] = 'FAIL'
        save()
        print(f"GLR06C {report['status']} report={directory / 'report.json'}", flush=True)
    return 0 if report['status'] == 'PASS_PUBLIC_HTTP' else 1


if __name__ == '__main__':
    raise SystemExit(main())
