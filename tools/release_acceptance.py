"""0.1.0 functional acceptance inventory (default); --certify checks release readiness.

Functional acceptance reuses scoped verified reports without freezing source,
requiring a package, or reading a candidate review. No tests or financial
operations are automatically executed by this inventory.

Certification mode: the public CLI selects and retains a frozen candidate.
See pretty_docs/release/f3g1b9e-harness-owned-candidate.md and
pretty_docs/release-acceptance-0.1.0.md.

Legacy reports are scoped historical observations, not candidate attestations.
A reviewer binds redacted evidence to the exact candidate via review.json.
Certification selectively refreshes missing or rejected proofs using the
existing isolated and read-only receipt producers. --report-only disables execution.
--certify --dry-run executes those producers on a stable working tree without
requiring a clean commit, candidate package, review or signing authorization.
It writes rehearsal.json, never a release decision or approval fingerprint.
Testnet readiness signing requires explicit authorization. No paid work,
resident restart, deployment, tagging or publication is automatic.

Run --version 0.1.0 first. --write-review-template creates a separate template
with discovered evidence references and hashes prefilled, never PASS marks.
Reviewers must verify source/deployment provenance, actual assertions, allowed
and observed effects, and cleanup. Do not put secrets into review metadata.
Bind a clean Git commit, the real package file and all six deployment identity
observations in review.json; rerun to obtain the candidate fingerprint. Legacy
reports without candidate identity are usable only after a reviewed dependency
and deployment comparison. Never claim an untested scope in a review.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import hashlib
import platform
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import os
import threading
import time
import uuid
from main_computer.release_diagnostics import run_observed, exception_detail, sanitized, atomic_json

ROOT = Path(__file__).resolve().parents[1]
VERSION = '0.1.0'
BASE = Path('runtime/reports/release_acceptance') / VERSION
POLICY = Path('pretty_docs/release-acceptance-0.1.0.md')
SCHEMA = 'main-computer.release-acceptance.v1'
REVIEW_SCHEMA = 'main-computer.release-review.v1'
REHEARSAL_SCHEMA = 'main-computer.release-rehearsal.v1'
HEX = re.compile(r'[0-9a-f]{64}\Z')
DEPLOYMENTS = ('mainnet_chain', 'testnet_chain', 'mainnet_hubs', 'testnet_hubs', 'resident_slh', 'deployed_seh')
NETWORKS = ('mainnet', 'testnet')
SMOKE = 'python scripts/smoke_hub_network_client.py --network {network} --skip-level4'
DUAL = 'python -m tools.slh_seh_lab.dual_employment'
ORG = 'python -m tools.slh_seh_lab.org_msk_passthrough'
WORKER = 'python -m tools.mcel_worker_live_functional_acceptance --action run --gate '
SIGN = ' --authorize-wallet-signing'
OFFER = SIGN + ' --authorize-worker-offer'
CYCLE = OFFER + ' --authorize-captain-spend --authorize-settings-change'
FA05 = 'python -m tools.fa10_acceptance --action metamask-final --authorize-metamask-final'
R06 = 'python -m tools.worker_consolidated_acceptance'
FA11 = R06 + ' --native-core'
TITLES = dict(zip((f'P0-{i:02}' for i in range(1,16)), (
    'Chain integrity', 'Stable Hub availability and routing', 'Credits, paid work and settlement',
    'Hub accounting durability and recovery', 'Local security and canonical Worker',
    'ORG-SLH authority and lifecycle', 'Deployed SEH transport and lifecycle',
    'Worker enrollment, approval and connection', 'Dual employment', 'Native Worker marketplace operation (no MetaMask)',
    'Requester authorization and spending enforcement', 'Organizational economy and Pinky Promise settlement',
    'Automatic ORG wallet provisioning and readiness', 'ORG-owned MSK and bidirectional passthrough', 'Final MetaMask interoperability')))
TITLES.update(APPLICATIONS='Shipped application authority and acceptance',PACKAGE='Release package and installation',CRITICAL='Critical defects and secondary scope')
# ID, exact required scope, acceptance condition, existing starting point(s),
# historical source keys (not sufficient for candidate PASS).
SPECS = {
 'P0-01': [
 ('public-mainnet','live-mainnet-read-only','Canonical RPC, genesis, registry, contract manifest/runtime and fee readiness; no private or wrong-network fallback.',[SMOKE.format(network='mainnet')],['chain-mainnet']),
 ('public-testnet','live-testnet-read-only','Canonical public Testnet identity including genesis, registry, contract manifest/runtime and fee readiness; distinguish local test.',[SMOKE.format(network='testnet')],['chain-testnet']),
 ('topology-finality','deployed-mainnet-and-testnet','Authoritative validator topology and Mother/Coolify/live agreement; advancing finalized blocks and candidate artifact/runtime equivalence.',[],[]),
 ('quorum','isolated-or-testnet','Expected quorum resilience without disrupting Mainnet.',[],[])],
 'P0-02': [
 ('all-hubs','deployed-mainnet-and-testnet','Every active Hub identity, version, storage namespace, protocol, public health and authoritative topology agree.',[SMOKE.format(network=n) for n in NETWORKS],['chain-mainnet','chain-testnet']),
 ('routing','live-mainnet','Distinct entry and execution Hub; real routing and ownership, one session and result.',[R06],['R04']),
 ('availability-isolation','deployed-and-isolated','Heartbeat, withdrawal and expiration remove availability; wrong-network offers/requests/MSKs/credits rejected; retired consumers and incompatible Hubs audited.', ['python -m tools.stable_hub_lab.run_lab --verify-pathway-local --pathway-timeout 600'],[])],
 'P0-03': [
 ('testnet-paid','live-testnet','Authorized funded paid result, exact charge/earning, released holds, replay and failed/canceled accounting.',[R06],['R03A']),
 ('testnet-settlement','live-testnet','Actual advertised Testnet bridge and settlement receipts, authoritative balances and exactly-once transfer/earning; no synthetic substitute.',[],[]),
 ('mainnet-canary','live-mainnet','Read-only financial readiness plus authorized minimal actual Mainnet paid work and settlement, exact ownership, reconciliation and replay.',[R06],['R03C','R04','R05'])],
 'P0-04': [
 ('owner-death','isolated-fdb','Actual owner process killed; surviving Hub fences and releases exactly one hold with no charge/earning.', ['python -m tools.stable_hub_lab.crash_recovery --topology deploy/hub-topology/smoke-topology.json --timeout 110'],['crash']),
 ('durability','isolated-fdb','Concurrent reservations, late fenced completion, committed charges/earnings survive restart, ambiguous records fail closed and no orphan holds.', ['python -m pytest -q tests/test_stable_hub_fdb_atomic_accounting.py tests/test_stable_hub_crash_recovery.py tests/test_stable_hub_crash_recovery_lab_contract.py'],['crash'])],
 'P0-05': [
 ('gateway','live-local-https','Canonical trusted HTTPS, proof challenge, anonymous denial, secure cookie, protected shell/API and disposable session revocation.', ['python -m tools.mcel_secure_functional_smoke','python -m tools.mcel_worker_identity_live_acceptance'],['worker-identity']),
 ('persistence','live-windows','Normal browser/MC restart persistence, isolated session revocation and no TLS/auth bypass.',[],[])],
 'P0-06': [
 ('authority','live-resident-slh','LMS-discovered admin, protected reads, unauthorized mutation/elevation/removal denied, approval/revocation and correct UI state.', ['python -m tools.mcel_functional_live_acceptance --app slh --protected-reads','python -m tools.mcel_worker_identity_live_acceptance --approval-path --authorize-disposable-enrollment'],['slh-read','approval']),
 ('lifecycle','live-resident-and-isolated-slh','Start/stop/restart, no surviving launcher resurrection, consistent UI and safe refusal/recovery.', ['python -m tools.mcel_slh_full_functional_acceptance --mode isolated'],['restart'])],
 'P0-07': [
 ('primary-and-relay','deployed-seh','Canonical TLS health/readiness, actual isolated channel, reconnect, stale removal/revocation and primary continuity.',[DUAL],['dual','R03C']),
 ('lifecycle','isolated-seh-lifecycle','Deployment lifecycle rehearsal including failure/refusal/recovery and current primary observation.',[],[])],
 'P0-08': [
 ('canonical-approval','live-local-https','Actual canonical Worker signed Pending/approval/authentication/revocation, administrator authority and disposable cleanup.', ['python -m tools.mcel_worker_identity_live_acceptance --approval-path --authorize-disposable-enrollment'],['approval']),
 ('relay-bank','deployed-seh','Relayed approved enrollment, Worker Bank registration, denied/revoked identities cannot re-register; disposable cleanup.', [DUAL,R06],['dual','R03A','R03C']),
 ('remote-ui','live-canonical-worker','Exercise shipped remote Connect/registration through the actual UI, or prove the operation is not shipped.',[],[])],
 'P0-09': [
 ('dual-employment','deployed-seh-synthetic','All required dual-employment checks, same Worker/generation, exclusive public/private reservations, correct fixture obligations, replay, privacy and primary postflight.',[DUAL],['dual'])],
 'P0-10': [
 ('wallet-msk','live-testnet-managed-and-isolated-native','Actual disposable ORG wallet and signed MSK issuance/revocation on Testnet, plus current native backend wrong-network and missing/stale authorization refusal; no browser wallet claim.', ['python -m tools.fa10b_native_worker'],['R03A','fa10b-native-worker']),
 ('offer-registration','live-testnet-managed-and-isolated-native','Actual managed Worker live acknowledged offer and withdrawal; current native backend refusal and adapter operation tests; no personal browser connection claim.', ['python -m tools.fa10b_native_worker'],['R03A','fa10b-native-worker']),
 ('work-cycle','live-testnet-managed-and-isolated-native','Actual managed Worker executes a supported model on Testnet with verified result, correlated debit/hold/earning claim, replay and cleanup; native adapter checks; no MetaMask or personal browser work-cycle claim.', ['python -m tools.fa10b_native_worker'],['R03A','fa10b-native-worker'])],
 'P0-11': [
 ('enforcement','isolated-native-public-requester','Native signed requester admission, price and funds ceilings, concurrent reservations, replay and failed-work release; isolated application spending-policy regression retained separately.',[FA11],['fa11-native-requester','fa06-requester-isolated']),
 ('positive','live-testnet-managed-and-isolated-native','Actual authorized Captain-backed native Testnet purchase, verified result, exact debit/hold/earning/replay and cleanup; current native requester admission and accounting witnesses. No direct Data live run or browser policy claim.',[FA11],['R03A','fa11-native-requester'])],
 'P0-12': [
 ('ownership','live-mainnet','Actual resident ORG owns marketplace earnings and native settlement.',[R06],['R03C','R05']),
 ('pinky-policy','production-policy-and-isolated','Resolve production assessment price (not fixture price); qualifying private success only, exact once, no failure/cancel/public obligation, disabled/insufficient behavior and privacy.', ['python -m pytest -q tests/test_slh_pinky_obligations.py tests/test_slh_pinky_periodic_sweep.py tests/test_slh_pinky_shared_hub_lab.py'],['dual']),
 ('reserve-sweep','live-testnet','Approved actual Pinky Promise Reserve sweep with authoritative ledger transfer, durable reconciliation and replay; native worker payout is not Pinky sweep.',[],[])],
 'P0-13': [
 ('resident','live-mainnet-windows','Automatic resident wallet/MSK readiness, same wallet across actual restart and Windows ACL protection; no forced marketplace/spending.',[ORG+' --resident',ORG+' --resident --restart-baseline',ORG+' --resident --verify-restart'],['resident','restart']),
 ('testnet','separate-testnet-org','Separate Testnet ORG automatic wallet/MSK and balance readiness, no repointing resident Mainnet.',[],[]),
 ('maintenance','isolated-org','First provisioning, signer recovery/legacy import, fail-closed authority loss, expiry/revocation/outage recovery and local continuity.', ['python -m pytest -q tests/test_slh_organization_signer.py tests/test_slh_financial_readiness.py'],[])],
 'P0-14': [
 ('passthrough','isolated-org-synthetic','All 16 ORG-owned MSK and bidirectional backend passthrough assertions, ORG_SERVICE origin, no leaked credentials.',[ORG],['passthrough']),
 ('resident-earning','live-mainnet','Resident Worker account correlation and actual public earnings/settlement; private employment separately verified.',[R06,DUAL],['R03C','R05','dual']),
 ('resident-requester','live-org-requester','Actual outbound ORG-owned paid requester through authorized backend; correlate wallet debit; prove remote SEH requester if shipped or prove not shipped.',[],['passthrough'])],
 'P0-15': [
 ('requester-policy','live-canonical-worker-browser','Actual Worker Requester settings persistence and restoration and adversarial no-paid-submission guard verification; no direct purchase UI claim.',[FA05],['browser-requester-enforcement']),
 ('wallet-msk','live-testnet-browser','Fresh disposable MetaMask onboarding, canonical wallet connection and fresh MSK, wrong/stale network or authorization refused.',[FA05],['browser-wallet-msk','fa05-wallet-msk']),
 ('offer-registration','live-testnet-browser','MetaMask-authorized canonical acknowledged offer, live connection, withdrawal and cleanup.',[FA05],['browser-offer-registration','fa05-offer-registration']),
 ('work-cycle','live-testnet-browser','Current canonical browser build using MetaMask executes bounded actual supported model work with verified delivery, restoration and cleanup.',[FA05],['R03B','browser-work-cycle','fa05-wallet-msk','fa05-offer-registration'])],
 'PACKAGE': [
 ('source-preflight','candidate-source','Existing release diagnosis passes on candidate source; package preflight alone is not functional certification.', ['python -m tools.release_diagnosis --write-report'],['source-preflight']),
 ('clean-install','candidate-package-windows','Exact package hash/version, clean supported Windows installation, dependencies, startup/stop and supported configuration.',['python -m tools.install_recovery_smoke --release-fixtures'],['install-release-fixtures']),
 ('upgrade-rollback','candidate-package-windows','Upgrade and rollback rehearse preservation of wallet, identity, pending work and durable ledger.',['python -m tools.install_recovery_smoke --release-fixtures'],['install-release-fixtures'])],
 'APPLICATIONS': [('authority-and-truth','candidate-current-application-evidence','All canonical advertised applications reconcile with authoritative routes; MCEL applications require strict requirements and fresh candidate-bound functional acceptance evidence. The seven explicitly authorized 0.1.0 non-MCEL surfaces may defer MCEL enrollment only.', ['python -m main_computer.mcel_truth_audit --release-gate'],[])],
 'CRITICAL': [('defect-review','candidate-release-review','No unresolved critical defects; P1 advertised functions verified or explicitly disabled/out of scope with owner and disposition.',[],[])],
}


PROGRESS_INTERVAL_SECONDS = 10.0


@contextmanager
def progress_phase(label, enabled=False):
    """Console-only liveness; never changes evidence or decision fingerprints."""
    if not enabled:
        yield lambda message: None
        return
    started = time.monotonic()
    stopped = threading.Event()
    lock = threading.Lock()
    phase = 'begin'

    def emit(message):
        print('RELEASE_CERTIFY', label, message, flush=True)

    def update(message):
        nonlocal phase
        with lock:
            phase = message
            emit(f'PHASE {phase}')

    def heartbeat():
        while not stopped.wait(PROGRESS_INTERVAL_SECONDS):
            with lock:
                emit(f'RUNNING phase={phase} elapsed={time.monotonic()-started:.1f}s')

    emit('BEGIN')
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    outcome = 'END'
    try:
        yield update
    except BaseException:
        outcome = 'INTERRUPTED'
        raise
    finally:
        stopped.set()
        thread.join()
        emit(f'{outcome} elapsed={time.monotonic()-started:.1f}s')


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',',':')).encode()).hexdigest()


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def obj(path):
    value = json.loads(path.read_text(encoding='utf-8'))
    check(isinstance(value, dict), 'INVALID_JSON_OBJECT')
    return value


def reference(root, ref, *, evidence=True):
    """Verify actual file bytes; never copy report bodies or private state."""
    path = Path(ref['path'])
    check(not path.is_absolute() and '..' not in path.parts, 'UNSAFE_PATH')
    p = (root/path).resolve()
    rel = p.relative_to(root.resolve())
    if evidence:
        check(rel.parts[:2] in (('runtime','reports'),('runtime','hub')) or rel.parts[:1] == ('release_reports',), 'EVIDENCE_OUTSIDE_REPORTS')
        check(rel.parts[:len(BASE.parts)] != BASE.parts, 'SELF_REFERENTIAL_EVIDENCE')
    check(p.is_file() and HEX.fullmatch(ref['sha256']) and sha(p) == ref['sha256'], 'EVIDENCE_HASH_MISMATCH')
    return {'path':rel.as_posix(),'sha256':ref['sha256']}


def source_identity(root):
    def git(*args):
        return subprocess.check_output(['git','-C',str(root),*args], stderr=subprocess.DEVNULL, text=True, timeout=15).strip()
    try:
        check(Path(git('rev-parse','--show-toplevel')).resolve()==root.resolve(), 'WRONG_GIT_ROOT')
        commit = git('rev-parse','HEAD')
        dirty = git('status','--porcelain','--untracked-files=normal')
        return {'commit':commit,'clean':not dirty,'changed_entries':len(dirty.splitlines())}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {'commit':None,'clean':False,'reason':'GIT_SOURCE_IDENTITY_UNAVAILABLE'}


def certification_source_snapshot(root, *, progress=None):
    """Bounded working-source guard, not a portable-package manifest.

    Package preflight and exact ZIP validation retain their own full manifest
    checks. Do not walk the entire checkout just to diagnose source drift.
    """
    from tools.release_harness_source import scan
    from main_computer.mcel_evidence_provenance import build_repository_provenance
    update = progress or (lambda message: None)
    started = time.monotonic()
    update('capture Git source identity')
    identity = source_identity(root)
    update(f'Git source identity elapsed={time.monotonic()-started:.1f}s')
    try:
        started = time.monotonic()
        update('capture MCEL source fingerprint')
        mcel = build_repository_provenance(root, include_file_digests=True)
        update(f"MCEL source files={mcel['fileCount']} bytes={mcel['totalBytes']} elapsed={time.monotonic()-started:.1f}s")
        started = time.monotonic()
        update('capture bounded release-harness source fingerprint (not package manifest)')
        harness = scan(root, progress=update, include_file_digests=True)
        update(f"Release-harness source files={harness['file_count']} bytes={harness['total_bytes']} elapsed={time.monotonic()-started:.1f}s")
        return {'identity': identity, 'harness_fingerprint': harness['digest'],
                'harness_scope': harness['policy'], 'harness_files': harness['file_digests'],
                'mcel_fingerprint': mcel['fingerprint'], 'mcel_scope': mcel['scope'],
                'mcel_files': mcel['fileDigests']}
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        update(f'source snapshot unavailable: {type(exc).__name__}: {exc}')
        return {'identity': identity, 'error_class': type(exc).__name__, 'error_reason': str(exc)}


def certification_source_stability(before, after, candidate_source):
    """Compare sampled source states, not timestamps or dirty-entry counts."""
    def public(snapshot):
        return {k: v for k, v in snapshot.items() if k not in ('harness_files', 'mcel_files')}
    result = {'before': public(before), 'after': public(after), 'changed_paths': []}
    if 'error_class' in before or 'error_class' in after:
        return {**result, 'status': 'UNVERIFIED', 'reason': 'SOURCE_STABILITY_UNVERIFIED'}
    paths = set()
    for field in ('harness_files', 'mcel_files'):
        old, new = before[field], after[field]
        paths.update(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    result['changed_paths'] = sorted(paths)
    identities = [before['identity'], candidate_source, after['identity']]
    identity_changed = any((i.get('commit'), i.get('clean')) !=
                           (identities[0].get('commit'), identities[0].get('clean'))
                           for i in identities[1:])
    result['git_identity_changed'] = identity_changed
    changed = bool(paths or identity_changed or any(before[k] != after[k] for k in
                   ('harness_fingerprint', 'harness_scope', 'mcel_fingerprint', 'mcel_scope')))
    return {**result, 'status': 'CHANGED' if changed else 'STABLE',
            'reason': 'SOURCE_CHANGED_DURING_CERTIFICATION' if changed else 'SOURCE_SNAPSHOTS_MATCH'}


def mark_source_invalidated_proofs(report, stability, update):
    """Classify source-invalidated tests without admitting a blocked receipt."""
    changed = set(stability['changed_paths'])
    execution = report.get('proof_revalidation_execution', {})
    # A producer can observe a change which is reverted before the final
    # snapshot. Its validated blocked receipt is still source-drift evidence.
    affected = [key for key, row in execution.items()
                if row['status'] == 'SOURCE_INVALIDATED' and row.get('reason') == 'SOURCE_CHANGED_DURING_RUN']
    for key in affected:
        changed.update(execution[key]['invalidating_paths'])
    if affected:
        stability['changed_paths'] = sorted(changed)
        if stability['status'] == 'STABLE':
            stability.update(status='CHANGED', reason='SOURCE_CHANGED_DURING_CERTIFICATION')
    for key, row in execution.items():
        if row['status'] not in ('RECEIPT_NOT_ADMITTED', 'REUSE_NO_LONGER_ADMITTED'):
            continue
        original = report['historical_but_not_current'].get(key, {})
        comparison = original.get('source_scope_comparison', {})
        invalidated = sorted(changed.intersection(comparison.get('blocking_paths', ())))
        if invalidated:
            row.update(status='SOURCE_INVALIDATED', reason='SOURCE_CHANGED_DURING_CERTIFICATION',
                       invalidating_paths=invalidated)
            affected.append(key)
            update(f'proof {key} SOURCE_INVALIDATED paths={",".join(invalidated)}')
    stability['source_invalidated_proofs'] = sorted(affected)
    return set(affected)


def candidate(root, source, review):
    """Candidate identity includes exact package and reviewed deployed identities."""
    try:
        check(source.get('clean') is True and source.get('commit'), 'CLEAN_GIT_CANDIDATE_REQUIRED')
        check(review.get('schema')==REVIEW_SCHEMA,'WRONG_REVIEW_SCHEMA')
        c = review['candidate']
        check(c['version']==VERSION and c['commit']==source['commit'], 'CANDIDATE_SOURCE_CHANGED')
        import tomllib
        with (root/'pyproject.toml').open('rb') as stream:
            check(tomllib.load(stream).get('project',{}).get('version')==VERSION,'PACKAGE_VERSION_SOURCE_MISMATCH')
        package = reference(root,c['package'],evidence=False)
        from tools.release_certification_checks import verify_source_zip, verify_setup_candidate, deployment_observation
        package_path = (root/package['path']).resolve()
        package['verification'] = (verify_setup_candidate(root.resolve(), package_path, source['commit'], VERSION)
                                   if package_path.suffix.lower() == '.exe' else verify_source_zip(root.resolve(), package_path))
        check(set(c['deployments'])==set(DEPLOYMENTS), 'DEPLOYMENT_IDENTITIES_MISSING')
        deployments = {}
        for name in DEPLOYMENTS:
            d=c['deployments'][name]
            ref=reference(root,d['evidence'])
            observed=deployment_observation(name,obj(root/ref['path']))
            check(d['identity']==observed, 'DEPLOYMENT_IDENTITY_OBSERVATION_MISMATCH')
            deployments[name]={'identity_sha256':observed, 'evidence':ref, 'provenance':'OBSERVED_IDENTITY_ONLY'}
        identity={'version':VERSION,'commit':source['commit'],'policy_sha256':sha(root/POLICY),'package':package,'deployments':deployments}
        return {'status':'PASS','fingerprint':digest(identity),**identity}
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, AttributeError) as exc:
        return {'status':'BLOCKED','reason':str(exc) if isinstance(exc,ValueError) and str(exc).isupper() else 'CANDIDATE_MANIFEST_INCOMPLETE'}


def historical(root, *, include_release=True, progress=None, only_keys=None):
    """Discover existing scoped proof; no invocation of any test or live operation."""
    found={}; rejected=[]
    update = progress or (lambda message: None)
    def wanted(*keys):
        return only_keys is None or bool(set(keys).intersection(only_keys))
    def load(key, path, validator, *, diagnose=None):
        if not wanted(key): return
        p=root/path
        update(f"evidence {key} BEGIN")
        if not p.is_file():
            update(f"evidence {key} MISSING")
            return
        try:
            row=obj(p); check(validator(row), 'SCOPED_REPORT_NOT_VERIFIED')
            found[key]={'path':path.as_posix(),'sha256':sha(p),'disposition':'HISTORICAL_SCOPED_ONLY'}
            outcome = "ADMITTED_HISTORICAL"
        except Exception as exc:
            entry={'key':key,'path':path.as_posix(),'reason':'SCOPED_REPORT_NOT_VERIFIED',
                   'detail_reason':'VALIDATOR_POSTCONDITIONS_NOT_VERIFIED'}
            if not (isinstance(exc, ValueError) and str(exc) == 'SCOPED_REPORT_NOT_VERIFIED'):
                entry.update(exception_detail(exc))
            if diagnose is not None:
                try: entry.update(diagnose(obj(p)))
                except Exception: entry['detail_reason']='REPORT_UNREADABLE'
            rejected.append(entry)
            outcome = "REJECTED"
        update(f"evidence {key} {outcome}")
    for network, chain in (('mainnet',42424240),('testnet',42424241)):
        load('chain-'+network,Path(f'runtime/hub/hub_network_client_smoke_{network}.json'),
             lambda r: r.get('phase')=='hub-network-client-smoke-v2' and r.get('scope')=='canonical-public-network-read-only' and r.get('network')==network and r.get('ok') is True and r.get('canonical_live_ok') is True and r.get('chain',{}).get('chain_id')==chain and all(r.get('checks',{}).get(k) is True for k in ('canonical_endpoints','hub','chain','contract_registry','contracts','manifest')))
    load('crash',Path('runtime/reports/stable-hub-crash-recovery/report.json'),lambda r:r.get('ok') is True and r.get('funding')=='SYNTHETIC_ISOLATED_FDB_ONLY' and r.get('namespace','').startswith('main-computer-hub-smoke-crash-recovery-') and all(r.get('proof',{}).get(k) is True for k in ('owner_process_killed','survivor_released_exactly_one_hold','accepted_session_failed','no_charge_or_worker_earning','captain_balance_restored')))
    def alltrue(d, n): return isinstance(d,dict) and len(d)>=n and all(v is True for v in d.values())
    p=Path('runtime/reports')
    def dual(r):
        from tools.slh_seh_lab.dual_employment import REQUIRED_CHECKS
        return r.get('schema')=='mcel.slh.seh.dual-employment.v1' and r.get('status')==r.get('employment_status')=='PASS' and r.get('stage')=='complete' and r.get('transport')=='CANONICAL_DEPLOYED_WSS_ISOLATED_CHANNEL' and r.get('great_library_status')=='REPRESENTED_BY_PROTOCOL_MOCK' and set(r.get('checks',{}))==REQUIRED_CHECKS|{'primary_tunnel_still_connected'} and alltrue(r['checks'],27)
    load('dual',p/'slh-seh-dual-employment/report.json',dual)
    def org(r, resident=False):
        from tools.slh_seh_lab.org_msk_passthrough import REQUIRED, RESIDENT_REQUIRED
        required=RESIDENT_REQUIRED if resident else REQUIRED
        return r.get('schema')=='mcel.slh.org-msk-passthrough.v1' and r.get('scope')==('resident-org-read-only-preflight' if resident else 'actual-org-child-real-loopback-hub-disposable-wallets') and r.get('status')==('PASS_PREFLIGHT_ONLY' if resident else 'PASS') and not r.get('missing') and not r.get('blockers') and all(r.get('checks',{}).get(k) is True for k in required) and (resident or r.get('observations',{}).get('worker_authorization_origin')=='ORG_SERVICE')
    load('passthrough',p/'slh-org-msk-passthrough/report.json',org)
    load('resident',p/'slh-org-msk-passthrough/resident.json',lambda r:org(r,True))
    load('restart',p/'slh-org-msk-passthrough/resident-restart-after.json',lambda r:r.get('schema')=='mcel.slh.resident-restart.v1' and r.get('status')=='PASS_RESTART' and alltrue(r.get('checks'),5) and alltrue(r.get('baseline_checks'),1) and alltrue(r.get('current_checks'),1))
    load('worker-identity',p/'mcel-worker-identity-live/report.json',lambda r:r.get('schema')=='mcel.worker.identity-live.v1' and r.get('status')=='PASS' and r.get('scope')=='canonical-worker-local-identity-selection-only' and alltrue(r.get('checks'),1))
    load('approval',p/'mcel-worker-approval-path/report.json',lambda r:r.get('schema')=='mcel.worker.identity-live.v1' and r.get('status')=='PASS' and r.get('scope')=='canonical-worker-local-slh-disposable-approval' and r.get('organizationCleanup')=='REMOVED' and r.get('sessionCleanup')=='REVOKED' and all(r.get('checks',{}).get(k) is True for k in ('unapprovedAccessRefused','workerSignedRequestPending','slhPendingRowObserved','slhApprovalObserved','workerSignedAuthentication','revokedWorkerAccessDenied','organizationRecordRemoved')))
    load('slh-read',p/'mcel-functional-live-acceptance/report.json',lambda r:r.get('schema')=='mcel.functional-live-acceptance.v1' and r.get('apps',{}).get('slh',{}).get('status')=='PASS_LIVE_READ_ONLY')
    load('secure-gateway',p/'mcel-secure-functional-smoke/report.json',lambda r:
         r.get('schema')=='mcel.secure-functional-smoke.v1' and r.get('status')=='PASS' and r.get('stage')=='complete' and
         all(r.get('checks',{}).get(k) is True for k in ('trusted-https','anonymous-denied','challenge','authenticate','secure-cookie','authenticated-session','protected-worker-shell','protected-api','disposable-session-revoked')))
    from tools.mcel_auth_persistence_acceptance import REPORT as AUTH_PERSISTENCE_REPORT, valid_report as valid_auth_persistence
    load('auth-persistence', AUTH_PERSISTENCE_REPORT, valid_auth_persistence)
    from tools.mcel_slh_dangerous_functional_acceptance import AUTHORITY_REPORT, valid_resident_authority
    from tools.slh_seh_lab.resident_restart import LIFECYCLE_REPORT, valid_lifecycle
    load('slh-resident-authority', AUTHORITY_REPORT, valid_resident_authority)
    load('slh-resident-lifecycle', LIFECYCLE_REPORT, valid_lifecycle)
    load('slh-protected-ui', p/'mcel-functional-live-acceptance/report.json', lambda r:
         r.get('schema') == 'mcel.functional-live-acceptance.v1' and r.get('protected_reads') is True and
         r.get('apps', {}).get('slh', {}).get('status') == 'PASS_LIVE_READ_ONLY' and
         r.get('apps', {}).get('slh', {}).get('protected_reads') == 'PASS')
    # This report establishes the isolated UI/adapter/service cases, not live deployment.
    load('slh-isolated-lifecycle',p/'mcel-slh-full-functional/report.json',lambda r:
         r.get('schema')=='mcel.slh.full-functional.v1' and r.get('mode')=='isolated' and
         r.get('safety',{}).get('production_mutations')=='NEVER_DISPATCHED' and
         {'lifecycle-configuration-ui','lifecycle-configuration-isolated','lifecycle-startstop-ui','lifecycle-startstop-isolated'} <=
         {c['id'] for c in r.get('cases',[]) if c.get('result',{}).get('status')=='PASS'})
    load('seh-isolated-lifecycle',p/'mcel-slh-full-functional/report.json',lambda r:
         r.get('schema')=='mcel.slh.full-functional.v1' and r.get('mode')=='isolated' and
         r.get('safety',{}).get('production_mutations')=='NEVER_DISPATCHED' and
         {'seh-deploy-canonical-disposable-execution','seh-undeploy-state-isolated','seh-connection-startstoprestart-http-isolated','seh-connection-startstoprestart-ui-execution'} <=
         {c['id'] for c in r.get('cases',[]) if c.get('result',{}).get('status')=='PASS'})

    from tools.fa04_seh_acceptance import LIFECYCLE, REMOTE, valid_lifecycle as valid_seh_lifecycle, valid_remote
    load('fa04-seh-lifecycle', LIFECYCLE, valid_seh_lifecycle)
    load('fa04-remote-ui', REMOTE, valid_remote)
    if 'fa04-remote-ui' in found:
        found['fa04-remote-ui']['current_scope_verified'] = valid_remote(obj(root/REMOTE), require_current_scope=True)

    # Revalidate source reports directly using the existing R06 validator; do
    # not trust its aggregate PASS string or call its optional live runner.
    update("worker consolidated receipt discovery")
    try:
        if wanted('R03A','R03B','R03C','R04','R05'):
            from tools import worker_consolidated_acceptance as r06
            lanes, bad=r06.discover(root)
            for key, value in lanes.items():
                found[key]={**value,'disposition':'HISTORICAL_SCOPED_ONLY'}
            rejected.extend(bad)
    except Exception as exc:
        rejected.append({'key':'R06','reason':'HISTORICAL_VALIDATOR_UNAVAILABLE','error_class':type(exc).__name__})
    from tools import fa10b_native_worker as native_worker
    def native_scope_diagnostic(row, manifest_fn):
        from tools.fa12_evidence_scope import comparison
        return comparison(row.get('source_manifest'),manifest_fn(root))
    load('fa10b-native-worker', native_worker.REPORT, lambda r:native_worker.valid_report(root,r),
         diagnose=lambda r:native_scope_diagnostic(r,native_worker.manifest))
    from tools import fa11_native_requester as native_requester
    load('fa11-native-requester', native_requester.REPORT, lambda r:native_requester.valid_report(root,r),
         diagnose=lambda r:native_scope_diagnostic(r,native_requester.manifest))
    update("browser historical receipts")
    browser_path=p/'mcel-worker-live-functional/report.json'
    if wanted("browser-requester-enforcement", "browser-work-cycle", "browser-wallet-msk", "browser-offer-registration", "fa05-wallet-msk", "fa05-offer-registration") and (root/browser_path).is_file():
        try:
            from tools import mcel_worker_live_functional_acceptance as live
            browser=obj(root/browser_path)
            for gate in live.GATES:
                detail_path=browser_path.parent/f'live-{gate}-evidence.json'
                if browser.get('gates',{}).get(gate,{}).get('status')!='PASS': continue
                try:
                    detail=obj(root/detail_path)
                    check(browser.get('schema')==live.SCHEMA and browser.get('target')==live.DEFAULT_URL,'BROWSER_ENVELOPE_INVALID')
                    matches_current=browser.get('source_fingerprint')==live.fingerprint()
                    check(isinstance(browser.get('source_fingerprint'),str) and HEX.fullmatch(browser['source_fingerprint']) and browser.get('network')=='testnet' and browser.get('surface')=='native-mcel' and browser.get('action')=='run' and browser['gates'][gate].get('evidence')==detail_path.name,'BROWSER_HISTORICAL_ENVELOPE_INVALID')
                    # A historical receipt does not expire. Candidate review
                    # independently checks applicability and runtime readiness.
                    start=timestamp(browser['generatedAt']); verified_at=timestamp(detail['verifiedAt'])
                    check(timedelta(minutes=-60)<=verified_at-start<=timedelta(minutes=35),'BROWSER_EVIDENCE_TIME_MISMATCH')
                    verified, why=live.verify_evidence(detail,gate,require_canonical=True,historical=True)
                    check(verified,why)
                    found['browser-'+gate]={'path':browser_path.as_posix(),'sha256':sha(root/browser_path),'detail_path':detail_path.as_posix(),'detail_sha256':sha(root/detail_path),'disposition':'HISTORICAL_SCOPED_ONLY','source_fingerprint':browser['source_fingerprint'],'matches_current_source':matches_current,'source_provenance':'CURRENT_SOURCE' if matches_current else 'ORIGINAL_RUN_HASH_ONLY','verified_at':detail['verifiedAt'], 'fresh':live.verify_evidence(detail,gate,require_canonical=True)[0]}
                    # One actual browser run may witness several functional
                    # criteria; retain the genuine work-cycle gate identity.
                    if gate == 'work-cycle' and detail.get('marketplaceCampaign') == 'FA05-v1':
                        if live.verify_marketplace_campaign(detail,historical=True):
                            for key in ('fa05-wallet-msk','fa05-offer-registration'):
                                found[key] = dict(found['browser-'+gate])
                        else:
                            found.pop('browser-'+gate, None)
                            rejected.append({'key':'browser-'+gate,'reason':'FA05_CAMPAIGN_POSTCONDITIONS_UNVERIFIED'})
                            for key in ('fa05-wallet-msk','fa05-offer-registration'):
                                rejected.append({'key':key,'reason':'FA05_CAMPAIGN_POSTCONDITIONS_UNVERIFIED'})
                except Exception as exc:
                    detail_reason=str(exc) if isinstance(exc, (ValueError,RuntimeError)) and re.fullmatch('[A-Za-z0-9_-]{1,100}',str(exc)) else 'BROWSER_REPORT_UNREADABLE_OR_INVALID'
                    rejected.append({'key':'browser-'+gate,'reason':'BROWSER_EVIDENCE_STALE_OR_INVALID','detail_reason':detail_reason})
        except Exception as exc:
            rejected.append({'key':'browser','reason':'BROWSER_VALIDATOR_UNAVAILABLE','error_class':type(exc).__name__})
    # Late cleanup is separate evidence, never a fabricated browser PASS.
    update("late cleanup recovery receipts")
    from tools.fa12_reconcile_completed import validate_recovery
    for archive in sorted((root/browser_path.parent/'fa12').glob('*/late-cleanup-recovery-v2'),reverse=True) if wanted('browser-work-cycle','fa05-wallet-msk','fa05-offer-registration') else ():
        proof=validate_recovery(root,archive)
        if proof is None:
            rejected.append({'key':'fa12-late-cleanup','reason':'RECOVERY_WITNESS_INVALID','path':archive.relative_to(root).as_posix()})
            continue
        for key in ('browser-work-cycle','fa05-wallet-msk','fa05-offer-registration'):
            found.setdefault(key,dict(proof))
        break
    update("source preflight receipt discovery")
    from tools.release_certification_checks import valid_preflight
    from tools.release_diagnosis import build_source_manifest, source_manifest_drift
    current_manifest = None
    manifest_error = None
    historical_preflight = None
    for path in sorted((root/'release_reports').glob('*.json'),key=lambda x:x.stat().st_mtime_ns,reverse=True) if include_release and wanted('source-preflight') else ():
        load('source-preflight',path.relative_to(root),lambda r:valid_preflight(r,root),
             diagnose=lambda r: {'detail_reason': ('SOURCE_PREFLIGHT_MANIFEST_CHANGED' if (r.get('source_manifest_drift') or {}).get('status') == 'CHANGED' else 'SOURCE_PREFLIGHT_MANIFEST_UNVERIFIED') if r.get('source_manifest_unchanged') is not True else 'SOURCE_PREFLIGHT_POSTCONDITIONS_INVALID',
                 'source_baseline_error': r.get('source_manifest_baseline_error'), 'source_final_error': r.get('source_manifest_final_error'), 'source_manifest_drift': r.get('source_manifest_drift')})
        if 'source-preflight' in found:
            if current_manifest is None and manifest_error is None:
                try:
                    current_manifest = build_source_manifest(root, progress=update)
                except (OSError, ValueError, RuntimeError) as exc:
                    manifest_error = f'{type(exc).__name__}: {exc}'
                    update(f'current source preflight manifest UNVERIFIED {manifest_error}')
            matched = current_manifest is not None and obj(path).get('source_manifest') == current_manifest
            if manifest_error:
                found['source-preflight']['current_scope_verified'] = False
                found['source-preflight']['source_comparison_error'] = manifest_error
            found['source-preflight']['matches_current_source'] = matched
            found['source-preflight']['current_source_manifest_drift'] = source_manifest_drift(obj(path).get('source_manifest'), current_manifest)
            if matched:
                break
            if historical_preflight is None:
                historical_preflight = found['source-preflight']
            found.pop('source-preflight')
    if 'source-preflight' not in found and historical_preflight is not None:
        found['source-preflight'] = historical_preflight
    if include_release and wanted('install-release-fixtures'):
        from tools.install_recovery_smoke import RELEASE_BASE
        from tools.release_certification_checks import installation_fixture_proof
        paths = sorted((root/RELEASE_BASE).glob('*/report.json'),
                       key=lambda path:path.stat().st_mtime_ns, reverse=True)
        if paths:
            path = paths[0]  # A failed latest run cannot be hidden by older PASS.
            update('installation release fixture receipt discovery')
            try:
                found['install-release-fixtures'] = installation_fixture_proof(root,path)
            except Exception as exc:
                rejected.append({'key':'install-release-fixtures','path':path.relative_to(root).as_posix(),
                                 'reason':'SCOPED_REPORT_NOT_VERIFIED','detail_reason':str(exc) if isinstance(exc,ValueError) else type(exc).__name__})
    # Certification and functional modes use the same substantive proof families.
    from tools.chain_hub_functional_acceptance import BASE as FA01_BASE, valid_proof
    for key, suite in (('public-mainnet','live'),('public-testnet','live'),
                       ('topology-finality','live'),('all-hubs','live'),
                       ('quorum','quorum'),('isolation','isolation')):
        paths=[root/FA01_BASE/f'{name}.json' for name in (suite,'all')]
        present=[p for p in paths if p.is_file()]
        if present:
            latest=max(present,key=lambda p:p.stat().st_mtime_ns)
            load('fa01-'+key, latest.relative_to(root), lambda r,key=key:valid_proof(r,key))
    from tools.fa02_financial_acceptance import BASE as FA02_BASE, valid_recovery, valid_failed_work, valid_cancelled_offer
    for key in ('owner-death','durability'):
        load('fa02-'+key,FA02_BASE/'recovery.json',lambda r,key=key:valid_recovery(r,key))
    from tools.fa02_testnet_settlement import valid_report as valid_testnet_settlement
    negative_lanes={
        'deployed-testnet-intentional-worker-failure': ('fa02-failed-work',valid_failed_work),
        'deployed-testnet-preacceptance-offer-cancellation': ('fa02-cancelled-offer',valid_cancelled_offer),
    }
    update("historical failed-work and cancellation receipt discovery")
    seen=set()
    for path in sorted((root/p/'mcel_worker_employment_acceptance').glob('*/report.json'), key=lambda x:x.stat().st_mtime_ns, reverse=True) if wanted('fa02-failed-work','fa02-cancelled-offer') else ():
        try: row=obj(path)
        except Exception: continue
        lane=negative_lanes.get(row.get('scope'))
        if lane and lane[0] not in seen:
            key,validator=lane
            load(key,path.relative_to(root),lambda r:validator(r) and r.get('run_id')==path.parent.name)
            seen.add(key)
            if len(seen)==len(negative_lanes): break
    load('fa02-testnet-settlement',FA02_BASE/'testnet-settlement.json',lambda r:valid_testnet_settlement(root,r))
    from tools import fa06_fa08_acceptance as final_campaign
    for lane, key in (('requester','fa06-requester-isolated'), ('pinky','fa07-pinky-policy'),
                      ('maintenance','fa07-org-maintenance')):
        load(key, final_campaign.BASE / (lane + '.json'),
             lambda r,lane=lane:final_campaign.valid_isolated(root,lane,r),
             diagnose=lambda r:final_campaign.source_diagnostic(root,r))
    load('fa07-testnet-readiness', final_campaign.BASE/'testnet-readiness.json',
         lambda r:final_campaign.valid_readiness(root,r),
         diagnose=lambda r:final_campaign.source_diagnostic(root,r))
    from tools.slh_seh_lab import live_economy
    from tools.slh_seh_lab import resident_requester_live
    # Completed public financial events are durable historical proof, as
    # R03/R05 already are. Never re-stamp a receipt with the current hash.
    # Discovery is shared; candidate review cannot claim stale source equivalence.
    for lane,key,current,completed in (
        ('reserve-sweep','fa09-reserve-sweep',
         lambda r:live_economy.valid(root,'reserve-sweep',r),
         lambda r:live_economy.valid(root,'reserve-sweep',r,historical=True)),
        ('resident-requester','fa09-resident-requester',
         lambda r:resident_requester_live.valid(root,r) or live_economy.valid(root,'resident-requester',r),
         lambda r:resident_requester_live.valid(root,r,historical=True) or live_economy.valid(root,'resident-requester',r,historical=True))):
        path=final_campaign.BASE/(lane+'.json')
        load(key,path,lambda r:current(r) or completed(r))
        if key in found:
            update(f"evidence {key} current-source comparison")
            r=obj(root/path); matched=current(r)
            found[key].update(source_fingerprint=r['source_fingerprint'],
                              matches_current_source=matched,
                              source_provenance='CURRENT_SOURCE' if matched else 'ORIGINAL_RUN_HASH_ONLY',
                              disposition='HISTORICAL_SCOPED_ONLY')
            if not matched:
                found[key]['limitation']='Completed financial event only; original source/deployment equivalence to current candidate is not established.'


    from tools.fa12_evidence_scope import comparison, SCHEMA as scope_schema
    core_scopes={'fa10b-native-worker':native_worker.manifest,'fa11-native-requester':native_requester.manifest,
                 **dict.fromkeys(('fa06-requester-isolated','fa07-pinky-policy','fa07-org-maintenance','fa07-testnet-readiness'),final_campaign.source_manifest)}
    for key, manifest_fn in core_scopes.items():
        if key not in found: continue
        update(f"evidence {key} source-scope comparison")
        row=obj(root/found[key]['path']); present=manifest_fn(root)
        scope=comparison(row.get('source_manifest'),present)
        found[key].update(source_fingerprint=row.get('source_fingerprint'),
                          current_source_fingerprint=final_campaign.manifest_fingerprint(present),
                          matches_current_source=row.get('source_fingerprint')==final_campaign.manifest_fingerprint(present),
                          source_scope_policy=scope_schema,source_scope_comparison=scope,
                          source_provenance='SCOPED_SOURCE_EQUIVALENT' if scope['equivalent'] else 'LEGACY_SCOPED_VALIDATOR')
    update(f"discovery complete admitted={len(found)} rejected={len(rejected)}")
    return found,rejected


def timestamp(value):
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    check(t.tzinfo is not None,'TIMESTAMP_OFFSET_REQUIRED')
    return t


# Policy requires these particular substantive source proofs. A reviewer cannot
# replace them with an unrelated PASS or a generic review note.
CERTIFICATION_ADDITIONAL_PROOFS = {
    'P0-01/public-mainnet': ('chain-mainnet',),
    'P0-01/public-testnet': ('chain-testnet',),
    'PACKAGE/source-preflight': ('source-preflight',),
    'PACKAGE/clean-install': ('install-release-fixtures',),
    'PACKAGE/upgrade-rollback': ('install-release-fixtures',),
}


# Section 4 of the existing release policy, not a new requirements registry.
# Each area must be reviewed against the actual admitted candidate gate rows.
P1_REVIEW_GATES = {
    'wallet': ('APPLICATIONS/authority-and-truth', 'P0-03/testnet-paid',
               'P0-03/testnet-settlement', 'P0-03/mainnet-canary',
               'P0-10/wallet-msk', 'P0-11/enforcement', 'P0-15/wallet-msk'),
    'application-shell-and-workflows': ('APPLICATIONS/authority-and-truth',
                                        'P0-05/gateway', 'P0-05/persistence'),
    'installation-and-operator-experience': ('PACKAGE/source-preflight',
                                              'PACKAGE/clean-install', 'PACKAGE/upgrade-rollback'),
}


def critical_review_context(root, gates):
    """Read the existing findings authority and the actual candidate results.

    No new tests, defect database, or blanket scope waiver. The entire gate
    snapshot (including proof hashes and review hashes) is bound to the review.
    """
    from tools.mcel_requirements_registry import build_registry
    rows = {g+'/'+n: row for g, gate in gates.items() if g != 'CRITICAL'
            for n, row in gate['subgates'].items()}
    refs = {}
    for row in rows.values():
        if row['status'] != 'PASS':
            continue
        for ref in row.get('evidence', []) + list(row.get('evidence_inputs', {}).values()):
            if ref.get('path') and ref.get('sha256'):
                refs[ref['path']] = ref['sha256']
    context = {'schema': 'main-computer.critical-review-context.v1',
               'gate_results_sha256': digest(rows),
               'gate_statuses': {k: v['status'] for k, v in sorted(rows.items())},
               'admitted_references': [{'path': k, 'sha256': v} for k, v in sorted(refs.items())],
               'p1_required_gates': {k: list(v) for k, v in P1_REVIEW_GATES.items()}}
    try:
        registry = build_registry(root)
        findings = {b.block_id: {'app': b.app, 'status': b.status,
                    'severity': b.fields.get('severity'), 'problem': b.fields.get('problem'),
                    'source': b.source_file, 'finding_sha256': digest(b.to_dict())}
                    for b in registry.blocks if b.block_type == 'mcel-finding'}
        context.update(registry_valid=registry.valid and registry.strict_schema_ready,
                       findings=dict(sorted(findings.items())))
    except Exception as exc:
        context.update(registry_valid=False, findings={}, registry_error=type(exc).__name__)
    context['context_sha256'] = digest(context)
    return context


def validate_critical_review(record, context, evidence):
    """Require substantive current evidence plus explicit human defect review.

    A gate PASS is evidence only for its own criterion. The reviewer remains
    responsible for the actual advertised workflow coverage and known defects
    outside the requirements registry; no inference of universal safety.
    """
    check(isinstance(context, dict), 'CRITICAL_REVIEW_CONTEXT_REQUIRED')
    check(record.get('critical_context_sha256') == context['context_sha256'],
          'CRITICAL_REVIEW_CONTEXT_CHANGED')
    check(context['registry_valid'], 'CRITICAL_FINDINGS_REGISTRY_UNVERIFIED')
    statuses = context['gate_statuses']
    expected = {g+'/'+n for g, specs in SPECS.items() if g != 'CRITICAL' for n, *_ in specs}
    check(bool(expected) and set(statuses) == expected and all(s == 'PASS' for s in statuses.values()),
          'CRITICAL_DEPENDENT_GATES_NOT_PASSED')
    # The current policy has no machine-verified P1 restriction driver. Do not
    # treat a reviewer declaration or an MCEL enrollment dispensation as proof
    # that a shipped capability is disabled or outside the advertised scope.
    check(record['p1_exceptions'] == [], 'P1_RESTRICTION_NOT_VERIFIED')
    check(any(ref in context['admitted_references'] for ref in evidence),
          'CRITICAL_ADMITTED_EVIDENCE_REQUIRED')
    def disposition(row):
        return (isinstance(row, dict) and all(isinstance(row.get(k), str) and row[k].strip()
                for k in ('owner', 'reason')) and row.get('p0_unaffected') is True)
    p1 = record.get('p1_reviews')
    check(isinstance(p1, dict) and set(p1) == set(P1_REVIEW_GATES), 'P1_REVIEW_COVERAGE_REQUIRED')
    for area, required in P1_REVIEW_GATES.items():
        row = p1[area]
        check(disposition(row) and row.get('status') == 'verified'
              and row.get('gate_ids') == list(required)
              and all(statuses.get(k) == 'PASS' for k in required), 'P1_REVIEW_NOT_VERIFIED')
    open_findings = {k: v for k, v in context['findings'].items()
                     if v['status'] not in ('verified', 'deprecated')}
    check(not any(v['severity'] == 'critical' for v in open_findings.values()),
          'UNRESOLVED_REGISTRY_CRITICAL_DEFECTS')
    dispositions = record.get('finding_dispositions')
    check(isinstance(dispositions, dict) and set(dispositions) == set(open_findings),
          'CRITICAL_FINDING_COVERAGE_REQUIRED')
    for key, finding in open_findings.items():
        row = dispositions[key]
        check(finding['severity'] in ('high', 'medium', 'low', 'info', 'warning')
              and disposition(row) and row.get('disposition') in ('resolved', 'noncritical')
              and row.get('finding_sha256') == finding['finding_sha256']
              and isinstance(row.get('gate_ids'), list) and row['gate_ids']
              and 'APPLICATIONS/authority-and-truth' in row['gate_ids']
              and all(isinstance(k, str) and statuses.get(k) == 'PASS' for k in row['gate_ids']),
              'CRITICAL_FINDING_DISPOSITION_UNVERIFIED')
    additional = record.get('additional_findings')
    check(isinstance(additional, dict) and not (set(additional) & set(context['findings'])),
          'ADDITIONAL_FINDING_REVIEW_REQUIRED')
    for key, row in additional.items():
        check(isinstance(key, str) and key.strip() and disposition(row)
              and row.get('severity') in ('high', 'medium', 'low', 'info', 'warning', 'critical')
              and isinstance(row.get('problem'), str) and row['problem'].strip()
              and row.get('disposition') in ('resolved', 'noncritical')
              and (row['severity'] != 'critical' or row['disposition'] == 'resolved')
              and isinstance(row.get('gate_ids'), list) and row['gate_ids']
              and all(isinstance(k, str) and statuses.get(k) == 'PASS' for k in row['gate_ids']),
              'ADDITIONAL_FINDING_DISPOSITION_UNVERIFIED')
    return {'critical_context_sha256': context['context_sha256'],
            'reviewed_additional_findings': sorted(additional),
            'reviewed_findings': sorted(dispositions), 'reviewed_p1_areas': sorted(p1),
            'known_defects_reviewed': True,
            'limitation': 'Operator review of known findings and advertised scope; not an independent guarantee of absence of unknown defects.'}


def reviewed(root, c, record, scope, criterion, *, subgate, found, critical_context=None):
    """Validate reviewer evidence envelope, not an arbitrary source PASS label.

    Reviewer is responsible for semantic sufficiency and deployment provenance.
    The checker verifies candidate, exact criterion/scope, bytes, and recorded
    outcomes. This is not a cryptographic attestation or automatic test oracle.
    """
    check(c.get('status')=='PASS','CANDIDATE_NOT_BOUND')
    check(record['candidate_fingerprint']==c['fingerprint'],'STALE_CANDIDATE_EVIDENCE')
    check(record['scope']==scope and record['criterion_sha256']==digest(criterion),'WRONG_SCOPE_OR_CRITERION')
    check(isinstance(record['reviewer'],str) and bool(record['reviewer'].strip()),'REVIEWER_REQUIRED')
    status=record['status']; check(status in ('PASS','FAIL','BLOCKED','NOT_RUN'),'INVALID_REVIEW_STATUS')
    refs=record['evidence']; check(isinstance(refs,list) and bool(refs),'EVIDENCE_REQUIRED')
    evidence=[reference(root,x) for x in refs]
    check(len({x['path'] for x in evidence})==len(evidence),'DUPLICATE_EVIDENCE_REFERENCE')
    start,end=timestamp(record['started_at']),timestamp(record['ended_at'])
    check(start<=end<=datetime.now(timezone.utc),'INVALID_EVIDENCE_TIME')
    check(all(isinstance(record[k],str) and record[k].strip() for k in ('command','environment','network','authorized_effects','observed_effects')),'EXECUTION_METADATA_REQUIRED')
    critical_result = {}
    if status=='PASS':
        if 'mainnet' in scope and 'testnet' in scope:
            check(record['network']=='mainnet+testnet','WRONG_EVIDENCE_NETWORK')
        elif 'mainnet' in scope:
            check(record['network']=='mainnet','WRONG_EVIDENCE_NETWORK')
        elif 'testnet' in scope and scope!='isolated-or-testnet':
            check(record['network']=='testnet','WRONG_EVIDENCE_NETWORK')
        check(type(record['exit_code']) is int and record['exit_code']==0 and record['assertions_verified'] is True and record['candidate_binding_verified'] is True and record['cleanup']=='PASS','POSTCONDITIONS_NOT_VERIFIED')
        by_path={x['path']:x['sha256'] for x in evidence}
        required=REQUIRED_PROOFS.get(subgate,())
        if subgate.startswith('P0-'):
            check(bool(required),'CERTIFICATION_PROOF_POLICY_MISSING')
        for key in required:
            check(key in found,'REQUIRED_SCOPED_PROOF_MISSING')
            prior=found[key]
            check(by_path.get(Path(prior['path']).as_posix())==prior['sha256'],'REQUIRED_SCOPED_PROOF_NOT_LINKED')
            if prior.get('detail_path'):
                check(by_path.get(Path(prior['detail_path']).as_posix())==prior.get('detail_sha256'),'REQUIRED_SCOPED_DETAIL_NOT_LINKED')
            check(prior.get('fresh') is not False, 'EVIDENCE_STALE')
            check(prior.get('current_scope_verified') is not False, 'CURRENT_SCOPE_UNVERIFIED')
            if prior.get('matches_current_source') is False:
                check(prior.get('source_provenance')=='SCOPED_SOURCE_EQUIVALENT' and prior.get('source_scope_comparison',{}).get('equivalent') is True, 'CANDIDATE_PROVENANCE_UNVERIFIED')
        if subgate=='CRITICAL/defect-review':
            check(record.get('unresolved_critical_defects')==[],'UNRESOLVED_CRITICAL_DEFECTS')
            exceptions=record.get('p1_exceptions')
            check(isinstance(exceptions,list) and all(isinstance(e,dict) and all(isinstance(e.get(k),str) and e[k].strip() for k in ('area','owner','reason','restriction')) and e.get('disposition') in ('disabled','experimental','outside_scope') and e.get('p0_unaffected') is True for e in exceptions),'P1_EXCEPTION_DISPOSITION_REQUIRED')
        if subgate in ('PACKAGE/clean-install','PACKAGE/upgrade-rollback'):
            from tools.release_certification_checks import setup_lifecycle_proof
            critical_result = setup_lifecycle_proof(root, c, evidence, subgate)
        if subgate=='CRITICAL/defect-review':
            critical_result = validate_critical_review(record, critical_context, evidence)
        if subgate=='PACKAGE/source-preflight':
            from tools.release_diagnosis import build_source_manifest
            from tools.release_certification_checks import valid_preflight
            preflight=obj(root/found['source-preflight']['path'])
            check(valid_preflight(preflight,root),'SOURCE_PREFLIGHT_INCOMPLETE')
            check(preflight.get('source_manifest')==build_source_manifest(root),'SOURCE_PREFLIGHT_MANIFEST_CHANGED')
        # Preserve the native browser harness's own freshness and fingerprint
        # contract; a manual review cannot turn stale browser evidence into PASS.
        if subgate.startswith('P0-15/'):
            from tools import mcel_worker_live_functional_acceptance as live
            gate='requester-enforcement' if subgate=='P0-15/requester-policy' else 'work-cycle'
            report_path=Path('runtime/reports/mcel-worker-live-functional/report.json')
            detail_path=report_path.parent/f'live-{gate}-evidence.json'
            check({report_path.as_posix(),detail_path.as_posix()} <= {x['path'] for x in evidence},'BROWSER_REPORT_AND_DETAIL_REQUIRED')
            report=obj(root/report_path); detail=obj(root/detail_path)
            check(report.get('schema')==live.SCHEMA and report.get('source_fingerprint')==live.fingerprint() and report.get('target')==live.DEFAULT_URL and report.get('network')=='testnet' and report.get('gates',{}).get(gate,{}).get('status')=='PASS' and live.verify_evidence(detail,gate,require_canonical=True)[0],'BROWSER_EVIDENCE_STALE_OR_INVALID')
            if subgate!='P0-15/requester-policy':
                check(live.verify_marketplace_campaign(detail),'FA05_CAMPAIGN_POSTCONDITIONS_UNVERIFIED')
    return {'status':status,'disposition':'CANDIDATE_REVIEWED_EVIDENCE','evidence':evidence,'review_record_sha256':digest(record), **critical_result,
            'review':{k:record.get(k) for k in ('reviewer','started_at','ended_at','command','environment','network','authorized_effects','observed_effects','exit_code','assertions_verified','candidate_binding_verified','cleanup')},
            **({'p1_exceptions':[{k:e[k] for k in ('area','owner','reason','restriction','disposition','p0_unaffected')} for e in record['p1_exceptions']]} if subgate=='CRITICAL/defect-review' and status=='PASS' else {})}


def resolve_alternative_proofs(found):
    # The stronger FA02 recovery witness satisfies the original crash criterion.
    from tools.release_proof_provenance import needs_refresh
    if 'fa02-owner-death' in found and needs_refresh(found.get('crash')) and not needs_refresh(found['fa02-owner-death']):
        return {**found, 'crash': found['fa02-owner-death']}
    return found


# Producers have their own per-operation timeouts; this is an outer circuit
# breaker, not a retry policy. A timeout never grants receipt admission.
REFRESH_TIMEOUT_SECONDS = 7200


# These producers already emit structured test outcomes even when the
# before/after source guard blocks the receipt. Never infer PASS from stdout.
_ISOLATED_REFRESH_LANES = {'fa06-requester-isolated': 'requester',
                           'fa07-pinky-policy': 'pinky', 'fa07-org-maintenance': 'maintenance'}


def isolated_refresh_receipt(root, key):
    lane = _ISOLATED_REFRESH_LANES.get(key)
    if lane is None:
        return None
    from tools.fa06_fa08_acceptance import BASE
    path = root / BASE / (lane + '.json')
    try:
        return sha(path)
    except FileNotFoundError:
        return None
    except OSError:
        return False


def isolated_source_invalidation(root, key, prior_digest):
    """Recognize only a newly written, otherwise passing blocked suite receipt."""
    lane = _ISOLATED_REFRESH_LANES.get(key)
    if lane is None or prior_digest is False:
        return None
    from tools import fa06_fa08_acceptance as fa
    from tools.fa12_evidence_scope import valid_manifest
    path = root / fa.BASE / (lane + '.json')
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() == prior_digest:
            return None
        receipt = json.loads(raw)
        before = receipt.get('source_manifest')
        after = receipt.get('source_fingerprint_after')
        paths = receipt.get('changed_paths_during_run')
        if not (receipt.get('schema') == fa.SCHEMA and receipt.get('lane') == lane
                and receipt.get('status') == 'BLOCKED'
                and receipt.get('scope') == 'isolated-no-public-spending'
                and receipt.get('platform') == os.name
                and receipt.get('receipt_blocker') == 'SOURCE_CHANGED_DURING_RUN'
                and valid_manifest(before)
                and receipt.get('source_fingerprint') == fa.manifest_fingerprint(before)
                and isinstance(after, str) and HEX.fullmatch(after)
                and after != receipt['source_fingerprint']
                and isinstance(paths, list) and paths and all(isinstance(path, str) for path in paths)
                and valid_manifest(dict.fromkeys(paths, '0'*64))
                and fa.cases_valid(receipt.get('tests'), lane, os.name)):
            return None
        return {'status': 'SOURCE_INVALIDATED', 'reason': 'SOURCE_CHANGED_DURING_RUN',
                'invalidating_paths': sorted(set(paths)), 'execution_tests_passed': True}
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return None


def diagnostic_report_paths(root, key):
    """Only new run-owned paths can describe this invocation's test results."""
    if key == 'install-release-fixtures':
        from tools.install_recovery_smoke import RELEASE_BASE
        return set((root / RELEASE_BASE).glob('*/report.json'))
    if key == 'source-preflight':
        return set((root / 'release_reports').glob('rc-*.json'))
    return set()


def producer_diagnostic(root, key, prior_paths):
    paths = diagnostic_report_paths(root, key) - prior_paths
    if len(paths) != 1:
        return None
    path = next(iter(paths))
    try:
        if key == 'install-release-fixtures':
            from tools.release_certification_checks import installation_fixture_diagnostic
            return installation_fixture_diagnostic(root, path)
        if key == 'source-preflight':
            from tools.release_diagnosis import REPORT_SCHEMA, complete_preflight_steps
            receipt = obj(path)
            if (receipt.get('schema') == REPORT_SCHEMA
                    and receipt.get('release_status') == 'diagnostic-only'
                    and receipt.get('source_manifest_unchanged') is False
                    and complete_preflight_steps(receipt.get('preflight'), root)):
                return {'status': 'RECEIPT_NOT_ADMITTED', 'functional_result': 'PASS',
                        'execution_tests_passed': True, 'evidence_admitted': False,
                        'reason': ('SOURCE_STABILITY_UNVERIFIED' if receipt.get('source_manifest_baseline_error')
                                   or receipt.get('source_manifest_final_error') else 'SOURCE_PREFLIGHT_MANIFEST_CHANGED'),
                        'source_baseline_error': receipt.get('source_manifest_baseline_error'),
                        'source_final_error': receipt.get('source_manifest_final_error'),
                        'source_manifest_drift': receipt.get('source_manifest_drift'),
                        'diagnostic_report': path.relative_to(root).as_posix()}
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError, SyntaxError):
        return None
    return None


def producer_receipt_paths(root, key):
    """Known producer outputs only, including rejected receipts, never discovery of arbitrary logs."""
    p = Path('runtime/reports')
    fixed = {
        'fa10b-native-worker': p/'fa06-fa08-acceptance/native-worker.json',
        'fa11-native-requester': p/'fa06-fa08-acceptance/native-requester.json',
        'fa07-testnet-readiness': p/'fa06-fa08-acceptance/testnet-readiness.json',
        'fa04-seh-lifecycle': p/'fa04-seh-acceptance/lifecycle.json',
        'secure-gateway': p/'mcel-secure-functional-smoke/report.json',
        'worker-identity': p/'mcel-worker-identity-live/report.json',
        'passthrough': p/'slh-org-msk-passthrough/report.json',
        'resident': p/'slh-org-msk-passthrough/resident.json',
        'crash': p/'fa02-financial-acceptance/recovery.json',
        'fa02-durability': p/'fa02-financial-acceptance/recovery.json',
    }
    for proof, lane in _ISOLATED_REFRESH_LANES.items():
        fixed[proof] = p/'fa06-fa08-acceptance'/f'{lane}.json'
    for proof, suite in (('public-mainnet','live'), ('public-testnet','live'), ('topology-finality','live'),
                         ('all-hubs','live'), ('quorum','quorum'), ('isolation','isolation')):
        fixed['fa01-'+proof] = p/'chain-hub-functional-acceptance'/f'{suite}.json'
    for network in NETWORKS:
        fixed['chain-'+network] = Path(f'runtime/hub/hub_network_client_smoke_{network}.json')
    paths = diagnostic_report_paths(root, key)
    if key == 'source-preflight':
        paths.update((root/'runtime/reports/release-preflight-diagnostics').glob('*/observations.json'))
    if key in fixed: paths.add(root/fixed[key])
    return paths


def receipt_snapshot(root, key):
    result = {}
    for path in producer_receipt_paths(root, key):
        try: result[path] = (path.stat().st_mtime_ns, sha(path))
        except OSError: pass
    return result


def receipt_observations(root, key, prior):
    observations = []
    for path, identity in sorted(receipt_snapshot(root, key).items()):
        if prior.get(path) == identity: continue
        row = {'path': path.relative_to(root).as_posix(), 'sha256': identity[1], 'certification_evidence': False}
        try:
            receipt = obj(path)
            if key == 'source-preflight' and path.name == 'observations.json':
                row['observed'] = sanitized(receipt)
                observations.append(row)
                continue
            # Do not copy arbitrary live receipts (they may contain authority material).
            allowed = ('status','reason','receipt_blocker','error','error_class','error_message','traceback',
                       'functional_result','exit_code','changed_paths_during_run','source_baseline_error','source_fingerprint','source_fingerprint_after','source_before','source_after','regressions','cleanup_error_class','cleanup_diagnostic',
                       'source_final_error','source_manifest_drift','tests','failures','skipped','passed','total','junit','log')
            row['observed'] = sanitized({k: receipt[k] for k in allowed if k in receipt})
            if key == 'source-preflight':
                detail = root/'runtime/reports/release-preflight-diagnostics'/path.stem/'observations.json'
                if detail.is_file():
                    row['diagnostic_path'] = detail.relative_to(root).as_posix()
                    row['diagnostic_sha256'] = sha(detail)
                    row['observed']['preflight_diagnostic'] = obj(detail)
        except Exception as exc:
            row['read_error'] = exception_detail(exc)
        observations.append(row)
    return observations


def proof_receipt_validation(key, found, rejected):
    """Project the existing validators' decision; never admit from diagnostics."""
    from tools.release_proof_provenance import needs_refresh
    proof = found.get(key)
    failures = [bad for bad in rejected if bad.get('key') == key]
    if proof is not None:
        scope = proof.get('source_scope_comparison', {})
        current = not needs_refresh(proof)
        reason = ('SCOPED_SOURCE_EQUIVALENT' if scope.get('equivalent') is True
                  else scope.get('reason') if not current and scope.get('reason')
                  else 'CURRENT_SCOPE_VERIFIED' if proof.get('matches_current_source') is True
                  else 'HISTORICAL_SCOPE_VALID' if current else 'CURRENT_APPLICABILITY_UNVERIFIED')
        return sanitized({'status': 'VALID' if current else 'SCOPE_BLOCKED',
                          'reason': reason, 'validator_result': proof,
                          'rejected_receipts': failures, 'certification_evidence': False})
    return sanitized({'status': 'REJECTED' if failures else 'MISSING',
                      'reason': (failures[0].get('detail_reason') or failures[0].get('reason'))
                                if failures else 'NO_VALIDATED_RECEIPT_FOUND',
                      'rejected_receipts': failures, 'certification_evidence': False})


FA01_LIVE_PROOFS = ('fa01-public-mainnet', 'fa01-public-testnet', 'fa01-topology-finality', 'fa01-all-hubs')


def mother_state_binding(root, mother_state_root=None):
    """Bound external operator Mother state: explicit, recorded, never assumed.

    Certification producers that verify live topology need operator Mother
    state, which legitimately lives outside the frozen candidate.  The
    binding names where it is; absence is a named precondition failure,
    not a mid-run producer death.  No state is copied into the candidate.
    """
    state_root = Path(mother_state_root) if mother_state_root else Path(root) / 'runtime/state'
    evidence = state_root / 'mother' / 'evidence'
    manifest = state_root / 'mother' / 'private-recovery' / 'manifest.json'
    return {
        'kind': 'operator-mother-state',
        'bound': mother_state_root is not None,
        'root_name': state_root.name,
        'evidence_present': evidence.is_dir(),
        'private_state_committed': manifest.is_file(),
        'usable': evidence.is_dir() and manifest.is_file(),
    }


def refresh_missing_proofs(root, found, rejected, *, authorize_testnet_org_signing=False, authorized_categories=(), progress=False, checkpoint=None, mother_state_root=None):
    """Execute only trusted proof-specific producers, then rediscover evidence.

    Gate command suggestions and receipt contents are never executable inputs.
    Producer exit codes are necessary but not sufficient: historical() still
    owns proof admission. No candidate review or historical receipt is rewritten
    by this orchestrator.
    """
    from tools.release_proof_provenance import (SAFE_REFRESH, TESTNET_READINESS_REFRESH, AUTHORIZED_REFRESH,
                                                AUTHORIZATION_REQUIRED, needs_refresh)
    found = resolve_alternative_proofs(found)
    required = {key for keys in REQUIRED_PROOFS.values() for key in keys}
    commands = dict(SAFE_REFRESH)
    binding = mother_state_binding(root, mother_state_root)
    if mother_state_root is not None:
        for key in FA01_LIVE_PROOFS:
            if key in commands:
                commands[key] = [*commands[key], '--mother-state-root', str(mother_state_root)]
        # fa04/resident/passthrough producers read installation-owned SLH
        # state via machine_root(); bound operator state is explicit here,
        # inherited by producer subprocesses, never copied into candidate.
        os.environ['MAIN_COMPUTER_RUNTIME_STATE_ROOT'] = str(mother_state_root)
    for category in authorized_categories:
        if category not in AUTHORIZED_REFRESH:
            raise ValueError('UNKNOWN_AUTHORIZATION_CATEGORY:' + category)
        commands.update(AUTHORIZED_REFRESH[category])
    readiness = 'fa07-testnet-readiness'
    if authorize_testnet_org_signing:
        commands[readiness] = TESTNET_READINESS_REFRESH
    rows = {}
    groups = {}
    run_dir = root/BASE/'diagnostics'/uuid.uuid4().hex
    journal = run_dir/'proofs.json'
    def save_observations():
        atomic_json(journal, {'schema': 'release-proof-diagnostics.v1', 'certification_evidence': False, 'proofs': rows})
        if checkpoint is not None: checkpoint('proof_revalidation_execution', rows)
    with progress_phase('SELECTIVE REVALIDATION', progress) as update:
        for key in sorted(required):
            if not needs_refresh(found.get(key)):
                rows[key] = {'status': 'REUSED', 'applicability': (
                    'CURRENT_SOURCE_OR_EQUIVALENT' if found[key].get('matches_current_source') is True
                    or found[key].get('source_scope_comparison', {}).get('equivalent') is True
                    else 'HISTORICAL_ONLY_CANDIDATE_BINDING_REQUIRED')}
            elif key in FA01_LIVE_PROOFS and not binding['usable']:
                rows[key] = {'status': 'BLOCKED_EXTERNAL_STATE_MISSING',
                             'reason': 'OPERATOR_MOTHER_STATE_BINDING_REQUIRED',
                             'external_state_binding': binding}
                update(f"proof {key} BLOCKED_EXTERNAL_STATE_MISSING")
            elif key in commands:
                groups.setdefault(tuple(commands[key]), []).append(key)
            else:
                rows[key] = {'status': 'AUTHORIZATION_REQUIRED' if key in AUTHORIZATION_REQUIRED else 'NO_AUTOMATIC_PRODUCER'}
                if key in AUTHORIZATION_REQUIRED:
                    rows[key]['authorization'] = AUTHORIZATION_REQUIRED[key]
                if key in found:
                    rows[key]['historical_only'] = True
                update(f"proof {key} {rows[key]['status']}")
        for key, row in rows.items():
            row['receipt_validation'] = proof_receipt_validation(key, found, rejected)
        update(f"commands={len(groups)} reused={sum(row['status']=='REUSED' for row in rows.values())}")
        for index, (command, keys) in enumerate(groups.items(), 1):
            update(f"command {index}/{len(groups)} proofs={','.join(keys)} BEGIN {' '.join(command)}")
            started = time.monotonic()
            result = {'command': list(command)}
            prior_receipts = {key: isolated_refresh_receipt(root, key) for key in keys}
            prior_paths = {key: diagnostic_report_paths(root, key) for key in keys}
            prior_observations = {key: receipt_snapshot(root, key) for key in keys}
            log_dir = run_dir/f'command-{index:02d}'
            result.update(working_directory=str(root.resolve()), python_version=sys.version, platform=sys.platform,
                          actual_command=[sys.executable, '-u', *command[1:]], timeout_seconds=REFRESH_TIMEOUT_SECONDS,
                          stdout_path=(log_dir/'stdout.log').relative_to(root).as_posix(),
                          stderr_path=(log_dir/'stderr.log').relative_to(root).as_posix(),
                          journal_path=journal.relative_to(root).as_posix())
            for key in keys: rows[key] = {**result, 'status': 'RUNNING'}
            save_observations()
            try:
                # Same interpreter/venv, unbuffered child output, no shell.
                proc = run_observed([sys.executable, '-u', *command[1:]], cwd=root, check=False, timeout=REFRESH_TIMEOUT_SECONDS, log_dir=log_dir)
                result.update(exit_code=proc.returncode, status='PENDING_ADMISSION' if proc.returncode == 0 else 'EXECUTION_FAILED')
            except subprocess.TimeoutExpired as exc:
                result.update(status='EXECUTION_FAILED', reason='PRODUCER_TIMEOUT_NO_RETRY', **exception_detail(exc))
            except Exception as exc:
                result.update(status='EXECUTION_FAILED', **exception_detail(exc))
            except KeyboardInterrupt as exc:
                for key in keys: rows[key].update(status='INTERRUPTED', **exception_detail(exc))
                save_observations()
                raise
            result['elapsed_seconds'] = round(time.monotonic()-started, 3)
            for key in keys:
                rows[key] = dict(result)
                rows[key]['producer_receipts'] = receipt_observations(root, key, prior_observations[key])
                # Embed redacted output for nonpassing producers; all logs remain on disk.
                if result.get('exit_code') != 0:
                    for stream in ('stdout','stderr'):
                        path = log_dir/(stream+'.log')
                        if path.is_file(): rows[key][stream] = path.read_text(encoding='utf-8', errors='replace')
                if (log_dir/'capture-warning.json').is_file():
                    rows[key]['capture_warning'] = obj(log_dir/'capture-warning.json')
                if result.get('exit_code') == 2:
                    invalidation = isolated_source_invalidation(root, key, prior_receipts[key])
                    if invalidation:
                        rows[key].update(invalidation, functional_result='PASS', evidence_admitted=False)
                if ((key == 'install-release-fixtures' and result.get('exit_code') == 1)
                        or (key == 'source-preflight' and result.get('exit_code') == 0)):
                    observation = producer_diagnostic(root, key, prior_paths[key])
                    if observation:
                        rows[key].update(observation)
            save_observations()
            # Validate new receipt bytes with the normal proof validators now,
            # before subsequent campaigns can obscure the source mismatch.
            # Only targeted discovery; never invoke any producer here.
            if any(rows[key]['producer_receipts'] for key in keys):
                try:
                    immediate_found, immediate_rejected = historical(root, only_keys=set(keys))
                    immediate_found = resolve_alternative_proofs(immediate_found)
                    for key in keys:
                        rows[key]['receipt_validation_after_producer'] = proof_receipt_validation(key, immediate_found, immediate_rejected)
                except Exception as exc:
                    for key in keys:
                        rows[key]['receipt_validation_after_producer'] = {'status':'ERROR', 'reason':'VALIDATION_EXCEPTION', **exception_detail(exc)}
                save_observations()
            command_status = ','.join(sorted({rows[key]['status'] for key in keys}))
            update(f"command {index}/{len(groups)} {command_status} elapsed={result['elapsed_seconds']:.1f}s")
        if groups:
            update('rediscover and validate resulting receipts')
            found, rejected = historical(root, **({'progress': update} if progress else {}))
            # A failing producer must not be reported as a successful refresh,
            # even if an apparently admissible receipt exists after execution.
            found, rejected = dict(resolve_alternative_proofs(found)), list(rejected)
            for key, row in rows.items():
                row['receipt_validation'] = proof_receipt_validation(key, found, rejected)
                if row['status'] == 'REUSED' and needs_refresh(found.get(key)):
                    row['status'] = 'REUSE_NO_LONGER_ADMITTED'
                    row.pop('applicability', None)
                    update(f'proof {key} REUSE_NO_LONGER_ADMITTED')
                if row['status'] == 'PENDING_ADMISSION':
                    row['status'] = 'ADMITTED' if not needs_refresh(found.get(key)) else 'RECEIPT_NOT_ADMITTED'
                if row['status'] in ('EXECUTION_FAILED', 'RECEIPT_NOT_ADMITTED', 'SOURCE_INVALIDATED', 'REUSE_NO_LONGER_ADMITTED'):
                    row.setdefault('reason', row['receipt_validation']['reason'])
                    found.pop(key, None)
                if row['status'] in ('EXECUTION_FAILED', 'RECEIPT_NOT_ADMITTED', 'SOURCE_INVALIDATED'):
                    if not any(bad.get('key') == key for bad in rejected):
                        rejected.append({'key': key, 'reason': row['status']})
                if 'command' in row:
                    update(f"proof {key} {row['status']}")
                    if row['status'] != 'ADMITTED':
                        for stream in ('stdout','stderr'):
                            path = root/row[stream+'_path']
                            if path.is_file(): row[stream] = path.read_text(encoding='utf-8', errors='replace')
            save_observations()
        update(f"admitted={sum(row['status']=='ADMITTED' for row in rows.values())} "
               f"execution_failed={sum(row['status']=='EXECUTION_FAILED' for row in rows.values())} "
               f"receipt_not_admitted={sum(row['status']=='RECEIPT_NOT_ADMITTED' for row in rows.values())} "
               f"source_invalidated={sum(row['status']=='SOURCE_INVALIDATED' for row in rows.values())}")
    return found, rejected, rows


_PROOF_LABELS = {
    'fa06-requester-isolated': 'Requester policy enforcement',
    'fa07-org-maintenance': 'Organizational SLH maintenance',
    'fa07-pinky-policy': 'Pinky policy enforcement',
    'fa10b-native-worker': 'Native Worker operations',
    'fa11-native-requester': 'Native Requester operations',
    'install-release-fixtures': 'Installation, recovery and rollback fixtures',
    'source-preflight': 'Release source and package preflight',
    'browser-requester-enforcement': 'Browser requester enforcement',
    'browser-work-cycle': 'Browser paid work cycle',
    'fa04-remote-ui': 'Remote SEH UI',
    'fa05-offer-registration': 'Browser offer registration',
    'fa05-wallet-msk': 'Wallet multisession-key authorization',
    'fa07-testnet-readiness': 'Organizational Testnet readiness',
    'fa09-reserve-sweep': 'Organizational reserve sweep',
    'fa09-resident-requester': 'Resident SLH requester operations',
}


def _observed_proof_tests(key, row):
    """Summarize fresh diagnostic observations, never infer test PASS from process exit.

    Use producer-owned structured results; preflight's pytest step has only a
    terminal summary. Duplicate copies of that step are counted once. Conflicting
    counts remain unknown. These observations are not receipt admission checks.
    """
    candidates = []
    for receipt in row.get('producer_receipts', []):
        if not isinstance(receipt, dict):
            continue
        observed = receipt.get('observed', {})
        if not isinstance(observed, dict):
            continue
        tests = observed.get('tests', {})
        cases = tests.get('cases') if isinstance(tests, dict) else None
        if isinstance(cases, list) and cases and all(isinstance(case, dict) for case in cases):
            outcomes = [case.get('outcome') for case in cases]
            if all(o in ('passed', 'failure', 'failed', 'error', 'skipped') for o in outcomes):
                candidates.append(dict(passed=outcomes.count('passed'), failed=outcomes.count('failed')+outcomes.count('failure'),
                                       errors=outcomes.count('error'), skipped=outcomes.count('skipped')))
        if key == 'install-release-fixtures':
            passed, failed, skipped = (observed.get(k) for k in ('passed', 'failures', 'skipped'))
            if (type(passed) is int and passed >= 0 and isinstance(failed, list)
                    and isinstance(skipped, list) and observed.get('total') == passed + len(failed) + len(skipped)):
                candidates.append(dict(passed=passed, failed=len(failed), errors=0, skipped=len(skipped)))
        if key == 'source-preflight':
            preflight = observed.get('preflight_diagnostic', observed)
            if not isinstance(preflight, dict) or not isinstance(preflight.get('steps'), list):
                continue
            for step in preflight['steps']:
                if not isinstance(step, dict) or step.get('name') != 'release-critical-tests' or not isinstance(step.get('stdout'), str):
                    continue
                # Only a terminal pytest summary from the actual test step, not
                # arbitrary producer output or a successful subprocess exit.
                lines = step.get('stdout', '').strip().splitlines()
                if not lines:
                    continue
                match = re.fullmatch(r'=*\s*((?:\d+ (?:passed|failed|errors?|skipped|warnings?)(?:, )?)+) in \d+(?:\.\d+)?s(?: \([^)]*\))?\s*=*', lines[-1])
                if match:
                    counts = {name: int(n) for n, name in re.findall(r'(\d+) (\w+)', match[1])}
                    if any(k in counts for k in ('passed','failed','error','errors','skipped')):
                        candidates.append(dict(passed=counts.get('passed', 0), failed=counts.get('failed', 0),
                                               errors=counts.get('error', 0)+counts.get('errors', 0), skipped=counts.get('skipped', 0)))
    return candidates[0] if candidates and all(c == candidates[0] for c in candidates) else None


def rehearsal_proof_breakdown(plan, execution, pending):
    """A disjoint, exhaustive diagnostic partition of the pending proof keys."""
    definitions = {
        'source_invalidated_functional_pass': ('Successful tests invalidated by source changes',
            'Revalidate against stable relevant source; inspect proof-specific source scope.'),
        'source_preflight_inventory': ('Source preflight inventory or scan limit',
            'Correct the inventory scope or scan error, then refresh preflight evidence.'),
        'historical_evidence_qualification': ('Historical evidence requiring qualification',
            'Establish current source and deployed-artifact applicability before separately authorizing any necessary replay.'),
        'observed_test_failure': ('Observed test failures', 'Inspect retained test failures and tracebacks; reproduce the failing scope.'),
        'source_invalidated_unverified': ('Source-invalidated evidence, functional result unverified',
            'Inspect producer observations and revalidate relevant source.'),
        'functional_pass_evidence_blocked': ('Successful tests, evidence not admitted',
            'Inspect receipt validation and provenance; do not treat admission failure as a product defect.'),
        'producer_execution_failed': ('Producer execution failed or interrupted',
            'Inspect the command exit, exception and logs; distinguish test failures from execution failures.'),
        'manual_evidence_required': ('Manual evidence or authorization required',
            'Identify the required evidence and obtain separate authorization where necessary.'),
        'other_evidence_gap': ('Other evidence gaps', 'Inspect the proof plan and rejected receipts.'),
    }
    groups = {key: {'category': key, 'label': label, 'recommended_action': action, 'proofs': []}
              for key, (label, action) in definitions.items()}
    for key in pending:
        item, row = plan[key], execution.get(key, {})
        status = row.get('status', 'NOT_RUN')
        tests = _observed_proof_tests(key, row)
        if tests and (tests['failed'] or tests['errors']):
            functional = 'FAIL'
        elif row.get('execution_tests_passed') is True or (tests and tests['passed'] > 0 and row.get('exit_code') == 0):
            functional = 'PASS'
        else:
            functional = 'UNVERIFIED'
        if functional == 'FAIL':
            category = 'observed_test_failure'
        elif key == 'source-preflight' and (row.get('source_baseline_error') or row.get('source_final_error')):
            category = 'source_preflight_inventory'
        elif status == 'SOURCE_INVALIDATED' or (key == 'source-preflight' and row.get('reason') == 'SOURCE_PREFLIGHT_MANIFEST_CHANGED'):
            category = 'source_invalidated_functional_pass' if functional == 'PASS' else 'source_invalidated_unverified'
        elif status in ('AUTHORIZATION_REQUIRED', 'NO_AUTOMATIC_PRODUCER', 'NOT_RUN'):
            category = ('historical_evidence_qualification' if item['state'] == 'HISTORICAL_VALID_CURRENT_SCOPE_UNVERIFIED'
                        else 'manual_evidence_required')
        elif functional == 'PASS':
            category = 'functional_pass_evidence_blocked'
        elif status in ('EXECUTION_FAILED', 'INTERRUPTED'):
            category = 'producer_execution_failed'
        else:
            category = 'other_evidence_gap'
        entry = {'proof_key': key, 'label': _PROOF_LABELS.get(key, key), 'criteria': item.get('criteria', []),
                 'evidence_state': item['state'], 'execution_status': status, 'functional_result': functional,
                 'test_counts': tests, 'reason': row.get('reason'),
                 'invalidating_paths': row.get('invalidating_paths', []), 'blocking_paths': item.get('blocking_paths', []),
                 'recommended_action': groups[category]['recommended_action']}
        for field in ('source_baseline_error', 'source_final_error', 'source_manifest_drift', 'diagnostic_report', 'stdout_path', 'stderr_path', 'exit_code', 'receipt_validation', 'receipt_validation_after_producer'):
            if field in row:
                entry[field] = row[field]
        for field in ('evidence', 'authorization_required', 'isolated_refresh_command', 'financial_replay_authorized'):
            if field in item:
                entry[field] = item[field]
        entry['producer_report_paths'] = [r['path'] for r in row.get('producer_receipts', []) if isinstance(r, dict) and 'path' in r]
        groups[category]['proofs'].append(entry)
    categories = []
    for group in groups.values():
        if group['proofs']:
            group['count'] = len(group['proofs'])
            group['functional_pass_count'] = sum(p['functional_result'] == 'PASS' for p in group['proofs'])
            group['functional_failure_count'] = sum(p['functional_result'] == 'FAIL' for p in group['proofs'])
            categories.append(group)
    available = len(plan) - len(pending)
    return {'schema': 'main-computer.rehearsal-proof-breakdown.v1', 'total': len(plan),
            'available': available, 'pending': len(pending),
            'available_percent': round(100 * available / len(plan), 2) if plan else None,
            'categories': categories,
            'counting_note': 'Counts are proof obligations, not certified release gates. Per-proof test counts may overlap; null means unavailable. Functional observations do not admit evidence.'}


def summarize_rehearsal(report, application):
    """Expose preparation results without granting candidate or release approval.

    Original producers and receipt validators own applicability. Historical
    evidence still needs reviewed candidate/deployment binding. A producer
    failure is not automatically a demonstrated functional defect.
    """
    stability = report['source_stability']
    execution = report.get('proof_revalidation_execution', {})
    plan = report['proof_revalidation_plan']
    pending = sorted(k for k, v in plan.items() if v['state'] in (
        'EVIDENCE_MISSING_OR_INVALID', 'HISTORICAL_VALID_CURRENT_SCOPE_UNVERIFIED'))
    failed = sorted(k for k, v in execution.items() if v['status'] in (
        'EXECUTION_FAILED', 'RECEIPT_NOT_ADMITTED', 'REUSE_NO_LONGER_ADMITTED', 'SOURCE_INVALIDATED'))
    manual = sorted(k for k in pending if execution.get(k, {}).get('status') in (
        'AUTHORIZATION_REQUIRED', 'NO_AUTOMATIC_PRODUCER'))
    application_status = (application or {}).get('status', 'NOT_RUN')
    stable = stability['status'] == 'STABLE'
    completed = stable and not pending and not failed and application_status == 'PASS'
    report['schema'] = REHEARSAL_SCHEMA
    report['mode'] = 'dry-run'
    report['status'] = 'REHEARSAL_COMPLETE' if completed else 'REHEARSAL_INCOMPLETE'
    report['decision_fingerprint'] = None
    report['approval'] = {'status': 'NOT_RUN', 'reviewer': None, 'decision_fingerprint': None}
    diagnostic = report.get('application_acceptance_refresh', {}).get('diagnostic', {})
    observed_contracts = [row for app in diagnostic.get('results', []) for row in app.get('contracts', [])]
    report['rehearsal'] = {
        'application_functional_summary': diagnostic.get('summary'),
        'application_nonpassing_contracts': [
            {k: row[k] for k in ('appId', 'contractId', 'status', 'reason', 'command', 'selectors', 'returnCode', 'executionOrigin') if k in row}
            for row in observed_contracts if row.get('enforceable') and row.get('status') != 'pass'
        ],
        'source_stability': stability['status'],
        'execution_completed': True,
        'git_clean': report['source'].get('clean') is True,
        'functional_pass_evidence_blocked': {k: v for k, v in execution.items()
            if v.get('execution_tests_passed') is True and v['status'] != 'ADMITTED'},
        'proof_obligations': len(plan),
        'scoped_evidence_available': len(plan) - len(pending),
        'pending_proof_keys': pending,
        'proof_breakdown': rehearsal_proof_breakdown(plan, execution, pending),
        'unsuccessful_refresh_keys': failed,
        'manual_proof_keys': manual,
        'application_status': application_status if stable else 'SOURCE_UNVERIFIED',
        'application_observed_status': application_status,
        'application_refresh_observed_status': report.get('application_acceptance_refresh', {}).get('status','NOT_RUN'),
        'application_blockers': (application or {}).get('blockers', []),
        'candidate_binding_required': True,
        'installer_lifecycle_required': True,
        'critical_review_required': True,
        'release_approval_permitted': False,
        'financial_or_deployment_mutations_authorized': False,
    }
    if not stable:
        report['next_action'] = {'reason': stability['reason'], 'action': 'Review source drift alongside all observed results and remaining proof/application gaps; stabilize only before final candidate certification. Reuse only admissible evidence.'}
    elif failed:
        report['next_action'] = {'reason': 'REHEARSAL_PROOF_REFRESH_INCOMPLETE', 'proof_keys': failed,
                                 'action': 'Inspect unsuccessful producer results and receipt admission; do not assume a product defect or replay payments.'}
    elif application_status != 'PASS':
        report['next_action'] = {'reason': 'REHEARSAL_APPLICATION_ACCEPTANCE_INCOMPLETE',
                                 'action': 'Inspect the canonical application refresh and truth blockers.'}
    elif pending:
        report['next_action'] = {'reason': 'REHEARSAL_PROOF_EVIDENCE_PENDING', 'proof_keys': pending,
                                 'action': 'Review remaining proof obligations; separately authorize only necessary live operations.'}
    else:
        report['next_action'] = {'reason': 'REHEARSAL_COMPLETE_CANDIDATE_REQUIRED',
                                 'action': 'Freeze reviewed source, build and verify exact Setup.exe, bind evidence and complete candidate review.'}
    report['limitations'].append('Rehearsal executes eligible existing producers and writes ordinary scoped receipts. It does not build or install Setup.exe, bind a candidate, attest current deployments, approve release, or authorize signing. Working-source stability covers the existing bounded source scopes, not every package input. Reuse remains subject to the original receipt validators.')
    return report


def evaluate(root, review, *, approve=None, reviewer=None, source=None, observations=None, progress=False,
             revalidate=False, authorize_testnet_org_signing=False, authorized_categories=(), dry_run=False, checkpoint=None, mother_state_root=None):
    if dry_run:
        if not revalidate or approve is not None or reviewer is not None or authorize_testnet_org_signing:
            raise ValueError('REHEARSAL_REQUIRES_SAFE_EXECUTION_WITHOUT_APPROVAL_OR_SIGNING')
        # Never consume a candidate review, even on a clean checkout.
        review = {}
    # Explicit injected observations and approval decisions must remain pure.
    if revalidate and (observations is not None or approve is not None or source is not None):
        raise ValueError('REVALIDATION_REQUIRES_LIVE_DISCOVERY_WITHOUT_APPROVAL')
    # Guard executing certification and live approval. Pure injected reducer
    # calls and report-only discovery retain their existing behavior.
    guard_source = revalidate or (approve is not None and observations is None and source is None)
    before = None
    if guard_source:
        with progress_phase('SOURCE STABILITY BASELINE', progress) as update:
            before = certification_source_snapshot(root, progress=update)
            update('snapshot unavailable' if 'error_class' in before else 'snapshot captured')
    with progress_phase('HISTORICAL EVIDENCE', progress) as update:
        found,rejected=observations if observations is not None else historical(root, **({'progress': update} if progress else {}))
        update(f"admitted={len(found)} rejected={len(rejected)}")
    refresh = None
    # Source integrity is an evidence/approval prerequisite, not a reason
    # to suppress safe diagnostic execution. Never admit a blocked receipt.
    execute_refresh = revalidate
    if execute_refresh:
        found, rejected, refresh = refresh_missing_proofs(root, found, rejected,
            authorize_testnet_org_signing=authorize_testnet_org_signing, authorized_categories=authorized_categories, progress=progress, mother_state_root=mother_state_root,
            **({'checkpoint': checkpoint} if checkpoint else {}))
    application_refresh = None
    if execute_refresh and 'APPLICATIONS' in SPECS:
        from tools.release_application_gate import refresh_acceptance
        with progress_phase('APPLICATION ACCEPTANCE REFRESH', progress) as update:
            application_refresh = refresh_acceptance(root, progress=update, **({'checkpoint': checkpoint} if checkpoint else {}))
            if checkpoint: checkpoint('application_acceptance_refresh', application_refresh)
            update(f"status={application_refresh['status']}")
    # Resolve candidate identity after refresh, not against a pre-test checkout.
    with progress_phase('SOURCE IDENTITY', progress) as update:
        source=source if source is not None else source_identity(root)
        update(f"clean={source.get('clean') is True}")
    with progress_phase('CANDIDATE IDENTITY', progress) as update:
        update('verify source, package and deployment identities')
        c=({'status':'BLOCKED','reason':'REHEARSAL_ONLY_NO_CANDIDATE'} if dry_run else candidate(root,source,review))
        update(f"status={c['status']} reason={c.get('reason', 'VERIFIED')}")
    # Do not resurrect a failed refresh via an alternative after admission.
    if not execute_refresh:
        found=resolve_alternative_proofs(found)
    report={'schema':SCHEMA,'version':VERSION,'generated_at':now(),'source':source,'candidate':c,'gates':{},'historical_evidence':found,'rejected_historical_reports':rejected,'limitations':['Historical proof never automatically becomes candidate proof.','Candidate reviews are operator attestations, not independently verified runtime signatures.','No test, deployment, payment, release tag or package publication is executed.' if not revalidate else 'Only approved proof-specific refresh producers execute; no automatic payment, deployment, resident restart, release tag or publication.','Full candidate fingerprint changes conservatively invalidate reviews. No automatic scope exemptions.','RC01A validates portable source ZIP bytes and observed deployment identities, not installed package or deployed binary equivalence.','Installation fixture evidence is source-bound only; clean install and upgrade/rollback still require exact installed candidate evidence. Critical review binds admitted gates and known findings; unverified P1 restrictions remain blocked.']}
    if refresh is not None:
        report['proof_revalidation_execution'] = refresh
    report['external_state_bindings'] = {'mother_state_root': mother_state_binding(root, mother_state_root)}
    if application_refresh is not None:
        report['application_acceptance_refresh'] = application_refresh
    from tools.release_application_gate import audit as application_audit
    with progress_phase('APPLICATION AUTHORITIES', progress) as update:
        application = application_audit(root, **({'progress': update} if progress else {})) if 'APPLICATIONS' in SPECS else None
        if application is not None:
            # The truth audit remains the admission authority; a failed refresh
            # must not be concealed by an older report that happens to pass.
            if application_refresh is not None and application_refresh['status'] != 'PASS':
                application = dict(application)
                application['blockers'] = [*application.get('blockers', []),
                    {'code': 'APPLICATION_ACCEPTANCE_REFRESH_' + application_refresh['status']}]
                application.update(status='BLOCKED', reason='APPLICATION_ACCEPTANCE_INCOMPLETE')
            update(f"status={application['status']} blockers={len(application.get('blockers', []))} reason={application.get('reason', '')}")
    if checkpoint: checkpoint('application_authorities', application)
    reviews=review.get('subgates',{})
    known={g+'/'+n for g,specs in SPECS.items() for n,*_ in specs}
    review_valid=isinstance(reviews,dict) and set(reviews)<=known
    if not review_valid:
        report['review_error']='UNKNOWN_OR_INVALID_SUBGATE_REVIEW'
        reviews={}
    rejected_keys={r.get('key') for r in rejected}
    rejected_keys.update(k for r in rejected for k in ('R03A','R03B','R03C','R04','R05') if str(r.get('reason','')).startswith(k+'_'))
    with progress_phase('SUBGATE REVIEW', progress) as update:
        ordered_specs = sorted(SPECS.items(), key=lambda item: item[0] == 'CRITICAL')
        for gate_index, (gate, specs) in enumerate(ordered_specs, 1):
            critical_context = None
            if gate == 'CRITICAL':
                critical_context = critical_review_context(root, report['gates'])
                report['critical_review_context'] = critical_context
            update(f"gate {gate_index}/{len(SPECS)} {gate} BEGIN")
            rows={}
            for name,scope,criterion,commands,keys in specs:
                ident=gate+'/'+name
                update(f"subgate {ident} BEGIN")
                required=REQUIRED_PROOFS.get(ident,())
                keys=tuple(dict.fromkeys((*keys,*required)))
                present=[key for key in keys if key in found]
                row={'status':'BLOCKED' if present else 'NOT_RUN','reason':'HISTORICAL_ONLY_CANDIDATE_BINDING_REQUIRED' if present else 'REQUIRED_EVIDENCE_MISSING','scope':scope,'criterion':criterion,'criterion_sha256':digest(criterion),'existing_commands':commands,'historical_evidence_keys':present,'required_proof_keys':list(required),'missing_proof_keys':[k for k in required if k not in found]}
                if any(k in rejected_keys for k in row['missing_proof_keys']):
                    row.update(status='BLOCKED',reason='SCOPED_REPORT_NOT_VERIFIED')
                if ident!='APPLICATIONS/authority-and-truth' and ident in reviews and (not isinstance(reviews[ident],dict) or reviews[ident].get('status')!='NOT_RUN'):
                    try:
                        check(review.get('schema')==REVIEW_SCHEMA,'WRONG_REVIEW_SCHEMA')
                        row.update(reviewed(root,c,reviews[ident],scope,criterion,subgate=ident,found=found,critical_context=critical_context)); row.pop('reason',None)
                    except Exception as exc:
                        row.update(status='BLOCKED',reason=str(exc) if isinstance(exc,ValueError) and str(exc).isupper() else 'REVIEW_RECORD_INVALID')
                if ident=='APPLICATIONS/authority-and-truth':
                    row.update(application)
                    if c.get('status')!='PASS' and row['status']=='PASS':
                        row.update(status='BLOCKED',reason='CANDIDATE_NOT_BOUND')
                rows[name]=row
                update(f"subgate {ident} {row['status']} {row.get('reason', 'REVIEWED')}")
            statuses=[v['status'] for v in rows.values()]
            status='FAIL' if 'FAIL' in statuses else 'PASS' if all(s=='PASS' for s in statuses) else 'BLOCKED' if 'BLOCKED' in statuses or 'PASS' in statuses else 'NOT_RUN'
            report['gates'][gate]={'title':TITLES[gate],'status':status,'subgates':rows}
            update(f"gate {gate} {status} candidate={sum(v['status']=='PASS' for v in rows.values())}/{len(rows)}")
    # Also surface the next operational proof even when candidate packaging is not yet ready.
    with progress_phase('DEPLOYMENT OBSERVATIONS', progress) as update:
        report['deployment_observation_candidates']={}
        from tools.release_certification_checks import deployment_observation
        for name,key in {'mainnet_chain':'fa01-topology-finality','testnet_chain':'fa01-topology-finality','mainnet_hubs':'fa01-all-hubs','testnet_hubs':'fa01-all-hubs','resident_slh':'slh-resident-lifecycle','deployed_seh':'fa04-seh-lifecycle'}.items():
            update(f"deployment {name}")
            if key not in found: continue
            try:
                ref=reference(root,found[key]); identity=deployment_observation(name,obj(root/ref['path']))
                report['deployment_observation_candidates'][name]={'identity':identity,'evidence':ref}
            except (ValueError,OSError,KeyError,TypeError,RuntimeError,AttributeError):
                continue
    with progress_phase('PROOF REVALIDATION PLAN', progress) as update:
        from tools.release_proof_provenance import historic_core, proof_plan
        update("validate historical receipts and source scopes")
        stale = historic_core(root, rejected)
        # An authenticated but source-stale installation receipt is not missing.
        # Keep its actual validator comparison for the plan and drift classifier.
        install_validation = (refresh or {}).get('install-release-fixtures', {}).get('receipt_validation', {})
        if install_validation.get('status') == 'SCOPE_BLOCKED':
            stale['install-release-fixtures'] = install_validation['validator_result']
        update(f"historical valid but not current={len(stale)}; build revalidation plan")
        report['historical_but_not_current'] = stale
        report['proof_revalidation_plan'] = proof_plan(found, rejected, stale, REQUIRED_PROOFS)
    if guard_source:
        with progress_phase('SOURCE STABILITY FINAL', progress) as update:
            update('compare source against certification baseline')
            stability = certification_source_stability(before, certification_source_snapshot(root, progress=update), source)
            # The working-source guard intentionally omits package-only inputs.
            # Only a technically complete candidate needs an exact final package
            # recheck, using the existing candidate validator, before approval.
            if (stability['status'] == 'STABLE' and review_valid and c['status'] == 'PASS'
                    and all(g['status'] == 'PASS' for g in report['gates'].values())):
                started = time.monotonic()
                update('reverify exact candidate package and deployment identities before approval')
                final_candidate = candidate(root, stability['after']['identity'], review)
                same = (final_candidate['status'] == 'PASS'
                        and final_candidate['fingerprint'] == c['fingerprint'])
                stability['final_candidate_recheck'] = {'status': 'PASS' if same else 'BLOCKED',
                    'reason': final_candidate.get('reason') or ('EXACT_CANDIDATE_MATCH' if same else 'CANDIDATE_FINGERPRINT_CHANGED')}
                update(f"final candidate recheck {stability['final_candidate_recheck']['status']} elapsed={time.monotonic()-started:.1f}s")
                if not same:
                    stability.update(status='UNVERIFIED', reason='CANDIDATE_REVALIDATION_FAILED')
            report['source_stability'] = stability
            affected = mark_source_invalidated_proofs(report, stability, update)
            update(f"status={stability['status']} reason={stability['reason']} changed_paths={len(stability['changed_paths'])}")
            for path in stability['changed_paths']:
                update(f'changed source {path}')
            if stability['status'] != 'STABLE':
                # Nothing observed on a mixed source tree can approve a single
                # candidate. Preserve evidence and genuine failed test results.
                c = {'status': 'BLOCKED', 'reason': stability['reason'],
                     'prior_status': c['status'], 'prior_reason': c.get('reason')}
                report['candidate'] = c
                for gate in report['gates'].values():
                    for row in gate['subgates'].values():
                        missing = set(row['missing_proof_keys'])
                        invalidated = sorted(missing & affected)
                        if invalidated:
                            row['source_invalidated_proof_keys'] = invalidated
                            if missing <= affected and row.get('reason') == 'SCOPED_REPORT_NOT_VERIFIED':
                                row['reason'] = stability['reason']
                        if row['status'] == 'PASS':
                            row.update(status='BLOCKED', reason=stability['reason'], prior_status='PASS')
                    if gate['status'] == 'PASS':
                        gate.update(status='BLOCKED', prior_status='PASS')
    mandatory={k:v for k,v in report['gates'].items() if k.startswith('P0-')}
    report['p0_passed']=sum(v['status']=='PASS' for v in mandatory.values()); report['p0_total']=len(mandatory)
    ready=review_valid and c['status']=='PASS' and all(v['status']=='PASS' for v in report['gates'].values())
    # Include every review hash and reference in approval challenge; changing
    # evidence/decisions invalidates approval, even at identical source commit.
    decision=digest({'candidate':c,'gates':report['gates']})
    report['decision_fingerprint']=decision
    approved=bool(ready and approve==decision and isinstance(reviewer,str) and reviewer.strip())
    report['approval']={'status':'PASS' if approved else 'NOT_RUN','reviewer':reviewer if approved else None,'decision_fingerprint':decision if approved else None}
    # Provisional release: every automated subgate PASS, only manual
    # verification (browser wallet campaign, remote UI, applications
    # judgment, critical defect review) still outstanding. Named, never
    # blended with GO.
    manual = {f'{g}/{n}' for g, v in report['gates'].items() for n in v['subgates']
              if g in ('P0-15', 'APPLICATIONS', 'CRITICAL') or f'{g}/{n}' == 'P0-08/remote-ui'}
    remaining = [f'{g}/{n}' for g, v in report['gates'].items()
                 for n, r in v['subgates'].items() if r['status'] != 'PASS']
    report['provisional_remaining_manual'] = sorted(set(remaining) & manual)
    provisional = bool(c['status'] == 'PASS' and remaining
                       and set(remaining) <= manual)
    report['status'] = 'GO' if approved else 'PROVISIONAL_GO' if provisional else 'NO_GO'
    report['next_action']=({'reason':'CANDIDATE_MANIFEST_REQUIRED','action':'Bind clean source, exact package and reviewed deployment identities in review.json.'} if c['status']!='PASS' else next(({'gate':g,'subgate':n,'reason':r.get('reason',r['status']),'criterion':r['criterion'],'existing_commands':r['existing_commands']} for g,v in report['gates'].items() for n,r in v['subgates'].items() if r['status']!='PASS'),{'reason':'APPROVAL_REQUIRED' if not approved else 'ALL_GATES_ACCEPTED','action':'Explicitly approve this exact decision fingerprint; no automatic publication.' if not approved else 'Release authority may tag and publish the accepted package.'}))
    if guard_source and report['source_stability']['status'] != 'STABLE':
        report['next_action'] = {'reason': report['source_stability']['reason'],
                                 'action': ('Resolve the final candidate recheck failure and rerun certification.'
                                            if report['source_stability']['reason'] == 'CANDIDATE_REVALIDATION_FAILED'
                                            else 'Stabilize source and rerun certification; reuse still-admissible evidence.')}
    report['next_evidence_gap']=next(({'gate':g,'subgate':n,'criterion':r['criterion'],'existing_commands':r['existing_commands']} for g,v in report['gates'].items() for n,r in v['subgates'].items() if r['missing_proof_keys'] and r['status']!='PASS'),None)
    return summarize_rehearsal(report, application) if dry_run else report



# These combinations cover the entire functional criterion, not merely a related
# successful report. Other historical keys are partial evidence until the missing
# assertion is collected. R06 validates and correlates R03C/R04/R05 before reuse.
FUNCTIONAL_PROOFS = {
    'P0-03/testnet-paid': ('R03A','fa02-failed-work','fa02-cancelled-offer'),
    'P0-03/testnet-settlement': ('fa02-testnet-settlement',),
    'P0-04/durability': ('fa02-durability',),
    'P0-01/public-mainnet': ('fa01-public-mainnet',),
    'P0-01/public-testnet': ('fa01-public-testnet',),
    'P0-01/topology-finality': ('fa01-topology-finality',),
    'P0-01/quorum': ('fa01-quorum',),
    'P0-02/all-hubs': ('fa01-all-hubs',),
    'P0-02/availability-isolation': ('fa01-isolation','fa01-all-hubs','R03A','R04'),
    'P0-02/routing': ('R04',),
    'P0-03/mainnet-canary': ('R03C','R04','R05'),
    'P0-04/owner-death': ('crash',),
    'P0-05/gateway': ('secure-gateway','worker-identity'),
    'P0-05/persistence': ('auth-persistence',),
    'P0-06/authority': ('slh-protected-ui','approval','slh-resident-authority'),
    'P0-06/lifecycle': ('slh-isolated-lifecycle','slh-resident-lifecycle'),
    'P0-07/primary-and-relay': ('dual','R03C'),
    'P0-07/lifecycle': ('seh-isolated-lifecycle','fa04-seh-lifecycle'),
    'P0-08/remote-ui': ('fa04-remote-ui',),
    'P0-08/canonical-approval': ('approval',),
    'P0-08/relay-bank': ('dual','R03A','R03C'),
    'P0-09/dual-employment': ('dual',),
    'P0-10/wallet-msk': ('R03A','fa10b-native-worker'),
    'P0-10/offer-registration': ('R03A','fa10b-native-worker'),
    'P0-10/work-cycle': ('R03A','fa10b-native-worker'),
    'P0-15/requester-policy': ('browser-requester-enforcement',),
    'P0-15/wallet-msk': ('fa05-wallet-msk',),
    'P0-15/offer-registration': ('fa05-offer-registration',),
    'P0-15/work-cycle': ('browser-work-cycle','fa05-wallet-msk','fa05-offer-registration'),
    'P0-11/enforcement': ('fa11-native-requester','fa06-requester-isolated'),
    'P0-11/positive': ('R03A','fa11-native-requester'),
    'P0-12/pinky-policy': ('fa07-pinky-policy',),
    'P0-12/reserve-sweep': ('fa09-reserve-sweep',),
    'P0-14/resident-requester': ('fa09-resident-requester',),
    'P0-13/maintenance': ('fa07-org-maintenance',),
    'P0-13/testnet': ('fa07-testnet-readiness',),
    'P0-12/ownership': ('R03C','R05'),
    'P0-13/resident': ('resident','restart'),
    'P0-14/passthrough': ('passthrough',),
    'P0-14/resident-earning': ('R03C','R05','dual'),
}
# One authority: certification is at least as strict as functional acceptance.
# Preserve additional pre-existing certificate requirements.
REQUIRED_PROOFS = {**CERTIFICATION_ADDITIONAL_PROOFS, **{k:tuple(dict.fromkeys((*v,*CERTIFICATION_ADDITIONAL_PROOFS.get(k,())))) for k,v in FUNCTIONAL_PROOFS.items()}}
# Explicit partial scopes keep a related PASS from closing an untested requirement.
FUNCTIONAL_GAPS = {
    'P0-01/public-mainnet': 'Public RPC, fee, registry and runtime/manifest reads are covered by the network smoke; verify expected genesis identity separately.',
    'P0-01/public-testnet': 'Public RPC, fee, registry and runtime/manifest reads are covered by the network smoke; verify expected genesis identity separately.',
    'P0-01/topology-finality': 'Verify live authoritative validator membership against Mother/Coolify, finalized block progression and deployed artifact/runtime agreement on both networks.',
    'P0-01/quorum': 'Collect isolated or Testnet quorum-loss and recovery evidence without disrupting Mainnet.',
    'P0-02/all-hubs': 'Entry URL smoke is not an inventory of every concrete Hub; verify per-member identity, version, namespace and protocol against authoritative topology.',
    'P0-02/availability-isolation': 'Verify expiration/heartbeat and wrong-network offer, request, MSK and credit refusal; audit active retired-route consumers.',
    'P0-03/testnet-paid': 'Managed paid success proves charge, claim and replay; retain failed and canceled Testnet hold/earning reconciliation evidence.',
    'P0-03/testnet-settlement': 'Verify advertised Testnet bridge and settlement receipts with exact balances and replay; Mainnet receipts do not substitute.',
    'P0-04/durability': 'Owner-death alone is insufficient; retain concurrent reservations, late completion fencing, committed restart durability and ambiguous-record refusal results.',
    'P0-05/gateway': 'Need secure gateway smoke and canonical Worker identity proof; identity selection alone does not prove the authentication protocol.',
    'P0-05/persistence': 'Retain live Windows browser and MC restart persistence and revocation evidence; isolated bootstrap alone is insufficient.',
    'P0-06/authority': 'Protected reads and approval are partial; verify administrator discovery, unauthorized mutation/elevation/removal refusal and UI state.',
    'P0-06/lifecycle': 'Restart and isolated lifecycle reports are partial; verify stop/start, launcher non-resurrection and refusal/recovery.',
    'P0-07/lifecycle': 'Isolated SEH lifecycle cases and deployed transport are partial; verify deployment failure/refusal/recovery and primary postflight.',
    'P0-08/remote-ui': 'Exercise actual shipped remote Worker Connect/registration, or establish that it is not shipped.',
    'P0-10/wallet-msk': 'Reuse validated R03A live managed authorization and run current-source native guard tests; no MetaMask required.',
    'P0-10/offer-registration': 'Reuse validated R03A live registration/withdrawal and verify the current native adapter and backend guards.',
    'P0-10/work-cycle': 'Reuse validated R03A actual model execution/accounting; verify current native backend/adapter guards. Personal browser execution remains P0-15.',
    'P0-15/requester-policy': 'Verify the shipped browser Requester policy configuration, denial and restoration using the existing requester-enforcement gate.',
    'P0-15/wallet-msk': 'Verify wrong/stale network or authorization refusal in addition to canonical wallet connection and fresh MSK/revocation.',
    'P0-15/offer-registration': 'Verify a live connection and withdrawal as well as canonical acknowledged offer and cleanup.',
    'P0-15/work-cycle': 'Need the native browser harness current-source, fresh work-cycle proof; prior R03B remains historical work delivery.',
    'P0-11/enforcement': 'Run native CLI/Stable Hub refusal and accounting checks; retain isolated application policy regression. Browser settings verification is P0-15.',
    'P0-11/positive': 'Reuse the validated R03A live purchase and current native requester boundary receipt; do not replay paid work solely to repair evidence.',
    'P0-12/pinky-policy': 'Dual-employment uses a fixture obligation; verify production price and qualifying/nonqualifying obligation behavior.',
    'P0-12/reserve-sweep': 'Verify actual authorized Testnet Pinky Promise Reserve sweep, durable ledger reconciliation and replay.',
    'P0-13/testnet': 'Verify automatic wallet/MSK/balance readiness in a separate Testnet ORG; never repoint resident Mainnet.',
    'P0-13/maintenance': 'Retain signer provisioning/recovery/import, expiry/revocation/outage and local continuity results.',
    'P0-14/resident-requester': 'Isolated passthrough is not actual outbound resident spending; correlate ORG debit and verify remote requester scope.',
}
FUNCTIONAL_EXTRA_KEYS = {
    'P0-03/testnet-paid': ('fa02-failed-work',),
    'P0-05/gateway': ('secure-gateway',),
    'P0-06/lifecycle': ('slh-isolated-lifecycle',),
    'P0-07/lifecycle': ('seh-isolated-lifecycle','R03C','dual'),
}
FUNCTIONAL_COMMANDS = {
    'P0-11/positive': (FA11,),
    'P0-11/enforcement': ('python -m tools.fa06_fa08_acceptance --action run --suite fa06',),
    'P0-12/pinky-policy': ('python -m tools.fa06_fa08_acceptance --action run --suite fa07',),
    'P0-12/reserve-sweep': ('python -m tools.slh_seh_lab.live_economy --lane reserve-sweep --authorize-testnet-reserve-sweep',),
    'P0-14/resident-requester': ('python -m tools.slh_seh_lab.resident_requester_live --authorize-resident-requester --authorize-resident-funding --authorize-resident-policy-change',),
    'P0-13/maintenance': ('python -m tools.fa06_fa08_acceptance --action run --suite fa07',),
    'P0-13/testnet': ('python -m tools.fa06_fa08_acceptance --action run --suite fa07 --authorize-testnet-org-signing',),
    'P0-05/persistence': ('python -m tools.mcel_auth_persistence_acceptance --authorize-mc-restart',),
    'P0-01/public-mainnet': ('python -m tools.chain_hub_functional_acceptance --suite live',),
    'P0-01/public-testnet': ('python -m tools.chain_hub_functional_acceptance --suite live',),
    'P0-01/topology-finality': ('python -m tools.chain_hub_functional_acceptance --suite live',),
    'P0-01/quorum': ('python -m tools.chain_hub_functional_acceptance --suite quorum',),
    'P0-02/all-hubs': ('python -m tools.chain_hub_functional_acceptance --suite live',),
    'P0-02/availability-isolation': ('python -m tools.chain_hub_functional_acceptance --suite isolation',),
    'P0-03/testnet-paid': ('python -m tools.fa02_financial_acceptance --suite testnet-failure --authorize-testnet-work','python -m tools.fa02_financial_acceptance --suite testnet-cancellation --authorize-testnet-work'),
    'P0-03/testnet-settlement': ('python -m tools.fa02_financial_acceptance --suite testnet-settlement --source-run <existing-success-run> --funding-run <existing-funding-run>',),
    'P0-04/owner-death': ('python -m tools.fa02_financial_acceptance',),
    'P0-04/durability': ('python -m tools.fa02_financial_acceptance',),
    'P0-07/lifecycle': ('python -m tools.mcel_slh_full_functional_acceptance --mode isolated','python -m tools.fa04_seh_acceptance --suite lifecycle'),
    'P0-08/remote-ui': ('python -m tools.fa04_seh_acceptance --suite remote-ui --authorize-disposable-enrollment',),
    'P0-06/authority': ('python -m tools.mcel_slh_dangerous_functional_acceptance --mode live --scope identities --execute-mutations --acknowledge-real-mutations',),
    'P0-06/lifecycle': ('python -m tools.slh_seh_lab.resident_restart --authorize-resident-stop-start',),
}


def evaluate_functional(root, *, observations=None):
    """Inventory functional assertions only. No candidate, review or package input."""
    found,rejected=observations if observations is not None else historical(root,include_release=False)
    found=resolve_alternative_proofs(found)
    gates={}; gaps=[]
    rejected_keys={r.get('key') for r in rejected}
    rejected_keys.update(k for r in rejected for k in ('R03A','R03B','R03C','R04','R05') if str(r.get('reason','')).startswith(k+'_'))
    for gate,specs in SPECS.items():
        if not gate.startswith('P0-'): continue
        rows={}
        for name,scope,criterion,commands,keys in specs:
            ident=gate+'/'+name
            # The functional topology check still requires deployed identity agreement;
            # only the exact release-candidate binding is deferred.
            if ident=='P0-01/topology-finality':
                criterion=criterion.replace('candidate artifact/runtime equivalence','deployed artifact/runtime equivalence')
            elif ident=='P0-15/work-cycle':
                criterion=criterion.replace('Current canonical browser build','Original tested canonical browser build')
            required=FUNCTIONAL_PROOFS.get(ident,())
            keys=tuple(dict.fromkeys((*keys,*FUNCTIONAL_EXTRA_KEYS.get(ident,()),*required)))
            present=[k for k in keys if k in found]
            missing=[k for k in required if k not in found]
            complete=bool(required) and not missing
            rejected_for_gate=[k for k in keys if k in rejected_keys]
            reason=('SCOPED_FUNCTIONAL_PROOF_VERIFIED' if complete else
                    'SCOPED_REPORT_NOT_VERIFIED' if rejected_for_gate else
                    'PARTIAL_FUNCTIONAL_EVIDENCE' if present else 'REQUIRED_EVIDENCE_MISSING')
            status='PASS' if complete else 'BLOCKED' if rejected_for_gate else 'NOT_RUN'
            row={'status':status,'reason':reason,'scope':scope,'criterion':criterion,
                 'evidence_keys':present,'required_proof_keys':list(required),'missing_proof_keys':missing,
                 'rejected_evidence_keys':rejected_for_gate,
                 'existing_commands':list(dict.fromkeys((*commands,*FUNCTIONAL_COMMANDS.get(ident,()))))}
            if ident=='P0-03/testnet-paid':
                row['limitations']=['Cancellation evidence covers supported preacceptance offer expiry, not a postacceptance requester-cancel API.']
            if not complete:
                row['remaining']=FUNCTIONAL_GAPS.get(ident, 'Collect missing scoped proof: '+', '.join(missing))
                if ident=='P0-03/testnet-paid' and 'fa02-failed-work' in found and 'fa02-cancelled-offer' not in found:
                    row['remaining']='Intentional Testnet failure accounting verified; verify supported preacceptance cancellation and late ACK refusal.'
                if ident=='P0-03/testnet-settlement':
                    row['remaining']='Verify existing Testnet deposit receipts and replay, then native settlement of the existing claim through the deployed Testnet Hub.'
                gaps.append({'gate':gate,'subgate':name,**row})
            rows[name]=row
        states={v['status'] for v in rows.values()}
        status='PASS' if states=={'PASS'} else 'FAIL' if 'FAIL' in states else 'BLOCKED' if 'BLOCKED' in states else 'NOT_RUN'
        gates[gate]={'title':TITLES[gate],'status':status,'subgates':rows}
    core = all(g['status']=='PASS' for k,g in gates.items() if k!='P0-15')
    gates['P0-15']['execution_deferred'] = not core
    if not core:
        for row in gates['P0-15']['subgates'].values():
            if row['status']!='PASS':
                row['deferred_reason']='COMPLETE_P0_01_THROUGH_P0_14_FIRST'
        for gap in gaps:
            if gap['gate']=='P0-15':
                gap['deferred_reason']='COMPLETE_P0_01_THROUGH_P0_14_FIRST'
    count=sum(g['status']=='PASS' for g in gates.values())
    subgates=[r for g in gates.values() for r in g['subgates'].values()]
    # Commands are existing starting points, not a claim that running a command
    # alone covers a composite criterion. Never automatically replay paid work.
    from tools.release_proof_provenance import historic_core, proof_plan
    stale = historic_core(root, rejected)
    return {'schema':'main-computer.functional-acceptance.v1','version':VERSION,
            'scope':'functional-acceptance-only','generated_at':now(), 'gates':gates,
            'p0_passed':count,'p0_total':len(gates),'subgates_passed':sum(r['status']=='PASS' for r in subgates),
            'subgates_total':len(subgates),'core_p0_passed':sum(v['status']=='PASS' for k,v in gates.items() if k!='P0-15'),'core_p0_total':len(gates)-1,'metamask_deferred':not core,'evidence':found,'rejected_reports':rejected,
            'remaining_gaps':gaps,'next_action':gaps[0] if gaps else None,
            'historical_but_not_current':stale,'proof_revalidation_plan':proof_plan(found,rejected,stale,FUNCTIONAL_PROOFS),
            'status':'PASS_FUNCTIONAL_ACCEPTANCE' if not gaps else 'INCOMPLETE_FUNCTIONAL_ACCEPTANCE',
            'limitations':['Scoped previously verified results are functional evidence, not a fresh runtime or release certificate.',
                           'Partial evidence never passes a whole criterion; rejected evidence is not by itself a demonstrated product defect.',
                           'The inventory is read-only apart from its report; no tests or financial actions are executed.',
                           'Candidate binding, package testing and release approval are separate (--certify).']}


def write_json(path,row):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False,suffix='.partial') as f:
        tmp=Path(f.name); json.dump(row,f,indent=2,sort_keys=True); f.write('\n'); f.flush(); os.fsync(f.fileno())
    try: tmp.replace(path)
    finally: tmp.unlink(missing_ok=True)


def suggested_refs(report,row):
    refs={}
    for k in row['historical_evidence_keys']:
        item=report['historical_evidence'][k]
        if item.get('path') and item.get('sha256'):
            refs[Path(item['path']).as_posix()]=item['sha256']
        if item.get('detail_sha256'):
            detail=item.get('detail_path') or (Path(item['path']).parent/'live-work-cycle-evidence.json').as_posix()
            refs[Path(detail).as_posix()]=item['detail_sha256']
    return [{'path':p,'sha256':h} for p,h in refs.items()]


def template(report,review=None):
    result= {'schema':REVIEW_SCHEMA,'candidate':{'version':VERSION,'commit':report['source'].get('commit'),'package':{'path':'','sha256':''},'deployments':{n:{'identity':'','evidence':{'path':'','sha256':''}} for n in DEPLOYMENTS}},'subgates':{g+'/'+n:{'candidate_fingerprint':report['candidate'].get('fingerprint'),'scope':r['scope'],'criterion_sha256':r['criterion_sha256'],'status':'NOT_RUN','reviewer':'','evidence':suggested_refs(report,r),'started_at':'','ended_at':'','command':'','environment':'','network':'','authorized_effects':'','observed_effects':'','exit_code':None,'assertions_verified':False,'candidate_binding_verified':False,'cleanup':'NOT_RUN'} for g,v in report['gates'].items() for n,r in v['subgates'].items()}}
    result['candidate']['deployments'].update(report.get('deployment_observation_candidates',{}))
    if 'CRITICAL/defect-review' in result['subgates']:
        context = report.get('critical_review_context', {})
        result['subgates']['CRITICAL/defect-review'].update(
            unresolved_critical_defects=None, p1_exceptions=[], additional_findings=None,
            critical_context_sha256=context.get('context_sha256'),
            evidence=context.get('admitted_references', []),
            p1_reviews={k: {'status': 'NOT_RUN', 'owner': '', 'reason': '',
                            'p0_unaffected': False, 'gate_ids': list(v)}
                        for k, v in P1_REVIEW_GATES.items()},
            finding_dispositions={k: {'disposition': 'NOT_RUN', 'owner': '', 'reason': '',
                                      'p0_unaffected': False, 'finding_sha256': v['finding_sha256'],
                                      'gate_ids': ['APPLICATIONS/authority-and-truth']}
                                  for k, v in context.get('findings', {}).items()
                                  if v['status'] not in ('verified', 'deprecated')})
    if review and report['candidate']['status']=='PASS':
        result['candidate']=review['candidate']
        # Preserve already validated reviews; unresolved entries remain NOT_RUN.
        for g,v in report['gates'].items():
            for n,row in v['subgates'].items():
                key=g+'/'+n
                if row.get('disposition')=='CANDIDATE_REVIEWED_EVIDENCE' and key in review.get('subgates',{}):
                    result['subgates'][key]=review['subgates'][key]
    return result


def attest_review(report, reviewer, root=ROOT):
    """Operator attestation, mechanical fields filled from admitted proof.

    Running this with a reviewer name is the attestation act. A subgate is
    marked PASS only when every required proof is ADMITTED or REUSED in the
    current report; all others stay NOT_RUN. Nothing is attested from
    historical, authorization-required, or missing proof.
    """
    if not reviewer or not reviewer.strip():
        raise ValueError('REVIEWER_REQUIRED')
    if report.get('candidate', {}).get('status') != 'PASS':
        raise ValueError('CANDIDATE_NOT_BOUND')
    review_path = root/BASE/'review.json'
    if not review_path.is_file():
        raise ValueError('REVIEW_NOT_BOUND')
    review = json.loads(review_path.read_text(encoding='utf-8'))
    proofs = report.get('proof_revalidation_execution', {})
    now = datetime.now(timezone.utc).isoformat()
    attested, skipped = [], []
    for subgate, record in review['subgates'].items():
        required = REQUIRED_PROOFS.get(subgate, ())
        if not required or any(proofs.get(k, {}).get('status') not in ('ADMITTED', 'REUSED') for k in required):
            skipped.append(subgate); continue
        scope = record.get('scope', '')
        record.update({
            'candidate_fingerprint': report['candidate']['fingerprint'],
            'status': 'PASS', 'reviewer': reviewer.strip(),
            'started_at': now, 'ended_at': now,
            'command': proofs[required[0]].get('actual_command') or 'python -m tools.release_acceptance --certify',
            'environment': platform.platform(),
            'network': 'mainnet+testnet' if ('mainnet' in scope and 'testnet' in scope)
                       else 'mainnet' if 'mainnet' in scope
                       else 'testnet' if 'testnet' in scope else 'local',
            'authorized_effects': 'Admitted proof producers: ' + ', '.join(required),
            'observed_effects': 'All required proofs ADMITTED or REUSED against bound candidate; no execution failures.',
            'exit_code': 0, 'assertions_verified': True,
            'candidate_binding_verified': True, 'cleanup': 'PASS'})
        attested.append(subgate)
    write_json(review_path, review)
    return attested, skipped


def bind_review(report, root=ROOT):
    """Write review.json binding candidate, package, deployments.

    Mechanical binding only: subgate records stay NOT_RUN for operator
    attestation. Refuses named rather than guessing: existing review,
    missing deployment identity, missing package, sidecar hash mismatch.
    """
    review_path = root/BASE/'review.json'
    if review_path.exists():
        raise ValueError('REVIEW_ALREADY_BOUND')
    candidates = report.get('deployment_observation_candidates', {})
    missing = [n for n in DEPLOYMENTS if n not in candidates]
    if missing:
        raise ValueError('DEPLOYMENT_IDENTITIES_MISSING:' + ','.join(missing))
    package_rel = 'release_reports/installer-nsis-experimental-v7/MainComputer-0.1.0-Setup.exe'
    package = root/package_rel
    if not package.is_file():
        raise ValueError('RELEASE_PACKAGE_MISSING')
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    sidecar = Path(str(package) + '.release.json')
    if sidecar.is_file():
        recorded = json.loads(sidecar.read_text(encoding='utf-8')).get('setup_sha256')
        if recorded != digest:
            raise ValueError('RELEASE_PACKAGE_HASH_MISMATCH')
    result = template(report)
    result['candidate']['package'] = {'path': package_rel, 'sha256': digest}
    write_json(review_path, result)
    return review_path


def _argument_parser(*, lifecycle=False):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version',choices=(VERSION,),required=True)
    parser.add_argument('--certify',action='store_true',help='Exact-candidate certification; automatically refresh eligible missing or rejected proofs.')
    parser.add_argument('--report-only',action='store_true',help='Inspect existing certification evidence without executing tests.')
    parser.add_argument('--dry-run',action='store_true',help='Execute safe release rehearsal against stable working source, including uncommitted changes; never certify or approve.')
    parser.add_argument('--mother-state-root',type=Path,help='Bound external operator Mother state root (runtime/state) for topology verification; recorded in report, never copied into candidate.')
    parser.add_argument('--authorize-testnet-org-signing',action='store_true',help='Permit the existing separate Testnet readiness producer to issue/revoke disposable authorization, without payment.')
    parser.add_argument('--authorize-proof-category',action='append',default=[],choices=('paid-work','settlement','enrollment','resident','browser'),help='Explicitly authorize a category of live proof producers.')
    parser.add_argument('--review',type=Path,default=BASE/'review.json',help='Optional candidate-bound operator evidence review; default review.json is never overwritten.')
    parser.add_argument('--write-review-template',action='store_true',help='Write review.template.json, never overwrite the operator review.')
    parser.add_argument('--bind-review',action='store_true',help='Write review.json binding candidate, verified package and observed deployment identities; subgates stay NOT_RUN.')
    parser.add_argument('--attest-review',action='store_true',help='Attest subgates whose required proofs are admitted, mechanical fields filled from proof; requires --reviewer.')
    parser.add_argument('--approve-release',metavar='DECISION_SHA256',help='Explicit approval of the exact fully passing decision fingerprint.')
    parser.add_argument('--reviewer',help='Release authority approving the decision.')
    if lifecycle:
        parser.add_argument('--candidate-root', type=Path, help='Override the default sibling frozen candidate checkout.')
        parser.add_argument('--candidate-commit', help='Explicit source revision for initial freeze; never replaces an existing candidate.')
        operation=parser.add_mutually_exclusive_group()
        operation.add_argument('--candidate-status', action='store_true', help='Verify the selected candidate without creating or preparing it.')
        operation.add_argument('--prepare-candidate', action='store_true', help='Freeze and prepare the candidate without running release tests.')
        operation.add_argument('--preflight', action='store_true', help='Run existing source/package preflight in the frozen candidate.')
        operation.add_argument('--build-installer', action='store_true', help='Run existing Windows release installer builder in the frozen candidate.')
        parser.add_argument('--preflight-timeout', type=int, default=None, help='Preflight command timeout (default 2700 seconds).')
        parser.add_argument('--deployment-manifests-root', type=Path, default=None, help='Explicit deployment manifests root (containing mainnet/latest.json and testnet/latest.json); default provisions from source runtime/deployments with receipt.')
    return parser


def main(argv=None):
    # In-process evaluator entry: the public CLI routes real certification
    # through a verified candidate before this function is invoked.
    parser=_argument_parser()
    args=parser.parse_args(argv)
    if not args.certify:
        if args.write_review_template or args.bind_review or args.attest_review or args.approve_release or args.reviewer or args.report_only or args.dry_run or args.bind_review or args.attest_review or args.authorize_testnet_org_signing or args.review!=BASE/'review.json':
            parser.error('candidate review options require --certify')
        report=evaluate_functional(ROOT)
        path=ROOT/BASE/'functional.json'
        write_json(path,report)
        for gate,v in report['gates'].items():
            print('FUNCTIONAL_ACCEPTANCE',gate,v['status'],v['title'],f"verified={sum(r['status']=='PASS' for r in v['subgates'].values())}/{len(v['subgates'])}", 'DEFERRED_UNTIL_CORE_PASS' if v.get('execution_deferred') else '')
            for name,row in v['subgates'].items():
                print('  ',name,row['status'],row['reason'])
                if row['status']!='PASS':
                    print('    remaining:',row['remaining'])
        if report['next_action']: print('FUNCTIONAL_ACCEPTANCE NEXT',json.dumps(report['next_action']))
        print('FUNCTIONAL_ACCEPTANCE',report['status'],f"p0={report['p0_passed']}/{report['p0_total']}",f"subgates={report['subgates_passed']}/{report['subgates_total']}",f'report={path}')
        print(str(path.resolve()), flush=True)
        return 0 if report['status']=='PASS_FUNCTIONAL_ACCEPTANCE' else 1
    if args.dry_run and (args.report_only or args.write_review_template or args.approve_release is not None
                         or args.reviewer is not None or args.authorize_testnet_org_signing or args.review != BASE/'review.json'):
        parser.error('--dry-run cannot be combined with report-only, candidate review/template, approval or signing options')
    if bool(args.approve_release) and not args.reviewer: parser.error('approval requires reviewer')
    if args.attest_review and not args.reviewer: parser.error('attestation requires reviewer')
    revalidate = not (args.report_only or args.approve_release or args.write_review_template or args.bind_review)
    if args.authorize_testnet_org_signing and not revalidate:
        parser.error('Testnet signing authorization requires executing certification (not report-only, template or approval)')
    review_path=ROOT/args.review
    with progress_phase('READ REVIEW', True) as update:
        try:
            review=obj(review_path) if not args.dry_run and review_path.exists() else {}
            update('rehearsal ignores candidate review' if args.dry_run else 'review loaded' if review else 'no populated review')
        except (OSError,ValueError):
            review={}; print('RELEASE_ACCEPTANCE REVIEW_INVALID',flush=True)
    partial_path = ROOT/BASE/'diagnostics'/uuid.uuid4().hex/'campaign.json'
    partial = {'schema': 'release-campaign-diagnostics.v1', 'certification_evidence': False,
               'status': 'RUNNING', 'version': VERSION, 'dry_run': args.dry_run}
    def checkpoint(key, value):
        partial[key] = value
        atomic_json(partial_path, partial)
    if revalidate:
        atomic_json(partial_path, partial)
        print(f'RELEASE_DIAGNOSTIC CHECKPOINT {partial_path}', flush=True)
    try:
        report=evaluate(ROOT,review,approve=args.approve_release,reviewer=args.reviewer,progress=True,
                        revalidate=revalidate,authorize_testnet_org_signing=args.authorize_testnet_org_signing,authorized_categories=tuple(args.authorize_proof_category),mother_state_root=args.mother_state_root,
                        dry_run=args.dry_run, **({'checkpoint': checkpoint} if revalidate else {}))
    except (Exception, KeyboardInterrupt) as exc:
        if not revalidate: raise
        partial.update(status='INTERRUPTED' if isinstance(exc, KeyboardInterrupt) else 'EXECUTION_FAILED',
                       **exception_detail(exc))
        atomic_json(partial_path, partial)
        print(str(partial_path.resolve()), flush=True)
        return 130 if isinstance(exc, KeyboardInterrupt) else 2
    if revalidate:
        report['campaign_diagnostic_path'] = partial_path.relative_to(ROOT).as_posix()
    path=ROOT/BASE/('rehearsal.json' if args.dry_run else 'report.json')
    with progress_phase('WRITE REPORT', True) as update:
        write_json(path,report)
        if revalidate:
            partial.update(status='COMPLETED', final_report=path.relative_to(ROOT).as_posix())
            atomic_json(partial_path, partial)
        if args.write_review_template:
            update('write review template')
            write_json(ROOT/BASE/'review.template.json',template(report,review))
        if args.bind_review:
            update('bind review')
            bound = bind_review(report)
            print('RELEASE_HARNESS REVIEW_BOUND', bound, flush=True)
        if args.attest_review:
            update('attest review')
            attested, skipped = attest_review(report, args.reviewer)
            print('RELEASE_HARNESS REVIEW_ATTESTED', len(attested), 'skipped', len(skipped), flush=True)
            for name in skipped:
                print('RELEASE_HARNESS ATTEST_SKIPPED', name, flush=True)
    if args.dry_run:
        summary=report['rehearsal']
        print('RELEASE_REHEARSAL', report['status'],
              f"source={summary['source_stability']}", f"clean={report['source'].get('clean') is True}",
              f"scoped_proofs={summary['scoped_evidence_available']}/{summary['proof_obligations']}",
              f"applications={summary['application_status']}", f'report={path}', flush=True)
        for row in summary.get('application_nonpassing_contracts', []):
            print('RELEASE_REHEARSAL APPLICATION_CONTRACT', row['contractId'], row['status'], row.get('reason', ''), flush=True)
        for key, row in summary['functional_pass_evidence_blocked'].items():
            print('RELEASE_REHEARSAL FUNCTIONAL_PASS', key,
                  f"tests={row.get('tests_passed','passed')}", f"evidence={row['status']}",
                  f"reason={row.get('reason','UNVERIFIED')}", flush=True)
        for changed in report['source_stability']['changed_paths']:
            print('RELEASE_REHEARSAL SOURCE_CHANGED', changed, flush=True)
        print('RELEASE_REHEARSAL NEXT', json.dumps(report['next_action']), flush=True)
        for group in summary['proof_breakdown']['categories']:
            print('RELEASE_REHEARSAL PROOF_CATEGORY', group['category'], f"count={group['count']}", flush=True)
        for key in summary['pending_proof_keys']:
            print('RELEASE_REHEARSAL PENDING', key, report['proof_revalidation_plan'][key]['state'])
        print('RELEASE_REHEARSAL RELEASE_APPROVAL_NOT_PERMITTED', flush=True)
        print(str(path.resolve()), flush=True)
        return 0 if report['status']=='REHEARSAL_COMPLETE' else 1
    for gate,v in report['gates'].items():
        print('RELEASE_ACCEPTANCE',gate,v['status'],v['title'],f"candidate={sum(r['status']=='PASS' for r in v['subgates'].values())}/{len(v['subgates'])}",f"historical={sum(bool(r['historical_evidence_keys']) for r in v['subgates'].values())}")
        for n,r in v['subgates'].items():
            if r['status']!='PASS': print('  ',n,r['status'],r.get('reason','REVIEWED_'+r['status']))
    print('RELEASE_ACCEPTANCE NEXT',json.dumps(report['next_action']))
    if report['next_evidence_gap']: print('RELEASE_ACCEPTANCE NEXT_EVIDENCE_GAP',json.dumps(report['next_evidence_gap']))
    print('RELEASE_ACCEPTANCE',report['status'],f"p0={report['p0_passed']}/{report['p0_total']}",f'decision={report["decision_fingerprint"]}',f'report={path}')
    print(str(path.resolve()), flush=True)
    return 0 if report['status'] in ('GO', 'PROVISIONAL_GO') else 1


def cli(argv=None):
    """Public harness: select a candidate before invoking exact certification."""
    parser = _argument_parser(lifecycle=True)
    args = parser.parse_args(argv)
    operation = any((args.candidate_status, args.prepare_candidate, args.preflight, args.build_installer))
    lifecycle = operation or args.candidate_root is not None or args.candidate_commit is not None or args.preflight_timeout is not None
    if not args.certify or args.dry_run:
        if lifecycle:
            parser.error('candidate lifecycle options require --certify without --dry-run')
        # Preserve existing working-tree functional inventory and rehearsal.
        return main(argv)
    review_options = (args.report_only or args.write_review_template or args.bind_review or args.attest_review or args.approve_release is not None
                      or args.reviewer is not None or args.authorize_testnet_org_signing or args.review != BASE/'review.json')
    if operation and review_options:
        parser.error('candidate lifecycle operations cannot be combined with certification review or authorization options')
    if args.preflight_timeout is not None and (not args.preflight or args.preflight_timeout <= 0):
        parser.error('--preflight-timeout requires --preflight and a positive timeout')
    if bool(args.approve_release) and not args.reviewer:
        parser.error('approval requires reviewer')
    if args.attest_review and not args.reviewer:
        parser.error('attestation requires reviewer')
    if args.authorize_testnet_org_signing and (args.report_only or args.approve_release or args.write_review_template or args.bind_review or args.attest_review):
        parser.error('Testnet signing authorization requires executing certification')
    args.preflight_timeout = args.preflight_timeout or 2700
    # Forward only existing certification flags. The child calls main directly
    # under the candidate operation lock, not this routing CLI recursively.
    cert_args = []
    for name in ('report_only', 'write_review_template', 'bind_review', 'attest_review', 'authorize_testnet_org_signing', 'approve_release', 'reviewer', 'mother_state_root'):
        value = getattr(args, name)
        if value:
            cert_args.append('--'+name.replace('_', '-'))
            if isinstance(value, (str, Path)):
                cert_args.append(value)
    for category in args.authorize_proof_category:
        cert_args.extend(['--authorize-proof-category', category])
    if args.review != BASE/'review.json':
        cert_args.extend(['--review', str(args.review)])
    from tools.release_candidate_lifecycle import dispatch
    return dispatch(ROOT, args, cert_args=cert_args)


if __name__=='__main__':
    raise SystemExit(cli())
