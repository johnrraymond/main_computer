"""Native requester boundary verification; no public mutations or browser.

The live positive witness is the original R03A receipt, independently
revalidated by R06/release_acceptance. This receipt proves only the current
isolated CLI, HTTP admission, market and accounting checks.
"""
from __future__ import annotations
import hashlib
from pathlib import Path
import sys
from tools import fa06_fa08_acceptance as campaign
from tools.fa04_seh_acceptance import run_tests, tests_valid

ROOT=campaign.ROOT
REPORT=campaign.BASE/'native-requester.json'
SCHEMA='mcel.fa11.native-requester.v1'
SCOPE='isolated-native-public-requester-no-public-mutations'
TARGETS=(
 'tests/test_captain_data_network_selection.py::test_data_shortcut_forwards_testnet_to_captain_o3',
 'tests/test_captain_data_network_selection.py::test_captain_testnet_profile_selects_hub_rpc_chain_and_manifest',
 'tests/test_stable_hub_temporal_captain_patch3.py::test_stable_request_payload_matches_hub_schema',
 'tests/test_stable_hub_temporal_captain_patch3.py::test_captain_stable_work_request',
 'tests/test_fa11_native_requester_boundary.py::test_captain_private_continuation_uses_owner_and_token',
 'tests/test_stable_hub_multisession_keys.py::test_stable_hub_rejects_wrong_chain_signed_msk_request',
 'tests/test_stable_hub_multisession_keys.py::test_stable_hub_validate_reports_stale_or_missing_msk_clearly',
 'tests/test_fa11_native_requester_boundary.py::test_native_requester_http_admission_reservation_and_replay',
 'tests/test_stable_hub_worker_market.py::test_market_directory_excludes_closed_over_budget_missing_capability_and_full_workers',
 'tests/test_stable_hub_fdb_atomic_accounting.py::test_cross_hub_reservations_never_overspend_available_balance',
 'tests/test_stable_hub_fdb_atomic_accounting.py::test_cross_hub_success_settlement_charges_one_reserved_request',
 'tests/test_stable_hub_fdb_atomic_accounting.py::test_cross_hub_worker_failure_releases_hold_without_earning',
 'tests/test_stable_hub_fdb_atomic_accounting.py::test_incomplete_charge_record_fails_closed_instead_of_debiting_again',
 'tests/test_stable_hub_fdb_atomic_accounting.py::test_same_request_cannot_be_charged_again_with_changed_session_or_worker',
)
EXTRA=('tools/fa11_native_requester.py','tools/worker_consolidated_acceptance.py','deploy/hub-topology/dev-topology.json','tests/test_stable_hub_hardening.py')

def manifest(root):
    files=campaign.source_manifest(root)
    for rel in set(EXTRA)|{x.split('::')[0] for x in TARGETS}:
        files[rel]=hashlib.sha256((root/rel).read_bytes()).hexdigest()
    return files

def guards_valid(result):
    if not tests_valid(result,TARGETS,{x.split('::')[1] for x in TARGETS}):
        return False
    expected=set()
    for target in TARGETS:
        module,name=target.split('::')
        names=[name+'[command0]',name+'[command1]'] if name=='test_data_shortcut_forwards_testnet_to_captain_o3' else [name]
        expected.update((Path(module).stem,n) for n in names)
    actual=[(c['module'].split('.')[-1],c['name']) for c in result['cases']]
    return len(actual)==len(expected) and set(actual)==expected

def valid_report(root,row):
    try:
        return (row.get('schema')==SCHEMA and row.get('scope')==SCOPE and row.get('status')=='PASS'
                and row.get('public_mutations') is False and row.get('source_manifest')==manifest(root)
                and row.get('source_fingerprint')==campaign.manifest_fingerprint(row['source_manifest'])==row.get('source_fingerprint_after')
                and guards_valid(row.get('tests')))
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return False

def run():
    path=ROOT/REPORT
    try:
        if valid_report(ROOT,campaign.read(path)):
            print('FA11 native-requester REUSED',flush=True); return True
    except (OSError,ValueError): pass
    row={'schema':SCHEMA,'scope':SCOPE,'status':'BLOCKED','public_mutations':False,'started_at':campaign.stamp()}
    try:
        before=manifest(ROOT)
        row['source_manifest']=before
        row['source_fingerprint']=campaign.manifest_fingerprint(before)
        row['tests']=run_tests(TARGETS)
        after=manifest(ROOT)
        row['source_fingerprint_after']=campaign.manifest_fingerprint(after)
        if before!=after: row['reason']='SOURCE_CHANGED_DURING_RUN'
        elif not guards_valid(row['tests']): row['reason']='GUARD_POSTCONDITIONS_INVALID'
        else: row['status']='PASS'
    except Exception as exc:
        row['reason']='GUARD_EXECUTION_FAILED'; row['error_class']=type(exc).__name__
    row['finished_at']=campaign.stamp(); campaign.save(path,row)
    print('FA11 native-requester',row['status'],row.get('reason',''),'report='+str(path),flush=True)
    return row['status']=='PASS'

if __name__=='__main__': sys.exit(0 if run() else 2)
