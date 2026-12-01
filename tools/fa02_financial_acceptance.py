"""FA02: isolated accounting recovery and scoped live Testnet failure evidence.

Default runs only local disposable FDB. Testnet failure requires explicit
permission for bounded existing automatic funding. Neither operation can spend
on Mainnet. Supported offer expiry and native Testnet settlement are separate lanes.
"""
from __future__ import annotations

import argparse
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
                and c['scope']=='preacceptance-offer-expiry' and c['http_status']==504 and c['reason']=='worker_offer_timeout'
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
    return {'exit_code':rc,'selectors':list(REGRESSIONS),'passed':passed,'other':len(cases)-passed}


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
            report['error_class'] = type(exc).__name__
            if isinstance(exc, RuntimeError) and str(exc).startswith('FA02_'):
                report['reason'] = str(exc)
        finally:
            try:
                if attempted:
                    fdb.stop_foundationdb_container(options,name)
                    observed = fdb.run_process(fdb.docker_command(options,'ps','-a','--format','{{.Names}}'),check=True)
                    report['container_cleanup_verified'] = name not in observed.stdout.splitlines()
            except Exception as exc:
                report['cleanup_error_class'] = type(exc).__name__
            if 'lab' in report and report['container_cleanup_verified'] and report['lab'].get('ok') is True:
                report['status']='PASS'
                if not valid_recovery(report,'durability'):
                    report['status']='INCOMPLETE'
            save(path,report)
    print('FA02',report['status'],'report='+str(path),flush=True)
    return report


def _negative_work(scope, validator, flag):
    # Existing valid report is enough; never retry an ambiguous submitted job.
    from tools.worker_consolidated_acceptance import candidates, exclusive
    with exclusive(ROOT/BASE/'testnet-failure.lock'):
        for path in candidates(ROOT):
            row=json.loads(path.read_text(encoding='utf-8'))
            if row.get('scope')!=scope:
                continue
            if validator(row):
                print('FA02 NEGATIVE_WORK_REUSED report='+str(path),flush=True)
                return row
            if row.get('paid_submission_attempted') or row.get('requester_replenishment',{}).get('status') in ('ATTEMPTING','UNVERIFIED') or any(row.get('checks',{}).get(k,{}).get('status') in ('FAIL','BLOCKED') for k in ('worker_withdrawal','disposable_worker_revocation','disposable_msk_revocation','primary_seh_preserved')):
                raise RuntimeError('FA02 prior negative-work attempt requires reconciliation; no automatic repeat: '+str(path))
        return r03.run(r03.parse(['--network','testnet','--authorize-paid-work',flag]))


def failed_work():
    return _negative_work('deployed-testnet-intentional-worker-failure',valid_failed_work,'--fa02-failed-work')


def cancelled_work():
    return _negative_work('deployed-testnet-preacceptance-offer-cancellation',valid_cancelled_offer,'--fa02-cancelled-offer')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite',choices=('recovery','testnet-failure','testnet-cancellation','testnet-settlement'),default='recovery')
    p.add_argument('--authorize-testnet-work',action='store_true')
    p.add_argument('--authorize-testnet-settlement',action='store_true')
    p.add_argument('--source-run')
    p.add_argument('--funding-run')
    args=p.parse_args(argv)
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
    row=failed_work() if args.suite=='testnet-failure' else cancelled_work()
    print('FA02',row['status'],'report='+str(r03.save_report(row)),flush=True)
    validator=valid_failed_work if args.suite=='testnet-failure' else valid_cancelled_offer
    return 0 if validator(row) else 2


if __name__=='__main__':
    raise SystemExit(main())
