"""FA03A: real Windows HTTPS browser/profile and full MC restart acceptance.

Run from the primary dev checkout. At the prompt, perform the normal full
stop/start in a second terminal. Only disposable browser sessions are modified.
No storage-state export, TLS bypass, proof reissue or incumbent profile access.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import http.client
import os
from pathlib import Path
import shutil
import tempfile
import time
from urllib.parse import urlsplit

from tools import mcel_functional_auth as auth

SCHEMA = 'mcel.auth-persistence-acceptance.v1'
SCOPE = 'live-windows-canonical-https-persistent-browser-full-mc-restart'
REPORT = Path('runtime/reports/mcel-auth-persistence-acceptance/report.json')
PROCESSES = ('supervisor', 'app', 'viewport', 'gateway')
REQUIRED = frozenset({
    'primary-process-ownership', 'initial-two-disposable-sessions',
    'initial-https-and-protected-access', 'initial-backend-direct-denied',
    'browser-profile-reopened', 'browser-restart-same-session',
    'browser-restart-protected-access', 'mc-processes-replaced',
    'mc-restart-same-sessions', 'mc-restart-protected-access', 'mc-restart-anonymous-denied',
    'mc-restart-backend-direct-denied', 'revoked-cookie-replay-denied',
    'other-session-preserved', 'second-session-revoked',
    'second-cookie-replay-denied', 'private-profiles-removed',
})


def require(condition, reason):
    if not condition:
        raise auth.SmokeFailure(reason)


def valid_report(r):
    if not isinstance(r, dict):
        return False
    try:
        before, after = r['processes']['before'], r['processes']['after']
        def identity(v):
            return (type(v['pid']) is int and v['pid'] > 0 and
                    type(v['created']) in (int, float) and 0 < v['created'] < float('inf'))
        return (r['schema'] == SCHEMA and r['scope'] == SCOPE and
                r['origin'] == auth.ORIGIN and r['platform'] == 'win32' and
                r['status'] == 'PASS' and r['stage'] == 'complete' and
                r['tls_verification'] is True and r['restart_authorized'] is True and
                r['cleanup'] == {'primary': True, 'witness': True, 'profiles': True} and
                set(r['checks']) == REQUIRED and all(v is True for v in r['checks'].values()) and
                set(before) == set(after) == set(PROCESSES) and
                all(identity(before[k]) and identity(after[k]) and
                    after[k]['created'] > before[k]['created'] for k in PROCESSES))
    except (KeyError, TypeError, ValueError):
        return False


def processes(root):
    """Reuse verified supervisor/app/viewport discovery; verify gateway ownership too."""
    import psutil
    from tools.mcel_terminal_lifecycle_smoke import Lifecycle, alive, identity, read
    from main_computer.auth_bootstrap_service import PID_NAME
    from main_computer.auth_hostnames import APP_PORTS
    life = Lifecycle(root, 0, {})
    supervisor, child, viewport = life.owned_viewport()
    env = supervisor.environ()
    require(env.get('MAIN_COMPUTER_HARDENED_CANDIDATE') == '1', 'HARDENED_SUPERVISOR_REQUIRED')
    lane = env.get('MAIN_COMPUTER_INSTALLATION_MODE') or 'dev'
    require(lane == 'dev' and int(env.get('MAIN_COMPUTER_CONTROL_PORT') or 8765) == APP_PORTS['dev'], 'DEV_VIEWPORT_REQUIRED')
    if env.get('MAIN_COMPUTER_DEPLOYMENT_MANAGED') == '1':
        require(env.get('MAIN_COMPUTER_PRIMARY_OWNER') == lane, 'RUN_FROM_PRIMARY_DEV_CHECKOUT')
    state = read(life.state)
    record = read(root / PID_NAME)
    gateway = psutil.Process(int(record['pid']))
    # Windows venv launchers may spawn the real Python listener as a child.
    # Require the recorded auth child to be on the actual gateway's ancestry
    # path below the verified supervisor (or be the gateway itself).
    auth_child = psutil.Process(int(state['children']['auth']['pid']))
    lineage = [gateway.pid, *(p.pid for p in gateway.parents())]
    require(record['service'] == 'main_computer.auth_bootstrap_service' and
            Path(record['root']).resolve() == root and alive(gateway) and
            alive(auth_child) and auth_child.pid in lineage and
            supervisor.pid in lineage[1:] and
            lineage.index(auth_child.pid) < lineage.index(supervisor.pid),
            'GATEWAY_OWNERSHIP_UNVERIFIED')
    args = gateway.cmdline()
    require(any(module in args for module in ('main_computer.auth_bootstrap_service',
            'main_computer.auth_bootstrap_service_deployment')) and 'run' in args and
            Path(args[args.index('--root')+1]).resolve() == root, 'GATEWAY_COMMAND_UNVERIFIED')
    port = urlsplit(auth.ORIGIN).port
    require(any(c.status == psutil.CONN_LISTEN and c.laddr.port == port and
                c.laddr.ip == '127.0.0.1' for c in gateway.net_connections(kind='tcp')),
            'GATEWAY_LISTENER_UNVERIFIED')
    procs = dict(zip(PROCESSES, (supervisor, child, viewport, gateway)))
    return procs, {k: identity(v) for k, v in procs.items()}


def verify_restart(root, old, before, timeout):
    from tools.mcel_terminal_lifecycle_smoke import alive
    import psutil
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(alive(p) for p in old.values()):
            try:
                _, after = processes(root)
                if all(after[k]['created'] > before[k]['created'] for k in PROCESSES):
                    return after
            except (OSError, ValueError, KeyError, RuntimeError, psutil.Error):
                pass
        time.sleep(1)
    raise auth.SmokeFailure('FULL_MC_PROCESS_REPLACEMENT_UNVERIFIED')


def backend_denied():
    from main_computer.auth_hostnames import APP_PORTS
    conn = http.client.HTTPConnection('127.0.0.1', APP_PORTS['dev'], timeout=10)
    try:
        conn.request('GET', auth.IDENTITIES)
        return conn.getresponse().status in (401, 403)
    finally:
        conn.close()


@contextmanager
def profile(p, directory, options):
    # The real browser, its own on-disk cookie jar, no storage_state/import.
    ctx = p.chromium.launch_persistent_context(str(directory), headless=True,
                ignore_https_errors=False, service_workers='block', **options)
    try:
        ctx.route('**/*', lambda r: r.continue_() if auth.allowed(r.request.url, r.request.method) else r.abort())
        yield ctx
    finally:
        ctx.close()


def cookie(ctx):
    cookies = [c for c in ctx.cookies([auth.ORIGIN]) if c['name'] == auth.COOKIE]
    require(len(cookies) == 1, 'PERSISTENT_COOKIE_MISSING')
    c = cookies[0]
    require(c['secure'] is True and c['httpOnly'] is True and c['sameSite'] == 'Strict' and
            c['path'] == '/' and c['domain'] == urlsplit(auth.ORIGIN).hostname and
            c['expires'] > time.time() and bool(c['value']), 'PERSISTENT_COOKIE_ATTRIBUTES_INVALID')
    return c


def observe(ctx, *, authenticated):
    page = ctx.new_page()
    try:
        response = page.goto(auth.ORIGIN + auth.SESSION, wait_until='domcontentloaded', timeout=10000)
        require(response is not None and response.status == 200 and page.url == auth.ORIGIN+auth.SESSION,
                'CANONICAL_HTTPS_SESSION_UNAVAILABLE')
        def fetch(path, kind):
            return page.evaluate(auth.FETCH, {'path': path, 'kind': kind, 'body': None})
        session = fetch(auth.SESSION, 'session')
        require(session['http'] == 200 and session.get('authenticated') is authenticated, 'SESSION_STATE_UNEXPECTED')
        require(not page.evaluate('(name) => document.cookie.split(";").some(c => c.trim().startsWith(name+"="))', auth.COOKIE),
                'SESSION_COOKIE_JS_VISIBLE')
        api = fetch(auth.IDENTITIES, 'identities')
        if authenticated:
            shell = fetch(auth.WORKER, 'worker')
            require(api['http'] == 200 and api.get('inventory') is True and
                    shell['http'] == 200 and shell.get('shell') is True, 'PROTECTED_ACCESS_UNVERIFIED')
        else:
            require(api['http'] in (401, 403), 'REVOKED_OR_ANONYMOUS_API_ADMITTED')
    finally:
        page.close()


def same_session(ctx, original):
    require(cookie(ctx)['value'] == original['value'], 'SESSION_COOKIE_CHANGED')
    observe(ctx, authenticated=True)


def revoke_and_replay(ctx, original):
    """A deleted browser cookie is not proof that the server revoked it."""
    # Only our freshly issued disposable cookie is ever replayed.
    ctx.clear_cookies()
    ctx.add_cookies([original])
    try:
        require(auth.revoke_context(ctx), 'SESSION_LOGOUT_UNVERIFIED')
        ctx.add_cookies([original])
        observe(ctx, authenticated=False)
    finally:
        ctx.clear_cookies()


def run(root, proof, timeout, confirm=input):
    import sys
    r = dict(schema=SCHEMA, scope=SCOPE, origin=auth.ORIGIN, platform=sys.platform,
             status='FAIL', stage='preflight', checks={}, processes={},
             restart_authorized=True, tls_verification=True,
             cleanup={'primary': False, 'witness': False, 'profiles': False})
    def passed(*names):
        for name in names:
            r['checks'][name] = True
            print('FA03A', name, 'PASS', flush=True)
    folder = None
    try:
        require(sys.platform == 'win32', 'LIVE_WINDOWS_REQUIRED')
        from playwright.sync_api import sync_playwright
        from tools.mcel_phase2b_browser import browser_launch_options
        from main_computer.auth_bootstrap import _private_folder
        old, before = processes(root)
        r['processes']['before'] = before
        passed('primary-process-ownership')
        folder = Path(tempfile.mkdtemp(prefix='mc-fa03a-'))
        _private_folder(folder)
        paths = {k: folder/k for k in ('primary', 'witness')}
        originals = {}
        attempted = set()
        with sync_playwright() as p:
            options = None
            # Choose an existing supported browser before issuing any session.
            for _, candidate in browser_launch_options():
                try:
                    with profile(p, folder/'probe', candidate) as ctx:
                        observe(ctx, authenticated=False)
                    options = candidate
                    break
                except Exception:
                    continue
            require(options is not None, 'TRUSTED_BROWSER_PREFLIGHT_FAILED')
            try:
                r['stage'] = 'initial-authentication'
                for key, path in paths.items():
                    with profile(p, path, options) as ctx:
                        attempted.add(key)
                        try:
                            auth.authenticate_context(ctx, proof)
                            originals[key] = cookie(ctx)
                            observe(ctx, authenticated=True)
                        except BaseException:
                            # Capture a cookie issued just before a failed check for cleanup only.
                            existing = [c for c in ctx.cookies([auth.ORIGIN]) if c['name'] == auth.COOKIE]
                            if len(existing) == 1:
                                originals[key] = existing[0]
                            raise
                require(originals['primary']['value'] != originals['witness']['value'], 'SESSIONS_NOT_DISTINCT')
                passed('initial-two-disposable-sessions', 'initial-https-and-protected-access')
                require(backend_denied(), 'DIRECT_BACKEND_ADMITTED')
                passed('initial-backend-direct-denied')
                r['stage'] = 'browser-restart'
                for key, path in paths.items():
                    with profile(p, path, options) as ctx:
                        same_session(ctx, originals[key])
                passed('browser-profile-reopened', 'browser-restart-same-session', 'browser-restart-protected-access')
                r['stage'] = 'mc-restart'
                confirm('In a second PowerShell window, perform your normal FULL MC stop and start (not -cli). '
                        'Wait for startup to finish, then press Enter here. ')
                r['processes']['after'] = verify_restart(root, old, before, timeout)
                passed('mc-processes-replaced')
                for key, path in paths.items():
                    with profile(p, path, options) as ctx:
                        same_session(ctx, originals[key])
                passed('mc-restart-same-sessions', 'mc-restart-protected-access')
                with profile(p, folder/'post-restart-anonymous', options) as ctx:
                    observe(ctx, authenticated=False)
                passed('mc-restart-anonymous-denied')
                require(backend_denied(), 'DIRECT_BACKEND_ADMITTED_AFTER_RESTART')
                passed('mc-restart-backend-direct-denied')
                r['stage'] = 'revocation'
                with profile(p, paths['primary'], options) as ctx:
                    same_session(ctx, originals['primary'])
                    revoke_and_replay(ctx, originals['primary'])
                r['cleanup']['primary'] = True
                passed('revoked-cookie-replay-denied')
                with profile(p, paths['witness'], options) as ctx:
                    same_session(ctx, originals['witness'])
                    passed('other-session-preserved')
                    revoke_and_replay(ctx, originals['witness'])
                r['cleanup']['witness'] = True
                passed('second-session-revoked', 'second-cookie-replay-denied')
            finally:
                # On failure, do not authenticate again. Revoke only known test
                # sessions, including ones no longer loaded in the profile.
                for key, path in paths.items():
                    if key not in attempted or r['cleanup'][key]:
                        continue
                    try:
                        with profile(p, path, options) as ctx:
                            original = originals.get(key)
                            if original is None:
                                candidates = [c for c in ctx.cookies([auth.ORIGIN]) if c['name'] == auth.COOKIE]
                                original = candidates[0] if len(candidates) == 1 else None
                            if original is not None:
                                ctx.clear_cookies(); ctx.add_cookies([original])
                                if not auth.revoke_context(ctx):
                                    ctx.add_cookies([original]); observe(ctx, authenticated=False)
                                ctx.add_cookies([original]); observe(ctx, authenticated=False)
                                ctx.clear_cookies()
                                r['cleanup'][key] = True
                    except Exception:
                        pass
        r['stage'] = 'profile-cleanup'
    except BaseException as exc:
        r['error_class'] = type(exc).__name__
        if isinstance(exc, auth.SmokeFailure):
            r['reason'] = str(exc)
    finally:
        if folder is not None:
            try:
                shutil.rmtree(folder)
                r['cleanup']['profiles'] = not folder.exists()
                if r['cleanup']['profiles']:
                    passed('private-profiles-removed')
            except OSError:
                r['cleanup']['profiles'] = False
        if set(r['checks']) == REQUIRED and all(r['cleanup'].values()) and 'error_class' not in r:
            r.update(status='PASS', stage='complete')
    return r


def main(argv=None):
    import json
    from tools.release_acceptance import ROOT, write_json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-mc-restart', required=True, action='store_true')
    parser.add_argument('--timeout', type=int, default=180)
    parser.add_argument('--proof-file', type=Path, default=auth.proof_path())
    args = parser.parse_args(argv)
    if not 10 <= args.timeout <= 900:
        parser.error('timeout must be 10–900 seconds')
    # Invalidate previous report before any live operation; never reuse stale PASS
    # after an interrupted run. Report contains no tokens, keys or profile paths.
    write_json(ROOT/REPORT, {'schema': SCHEMA, 'scope': SCOPE, 'status': 'RUNNING'})
    row = run(ROOT, args.proof_file, args.timeout)
    if row['status'] == 'PASS' and not valid_report(row):
        row.update(status='FAIL', reason='EVIDENCE_CONTRACT_UNVERIFIED')
    write_json(ROOT/REPORT, row)
    print('FA03A', row['status'], 'report='+str(ROOT/REPORT), flush=True)
    print(json.dumps(row, sort_keys=True), flush=True)
    return 0 if row['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
