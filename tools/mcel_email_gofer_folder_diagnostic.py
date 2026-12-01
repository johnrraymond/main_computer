"""Observe an existing failed F03 fixture without issuing another mail mutation."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import time

from main_computer import gofer_service as g, mcel_email_gofer_atomic as migration
from tools.mcel_email_full_functional_acceptance import require, gofer_witness
from tools.mcel_email_gofer_functional import local_observation, migrated_pair, token_meta, safe_error
from tools.mcel_email_gofer_folders_acceptance import remote_membership

PREFIX = 'MCEL_EMAIL_FOLDER_DIAGNOSTIC'


def prior_run(root, tag):
    require(bool(re.fullmatch(r'[a-f0-9]{24}', tag)), 'INVALID_FOLDER_RUN_ID')
    path = root / 'runtime' / 'reports' / 'mcel_email_gofer_functional' / tag / 'report.json'
    report = json.loads(path.read_text(encoding='utf-8'))
    require(report.get('schema') == 'mcel.email.gofer-functional.v1' and report.get('run_id') == tag and report.get('suite') == 'folders', 'FOLDER_RUN_REQUIRED')
    checks = report.get('checks', {})
    require(all(checks.get(k, {}).get('status') == 'PASS' for k in ('folder-disposable-fixture-submit', 'folder-disposable-fixture-receive', 'folder-provider-baseline')), 'FOLDER_FIXTURE_NOT_VERIFIED')
    require(checks.get('native-move-to-spam', {}).get('status') == 'FAIL' and checks['native-move-to-spam'].get('error') == 'REMOTE_FOLDER_MEMBERSHIP_NOT_OBSERVED', 'FAILED_REMOTE_SPAM_WITNESS_REQUIRED')
    require(report.get('mutations', {}).get('native-move-to-spam') == 'UI_ACKNOWLEDGED', 'FOLDER_MOVE_NOT_ACKNOWLEDGED')
    return path.parent


def credential_summary(rows, now):
    return {label: {kind: {'present': bool(row.get(kind)), 'seconds_remaining': math.floor(row[kind]['exp'] - now) if row.get(kind) else None} for kind in ('session', 'capability')} for label, row in zip(('sender', 'recipient'), rows)}


def credential_snapshot(record, pair):
    now, rows = token_meta(record, pair)
    return credential_summary(rows, now)


def observe_local(client, pair, tag):
    (a, ae, _), (b, be, _) = pair
    subject, body = 'MCEL functional ' + tag, 'MCEL disposable ' + tag + ' folders'
    # ids() can change grouping when enabled. Refuse rather than alter settings.
    require(client.obj('/api/settings/ui').get('group_conversations') == 'false', 'INDIVIDUAL_ENUMERATION_REQUIRED')
    observations = {key: local_observation(client, aid, folder, ae, be, subject, body, tag) for key, aid, folder in (('sender_sent', a, 'sent'), ('recipient_all', b, 'all'), ('recipient_inbox', b, 'inbox'), ('recipient_spam', b, 'spam'), ('recipient_trash', b, 'trash'))}
    mids = {v['match'][1] for v in observations.values() if v['match']}
    require(len(mids) == 1, 'FOLDER_FIXTURE_MESSAGE_ID_UNVERIFIED')
    summary = {key: {'rows': v['rows'], 'uncached': v['uncached'], 'exact_original': bool(v['match'])} for key, v in observations.items()}
    return summary, next(iter(mids))


def decision(local, remote):
    if remote.get('error') or remote.get('query_truncated') is not False or type(remote.get('exact_matches')) is not int:
        return 'REMOTE_WITNESS_UNAVAILABLE'
    if remote['exact_matches'] != 1 or not remote.get('remote_id'):
        return 'REMOTE_FIXTURE_UNVERIFIED'
    if any(local[k]['uncached'] for k in ('recipient_inbox','recipient_spam','recipient_trash','recipient_all')):
        return 'LOCAL_FIXTURE_UNVERIFIED'
    if remote.get('roles') == {'junk': 1} and local['recipient_all']['exact_original'] and local['recipient_spam']['exact_original'] and local['recipient_inbox']['rows'] == 0 and local['recipient_trash']['rows'] == 0:
        return 'MOVE_TO_SPAM_VERIFIED'
    if remote.get('roles') == {'inbox': 1} and local['recipient_spam']['exact_original']:
        return 'LOCAL_REMOTE_DIVERGENCE'
    if remote.get('roles') == {'inbox': 1} and local['recipient_inbox']['exact_original']:
        return 'MOVE_NOT_PERSISTED'
    return 'FOLDER_STATE_REQUIRES_INSPECTION'


def say(key, value):
    print(PREFIX, key, json.dumps(value, sort_keys=True), flush=True)


def run(root, tag):
    dest = prior_run(root, tag)
    require(g.local_store_mode(root), 'GOFER_ONLY_CUTOVER_REQUIRED')
    gofer_witness(root)
    path, record = g.state(root)
    client = g.authenticated(root, record, path)
    pair = migrated_pair(migration.load(migration.journal_path(root)), client.sending_accounts())
    (a, ae, _), (b, be, entry) = pair
    report = {'source_run': tag, 'scope': 'read-only mail observation; isolated capability mint permitted; no session renewal or sync requested', 'credential_time_reference': 'gofer-container'}
    report['credentials_before'] = credential_snapshot(record, pair); say('credentials-before', report['credentials_before'])
    local, mid = observe_local(client, pair, tag)
    report['local'] = local; say('local', local)
    # Reuse the already installed, account-scoped diagnostics. Never include raw logs or IDs.
    from tools.mcel_email_gofer_sync_diagnostic import sync_logs
    from tools.mcel_email_gofer_outgoing_diagnostic import operations
    for name, call in (('sync-logs', lambda: sync_logs(record, {'sender': a, 'recipient': b})), ('recipient-mail-operations', lambda: operations(client, b))):
        try: report[name] = call()
        except Exception as exc: report[name] = {'error': safe_error(exc)}
        say(name, report[name])
    host_before = time.time()
    try:
        remote = remote_membership(record, entry, ae, be, 'MCEL functional ' + tag, mid)
    except Exception as exc:
        remote = {'error': safe_error(exc)}
    host_after = time.time()
    # The gate runs between these host times; report an offset interval, not a false exact skew.
    gate = remote.get('token_gate')
    if isinstance(gate, dict) and type(gate.get('container_unix_seconds')) in (int, float):
        t = gate['container_unix_seconds']
        report['clock_offset_bounds_seconds'] = {'container_minus_host_min': round(t - host_after, 3), 'container_minus_host_max': round(t - host_before, 3)}
        say('clock-offset-bounds', report['clock_offset_bounds_seconds'])
    # Preserve sanitized status only. Never publish provider IDs or Message-ID.
    report['remote'] = {k: remote[k] for k in ('auth_source', 'error', 'token_gate', 'session', 'mint', 'mailboxes', 'email_query', 'email_get', 'query_truncated', 'exact_matches', 'roles') if k in remote}
    say('remote', report['remote'])
    report['credentials_after'] = credential_snapshot(record, pair); say('credentials-after', report['credentials_after'])
    report['status'] = decision(local, remote); say('status', report['status'])
    output = dest / ('folder-diagnostic-' + str(time.time_ns()) + '.json')
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print('REPORT', output, flush=True)
    return 0 if report['status'] == 'MOVE_TO_SPAM_VERIFIED' else 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-id', required=True)
    args = p.parse_args(argv)
    try:
        root = Path.cwd().resolve()
        from main_computer.auth_bootstrap import _private_folder
        with g._auth_lock(_private_folder(g.private_state(root).parent / 'functional-acceptance-lock') / 'lock'):
            return run(root, args.run_id)
    except Exception as exc:
        say('BLOCKED', {'error': safe_error(exc)})
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
