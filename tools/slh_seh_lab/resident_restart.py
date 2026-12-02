"""R01 read-only resident restart and Windows signer ACL evidence.

The original read-only comparison remains unchanged. FA03B optionally performs
an explicitly authorized resident stop/start, with read-only browser observations.
No private key/MSK access, ACL or marketplace mutations.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import re
import time

import psutil

from main_computer.slh.organization_process import read_record, _matching_process
from main_computer.slh.organization_signer import DIRECTORY, FILENAME
from main_computer.slh.organization_wallet import WALLET_BINDING_FIELDS
from main_computer.slh.storage import _windows_caller_sid
from main_computer.slh.wallet_acl import (acl_record as _acl_record, acl_is_private,
    acl_failure_reasons, unexpected_principal_details, safe_node as _safe_node)

SCHEMA = 'mcel.slh.resident-restart.v1'
POLICY_PATH = '/v1/org/admin/marketplace/requester-policy'


def process_identity(state_dir):
    record = read_record(state_dir)
    if not record or _matching_process(record, state_dir) is None:
        raise RuntimeError('RESIDENT_PROCESS_UNVERIFIED')
    return {'pid': record['pid'], 'created': record['created']}


def signer_acl(state_dir):
    if os.name != 'nt':
        return {'platform': 'NON_WINDOWS', 'directory_private': False, 'file_private': False}
    root = Path(state_dir) / DIRECTORY
    signer = root / FILENAME
    caller = _windows_caller_sid()
    # Fail closed on junctions, symlinks and unexpected file types.
    safe = (_safe_node(Path(state_dir), directory=True) and _safe_node(root, directory=True)
            and _safe_node(signer, directory=False))
    directory_record = _acl_record(root) if safe else None
    file_record = _acl_record(signer) if safe else None
    directory_reasons = acl_failure_reasons(directory_record, caller) if safe else ['UNSAFE_PATH']
    file_reasons = acl_failure_reasons(file_record, caller) if safe else ['UNSAFE_PATH']
    result = {'platform': 'WINDOWS', 'directory_private': not directory_reasons,
              'file_private': not file_reasons}
    if directory_reasons:
        result['directory_failure_reasons'] = directory_reasons
        result['directory_unexpected_principals'] = unexpected_principal_details(directory_record, caller)
    if file_reasons:
        result['file_failure_reasons'] = file_reasons
        result['file_unexpected_principals'] = unexpected_principal_details(file_record, caller)
    return result


def policy_evidence(cfg, policy):
    """Compare only administrative policy, not changing spent/held counters."""
    market = {k: cfg[k] for k in ('enabled', 'revision', 'hub_url', 'interval_seconds')}
    grant = {k: policy[k] for k in ('enabled', 'revision', 'max_request_credit_wei', 'budget_credit_wei')}
    for obj in (market, grant):
        if type(obj['enabled']) is not bool or type(obj['revision']) is not int or obj['revision'] < 0:
            raise ValueError('invalid policy')
    if (not isinstance(market['hub_url'], str) or type(market['interval_seconds']) is not int
            or not 1 <= market['interval_seconds'] <= 3600 or
            any(not isinstance(grant[k], str) or not re.fullmatch(r'[0-9]{1,78}', grant[k])
                for k in ('max_request_credit_wei', 'budget_credit_wei'))):
        raise ValueError('invalid policy')
    return {'marketplace': market, 'requester': grant}


def binding_evidence(binding):
    result = {k: binding[k] for k in WALLET_BINDING_FIELDS + ('trust_mode',)}
    if not all(isinstance(v, str) and v for v in result.values()):
        raise ValueError('invalid binding')
    return result


def same_binding_evidence(left, right):
    # Historical reports include hub_id; compare only authoritative fields.
    try:
        return binding_evidence(left) == binding_evidence(right)
    except (KeyError, TypeError, ValueError):
        return False


def _valid_process(value):
    return (isinstance(value, dict) and type(value.get('pid')) is int and value['pid'] > 0
            and type(value.get('created')) in (int, float) and math.isfinite(value['created']) and value['created'] > 0)


def old_process_gone(process):
    if not _valid_process(process):
        return False
    try:
        proc = psutil.Process(process['pid'])
        return abs(proc.create_time() - process['created']) > .05 or not proc.is_running()
    except psutil.NoSuchProcess:
        return True
    except psutil.Error:
        return False


def _evidence(report):
    value = report.get('restart_evidence') if isinstance(report, dict) else None
    return value if isinstance(value, dict) else {}


def snapshot_checks(report):
    r = _evidence(report)
    acl = r.get('signer_acl') if isinstance(r.get('signer_acl'), dict) else {}
    p = r.get('process')
    checked = r.get('readiness_checked_at')
    captured = r.get('captured_at')
    fresh = (_valid_process(p) and type(checked) in (int, float) and type(captured) in (int, float)
             and math.isfinite(checked) and math.isfinite(captured)
             and p['created'] - .05 <= checked <= captured and 0 <= captured - checked <= 120)
    return {'resident_preflight': isinstance(report, dict) and report.get('status') == 'PASS_PREFLIGHT_ONLY',
            'verified_process_stable': bool(r.get('schema') == SCHEMA and _valid_process(p) and r.get('process_stable') is True),
            'fresh_financial_readiness': bool(fresh),
            'windows_signer_directory_private': acl.get('platform') == 'WINDOWS' and acl.get('directory_private') is True,
            'windows_signer_file_private': acl.get('platform') == 'WINDOWS' and acl.get('file_private') is True,
            'binding_and_policy_observed': isinstance(r.get('binding'), dict) and bool(r['binding']) and isinstance(r.get('policy'), dict) and bool(r['policy'])}


def snapshot_valid(report):
    return all(snapshot_checks(report).values())


def compare(before, after):
    """A different verified process, same authority/policy, both fresh READY."""
    a, b = _evidence(before), _evidence(after)
    valid_a, valid_b = snapshot_valid(before), snapshot_valid(after)
    old, new = a.get('process'), b.get('process')
    checks = {'baseline_valid': valid_a, 'current_valid': valid_b,
              'actual_restart': bool(valid_a and valid_b and new['created'] > a['captured_at'] and old_process_gone(old)),
              'same_wallet_and_hub_binding': bool(valid_a and valid_b and same_binding_evidence(a['binding'], b['binding'])),
              'same_marketplace_and_spending_policy': bool(valid_a and valid_b and a['policy'] == b['policy'])}
    return {'schema': SCHEMA, 'status': 'PASS_RESTART' if all(checks.values()) else 'BLOCKED',
            'checks': checks, 'baseline_checks': snapshot_checks(before), 'current_checks': snapshot_checks(after),
            'baseline': before, 'current': after,
            'limitations': ['read-only, no restart initiated by test', 'current MSK verified by resident readiness; exact reuse/renewal tested in isolated fixtures', 'no funded transactions or Testnet certification']}

# FA03B: extend the existing resident restart lane; no separate service manager.
LIFECYCLE_SCHEMA = 'mcel.slh.resident-lifecycle.v1'
LIFECYCLE_REPORT = Path('runtime/reports/slh-resident-lifecycle/report.json')
STOP_SECONDS = 10  # five normal two-second watchdog intervals
LIFECYCLE_CHECKS = frozenset({
    'resident-baseline', 'lms-admin', 'initial-config-and-ui', 'primary-seh-before',
    'explicit-stop', 'stopped-ui', 'stopped-login-refused', 'duplicate-stop-refused',
    'sustained-stop', 'explicit-start', 'running-ui', 'resident-restart-comparison',
    'configuration-and-admin-preserved', 'primary-seh-after', 'local-session-revoked',
})


def valid_lifecycle(report):
    """Accept only a completed live stop/start with independently correlated snapshots."""
    try:
        comparison = report['restart']
        a, b = comparison['baseline'], comparison['current']
        before, after = _evidence(a), _evidence(b)
        return (report['schema'] == LIFECYCLE_SCHEMA and report['scope'] == 'live-resident-windows'
                and report['status'] == 'PASS' and report['authorized'] is True
                and report['platform'] == 'win32'
                and report['cleanup'] == 'VERIFIED_RUNNING'
                and set(report['checks']) == LIFECYCLE_CHECKS
                and all(v is True for v in report['checks'].values())
                and type(report['stopped_seconds']) in (int, float)
                and math.isfinite(report['stopped_seconds']) and report['stopped_seconds'] >= STOP_SECONDS
                and type(report['stopped_samples']) is int and report['stopped_samples'] >= 5
                and comparison['schema'] == SCHEMA and comparison['status'] == 'PASS_RESTART'
                and comparison['checks'] == {k: True for k in ('baseline_valid', 'current_valid', 'actual_restart',
                    'same_wallet_and_hub_binding', 'same_marketplace_and_spending_policy')}
                and snapshot_valid(a) and snapshot_valid(b)
                and after['process']['created'] > before['captured_at']
                and same_binding_evidence(before['binding'], after['binding']) and before['policy'] == after['policy']
                and report['ui'] == {'before': {'state': 'running', 'toggle': 'Stop', 'enablement': 'Disable'},
                                     'stopped': {'state': 'stopped', 'toggle': 'Start', 'enablement': 'Disable'},
                                     'after': {'state': 'running', 'toggle': 'Stop', 'enablement': 'Disable'}})
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def observe_ui(expected):
    """Read the shipped browser controls through trusted HTTPS; no UI mutations."""
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from tools.mcel_functional_auth import ORIGIN, new_context
    from tools.mcel_slh_live_readonly_frob import SLH_ROUTE, request_decision, _ANONYMOUS_INIT_SCRIPT
    with sync_playwright() as p:
        browser, _ = launch_semantic_browser(p)
        try:
            ctx = new_context(browser, ORIGIN, viewport={'width': 1440, 'height': 900})
            try:
                ctx.add_init_script(_ANONYMOUS_INIT_SCRIPT)
                ctx.route('**/*', lambda route: route.continue_() if request_decision(
                    ORIGIN, route.request.url, route.request.method, route.request.post_data).startswith('allow-') else route.abort())
                ctx.route_web_socket('**/*', lambda ws: ws.close())
                page = ctx.new_page()
                response = page.goto(ORIGIN + SLH_ROUTE, wait_until='domcontentloaded', timeout=15000)
                if response is None or response.status != 200 or page.url != ORIGIN + SLH_ROUTE:
                    raise RuntimeError('LIVE_SLH_UI_UNAVAILABLE')
                page.wait_for_function('() => !!window.__mcelSlh?.app', timeout=15000)
                # Initial hydration itself performs a real lifecycle read. Wait
                # for its completion rather than racing the startup read.
                page.wait_for_function("() => window.__mcelSlh.diagnostics()?.startup?.lifecycleRefresh === 'completed'", timeout=15000)
                page.wait_for_function("s => window.__mcelSlh.app.readState('state:organization-lifecycle')?.state === s", arg=expected, timeout=15000)
                form = page.locator('form[data-intent="intent:configure-and-enable-organization"]')
                toggle = form.locator('button[data-intent="intent:toggle-organization"]')
                enablement = form.locator('button[data-intent="intent:toggle-organization-enablement"]')
                observed = {'state': expected, 'toggle': toggle.inner_text(timeout=5000).strip(),
                            'enablement': enablement.inner_text(timeout=5000).strip()}
                if observed != {'state': expected, 'toggle': 'Stop' if expected == 'running' else 'Start',
                                'enablement': 'Disable'}:
                    raise RuntimeError('LIVE_SLH_UI_STATE_MISMATCH')
                return observed
            finally:
                ctx.close()
        finally:
            browser.close()


def stop_observation(controller, old, config):
    """Observe the local controller, process record and kernel TCP listeners.

    A connect timeout on a non-loopback Windows address is not evidence that
    a socket is listening or closed. Use the local OS listener table instead;
    failure to enumerate it is never treated as absence.
    """
    status = controller._request('GET', '/v1/local/status')
    org = status.get('organization_service', {})
    record = read_record(controller.state_dir)
    result = {'schema_verified': status.get('schema') == 'main-computer.slh-local-status.v1',
              'state': org.get('state'), 'enabled': org.get('enabled'),
              'configured': org.get('configured'), 'listening': org.get('listening'),
              'pid': org.get('pid'), 'old_process_gone': old_process_gone(old),
              'record_absent': record is None,
              'recorded_process': None if record is None else
                  {'pid': record.get('pid'), 'created': record.get('created')},
              'listener_table_verified': False, 'listeners': []}
    try:
        listeners = [c for c in psutil.net_connections(kind='tcp') if c.status == psutil.CONN_LISTEN]
        # Conservatively refuse any listener on the configured API port,
        # including wildcard and IPv6 bindings. No connect/firewall inference.
        result['listeners'] = [{'address': c.laddr.ip, 'port': c.laddr.port, 'pid': c.pid}
                               for c in listeners if c.laddr.port == config['api_port']]
        result['listener_table_verified'] = True
    except (OSError, psutil.Error, AttributeError, TypeError, ValueError) as exc:
        result['listener_table_error'] = type(exc).__name__
    result['verified'] = (result['schema_verified'] and result['state'] == 'stopped'
        and result['enabled'] is True and result['configured'] is True
        and result['listening'] is False and result['pid'] is None
        and result['old_process_gone'] and result['record_absent']
        and result['listener_table_verified'] and not result['listeners'])
    return result


def stopped_observation(controller, old, config):
    return stop_observation(controller, old, config)['verified']


def await_stopped(controller, old, config, observe, *, timeout=5):
    """Allow observation lag, never allow a replacement generation to pass."""
    deadline = time.monotonic() + timeout
    while True:
        observed = stop_observation(controller, old, config)
        observe(observed)
        if observed['verified']:
            return True
        if (not observed['schema_verified'] or observed['state'] != 'stopped'
                or observed['enabled'] is not True or observed['configured'] is not True
                or (observed['recorded_process'] is not None and observed['recorded_process'] != old)
                or (observed['pid'] is not None and observed['pid'] != old['pid'])
                or time.monotonic() >= deadline):
            return False
        time.sleep(.25)


def await_running(controller, config, read_config, observe, *, timeout=90):
    """Wait for the original configured service and its verified live process."""
    deadline = time.monotonic() + timeout
    while True:
        status = controller._request('GET', '/v1/local/status')
        org = status.get('organization_service', {})
        unchanged = read_config() == config
        process = None
        if org.get('state') == 'running':
            try:
                process = process_identity(controller.state_dir)
            except RuntimeError:
                pass
        verified = (status.get('schema') == 'main-computer.slh-local-status.v1'
                    and unchanged and org.get('state') == 'running'
                    and org.get('listening') is True and org.get('enabled') is True
                    and org.get('configured') is True and process is not None
                    and process['pid'] == org.get('pid'))
        observe({'state': org.get('state'), 'pid': org.get('pid'),
                 'listening': org.get('listening'), 'configuration_unchanged': unchanged,
                 'process': process, 'verified': verified})
        if verified:
            return True
        if not unchanged or org.get('state') not in ('running', 'starting') or time.monotonic() >= deadline:
            return False
        time.sleep(1)


def run_lifecycle(*, authorized, report_path=LIFECYCLE_REPORT):
    from main_computer.mcel_slh_first_run import SlhFirstRunController, FirstRunError
    from main_computer.slh.seh_canonical_connection import resolve_canonical_connection
    from tools.mcel_slh_dangerous_functional_acceptance import (
        discover_admin_device, _open_lms_authenticated_session, _request, expect_refusal)
    from .org_msk_passthrough import resident
    from .dual_employment import relay_observation
    import json
    import sys
    r = {'platform': sys.platform, 'schema': LIFECYCLE_SCHEMA, 'scope': 'live-resident-windows', 'status': 'INCOMPLETE',
         'authorized': authorized, 'checks': {}, 'ui': {}, 'cleanup': 'NOT_STARTED'}
    target = Path(report_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    def save():
        tmp = target.with_suffix('.tmp')
        tmp.write_text(json.dumps(r, indent=2, sort_keys=True)+'\n', encoding='utf-8')
        tmp.replace(target)
    def check(name, ok):
        r['checks'][name] = bool(ok)
        save()
        print('FA03B', name, 'PASS' if ok else 'FAIL', flush=True)
        if not ok:
            raise RuntimeError(name)
    save()
    token = None
    attempted = False
    start_attempted = False
    controller = None
    try:
        if not authorized or os.name != 'nt':
            raise RuntimeError('AUTHORIZED_WINDOWS_RESIDENT_REQUIRED')
        controller = SlhFirstRunController()
        port = controller.local_port
        before = resident(restart_evidence=True)
        check('resident-baseline', snapshot_valid(before))
        old = _evidence(before)['process']
        r['before_process'] = old
        did = discover_admin_device(port=port, source='lms')
        token, session = _open_lms_authenticated_session(port, did)
        check('lms-admin', session.get('role') == 'admin' and session.get('active') is True)
        config = _request(port, 'GET', '/v1/local/organization/config', token=token)
        admins = _request(port, 'GET', '/v1/enrollment/admins')['admins']
        r['ui']['before'] = observe_ui('running')
        check('initial-config-and-ui', config.get('enabled') is True and config.get('configured') is True
              and process_identity(controller.state_dir) == old and any(a['id'] == session['user_id'] for a in admins))
        uri = resolve_canonical_connection(controller.state_dir).seh_url
        check('primary-seh-before', relay_observation(uri, '/readyz').get('slh_connected') is True)
        # Record intent before the sole stop POST. An ambiguous response is never retried.
        attempted = True
        r['cleanup'] = 'STOP_MAY_HAVE_COMMITTED'
        save()
        stop = _request(port, 'POST', '/v1/local/organization/stop', {}, token=token)
        r['stop_receipt'] = {k: stop.get(k) for k in ('state', 'pid', 'listening', 'enabled', 'configured')}
        def record_stop(observed):
            r['last_stop_observation'] = observed
            save()
        save()
        # Even a rejected receipt gets a diagnostic observation.
        if stop.get('state') != 'stopped':
            record_stop(stop_observation(controller, old, config))
            check('explicit-stop', False)
        check('explicit-stop', await_stopped(controller, old, config, record_stop))
        r['ui']['stopped'] = observe_ui('stopped')
        check('stopped-ui', True)
        try:
            unavailable = controller.login(device_id=did)
        except FirstRunError as exc:
            check('stopped-login-refused', exc.code == 'ORGANIZATION_NOT_RUNNING')
        else:
            controller.logout(unavailable['access_token'])
            check('stopped-login-refused', False)
        expect_refusal(lambda: _request(port, 'POST', '/v1/local/organization/stop', {}, token=token),
                       ('ORGANIZATION_NOT_RUNNING',), 'DUPLICATE_STOP')
        check('duplicate-stop-refused', True)
        start = time.monotonic()
        samples = 0
        while True:
            observed = stop_observation(controller, old, config)
            record_stop(observed)
            if not observed['verified']:
                raise RuntimeError('STOPPED_STATE_LOST')
            samples += 1
            if time.monotonic() - start >= STOP_SECONDS:
                break
            time.sleep(1)
        r['stopped_seconds'] = time.monotonic() - start
        r['stopped_samples'] = samples
        check('sustained-stop', samples >= 5)
        def current_config():
            return _request(port, 'GET', '/v1/local/organization/config', token=token)
        def record_start(observed):
            r['last_start_observation'] = observed
            save()
        start_attempted = True
        r['start_attempted'] = True
        save()
        _request(port, 'POST', '/v1/local/organization/enable', {}, token=token)
        check('explicit-start', await_running(controller, config, current_config, record_start))
        r['cleanup'] = 'VERIFIED_RUNNING'
        r['ui']['after'] = observe_ui('running')
        check('running-ui', True)
        # Readiness may initialize asynchronously after the listener starts.
        deadline = time.monotonic()+120
        while True:
            after = resident(restart_evidence=True)
            if snapshot_valid(after) or time.monotonic() >= deadline:
                break
            time.sleep(2)
        r['restart'] = compare(before, after)
        check('resident-restart-comparison', r['restart']['status'] == 'PASS_RESTART')
        check('configuration-and-admin-preserved', config == _request(port, 'GET', '/v1/local/organization/config', token=token)
              and admins == _request(port, 'GET', '/v1/enrollment/admins')['admins'])
        deadline = time.monotonic()+90
        connected = False
        while time.monotonic() < deadline:
            try:
                connected = relay_observation(uri, '/readyz').get('slh_connected') is True
            except RuntimeError:
                connected = False
            if connected:
                break
            time.sleep(2)
        check('primary-seh-after', connected)
    except (Exception, KeyboardInterrupt) as exc:
        r['error_class'] = type(exc).__name__
        r['reason'] = str(exc) if str(exc) in LIFECYCLE_CHECKS or str(exc) in (
            'AUTHORIZED_WINDOWS_RESIDENT_REQUIRED', 'STOPPED_STATE_LOST',
            'LIVE_SLH_UI_UNAVAILABLE', 'LIVE_SLH_UI_STATE_MISMATCH',
            'RESIDENT_PROCESS_UNVERIFIED', 'DUPLICATE_STOP_UNEXPECTED_SUCCESS',
            'DUPLICATE_STOP_UNEXPECTED_REFUSAL') else 'LIFECYCLE_UNVERIFIED'
    finally:
        if attempted and r['cleanup'] != 'VERIFIED_RUNNING':
            # Only restore a verified, explicitly stopped, unchanged resident.
            # Never issue a blind toggle or retry a possibly committed stop.
            try:
                def cleanup_config():
                    return _request(port, 'GET', '/v1/local/organization/config', token=token)
                def record_cleanup(observed):
                    r['cleanup_observation'] = observed
                    save()
                state = controller.status()['organization']
                r['cleanup_initial_state'] = state
                save()
                if state == 'stopped' and not start_attempted and cleanup_config() == config:
                    start_attempted = True
                    r['cleanup_start_attempted'] = True
                    save()
                    try:
                        _request(port, 'POST', '/v1/local/organization/enable', {}, token=token)
                    except Exception as exc:
                        # A lost response is not permission to repeat enable.
                        r['cleanup_start_error'] = type(exc).__name__
                        save()
                if await_running(controller, config, cleanup_config, record_cleanup):
                    r['cleanup'] = 'VERIFIED_RUNNING'
                else:
                    r['cleanup'] = 'RECOVERY_UNVERIFIED'
            except Exception as exc:
                r['cleanup_error_class'] = type(exc).__name__
                r['cleanup'] = 'RECOVERY_UNVERIFIED'
        if token is not None:
            try:
                r['checks']['local-session-revoked'] = _request(port, 'POST', '/v1/auth/logout', {}, token=token).get('status') == 'LOGGED_OUT'
            except Exception:
                r['checks']['local-session-revoked'] = False
        if 'error_class' not in r:
            r['status'] = 'PASS'
            if not valid_lifecycle(r):
                r['status'] = 'INCOMPLETE'
        save()
    print('FA03B', r['status'], 'report='+str(target), flush=True)
    return r


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description='Resident SLH lifecycle acceptance; intentional brief ORG outage.')
    parser.add_argument('--authorize-resident-stop-start', action='store_true')
    args = parser.parse_args(argv)
    if not args.authorize_resident_stop_start:
        parser.error('explicit resident stop/start authorization required')
    return 0 if run_lifecycle(authorized=True)['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
