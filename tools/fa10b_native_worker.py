"""Current-source isolated native Worker guards, independent of MetaMask.

Live paid work is evidenced separately by validated R03A receipts. This
command never starts a live marketplace, signs against a public Hub, or spends.
"""
from __future__ import annotations
import hashlib
from pathlib import Path
import sys

from tools import fa06_fa08_acceptance as campaign
from tools.fa04_seh_acceptance import run_tests, tests_valid

ROOT = campaign.ROOT
REPORT = campaign.BASE / 'native-worker.json'
SCHEMA = 'mcel.fa10b.native-worker.v1'
SCOPE = 'isolated-native-worker-no-public-mutations'
TARGETS = (
    'tests/test_worker_msk_revoke_cluster_contract.py::test_real_hub_service_issue_cache_revoke_roundtrip',
    'tests/test_worker_offer_authenticated_p54h.py::test_wrong_posted_network_is_rejected_before_authentication',
    'tests/test_worker_offer_authenticated_p54h.py::test_missing_active_private_msk_denies_offer_without_hub_side_effects',
    'tests/test_worker_offer_authenticated_p54h.py::test_explicit_wrong_msk_id_does_not_fallback_to_another_cached_key',
    'tests/test_worker_offer_authenticated_p54h.py::test_wrong_chain_private_msk_does_not_authorize_offer',
    'tests/test_worker_supervisor_recovery_p55b.py::test_pending_offer_refuses_revoked_or_expired_msk_then_resumes_when_reauthorized',
    'tests/test_stable_hub_worker_live_session.py::test_graceful_worker_close_ack_waits_for_durable_cleanup',
    'tests/test_stable_hub_worker_market.py::test_market_directory_excludes_closed_over_budget_missing_capability_and_full_workers',
    'tests/test_mcel_worker_marketplace_parity.py::test_native_worker_marketplace_ports_preserve_legacy_authority_and_scoped_settings',
)
# Include the explicit fixture dependencies as well as the existing conservative
# financial Python scope. No changes to FA10A's manifest or previous receipts.
EXTRA = (
    'tools/fa10b_native_worker.py',
    'tools/stable_hub_lab/run_lab.py',
    'tests/test_worker_offer_lifecycle_p55a.py',
    'main_computer/web/applications/scripts/mcel-semantic-worker-ports.js',
    'mcel_apps/worker/application.js',
)


def manifest(root):
    files = campaign.source_manifest(root)
    for rel in set(EXTRA) | {t.split('::')[0] for t in TARGETS}:
        files[rel] = hashlib.sha256((root/rel).read_bytes()).hexdigest()
    return files


def guards_valid(result):
    if not tests_valid(result, TARGETS, {t.split('::')[1] for t in TARGETS}):
        return False
    # All exact selected test identities must be present once, including both
    # variants of the revoked/expired supervisor case. Do not accept extras.
    expected = set()
    for target in TARGETS:
        module, name = target.split('::')
        if name.startswith('test_pending_offer_refuses_revoked_or_expired_msk'):
            expected.update((Path(module).stem, f'{name}[{kind}]') for kind in ('revoked','expired'))
        else:
            expected.add((Path(module).stem, name))
    actual = [(c['module'].split('.')[-1], c['name']) for c in result['cases']]
    return len(actual) == len(expected) and set(actual) == expected


def valid_report(root, row):
    try:
        return (row.get('schema') == SCHEMA and row.get('scope') == SCOPE and
                row.get('status') == 'PASS' and row.get('public_mutations') is False and
                row.get('source_manifest') == manifest(root) and
                row.get('source_fingerprint') == campaign.manifest_fingerprint(row['source_manifest']) == row.get('source_fingerprint_after') and
                guards_valid(row.get('tests')))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def run():
    path = ROOT / REPORT
    try:
        if valid_report(ROOT, campaign.read(path)):
            print('FA10B native-worker REUSED', flush=True)
            return True
    except (OSError, ValueError):
        pass
    row = {'schema':SCHEMA, 'scope':SCOPE, 'status':'BLOCKED', 'public_mutations':False,
           'started_at':campaign.stamp()}
    try:
        before = manifest(ROOT)
        row['source_manifest'] = before
        row['source_fingerprint'] = campaign.manifest_fingerprint(before)
        row['tests'] = run_tests(TARGETS)
        after = manifest(ROOT)
        row['source_fingerprint_after'] = campaign.manifest_fingerprint(after)
        if before != after:
            row['reason'] = 'SOURCE_CHANGED_DURING_RUN'
        elif not guards_valid(row['tests']):
            row['reason'] = 'GUARD_POSTCONDITIONS_INVALID'
        else:
            row['status'] = 'PASS'
    except Exception as exc:
        row['reason'] = 'GUARD_EXECUTION_FAILED'
        row['error_class'] = type(exc).__name__
    row['finished_at'] = campaign.stamp()
    campaign.save(path, row)
    print('FA10B native-worker', row['status'], row.get('reason',''), 'report='+str(path), flush=True)
    return row['status']=='PASS'


if __name__ == '__main__':
    sys.exit(0 if run() else 2)
