"""FA02: isolated accounting recovery and scoped live Testnet failure evidence.

Default runs only local disposable FDB. Testnet failure requires explicit
permission for bounded existing automatic funding. Neither operation can spend
on Mainnet. Supported offer expiry and native Testnet settlement are separate lanes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

from tools import mcel_worker_employment_acceptance as r03
from tools.stable_hub_lab import crash_recovery as crash

ROOT = r03.ROOT
BASE = Path('runtime/reports/fa02-financial-acceptance')
SCHEMA = 'main-computer.fa02.recovery.v1'
REGRESSIONS = (
    'tests/test_stable_hub_fdb_atomic_accounting.py',
    'tests/test_stable_hub_crash_recovery.py',
    'tests/test_stable_hub_crash_recovery_lab_contract.py',
    'tests/test_fa02_financial_acceptance.py::test_late_terminal_fenced_inside_atomic_commit',
)
OWNER_CHECKS = ('owner_process_killed','survivor_released_exactly_one_hold',
                'accepted_session_failed','no_charge_or_worker_earning','captain_balance_restored')


def valid_recovery(report, key):
    try:
        row = report['lab']
        if not (report['schema'] == SCHEMA and report['deployed_mutations'] is False
                and report['paid_work'] is False and report['container_cleanup_verified'] is True
                and row['ok'] is True and row['cleanup_verified'] is True
                and row['funding'] == 'SYNTHETIC_ISOLATED_FDB_ONLY'
                and re.fullmatch(r'main-computer-hub-smoke-crash-recovery-[0-9a-f]{16}', row['namespace'])
                and row['victim'] != row['survivor'] and type(row['victim_pid']) is int and row['victim_pid'] > 0
                and all(row['proof'][name] is True for name in OWNER_CHECKS)):
            return False
        if key == 'owner-death':
            return True
        if key != 'durability':
            return False
        d = row['durability']; restart = d['restart']; tests = report['regressions']
        return (report['status']=='PASS' and all(d[name] is True for name in crash.DURABILITY_CHECKS)
                and all(type(restart[k]) is int and restart[k]>0 for k in ('old_pid','new_pid'))
                and restart['old_pid'] != restart['new_pid']
                and d['committed_credit_wei'] == '750000000000000000'
                and d['charge_id'].startswith('chg_') and d['earning_id'].startswith('earn_')
                and tests['exit_code']==0 and tests['selectors']==list(REGRESSIONS)
                and type(tests['passed']) is int and tests['passed']>0 and tests['other']==0)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def valid_failed_work(row):
    try:
        checks = row['checks']; f = checks['fa02_failed_accounting']; replay = checks['fa02_failure_replay']
        money = f['before']; diag = row['execution_diagnostics']['executor']
        return (row['schema']=='mcel.worker.employment.acceptance.v1' and row['network']=='testnet'
                and row['scope']=='deployed-testnet-intentional-worker-failure'
                and row['status']=='PASS_FA02_FAILED_WORK_ONLY' and row['paid_submission_attempted'] is True
                and row['paid_outcome']=='TERMINAL_FAILED' and row['execution_mode']=='deterministic_test_executor'
                and all(checks[k]['status']=='PASS' for k in r03.FA02_FAILURE_GATES)
                and not any(c['status'] in ('FAIL','BLOCKED') for c in checks.values())
                and row['msk_cleanup']=={'org':'PASS','requester':'PASS'}
                and f['terminal_status']=='failed' and all(f[k] is True for k in ('intentional_failure','hold_released','no_charge','no_earning'))
                and money == f['after'] and set(money)=={'available_credit_wei','held_credit_wei','spent_credit_wei'}
                and all(type(v) is int and v>=0 for v in money.values()) and money['held_credit_wei']==0
                and money['available_credit_wei']>=r03.AMOUNT
                and all(replay[k] is True for k in ('same_session','balance_unchanged','empty_claim'))
                and replay['execution_count']==1 and diag['ai_inference_performed'] is False
                and diag['test_offer_count']==1 and diag['failure']['reason']=='FA02_INTENTIONAL_EXECUTION_FAILURE')
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def valid_expiry_evidence(row, c):
    proof=c['submission_response']; offer=c['offer_identity']; cp=row['cancellation_checkpoint']
    basis=c['expiry_basis']; status=c['http_status']
    session_identity={'error':'work_session_not_found','session_id':c['offer_id'],
                      'hub_id':cp['owner_hub'],'cluster_id':cp['cluster_id']}
    reads=cp['session_reads']
    return (offer['session_id']==c['offer_id'] and offer['request_id']==row['request_id']
            and isinstance(offer['run_id'],str) and bool(offer['run_id'])
            and cp['offer']==offer and cp['request_id']==row['request_id']
            and cp['owner_hub']=='testnetb-hub1' and cp['cluster_id']=='main-computer-testnet-hubs'
            and cp['stage']=='verified' and cp['expiry_basis']==basis and cp['submission_response']==proof
            and cp['before']==c['before'] and cp['after']==c['after']
            and cp['offer_age_ms']==c['offer_age_ms'] and type(c['offer_age_ms']) is int and c['offer_age_ms']>=0
            and all(cp[k] is True for k in ('session_absent_before_ack','session_absent_after_ack','late_ack_refused','empty_claim'))
            and all(c[k] is True for k in ('session_absent_before_ack','session_absent_after_ack'))
            and cp['late_ack_refusal']=={'received_type':'worker.work.accepted',
                'error':'worker.work.accepted does not match a pending offer.'}
            and all(any(x['phase']==phase and x['verified'] is True and x['response']['status']==404
                        and x['identity']==session_identity for x in reads) for phase in ('before_ack','after_ack'))
            and proof['status']==status
            and ((basis=='hub_timeout_response' and status==504 and proof['kind']=='json_object'
                     and proof['hub_timeout']=={'error':'worker_offer_timeout','request_id':row['request_id'],
                                               'hub_id':cp['owner_hub'],'cluster_id':cp['cluster_id']})
                 or (basis=='elapsed_timeout_and_hub_fence' and status in (None,408,502,503,504)
                     and 'hub_timeout' not in proof and proof['kind'] in ('transport_error','empty','non_json','non_object_json','json_object')
                     and c['offer_age_ms']>=int(1000*(r03.CANCEL_OFFER_TIMEOUT_SECONDS+r03.CANCEL_EXPIRY_MARGIN_SECONDS)))))


def valid_cancelled_offer(row):
    try:
        checks=row['checks']; c=checks['fa02_cancelled_offer']; money=c['before']
        diag=row['execution_diagnostics']['executor']
        return (row['schema']=='mcel.worker.employment.acceptance.v1' and row['network']=='testnet'
                and row['scope']=='deployed-testnet-preacceptance-offer-cancellation'
                and row['status']=='PASS_FA02_CANCELLED_OFFER_ONLY' and row['paid_submission_attempted'] is True
                and row['paid_outcome']=='OFFER_CANCELLED' and row['execution_mode']=='deterministic_test_executor'
                and all(checks[k]['status']=='PASS' for k in r03.FA02_CANCEL_GATES)
                and not any(x['status'] in ('FAIL','BLOCKED') for x in checks.values())
                and row['msk_cleanup']=={'org':'PASS','requester':'PASS'} and not row.get('session_id')
                and c['scope']=='preacceptance-offer-expiry' and c['reason']=='worker_offer_timeout' and valid_expiry_evidence(row,c)
                and re.fullmatch(r'sess_[A-Za-z0-9_-]+',c['offer_id']) is not None
                and all(c[k] is True for k in ('offer_expired','no_accepted_session','late_ack_refused','no_charge','no_earning','empty_claim'))
                and money==c['after'] and set(money)=={'available_credit_wei','held_credit_wei','spent_credit_wei'}
                and all(type(v) is int and v>=0 for v in money.values()) and money['held_credit_wei']==0
                and money['available_credit_wei']>=r03.AMOUNT and c['execution_count']==0
                and c['ai_inference_performed'] is False and diag['ai_inference_performed'] is False
                and diag['test_offer_count']==0 and diag['result_ready'] is False)
    except (KeyError,TypeError,ValueError,AttributeError):
        return False


def save(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.partial')
    tmp.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    tmp.replace(path)


def run_regressions(out):
    import xml.etree.ElementTree as ET
    xml = out/'regressions.xml'
    rc = subprocess.run([sys.executable,'-m','pytest','-q',*REGRESSIONS,
                         '--junitxml',str(xml)], cwd=ROOT, timeout=300).returncode
    tree = ET.parse(xml)
    cases = list(tree.iter('testcase'))
    passed = sum(not any(c.find(tag) is not None for tag in ('failure','error','skipped')) for c in cases)
    from main_computer.release_diagnostics import redact
    failures = []
    for case in cases:
        for outcome in ('failure','error','skipped'):
            bad = case.find(outcome)
            if bad is not None:
                failures.append({'test': (case.get('classname') or '')+'::'+(case.get('name') or ''),
                                 'outcome': outcome, 'message': redact(bad.get('message','')),
                                 'detail': redact(bad.text or '')})
    return {'exit_code':rc,'selectors':list(REGRESSIONS),'passed':passed,'other':len(cases)-passed,
            'failures': failures}


def isolated_recovery():
    from scripts import smoke_foundationdb_credit_ledger_primitives as fdb
    run_id = secrets.token_hex(8)
    path = ROOT/BASE/'recovery.json'
    report = {'schema':SCHEMA,'status':'INCOMPLETE','deployed_mutations':False,'paid_work':False,
              'container_cleanup_verified':False,'run_id':run_id}
    # Separate container + file + namespace; never remove or repoint the existing smoke DB.
    with tempfile.TemporaryDirectory(prefix='fa02-',dir=None) as temporary:
        out = Path(temporary)
        name = 'fa02-fdb-'+run_id
        options = fdb.parse_args(['--fdb-container-name',name,'--fdb-port',str(crash._pick_port()),
                                  '--cluster-file',str(out/'isolated.cluster')])
        attempted = False
        try:
            print('FA02 accounting-regressions BEGIN',flush=True)
            report['regressions'] = run_regressions(out)
            if report['regressions']['exit_code'] or report['regressions']['other'] or not report['regressions']['passed']:
                raise RuntimeError('FA02_REGRESSIONS_NOT_COMPLETE')
            print('FA02 isolated-fdb BEGIN',flush=True)
            fdb.ensure_native_client_from_nuget(options)
            # Never allow the existing helper to replace an existing container.
            if fdb.container_exists(options,name):
                raise RuntimeError('FA02_UNEXPECTED_CONTAINER_NAME_COLLISION')
            attempted = True
            runtime = fdb.start_foundationdb_container(options)
            topo = json.loads((ROOT/'deploy/hub-topology/smoke-topology.json').read_text(encoding='utf-8'))
            topo['storage']['cluster_file'] = str(runtime.cluster_file)
            topology_path = out/'smoke-topology.json'
            topology_path.write_text(json.dumps(topo),encoding='utf-8')
            report['lab'] = crash.run_isolated_process_death(topology_path=topology_path,
                                out=ROOT/BASE/'crash-runs',durability=True)
        except Exception as exc:
            from main_computer.release_diagnostics import exception_detail
            report.update(exception_detail(exc))
            if isinstance(exc, RuntimeError) and str(exc).startswith('FA02_'):
                report['reason'] = str(exc)
        finally:
            try:
                if attempted:
                    fdb.stop_foundationdb_container(options,name)
                    observed = fdb.run_process(fdb.docker_command(options,'ps','-a','--format','{{.Names}}'),check=True)
                    report['container_cleanup_verified'] = name not in observed.stdout.splitlines()
            except Exception as exc:
                from main_computer.release_diagnostics import exception_detail
                report['cleanup_error_class'] = type(exc).__name__
                report['cleanup_diagnostic'] = exception_detail(exc)
            if 'lab' in report and report['container_cleanup_verified'] and report['lab'].get('ok') is True:
                report['status']='PASS'
                if not valid_recovery(report,'durability'):
                    report['status']='INCOMPLETE'
            save(path,report)
    print('FA02',report['status'],'report='+str(path),flush=True)
    return report


CANCEL_SCOPE = 'deployed-testnet-preacceptance-offer-cancellation'
CLEANUP_GATES = ('worker_withdrawal','disposable_worker_revocation','disposable_msk_revocation','primary_seh_preserved')


def _run_report(run_id):
    if not isinstance(run_id,str) or not re.fullmatch(r'[0-9a-f]{24}',run_id):
        raise RuntimeError('FA02_INVALID_RUN_ID')
    path=ROOT/'runtime/reports/mcel_worker_employment_acceptance'/run_id/'report.json'
    raw=path.read_bytes(); row=json.loads(raw)
    if row.get('run_id')!=run_id:
        raise RuntimeError('FA02_RUN_ID_MISMATCH')
    return row,hashlib.sha256(raw).hexdigest()


def cancellation_baseline(row, baseline):
    """Clear only the retry interlock, never certify historical cancellation."""
    try:
        checks=row['checks']; wallet=checks['requester_funding']['wallet_address']
        if not (row['schema']=='mcel.worker.employment.acceptance.v1' and row['network']=='testnet'
                and row['scope']==CANCEL_SCOPE and row['paid_submission_attempted'] is True
                and row['paid_outcome']=='SUBMISSION_UNCERTAIN' and not row.get('session_id')
                and row['status'] in ('FAIL','BLOCKED') and row['request_id']=='r03-'+row['run_id']
                and checks['requester_funding']['status']=='PASS'
                and checks['public_marketplace_registration']['status']=='PASS'
                and checks['public_marketplace_registration']['owner_hub']=='testnetb-hub1'
                and row['requester_replenishment']['status']=='NOT_NEEDED'
                and row['msk_cleanup']=={'org':'PASS','requester':'PASS'}
                and all(checks[k]['status']=='PASS' for k in CLEANUP_GATES)
                and re.fullmatch(r'0x[0-9a-f]{40}',wallet)):
            raise ValueError('unverified cleanup or submission')
        cp=row.get('cancellation_checkpoint')
        if cp:
            if cp['request_id']!=row['request_id'] or cp['owner_hub']!='testnetb-hub1' or cp['cluster_id']!='main-computer-testnet-hubs':
                raise ValueError('checkpoint identity')
            expected=cp['before']
        else:
            if not valid_failed_work(baseline) or baseline['checks']['requester_funding']['wallet_address']!=wallet:
                raise ValueError('unverified legacy baseline')
            expected=baseline['checks']['fa02_failed_accounting']['after']
        if (set(expected)!={'available_credit_wei','held_credit_wei','spent_credit_wei'}
                or any(type(v) is not int or v<0 for v in expected.values()) or expected['held_credit_wei']!=0
                or expected['available_credit_wei']<r03.AMOUNT
                or int(checks['requester_funding']['available_credit_wei'])!=expected['available_credit_wei']):
            raise ValueError('baseline mismatch')
        return wallet,expected
    except (KeyError,TypeError,ValueError,AttributeError) as exc:
        raise RuntimeError('FA02_CANCELLATION_RECONCILIATION_REFUSED') from exc


def _read_reconciliation_balance(wallet):
    from tools.worker_captain_reserve_siphon import _runtime
    from main_computer.hub_networks import load_hub_network_registry, resolve_profile_runtime_defaults
    from main_computer.hub_cli_live_session import issue_cli_multisession_authorization
    runtime=_runtime(ROOT)
    if runtime.wallet.address.lower()!=wallet:
        raise RuntimeError('FA02_RECONCILIATION_WALLET_MISMATCH')
    profile=resolve_profile_runtime_defaults(load_hub_network_registry().get('testnet'),repo_root=ROOT)
    url=r03.hub_url('testnetb-hub1','testnet'); client=r03.reader(url)
    hub=r03.identity(client,profile,'testnetb-hub1')
    auth=issue_cli_multisession_authorization(url,wallet=runtime.wallet,stable_identity=hub,
        post_json=lambda p,b:client.request('POST',p,b),origin='fa02-cancellation-reconciliation')
    key=auth['multisession_key_id']
    try:
        current=r03.balance(client,wallet,key)
    finally:
        r03.revoke(client,wallet,runtime.wallet.private_key,key,hub)
    return current


def reconcile_cancellation(run_id, baseline_id):
    row,digest=_run_report(run_id)
    baseline,baseline_digest=_run_report(baseline_id) if baseline_id else (None,None)
    wallet,expected=cancellation_baseline(row,baseline)
    current=_read_reconciliation_balance(wallet)
    if current!=expected:
        raise RuntimeError('FA02_CANCELLATION_ACCOUNTING_CHANGED')
    proof={'schema':'main-computer.fa02.cancellation-reconciliation.v1','status':'PASS_RETRY_INTERLOCK_ONLY',
           'network':'testnet','run_id':run_id,'source_sha256':digest,'baseline_run_id':baseline_id,
           'baseline_sha256':baseline_digest,'wallet_address':wallet,'before':expected,'after':current,
           'cleanup_verified':True,'diagnostic_msk_revoked':True,'historical_cancellation_verified':False}
    path=ROOT/BASE/f'cancellation-reconciliation-{run_id}.json'
    save(path,proof)
    print('FA02 CANCELLATION_RECONCILED report='+str(path),flush=True)
    return proof


def _negative_work(scope, validator, flag, *, reconcile_run=None, baseline_run=None):
    from tools.worker_consolidated_acceptance import candidates, exclusive
    with exclusive(ROOT/BASE/'testnet-failure.lock'):
        blocked=[]
        for path in candidates(ROOT):
            row=json.loads(path.read_text(encoding='utf-8'))
            if row.get('scope')!=scope:
                continue
            if validator(row):
                print('FA02 NEGATIVE_WORK_REUSED report='+str(path),flush=True)
                return row
            if row.get('paid_submission_attempted') or row.get('requester_replenishment',{}).get('status') in ('ATTEMPTING','UNVERIFIED') or any(row.get('checks',{}).get(k,{}).get('status') in ('FAIL','BLOCKED') for k in CLEANUP_GATES):
                blocked.append((path,row))
        proof=None
        if blocked:
            if (scope!=CANCEL_SCOPE or len(blocked)!=1 or not reconcile_run
                    or blocked[0][1].get('run_id')!=reconcile_run
                    or blocked[0][0].parent.name!=reconcile_run):
                raise RuntimeError('FA02 prior negative-work attempt requires reconciliation; no automatic repeat: '+str(blocked[0][0]))
            proof=reconcile_cancellation(reconcile_run,baseline_run)
        elif reconcile_run:
            raise RuntimeError('FA02_RECONCILIATION_RUN_NOT_BLOCKING')
        options=r03.parse(['--network','testnet','--authorize-paid-work',flag])
        if proof: options.previous_cancellation_reconciliation=proof
        return r03.run(options)


def failed_work():
    return _negative_work('deployed-testnet-intentional-worker-failure',valid_failed_work,'--fa02-failed-work')


def cancelled_work(reconcile_run=None, baseline_run=None):
    return _negative_work(CANCEL_SCOPE,valid_cancelled_offer,'--fa02-cancelled-offer',
                          reconcile_run=reconcile_run,baseline_run=baseline_run)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite',choices=('recovery','testnet-failure','testnet-cancellation','testnet-settlement'),default='recovery')
    p.add_argument('--authorize-testnet-work',action='store_true')
    p.add_argument('--authorize-testnet-settlement',action='store_true')
    p.add_argument('--source-run')
    p.add_argument('--funding-run')
    p.add_argument('--reconcile-cancellation-run',metavar='RUN_ID')
    p.add_argument('--baseline-run',metavar='VERIFIED_FAILED_WORK_RUN_ID')
    args=p.parse_args(argv)
    if (args.reconcile_cancellation_run or args.baseline_run) and (args.suite!='testnet-cancellation' or not args.reconcile_cancellation_run):
        p.error('reconciliation options require --suite testnet-cancellation and --reconcile-cancellation-run')
    if args.suite in ('testnet-failure','testnet-cancellation'):
        if not args.authorize_testnet_work:
            p.error('Testnet negative work requires --authorize-testnet-work (bounded automatic funding)')
    elif args.authorize_testnet_work:
        p.error('work authorization is only for negative-work suites')
    if args.suite=='testnet-settlement':
        if not args.source_run or not args.funding_run:
            p.error('settlement requires existing --source-run and --funding-run')
        from tools.fa02_testnet_settlement import run
        row=run(args.source_run,args.funding_run,execute=args.authorize_testnet_settlement)
        return 0 if row['status'] in ('PASS','PASS_PREFLIGHT_ONLY') else 2
    if args.authorize_testnet_settlement or args.source_run or args.funding_run:
        p.error('settlement options require --suite testnet-settlement')
    if args.suite=='recovery':
        return 0 if valid_recovery(isolated_recovery(),'durability') else 2
    row=failed_work() if args.suite=='testnet-failure' else cancelled_work(args.reconcile_cancellation_run,args.baseline_run)
    print('FA02',row['status'],'report='+str(r03.save_report(row)),flush=True)
    validator=valid_failed_work if args.suite=='testnet-failure' else valid_cancelled_offer
    return 0 if validator(row) else 2


if __name__=='__main__':
    raise SystemExit(main())
