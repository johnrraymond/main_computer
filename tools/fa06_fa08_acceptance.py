"""Consolidated remaining functional acceptance; never certifies a release.

Isolated suites are resumable, source-bound and written under runtime/reports.
A public Testnet readiness probe requires an explicit signing authorization.
No live payments, resident setting changes or automatic retry of ambiguous
signatures are performed by this command. Unimplemented live lanes stay blocked.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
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
              'test_public_completion_does_not_assess_private_obligation'},
    'maintenance': {'test_create_once_and_reload_across_wallet_instances','test_key_loss_never_rotates_wallet_even_before_binding',
                    'test_legacy_key_migrates_and_no_longer_requires_env','test_recover_atomic_publication_before_db_commit',
                    'test_startup_without_admin_api_and_restart_reuse','test_renewal_before_or_after_expiration',
                    'test_revocation_is_not_renewed_and_existing_slots_drain','test_outage_does_not_issue_again_and_recovers',
                    'test_missing_or_changed_signer_blocks_without_new_wallet','test_resident_creates_wallet_and_msk_without_environment',
                    'test_existing_bound_legacy_wallet_is_imported_without_rotation','test_real_cross_hub_maintenance_and_renewal'},
}
# Only the platform-specific ACL assertion can be skipped on POSIX. The production
# Windows campaign must run it. Other skipped/xfailed cases never count.
WINDOWS_ONLY = 'test_generated_signer_windows_acl'
BLOCKERS = {
    'requester-positive': 'PUBLIC_TESTNET_REQUESTER_GUARD_EXECUTION_NOT_IMPLEMENTED',
    'reserve-sweep': 'LIVE_FUNDED_TESTNET_ORG_AND_QUALIFYING_OBLIGATION_REQUIRED',
    'resident-requester': 'LIVE_RESIDENT_OUTBOUND_AND_REMOTE_REQUESTER_SCOPE_NOT_IMPLEMENTED_IN_CAMPAIGN',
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


def fingerprint(root):
    # Conservative dependency closure: source changes invalidate these receipts,
    # but changing this runner does not invalidate unrelated FA05 evidence.
    paths = set((root/'main_computer').rglob('*.py'))
    paths.update((root/'tools/slh_seh_lab').glob('*.py'))
    paths.update((root/'tests').glob('test_slh*.py'))
    paths.update(root/p for p in ('tools/fa06_fa08_acceptance.py', 'tools/fa04_seh_acceptance.py',
                                  'tools/mcel_worker_employment_acceptance.py',
                                  'tests/test_requester_spend_enforcement.py', 'tests/test_fa06_fa08_acceptance.py'))
    h = hashlib.sha256()
    for path in sorted(paths):
        h.update(path.relative_to(root).as_posix().encode() + b'\0')
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def cases_valid(result, lane, platform):
    if not isinstance(result, dict) or result.get('targets') != list(SUITES[lane]) or result.get('returncode') != 0:
        return False
    cases = result.get('cases')
    if not isinstance(cases, list) or not cases:
        return False
    modules, names, identities = set(), set(), set()
    for c in cases:
        if not isinstance(c, dict) or not isinstance(c.get('module'), str) or not isinstance(c.get('name'), str):
            return False
        module = next((p for p in c['module'].split('.') if p.startswith('test_')), '')
        name = c['name'].split('[')[0]
        ident = (module, c['name'])
        if ident in identities: return False
        identities.add(ident)
        if c.get('outcome') != 'passed':
            if not (lane == 'maintenance' and platform == 'posix' and name == WINDOWS_ONLY and c.get('outcome') == 'skipped'):
                return False
            continue
        modules.add(module); names.add(name)
    expected = {Path(t.split('::')[0]).stem for t in SUITES[lane]}
    return (modules == expected and WITNESSES[lane] <= names and
            (lane != 'maintenance' or platform != 'nt' or WINDOWS_ONLY in names) and
            all('::' not in t or (Path(t.split('::')[0]).stem, t.split('::')[1]) in identities for t in SUITES[lane]))


def valid_isolated(root, lane, row):
    return (isinstance(row, dict) and row.get('schema') == SCHEMA and row.get('lane') == lane and
            row.get('status') == 'PASS' and row.get('scope') == 'isolated-no-public-spending' and
            row.get('source_fingerprint') == fingerprint(root) and row.get('platform') == os.name and
            cases_valid(row.get('tests'), lane, os.name))


def run_isolated(lane):
    path = ROOT / BASE / (lane + '.json')
    try:
        if valid_isolated(ROOT, lane, read(path)):
            print('FA06_FA08', lane, 'REUSED', flush=True); return True
    except (OSError, ValueError): pass
    before = fingerprint(ROOT)
    row = {'schema':SCHEMA, 'lane':lane, 'scope':'isolated-no-public-spending',
           'platform':os.name, 'source_fingerprint':before, 'started_at':stamp(), 'status':'BLOCKED'}
    try:
        row['tests'] = run_tests(SUITES[lane])
        if fingerprint(ROOT) == before and cases_valid(row['tests'], lane, os.name):
            row['status'] = 'PASS'
    except Exception as exc:
        row['error_class'] = type(exc).__name__
    row['finished_at'] = stamp(); save(path, row)
    print('FA06_FA08', lane, row['status'], flush=True)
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


def valid_readiness(root, row):
    if (not isinstance(row, dict) or row.get('schema') != SCHEMA or row.get('lane') != 'testnet-readiness' or
        row.get('status') != 'PASS' or row.get('scope') != 'separate-testnet-financial-controller' or
        row.get('source_fingerprint') != fingerprint(root) or row.get('network') != 'testnet' or
        row.get('chain_id') != '42424241' or row.get('cluster_id') != 'main-computer-testnet-hubs'):
        return False
    checks = row.get('checks', {})
    return all(checks.get(k) is True for k in ('fresh_signer','auto_ready','same_wallet_restart','same_msk_restart',
            'hub_balance_verified','employment_disabled','no_payment','revocation_verified','resident_untouched'))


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
    try:
        if valid_readiness(ROOT, read(path)):
            print('FA07 testnet-readiness REUSED', flush=True); return True
    except (OSError, ValueError): pass
    # Fixed, dedicated state path prevents automatic repeat after an ambiguous
    # live operation. Never touch an existing wallet or resident state.
    state = ROOT / STATE
    if state.exists() or state.is_symlink() or state.resolve() == slh_state_dir().resolve():
        print('FA07 BLOCKED existing readiness state requires reconciliation', flush=True); return False
    if state.parent.resolve() != (ROOT/'runtime/state').resolve() or state.parent.is_symlink():
        raise RuntimeError('UNSAFE_TESTNET_STATE_PARENT')
    profile = load_hub_network_registry().networks['testnet']
    if str(profile.chain_id) != '42424241' or not profile.hub_url.startswith('https://'):
        raise RuntimeError('TESTNET_REGISTRY_MISMATCH')
    reader = HubCreditReader(profile.hub_url)
    hub = identity(reader, profile)
    state.mkdir(parents=True, exist_ok=False)
    secure_machine_state_dir(state)
    row = {'schema':SCHEMA,'lane':'testnet-readiness','scope':'separate-testnet-financial-controller',
           'source_fingerprint':fingerprint(ROOT),'network':'testnet','chain_id':'42424241',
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
    a = p.parse_args(argv)
    if a.action == 'plan':
        print('FA06_FA08 PLAN no changes; isolated requester/pinky/maintenance; optional separate Testnet readiness; remaining live lanes fail closed')
        return 0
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
        print('FA07 BLOCKED',BLOCKERS['reserve-sweep'],flush=True); ok=False
    if a.suite in ('all','fa08'):
        print('FA08 BLOCKED',BLOCKERS['resident-requester'],flush=True); ok=False
    print('FA06_FA08', 'COMPLETE' if ok else 'INCOMPLETE',flush=True)
    return 0 if ok else 2


if __name__=='__main__':
    sys.exit(main())
