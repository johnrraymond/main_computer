"""Consolidated remaining functional acceptance; never certifies a release.

Isolated suites are resumable, source-bound and written under runtime/reports.
A public Testnet readiness probe requires an explicit signing authorization.
Live reserve and resident requester extensions require separate explicit
authorization. Resident marketplace activation is temporary and revision-checked;
requester spending policy is never changed or ambiguous payments retried.
"""
from __future__ import annotations
from main_computer.release_diagnostics import exception_detail

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import secrets
import re
import sys
from unittest.mock import patch

from tools.fa04_seh_acceptance import run_tests

ROOT = Path(__file__).resolve().parents[1]
BASE = Path('runtime/reports/fa06-fa08-acceptance')
STATE = Path('runtime/state/fa07-testnet-readiness')
SCHEMA = 'mcel.fa06-fa08.acceptance.v1'
SUITES = {
    'requester': ('tests/test_requester_spend_enforcement.py',
                  'tests/test_fa06_fa08_acceptance.py::test_uncertain_hold_reconciles_after_reopen'),
    'pinky': ('tests/test_slh_pinky_obligations.py', 'tests/test_slh_pinky_periodic_sweep.py',
              'tests/test_pinky_reserve_identity.py',
              'tests/test_slh_pinky_shared_hub_lab.py',
              'tests/test_slh_private_requests.py::test_credit_admission_and_net_recovery_with_one_worker',
              'tests/test_slh_private_requests.py::test_private_admission_fails_closed_on_unverified_wallet',
              'tests/test_slh_private_requests.py::test_local_charge_tracks_worker_market_price_not_fixed_credit',
              'tests/test_fa06_fa08_acceptance.py::test_public_completion_does_not_assess_private_obligation'),
    'maintenance': ('tests/test_slh_organization_signer.py', 'tests/test_slh_financial_readiness.py'),
}
WITNESSES = {
    'requester': {'test_backend_denies_forged_authorization_and_never_calls_hub',
                  'test_backend_policy_wins_over_browser_claims', 'test_local_capacity_is_measured_by_server_not_client',
                  'test_approval_is_one_shot_bound_to_exact_request_and_real_gateway_path',
                  'test_ask_mode_requires_consent_even_if_checkbox_is_off', 'test_atomic_budget_concurrency_and_restart',
                  'test_unknown_outcome_keeps_hold_and_refuses_excess_charge', 'test_uncertain_hold_reconciles_after_reopen'},
    'pinky': {'test_success_fixed_fraction_same_transaction_and_replay', 'test_admin_policy_disables_future_eligible_requests_only',
              'test_failure_unknown_and_invalid_work_no_assessment', 'test_atomic_rollback_if_assessment_insert_fails',
              'test_concurrent_duplicate_submit_one_liability', 'test_credit_admission_and_net_recovery_with_one_worker',
              'test_private_admission_fails_closed_on_unverified_wallet', 'test_local_charge_tracks_worker_market_price_not_fixed_credit',
              'test_partial_funds_carry_forward', 'test_actual_private_fulfillment_creates_batchable_debt',
              'test_public_completion_does_not_assess_private_obligation',
              'test_public_reserve_shared_by_hub_and_slh',
              'test_real_http_transfer_uses_genesis_identity_even_with_stale_env'},
    'maintenance': {'test_concurrent_first_start_serialized','test_slow_writer_queues_wallet_instances','test_failed_begin_releases_admission_and_closes_connection','test_create_once_and_reload_across_wallet_instances','test_key_loss_never_rotates_wallet_even_before_binding',
                    'test_legacy_key_migrates_and_no_longer_requires_env','test_recover_atomic_publication_before_db_commit',
                    'test_startup_without_admin_api_and_restart_reuse','test_renewal_before_or_after_expiration',
                    'test_revocation_is_not_renewed_and_existing_slots_drain','test_outage_does_not_issue_again_and_recovers',
                    'test_missing_or_changed_signer_blocks_without_new_wallet','test_resident_creates_wallet_and_msk_without_environment',
                    'test_existing_bound_legacy_wallet_is_imported_without_rotation','test_real_cross_hub_maintenance_and_renewal'},
}
# Allow only the exact opposite-platform cases, never general skips.
WINDOWS_ONLY = 'test_generated_signer_windows_acl'
POSIX_ONLY = {'test_insecure_permissions_block_signing', 'test_broken_symlink_is_not_missing_wallet'}
BLOCKERS = {
    'requester-positive': 'PUBLIC_TESTNET_REQUESTER_GUARD_EXECUTION_NOT_IMPLEMENTED',
}

def stamp():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + secrets.token_hex(8) + '.tmp')
    try:
        with tmp.open('x', encoding='utf-8') as out:
            json.dump(row, out, indent=2, sort_keys=True)
            out.write('\n'); out.flush(); os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# These suites exercise accounting, wallet and signer authorities, not the
# renderer for File Explorer, Task Manager and Code Editor. Keep all other
# existing conservative dependencies. This is NOT a release source manifest.
UNRELATED_PRESENTATION_HOST = 'main_computer/mcel_semantic_other_apps_host.py'
LEGACY_FA10_RUNNER_SHA = 'c51bc93edcc840a354c3bd30c3fd06bb644c3b9ba84236b07fadf495fc333b32'
RUNNER_PATH = 'tools/fa06_fa08_acceptance.py'
SCOPE_HELPER = 'tools/fa10a_scope_revision.py'


def source_manifest(root):
    paths = set((root/'main_computer').rglob('*.py'))
    paths.update((root/'tools/slh_seh_lab').glob('*.py'))
    paths.update((root/'tests').glob('test_slh*.py'))
    paths.update((root/'main_computer/config').glob('*_contracts.json'))
    paths.add(root/'main_computer/config/hub_networks.json')
    paths.add(root/'tests/test_pinky_reserve_identity.py')
    paths.update(root/p for p in ('tools/fa06_fa08_acceptance.py', 'tools/fa04_seh_acceptance.py',
                                  'tools/mcel_worker_employment_acceptance.py',
                                  'tests/test_requester_spend_enforcement.py', 'tests/test_fa06_fa08_acceptance.py'))
    paths.add(root/SCOPE_HELPER)
    paths.add(root/'tools/fa11_scope_revision.py')
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(paths) if p.relative_to(root).as_posix() != UNRELATED_PRESENTATION_HOST}


def manifest_fingerprint(manifest, *, legacy_windows=False):
    h = hashlib.sha256()
    order = sorted(manifest, key=PureWindowsPath) if legacy_windows else sorted(manifest)
    for rel in order:
        value = manifest[rel]
        h.update(rel.encode() + b'\0')
        h.update(bytes.fromhex(value))
    return h.hexdigest()


def fingerprint(root):
    return manifest_fingerprint(source_manifest(root))


def source_matches(root, row):
    if row.get('source_fingerprint') == fingerprint(root):
        return True
    from tools.fa12_evidence_scope import receipt_matches
    if receipt_matches(row, source_manifest(root)):
        return True
    # Narrow one-time migration for complete receipts written by FA10.
    # Validate the original manifest hash; never rewrite the original receipt.
    # Only this exact audited runner revision and the unrelated renderer may
    # differ. A changed relevant source, missing path, or later runner revision
    # requires new evidence. BLOCKED receipts never enter this migration.
    if row.get('status') != 'PASS':
        return False
    old = row.get('source_manifest')
    if not isinstance(old, dict) or not old or any(
            not isinstance(k, str) or not isinstance(v, str) or
            re.fullmatch(r'[0-9a-f]{64}', v) is None for k, v in old.items()):
        return False
    if row.get('source_fingerprint') not in (manifest_fingerprint(old),manifest_fingerprint(old,legacy_windows=True)):
        return False
    from tools.fa10a_scope_revision import AUDITED_RUNNER_SHA
    current = source_manifest(root)
    # For older FA10/FA11 receipts, first reverse this exact policy-only revision.
    from tools.fa12_evidence_scope import TRANSITIONS, UNRELATED_APP_LEAVES
    current = dict(current)
    for path, (before, after) in TRANSITIONS.items():
        if current.get(path) == after and path in old and old[path] != after:
            current[path] = before
    for path in UNRELATED_APP_LEAVES:
        if path in old: current[path] = old[path]
        else: current.pop(path, None)
    # FA11 changes only acceptance orchestration and one evaluator assertion
    # in this manifest, not the actual isolated test cases or production code.
    # Compare against the exact preceding bytes, not a wildcard exclusion.
    from tools.fa11_scope_revision import previous_manifest
    current = previous_manifest(current) or current
    if old == current:
        return True
    if (old.get(RUNNER_PATH) != LEGACY_FA10_RUNNER_SHA or
            UNRELATED_PRESENTATION_HOST not in old or SCOPE_HELPER in old or
            current.get(RUNNER_PATH) != AUDITED_RUNNER_SHA):
        return False
    old = {k:v for k,v in old.items() if k not in (UNRELATED_PRESENTATION_HOST, RUNNER_PATH)}
    current = {k:v for k,v in current.items() if k not in (RUNNER_PATH, SCOPE_HELPER)}
    return old == current


def source_diagnostic(root, row):
    current=fingerprint(root)
    old=row.get('source_fingerprint')
    detail={'detail_reason':'SOURCE_FINGERPRINT_CHANGED' if old!=current else 'RECEIPT_POSTCONDITIONS_INVALID',
            'recorded_source_fingerprint':old,'current_source_fingerprint':current}
    detail['receipt_status']=row.get('status')
    if row.get('receipt_blocker'):
        detail['receipt_blocker']=row['receipt_blocker']
    prior=row.get('source_manifest')
    if isinstance(prior,dict):
        present=source_manifest(root)
        detail['changed_paths']=sorted(p for p in set(prior)|set(present) if prior.get(p)!=present.get(p))
    else:
        detail['source_comparison']='LEGACY_AGGREGATE_ONLY_NO_PATH_LEVEL_COMPARISON'
    return detail


def cases_valid(result, lane, platform):
    if not isinstance(result, dict) or result.get('targets') != list(SUITES[lane]) or result.get('returncode') != 0:
        return False
    cases = result.get('cases')
    if not isinstance(cases, list) or not cases:
        return False
    modules, names, identities = set(), set(), set()
    skipped = set()
    allowed_skips = ({WINDOWS_ONLY} if platform == 'posix' else POSIX_ONLY if platform == 'nt' else set()) if lane == 'maintenance' else set()
    required_platform_cases = (POSIX_ONLY if platform == 'posix' else {WINDOWS_ONLY} if platform == 'nt' else set()) if lane == 'maintenance' else set()
    for c in cases:
        if not isinstance(c, dict) or not isinstance(c.get('module'), str) or not isinstance(c.get('name'), str):
            return False
        module = next((p for p in c['module'].split('.') if p.startswith('test_')), '')
        name = c['name'].split('[')[0]
        ident = (module, c['name'])
        if ident in identities: return False
        identities.add(ident)
        if c.get('outcome') != 'passed':
            if not (module == 'test_slh_organization_signer' and c['name'] in allowed_skips and c.get('outcome') == 'skipped'):
                return False
            skipped.add(c['name'])
            continue
        if module == 'test_slh_organization_signer' and c['name'] in allowed_skips:
            return False
        modules.add(module); names.add(name)
    expected = {Path(t.split('::')[0]).stem for t in SUITES[lane]}
    return (modules == expected and WITNESSES[lane] <= names and
            skipped == allowed_skips and
            all(('test_slh_organization_signer', n) in identities and n in names for n in required_platform_cases) and
            all('::' not in t or (Path(t.split('::')[0]).stem, t.split('::')[1]) in identities for t in SUITES[lane]))


def valid_isolated(root, lane, row):
    return (isinstance(row, dict) and row.get('schema') == SCHEMA and row.get('lane') == lane and
            row.get('status') == 'PASS' and row.get('scope') == 'isolated-no-public-spending' and
            source_matches(root, row) and row.get('platform') == os.name and
            cases_valid(row.get('tests'), lane, os.name))


def run_isolated(lane):
    path = ROOT / BASE / (lane + '.json')
    try:
        if valid_isolated(ROOT, lane, read(path)):
            print('FA06_FA08', lane, 'REUSED', flush=True); return True
    except (OSError, ValueError): pass
    manifest = source_manifest(ROOT)
    before = manifest_fingerprint(manifest)
    row = {'schema':SCHEMA, 'lane':lane, 'scope':'isolated-no-public-spending',
           'platform':os.name, 'source_fingerprint':before, 'source_manifest':manifest, 'started_at':stamp(), 'status':'BLOCKED'}
    try:
        row['tests'] = run_tests(SUITES[lane])
        after = source_manifest(ROOT)
        row['source_fingerprint_after'] = manifest_fingerprint(after)
        row['changed_paths_during_run'] = sorted(p for p in set(manifest)|set(after) if manifest.get(p)!=after.get(p))
        if row['changed_paths_during_run']:
            row['receipt_blocker'] = 'SOURCE_CHANGED_DURING_RUN'
        elif not cases_valid(row['tests'], lane, os.name):
            row['receipt_blocker'] = 'TEST_CASE_POSTCONDITIONS_INVALID'
        else:
            row['status'] = 'PASS'
    except Exception as exc:
        row.update(exception_detail(exc))
    row['finished_at'] = stamp(); save(path, row)
    print('FA06_FA08', lane, row['status'], row.get('receipt_blocker',''), flush=True)
    return row['status'] == 'PASS'


def browser_verified():
    from tools import mcel_worker_live_functional_acceptance as live
    path = ROOT / 'runtime/reports/mcel-worker-live-functional/report.json'
    try:
        row = read(path)
        detail = read(path.parent/'live-requester-enforcement-evidence.json')
        return (row.get('schema') == live.SCHEMA and row.get('target') == live.DEFAULT_URL and
                row.get('source_fingerprint') == live.fingerprint() and
                row.get('gates',{}).get('requester-enforcement',{}).get('status') == 'PASS' and
                live.verify_evidence(detail, 'requester-enforcement', require_canonical=True)[0])
    except (OSError, ValueError, KeyError): return False


def _readiness_receipt(row, expected_fingerprint):
    if (not isinstance(row, dict) or row.get('schema') != SCHEMA or row.get('lane') != 'testnet-readiness' or
        row.get('status') != 'PASS' or row.get('scope') != 'separate-testnet-financial-controller' or
        row.get('source_fingerprint') != expected_fingerprint or row.get('network') != 'testnet' or
        row.get('chain_id') != '42424241' or row.get('cluster_id') != 'main-computer-testnet-hubs'):
        return False
    checks = row.get('checks', {})
    return isinstance(checks, dict) and all(checks.get(k) is True for k in ('fresh_signer','auto_ready','same_wallet_restart','same_msk_restart',
            'hub_balance_verified','employment_disabled','no_payment','revocation_verified','resident_untouched'))


def valid_readiness(root, row):
    return (isinstance(row,dict) and _readiness_receipt(row, row.get('source_fingerprint'))
            and source_matches(root,row))


def readiness_state(root, prior, current_fingerprint):
    # Source changes invalidate proof, not the historical cleanup result.
    # Only a completed prior run permits a fresh generation. A failed or
    # missing receipt with existing state must still be reconciled manually.
    initial = root / STATE
    if prior is None:
        return initial
    old = prior.get('source_fingerprint') if isinstance(prior, dict) else None
    if (not isinstance(old, str) or len(old) != 64 or
            any(c not in '0123456789abcdef' for c in old) or
            not _readiness_receipt(prior, old) or old == current_fingerprint):
        return None
    return initial.with_name(initial.name + '-' + current_fingerprint)


def run_readiness():
    """Exercise production financial controller on the canonical Testnet only.

    No ORG process launch, worker registration or payment. Keep protected state
    if an issuance/revocation is uncertain; require operator reconciliation.
    """
    from main_computer.hub_networks import load_hub_network_registry
    from main_computer.slh.storage import secure_machine_state_dir, slh_state_dir
    from main_computer.slh.marketplace_auto import AutomaticMarketplace, update_settings, read_settings, load_authorization
    from main_computer.slh.organization_wallet import OrganizationWallet, HubCreditReader
    from main_computer.slh.organization_signer import resolve_organization_signer, SIGNER_ENV
    from main_computer.slh.pinky_sweep import RESERVE_ENV
    from main_computer.slh.managed_gateway import SLHMarketplaceProxy
    from main_computer.hub_credit_indexer import wallet_account_id
    from tools.mcel_worker_employment_acceptance import identity, revoke, balance
    path = ROOT / BASE / 'testnet-readiness.json'
    prior = None
    if path.exists():
        try:
            prior = read(path)
            if valid_readiness(ROOT, prior):
                print('FA07 testnet-readiness REUSED', flush=True); return True
        except (OSError, ValueError):
            print('FA07 BLOCKED unreadable readiness receipt requires reconciliation', flush=True); return False
        if not isinstance(prior, dict):
            print('FA07 BLOCKED invalid readiness receipt requires reconciliation', flush=True); return False
    manifest = source_manifest(ROOT)
    source = manifest_fingerprint(manifest)
    state = readiness_state(ROOT, prior, source)
    if state is None or state.exists() or state.is_symlink() or state.resolve() == slh_state_dir().resolve():
        print('FA07 BLOCKED existing readiness state requires reconciliation', flush=True); return False
    if state.parent.resolve() != (ROOT/'runtime/state').resolve() or state.parent.is_symlink():
        raise RuntimeError('UNSAFE_TESTNET_STATE_PARENT')
    profile = load_hub_network_registry().networks['testnet']
    if str(profile.chain_id) != '42424241' or not profile.hub_url.startswith('https://'):
        raise RuntimeError('TESTNET_REGISTRY_MISMATCH')
    reader = HubCreditReader(profile.hub_url)
    hub = identity(reader, profile)
    if prior is not None:
        # Preserve the previous successful proof; never relabel it as current.
        archive = path.with_name('testnet-readiness-' + prior['source_fingerprint'] + '.json')
        if archive.exists():
            if read(archive) != prior:
                raise RuntimeError('READINESS_ARCHIVE_CONFLICT')
        else:
            save(archive, prior)
    state.mkdir(parents=True, exist_ok=False)
    secure_machine_state_dir(state)
    row = {'schema':SCHEMA,'lane':'testnet-readiness','scope':'separate-testnet-financial-controller',
           'source_fingerprint':source,'source_manifest':manifest,'state_dir':state.relative_to(ROOT).as_posix(),'network':'testnet','chain_id':'42424241',
           'cluster_id':hub['cluster_id'],'started_at':stamp(),'status':'BLOCKED','checks':{}}
    save(path,row)
    checks = row['checks']; wallet = None; key = None; address = None; secret = None
    # Do not import resident legacy signer or reserve configuration.
    with patch.dict(os.environ, {SIGNER_ENV:'', RESERVE_ENV:''}):
        try:
            update_settings(state, {'hub_url':profile.hub_url,'enabled':False}, 0)
            wallet = OrganizationWallet(state)
            checks['fresh_signer'] = load_authorization(state) is None and wallet.status()['state']=='UNBOUND'
            controller = AutomaticMarketplace(SLHMarketplaceProxy(None),state,wallet_service=wallet,
                                               financial_startup=True,provision_wallet=True)
            controller.reconcile()
            first = controller.status(); binding = first['organization_wallet']['binding'] or {}
            address, secret = resolve_organization_signer(wallet)
            auth = load_authorization(state); key = auth['multisession_key_id'] if auth else None
            checks['auto_ready'] = (first['financial_readiness'].get('state')=='READY' and
                first['financial_readiness'].get('network')=='testnet' and first['organization_wallet']['state']=='CURRENT' and
                binding.get('wallet_address')==address and binding.get('account_id')==wallet_account_id(address) and
                binding.get('chain_id')=='42424241' and binding.get('cluster_id')==hub['cluster_id'] and bool(key))
            if not checks['auto_ready']: raise RuntimeError('AUTO_READINESS_UNVERIFIED')
            quantities = balance(reader,address,key)
            observed = first['organization_wallet']['balance']
            checks['hub_balance_verified'] = all(int(observed[k]) == quantities[k] for k in quantities)
            checks['no_payment'] = all(v == 0 for v in quantities.values())
            controller.stop()
            other = AutomaticMarketplace(SLHMarketplaceProxy(None),state,wallet_service=OrganizationWallet(state),
                                          financial_startup=True,provision_wallet=True)
            other.reconcile(); second = other.status(); other.stop()
            checks['same_wallet_restart'] = (second['financial_readiness'].get('state')=='READY' and
                second['organization_wallet']['binding']['wallet_address']==address)
            checks['same_msk_restart'] = load_authorization(state)==auth
            checks['employment_disabled'] = not read_settings(state)['enabled'] and not controller.market.sessions and not other.market.sessions
            checks['resident_untouched'] = state.resolve() != slh_state_dir().resolve()
            row['wallet_address'] = address; row['balance_wei'] = quantities
        except Exception as exc:
            row['error_class'] = type(exc).__name__
        finally:
            # Recover saved authority even if readiness failed after issuance.
            try:
                saved = load_authorization(state)
                if saved and wallet:
                    address, secret = resolve_organization_signer(wallet)
                    saved_key = saved['multisession_key_id']
                    if key and key != saved_key:
                        revoke(reader,address,secret,key,hub)
                    revoke(reader,address,secret,saved_key,hub)
                    checks['revocation_verified'] = True
            except Exception as exc:
                row['cleanup_error_class'] = type(exc).__name__
    if fingerprint(ROOT) == row['source_fingerprint']:
        row['status'] = 'PASS'
        if not valid_readiness(ROOT,row): row['status']='BLOCKED'
    row['finished_at']=stamp(); save(path,row)
    print('FA07 testnet-readiness',row['status'],flush=True)
    return row['status']=='PASS'


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action',choices=('plan','run'),default='plan')
    p.add_argument('--suite',choices=('all','fa06','fa07','fa08'),default='all')
    p.add_argument('--authorize-testnet-org-signing',action='store_true')
    p.add_argument('--authorize-testnet-reserve-sweep',action='store_true')
    p.add_argument('--reserve-wallet',help='Optional assertion of the automatically discovered public Testnet Reserve address')
    p.add_argument('--authorize-resident-requester',action='store_true')
    p.add_argument('--authorize-resident-funding',action='store_true',help='Authorize up to 0.05 existing Mainnet Captain credits for the resident ORG; no Reserve withdrawal')
    p.add_argument('--authorize-resident-policy-change',action='store_true',help='Authorize temporary bounded resident requester policy and restoration')
    a = p.parse_args(argv)
    if a.action == 'plan':
        print('FA06_FA08 PLAN no changes; isolated requester/pinky/maintenance; optional Testnet readiness; separately authorized Testnet sweep and resident outbound lanes')
        return 0
    from tools.slh_seh_lab import live_economy
    ok = True
    if a.suite in ('all','fa06'):
        ok = run_isolated('requester') and ok
        if not browser_verified():
            print('FA06 requester browser evidence absent/stale; run existing requester-enforcement gate',flush=True); ok=False
        print('FA06 BLOCKED',BLOCKERS['requester-positive'],flush=True); ok=False
    if a.suite in ('all','fa07'):
        for lane in ('pinky','maintenance'): ok = run_isolated(lane) and ok
        if a.authorize_testnet_org_signing:
            try: ok=run_readiness() and ok
            except Exception as exc:
                print('FA07 readiness BLOCKED',type(exc).__name__,flush=True); ok=False
        else:
            print('FA07 readiness NOT_RUN explicit Testnet signing authorization required',flush=True); ok=False
        ok=live_economy.run('reserve-sweep',authorized=a.authorize_testnet_reserve_sweep,reserve=a.reserve_wallet) and ok
    if a.suite in ('all','fa08'):
        from tools.slh_seh_lab import resident_requester_live
        ok=resident_requester_live.run(authorized=a.authorize_resident_requester,funding_authorized=a.authorize_resident_funding,policy_change_authorized=a.authorize_resident_policy_change) and ok
    print('FA06_FA08', 'COMPLETE' if ok else 'INCOMPLETE',flush=True)
    return 0 if ok else 2


if __name__=='__main__':
    sys.exit(main())
