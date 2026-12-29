"""R06: consolidate R03A/B/C, R04 and R05 evidence, optionally run missing lanes.

Default is offline historical acceptance, never a new spend or a current
cutover certificate. Each missing live lane requires its own authorization.
Existing runners own funding, cleanup and settlement recovery. No new paid
request is used to repair an uncertain earlier request.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import time

from tools import mcel_worker_employment_acceptance as employment
from tools import worker_settlement_preflight as intake

ROOT = employment.ROOT
SCHEMA = 'mcel.worker.consolidated-acceptance.v1'
REPORT = Path('runtime/reports/mcel_worker_consolidated_acceptance/report.json')
EMP = Path('runtime/reports/mcel_worker_employment_acceptance')
BROWSER = Path('runtime/reports/mcel-worker-live-functional/report.json')
LANES = ('R03A', 'R03B', 'R03C', 'R04', 'R05')
EXPECTED = {'R03A': 'PASS_MANAGED_LANE_ONLY', 'R03C': intake.LANES[0],
            'R04': intake.LANES[1], 'R05': 'PASS_R05_NATIVE_EARNINGS_SETTLED'}
SCOPES = {'R03A': 'deployed-hub-and-SEH-disposable-ORG-managed-worker',
          'R03C': 'deployed-resident-ORG-SLH-primary-SEH-managed-worker',
          'R04': 'deployed-mainnet-cross-hub-deterministic-earnings',
          'R05': 'r05-mainnet-native-earnings-settlement'}
COMMON = ('canonical_mcel_surface', 'resident_org_preflight', 'public_hub_identity',
          'deployed_seh_preflight', 'org_wallet_and_msk', 'requester_funding',
          'worker_enrollment', 'seh_worker_connection', 'public_marketplace_registration',
          'paid_request_accepted', 'execution_owner', 'requester_charge_and_hold',
          'idempotent_replay', 'org_earning_claim', 'worker_withdrawal',
          'disposable_worker_revocation', 'disposable_msk_revocation', 'primary_seh_preserved')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    raw = path.read_bytes()
    row = json.loads(raw)
    require(isinstance(row, dict), 'INVALID_REPORT')
    return row, hashlib.sha256(raw).hexdigest()


def save(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.partial')
    with tmp.open('w', encoding='utf-8') as f:
        json.dump(row, f, indent=2, sort_keys=True)
        f.write('\n'); f.flush(); os.fsync(f.fileno())
    for attempt in range(8):
        try:
            tmp.replace(path); return
        except PermissionError:
            if attempt == 7: raise
            time.sleep(.1 * (attempt + 1))


@contextmanager
def exclusive(path):
    """Process lock; OS releases it even after an interrupted Python process."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as f:
        f.seek(0, 2)
        if f.tell() == 0: f.write(b'0'); f.flush()
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try: yield
        finally:
            f.seek(0)
            if os.name == 'nt': msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(f, fcntl.LOCK_UN)


def gates(row, names):
    checks = row.get('checks', {})
    require(all(checks.get(n, {}).get('status') == 'PASS' for n in names), 'REQUIRED_GATES_MISSING')
    require(not any(c.get('status') in ('FAIL', 'BLOCKED') for c in checks.values()), 'FAILED_SOURCE_GATE')
    return checks


def validate_employment(root, path, lane):
    row, digest = read(path)
    require(row.get('schema') == 'mcel.worker.employment.acceptance.v1' and
            row.get('run_id') == path.parent.name and re.fullmatch(r'[a-f0-9]{24}', path.parent.name) and
            row.get('status') == EXPECTED[lane] and row.get('scope') == SCOPES[lane] and
            row.get('network') == ('testnet' if lane == 'R03A' else 'mainnet') and
            row.get('paid_submission_attempted') is True and row.get('paid_outcome') == 'CLAIMED', 'WRONG_EMPLOYMENT_SCOPE')
    checks = gates(row, COMMON)
    if lane == 'R03A':
        gates(row, ('local_model_available', 'actual_model_result'))
        result = checks['actual_model_result']
        require(result.get('result_verified') is True and result.get('inference_calls') == 1, 'MANAGED_INFERENCE_UNVERIFIED')
        a = checks['requester_charge_and_hold']; before, after = a['before'], a['after']
        require(int(a['charged_credit_wei']) == employment.AMOUNT == int(checks['org_earning_claim']['claimed_credit_wei']) and
                int(before['available_credit_wei']) - int(after['available_credit_wei']) == employment.AMOUNT and
                int(after['spent_credit_wei']) - int(before['spent_credit_wei']) == employment.AMOUNT and
                int(before['held_credit_wei']) == int(after['held_credit_wei']) == 0, 'MANAGED_ACCOUNTING_MISMATCH')
        require(intake._address(checks['org_wallet_and_msk']['wallet_address']) != intake._address(checks['requester_funding']['wallet_address']), 'MANAGED_WALLET_COLLISION')
        require(row.get('session_id') == checks['paid_request_accepted'].get('session_id') and
                isinstance(row.get('session_id'), str) and row['session_id'].startswith('sess_') and
                checks['org_earning_claim'].get('claim_id', '').startswith('wclaim_') and
                checks['org_earning_claim'].get('earning_id', '').startswith('earn_'), 'MANAGED_CLAIM_UNVERIFIED')
    else:
        if lane == 'R03C':
            gates(row, ('resident_org_paid_execution', 'resident_marketplace_activation', 'resident_marketplace_restoration', 'resident_test_session_revoked', 'worker_transport_closed'))
        else:
            gates(row, ('cross_hub_execution',))
            require(checks['execution_owner'].get('hub_id') == 'mainnetc-hub1' and checks['paid_request_accepted'].get('entry_hub') == 'mainneta-hub1' and
                    checks['idempotent_replay'].get('execution_count') == 1 and checks['idempotent_replay'].get('same_session_on_both_hubs') is True,
                    'CROSS_HUB_EXECUTION_UNVERIFIED')
        claim = intake.read_checkpoint(root, row['run_id'], EXPECTED[lane])
        require(claim['source_sha256'] == digest, 'SOURCE_CHANGED_DURING_READ')
    return row, digest


def validate_browser(root, path):
    from tools import mcel_worker_live_functional_acceptance as live
    row, digest = read(path)
    gate = row.get('gates', {}).get('work-cycle', {})
    require(row.get('schema') == live.SCHEMA and row.get('surface') == 'native-mcel' and row.get('network') == 'testnet' and
            row.get('target') == live.DEFAULT_URL and row.get('action') == 'run' and gate.get('status') == 'PASS' and
            gate.get('evidence') == 'live-work-cycle-evidence.json' and gate.get('lastVerifiedStage') == 'workerDelivered' and
            re.fullmatch(r'[a-f0-9]{64}', row.get('source_fingerprint', '')), 'BROWSER_REPORT_UNVERIFIED')
    detail_path = path.parent / gate['evidence']
    detail, detail_hash = read(detail_path)
    require(detail.get('schema') == 'mcel.worker.native-live-evidence.v1' and detail.get('gate') == 'work-cycle' and
            detail.get('surface') == 'native-mcel' and detail.get('network') == 'testnet' and detail.get('stage') == 'workerDelivered' and
            all(detail.get(k) is True for k in ('ok', 'cleanupOk', 'gatewayAuthenticated', 'gatewaySessionRevoked')) and
            detail.get('canonicalRoute') == {'url':live.DEFAULT_URL, 'childUrl':live.DEFAULT_URL+'?mcel-shell-child=1', 'phase':'promoted', 'mounted':True} and
            all(detail.get('proofs', {}).get(k) is True for k in ('realExtension','testnetChain','hubMskVerified','hubOfferAccepted','hubSessionLive','captainCompleted','workerDelivered')), 'BROWSER_POSTCONDITIONS_UNVERIFIED')
    # Historical evidence is not a current cutover decision. Check that the
    # raw proof belongs to the report's time window, not today's 60-min window.
    start = datetime.fromisoformat(row['generatedAt'].replace('Z','+00:00'))
    verified = datetime.fromisoformat(detail['verifiedAt'].replace('Z','+00:00'))
    require(start.tzinfo is not None and verified.tzinfo is not None and
            timedelta(minutes=-60) <= verified-start <= timedelta(minutes=35) and
            verified <= datetime.now(timezone.utc)+timedelta(minutes=2), 'BROWSER_EVIDENCE_TIME_MISMATCH')
    return {'path':str(path.relative_to(root)), 'sha256':digest, 'detail_sha256':detail_hash,
            'verified_at':detail['verifiedAt'], 'source_fingerprint':row['source_fingerprint'],
            'matches_current_browser_fingerprint':row['source_fingerprint'] == live.fingerprint()}


def validate_settlement(root, path, selected):
    row, digest = read(path)
    require(row.get('schema') == 'mcel.worker.employment.acceptance.v1' and row.get('run_id') == path.parent.name and
            row.get('status') == EXPECTED['R05'] and row.get('scope') == SCOPES['R05'] and row.get('network') == 'mainnet' and
            row.get('settlement_mutation_attempted') is True and row.get('paid_submission_attempted') is False, 'SETTLEMENT_SCOPE_MISMATCH')
    checks = gates(row, ('r05_live_claim_status','r05_reserve_governance','r05_resident_payout','r05_cross_hub_payout'))
    require(checks['r05_live_claim_status'].get('both_hubs_agree') is True and checks['r05_live_claim_status'].get('claim_count') == 2 and
            all(checks['r05_reserve_governance'].get(k) is True for k in ('captain_office_verified','beta_office_verified')), 'SETTLEMENT_GOVERNANCE_UNVERIFIED')
    claims = [intake.read_checkpoint(root, selected[l]['run_id'], EXPECTED[l]) for l in ('R03C','R04')]
    require(row.get('source_claims') == claims, 'SETTLEMENT_SOURCE_CHECKPOINT_MISMATCH')
    require(len({c['claim_id'] for c in claims}) == len({c['earning_id'] for c in claims}) == len({c['wallet_address'] for c in claims}) == 2, 'SETTLEMENT_CLAIMS_NOT_DISTINCT')
    proof = row.get('payout_evidence', {})
    require(set(proof) == {c['claim_id'] for c in claims}, 'SETTLEMENT_PAYOUT_SET_MISMATCH')
    transactions, proposals = set(), set()
    for name, c in zip(('r05_resident_payout','r05_cross_hub_payout'), claims):
        p = proof[c['claim_id']]; receipt = p['payout']; amount = int(c['claimed_credit_wei'])
        require(all(checks[name].get(k) == v for k,v in p.items()) and all(p.get(k) == c[k] for k in ('claim_id','earning_id','wallet_address')) and
                all(p.get(k) is True for k in ('both_hubs_agree','finalization_replay_verified','single_proposal_executed','balance_delta_exact')) and
                int(p['balance_after_wei'])-int(p['balance_before_wei']) == int(p['balance_delta_wei']) == int(receipt['native_wei']) == amount and
                receipt['wallet_address'] == c['wallet_address'] and receipt['chain_id'] == intake.CHAIN and
                receipt['reserve'] == checks['r05_reserve_governance']['reserve'] and
                type(receipt['proposal_id']) is int and receipt['proposal_id'] > 0 and type(receipt['block_number']) is int and receipt['block_number'] > 0 and
                all(re.fullmatch(r'0x[a-fA-F0-9]{64}', receipt.get(k,'')) for k in ('transaction_hash','block_hash')), 'SETTLEMENT_RECEIPT_MISMATCH')
        transactions.add(receipt['transaction_hash'].lower()); proposals.add(receipt['proposal_id'])
    require(len(transactions) == len(proposals) == 2, 'SETTLEMENT_DUPLICATE_PAYOUT')
    return row, digest


def source_ref(root, path, row, digest):
    return {'run_id':row['run_id'], 'path':str(path.relative_to(root)), 'sha256':digest, 'source_status':row['status']}


def candidates(root):
    return sorted((root/EMP).glob('*/report.json'), key=lambda p:(p.stat().st_mtime_ns,str(p)), reverse=True)


def discover(root):
    paths = candidates(root); found = {}; all_valid = {}; rejected = []
    for path in paths:
        try: row, _ = read(path)
        except Exception:
            rejected.append({'path':str(path.relative_to(root)), 'reason':'UNREADABLE_REPORT'}); continue
        for lane in ('R03A','R03C','R04'):
            if row.get('status') != EXPECTED[lane]: continue
            try:
                row, digest = validate_employment(root,path,lane)
                ref = source_ref(root,path,row,digest)
                all_valid[(lane,row['run_id'])] = ref
                found.setdefault(lane,ref)
            except Exception:
                rejected.append({'path':str(path.relative_to(root)), 'reason':lane+'_EVIDENCE_INVALID'})
    # Prefer a coherent already-settled pair over independently newest jobs.
    # A partial settlement also pins its inputs for safe resumption.
    pending_pair = None
    for path in paths:
        try:
            row, _ = read(path)
            if row.get('scope') != SCOPES['R05']: continue
            ids = [c['source_run_id'] for c in row['source_claims']]
            require(len(ids)==2, 'SETTLEMENT_PAIR_INVALID')
            pair = {l:all_valid[(l,rid)] for l,rid in zip(('R03C','R04'),ids)}
            if row.get('status') == EXPECTED['R05']:
                row,digest = validate_settlement(root,path,pair)
                found.update(pair); found['R05'] = source_ref(root,path,row,digest); break
            if pending_pair is None and row.get('settlement_mutation_attempted') is True:
                pending_pair = pair
        except Exception:
            rejected.append({'path':str(path.relative_to(root)), 'reason':'R05_EVIDENCE_INVALID'})
    if 'R05' not in found and pending_pair: found.update(pending_pair)
    path = root/BROWSER
    if path.exists():
        try: found['R03B'] = validate_browser(root,path)
        except Exception: rejected.append({'path':str(BROWSER), 'reason':'R03B_EVIDENCE_INVALID'})
    return found, rejected


def unsafe_prior(root, lane):
    """Never silently repeat a possibly charged or incompletely cleaned job."""
    if lane == 'R03B':
        path = root/BROWSER
        if not path.exists(): return (path.parent/'live-work-cycle-evidence.json').exists()
        try:
            row,_ = read(path); mark = row.get('gates',{}).get('work-cycle',{}).get('status')
            return mark not in ('NOT_TESTED', 'REFUSED') or (path.parent/'live-work-cycle-evidence.json').exists()
        except Exception: return True
    for path in candidates(root):
        try: row,_ = read(path)
        except Exception: return True
        # If a settlement exists but its original claim evidence has been lost,
        # do not create replacement earnings to fill that evidentiary gap.
        if lane in ('R03C','R04') and row.get('scope') == SCOPES['R05'] and (row.get('source_claims') or row.get('settlement_mutation_attempted') is True):
            return True
        if row.get('scope') != SCOPES[lane] or row.get('network') != ('testnet' if lane=='R03A' else 'mainnet'): continue
        if row.get('status') == EXPECTED[lane]: return True # invalid success evidence
        if row.get('resident_marketplace_transition',{}).get('status') not in (None,'NOT_ATTEMPTED','RESTORED','ALREADY_ENABLED','ACTIVATION_NOT_APPLIED'): return True
        checks = row.get('checks',{})
        if any(checks.get(k,{}).get('status') in ('FAIL','BLOCKED') for k in ('worker_withdrawal','worker_transport_closed','disposable_worker_revocation','disposable_msk_revocation','primary_seh_preserved','resident_test_session_revoked','resident_marketplace_restoration')): return True
        if row.get('paid_submission_attempted') is True:
            if not (row.get('paid_outcome') == 'TERMINAL_FAILED' and row.get('failed_job_accounting',{}).get('status')=='PASS' and
                    row.get('checks',{}).get('primary_seh_preserved',{}).get('status')=='PASS'):
                return True
        if row.get('status') == 'BLOCKED' and not row.get('lane_error') and row.get('paid_outcome') != 'NOT_ATTEMPTED': return True
        if row.get('requester_replenishment',{}).get('status') in ('ATTEMPTING','UNVERIFIED'): return True
    return False


def unsafe_settlement(root, pair):
    expected = [intake.read_checkpoint(root,rid,status) for rid,status in zip(pair,intake.LANES)]
    for path in candidates(root):
        try: row,_ = read(path)
        except Exception: return True
        if row.get('scope') != SCOPES['R05'] or row.get('settlement_mutation_attempted') is not True: continue
        if row.get('status') == EXPECTED['R05']:
            # A completed other pair is not a pending payout.
            continue
        if row.get('source_claims') != expected: return True
    return False


def run_lane(lane, found):
    if lane == 'R03B':
        from tools.mcel_worker_live_functional_acceptance import main
        return main(['--action','run','--gate','work-cycle','--authorize-wallet-signing','--authorize-worker-offer',
                     '--authorize-captain-spend','--authorize-settings-change'])
    if lane == 'R05':
        return employment.main(['--network','mainnet','--settle-earnings',found['R03C']['run_id'],found['R04']['run_id'],'--authorize-mainnet-settlement'])
    args = ['--network','testnet' if lane=='R03A' else 'mainnet','--authorize-paid-work']
    if lane == 'R03C': args.append('--resident-org')
    if lane == 'R04': args.append('--cross-hub')
    return employment.main(args)


def run(args, *, root=ROOT):
    root = Path(root); path = root/REPORT
    with exclusive(path.with_suffix('.lock')):
        old = read(path)[0] if path.exists() else {}
        require(not old or old.get('schema')==SCHEMA,'INVALID_CONSOLIDATED_CHECKPOINT')
        attempts = old.get('attempts',{})
        found, rejected = discover(root)
        report = {'schema':SCHEMA,'status':'INCOMPLETE','generated_at':datetime.now(timezone.utc).isoformat(),
                  'scope':'historical-worker-economic-cycle','checks':{},'attempts':attempts,'rejected_reports':rejected,
                  'limitations':['Historical evidence is not current runtime or cutover certification.',
                                 'R03C/R04 use deterministic execution; only managed/browser lanes exercise real work.',
                                 'No independent on-chain re-verification of historical receipts; live settlement runner verifies new payouts.',
                                 'Mainnet uses existing requester credits only; no automatic Mainnet reserve top-up.',
                                 'Do not run other financial harnesses concurrently. Interrupted or uncertain work requires reconciliation.',
                                 'Prior report hashes attest to local file consistency, not cryptographic runtime attestation.']}
        def checkpoint(): save(path,report)
        for lane in LANES:
            row = report['checks'][lane] = {'status':'NOT_RUN'}
            if lane in found:
                row.update(status='PASS', evidence=found[lane], disposition='REUSED_HISTORICAL_REPORT')
                if attempts.get(lane,{}).get('state') in ('STARTED','UNVERIFIED'):
                    attempts[lane]['state']='EVIDENCE_RECOVERED'
                checkpoint(); continue
            if lane=='R05' and not all(l in found for l in ('R03C','R04')):
                row.update(status='BLOCKED',reason='SOURCE_CLAIMS_MISSING'); checkpoint(); continue
            authorized = args.authorize_mainnet_settlement if lane=='R05' else args.authorize_testnet_work if lane in ('R03A','R03B') else args.authorize_mainnet_work
            if not args.run_missing or not authorized:
                row.update(status='BLOCKED',reason='MISSING_EVIDENCE_OR_EXPLICIT_AUTHORIZATION'); checkpoint(); continue
            previous = attempts.get(lane,{})
            if lane != 'R05' and (previous.get('state') in ('STARTED','UNVERIFIED') or unsafe_prior(root,lane)):
                row.update(status='BLOCKED',reason='PRIOR_WORK_REQUIRES_RECONCILIATION'); checkpoint()
                # R03B is the browser work-cycle lane; its reconciliation
                # must not block the independent managed lanes behind it.
                if lane == 'R03B': continue
                break
            pair = [found[l]['run_id'] for l in ('R03C','R04')] if lane=='R05' else None
            if lane=='R05' and ((previous.get('state') in ('STARTED','UNVERIFIED') and previous.get('source_runs') != pair) or unsafe_settlement(root,pair)):
                row.update(status='BLOCKED',reason='SETTLEMENT_RESUME_PAIR_CHANGED'); checkpoint(); break
            attempts[lane] = {'state':'STARTED','source_runs':pair}; row['status']='IN_PROGRESS'; checkpoint()
            print('R06',lane,'BEGIN',flush=True)
            try:
                code = run_lane(lane,found)
                current, rejected = discover(root); report['rejected_reports']=rejected
                # Do not silently switch the pair during a settlement run.
                valid = code==0 and lane in current and (lane!='R05' or [current[l]['run_id'] for l in ('R03C','R04')]==pair)
                if valid:
                    found.update(current); attempts[lane]['state']='VERIFIED'
                    row.update(status='PASS',evidence=found[lane],disposition='EXECUTED_AND_VALIDATED')
                else:
                    attempts[lane]['state']='UNVERIFIED'; row.update(status='BLOCKED',reason='CHILD_ACCEPTANCE_UNVERIFIED',exit_code=code)
            except Exception as exc:
                attempts[lane]['state']='UNVERIFIED'; row.update(status='BLOCKED',reason='CHILD_ACCEPTANCE_EXCEPTION',error_class=type(exc).__name__)
            checkpoint()
            if row['status']!='PASS': break
        for lane in LANES: report['checks'].setdefault(lane,{'status':'NOT_RUN','reason':'EARLIER_LANE_BLOCKED'})
        if all(row['status']=='PASS' for row in report['checks'].values()):
            # Final scan prevents a completed report from combining a settlement
            # with unrelated newly discovered source claims.
            final,_ = discover(root)
            if all(l in final and final[l]==report['checks'][l]['evidence'] for l in LANES):
                report['status']='PASS_R06_HISTORICAL_ACCEPTANCE'
                settlement,_ = read(root/final['R05']['path'])
                report['settlement_summary'] = {'native_wei_total':str(sum(int(p['payout']['native_wei']) for p in settlement['payout_evidence'].values())),
                    'claim_count':len(settlement['payout_evidence']), 'source_runs':[final[l]['run_id'] for l in ('R03C','R04')],
                    'settlement_run':final['R05']['run_id']}
            else: report['status']='BLOCKED_R06_EVIDENCE_CHANGED'
        checkpoint()
        return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--native-core',action='store_true',help='FA11: reuse native financial evidence and run missing isolated marketplace guards only; no browser or spend')
    p.add_argument('--run-missing',action='store_true',help='Execute only missing acceptance lanes, with separate effect authorizations')
    p.add_argument('--authorize-testnet-work',action='store_true',help='Permit missing managed and browser work, their existing bounded funding and cleanup')
    p.add_argument('--authorize-mainnet-work',action='store_true',help='Permit one 0.05-credit job per missing resident/cross-Hub lane, including temporary resident marketplace activation')
    p.add_argument('--authorize-mainnet-settlement',action='store_true',help='Permit settlement of the exact selected resident/cross-Hub claims using existing R05 recovery')
    args=p.parse_args(argv)
    if args.native_core:
        if args.run_missing or any((args.authorize_testnet_work,args.authorize_mainnet_work,args.authorize_mainnet_settlement)):
            p.error('--native-core is strictly nonspending and cannot be combined with live execution flags')
        from tools import fa10b_native_worker, fa11_native_requester, fa06_fa08_acceptance as campaign, release_acceptance
        ok=fa10b_native_worker.run()
        ok=fa11_native_requester.run() and ok
        ok=campaign.run_isolated('requester') and ok
        report=release_acceptance.evaluate_functional(ROOT)
        for gate in ('P0-10','P0-11'):
            print('FA11',gate,report['gates'][gate]['status'],flush=True)
        print('FA11 core',f"{report['core_p0_passed']}/{report['core_p0_total']}",'no public mutations',flush=True)
        return 0 if ok and all(report['gates'][g]['status']=='PASS' for g in ('P0-10','P0-11')) else 2
    if not args.run_missing and any((args.authorize_testnet_work,args.authorize_mainnet_work,args.authorize_mainnet_settlement)):
        p.error('effect authorizations require --run-missing')
    try: report=run(args)
    except Exception as exc:
        print('R06 BLOCKED',type(exc).__name__,flush=True); return 2
    for lane,row in report['checks'].items(): print('R06',lane,row['status'],row.get('disposition',row.get('reason','')),flush=True)
    print('R06',report['status'],'report='+str(ROOT/REPORT),flush=True)
    return 0 if report['status']=='PASS_R06_HISTORICAL_ACCEPTANCE' else 2


if __name__=='__main__': raise SystemExit(main())
