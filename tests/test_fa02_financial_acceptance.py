from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from tools import fa02_financial_acceptance as f, release_acceptance as release
from tools import mcel_worker_employment_acceptance as r03
from main_computer.stable_hub import StableHubRequestHandler
from main_computer.stable_hub_worker_sessions import StableHubWorkerSessionError
from main_computer.stable_hub_recovery import recover_expired_worker_leases
from test_stable_hub_crash_recovery import _scenario, _money


def test_late_terminal_fenced_inside_atomic_commit():
    store, victim, survivor, now = _scenario()
    # The former owner has read the accepted session, but the survivor wins
    # the race before the former owner's terminal transaction begins.
    original = store.atomic
    def race(action):
        store.atomic = original
        result = recover_expired_worker_leases(survivor, now=now, lease_seconds=90)
        assert result['recovered'] == 1
        return original(action)
    store.atomic = race
    handler = SimpleNamespace(server=victim, _log_event=lambda *args: None)
    def no_ack(_):
        pytest.fail('late terminal acknowledged as a successful execution')
    session = SimpleNamespace(verify_durable_execution_authorization=lambda **kwargs: True, send_json=no_ack)
    with pytest.raises(StableHubWorkerSessionError, match='worker_owner_lease_fenced'):
        StableHubRequestHandler._handle_worker_terminal_message(handler,session=session,
            worker_id='conn_one',connection_id='conn_one',message={'type':'worker.work.result','session_id':'sess_one',
            'request_id':'req_one','run_id':'run_one','result':{'status':'success','response':{'model':'model-alpha'}}})
    account, data = _money(store)
    assert data['accepted_sessions']['sess_one']['status']=='failed'
    assert data['payout_charges']==data['worker_earnings']=={}
    assert int(account['available_credit_wei'])==10**18 and int(account['held_credit_wei'])==0


def recovery():
    return {'schema':f.SCHEMA,'status':'PASS','deployed_mutations':False,'paid_work':False,
            'container_cleanup_verified':True,'regressions':{'exit_code':0,'selectors':list(f.REGRESSIONS),'passed':36,'other':0},
            'lab':{'ok':True,'cleanup_verified':True,'funding':'SYNTHETIC_ISOLATED_FDB_ONLY',
                   'namespace':'main-computer-hub-smoke-crash-recovery-'+'a'*16,'victim':'v','survivor':'s','victim_pid':1,
                   'proof':dict.fromkeys(f.OWNER_CHECKS,True),'durability':{**dict.fromkeys(f.crash.DURABILITY_CHECKS,True),
                     'restart':{'old_pid':2,'new_pid':3},'charge_id':'chg_test','earning_id':'earn_test',
                     'committed_credit_wei':'750000000000000000'}}}


def test_recovery_discovered_and_required_in_certification(tmp_path):
    path=tmp_path/f.BASE/'recovery.json'; path.parent.mkdir(parents=True); path.write_text(json.dumps(recovery()))
    out=release.evaluate_functional(tmp_path)
    assert out['gates']['P0-04']['status']=='PASS'
    assert 'fa02-durability' in release.REQUIRED_PROOFS['P0-04/durability']
    assert 'fa02-durability' in release.historical(tmp_path)[0]
    assert out['gates']['P0-03']['status']!='PASS'


@pytest.mark.parametrize('change',[
    lambda r:r.update(container_cleanup_verified=False),
    lambda r:r['lab'].update(cleanup_verified=False),
    lambda r:r['lab']['proof'].update(owner_process_killed=False),
    lambda r:r['lab']['durability']['restart'].update(new_pid=2),
    lambda r:r['regressions'].update(other=1),
    lambda r:r['lab']['durability'].update(no_orphan_holds=False),
])
def test_invalid_durability_refused(change):
    row=recovery(); change(row); assert not f.valid_recovery(row,'durability')


def test_owner_proof_independent_of_durability():
    row=recovery(); row['status']='INCOMPLETE'; del row['lab']['durability']
    assert f.valid_recovery(row,'owner-death') and not f.valid_recovery(row,'durability')


def failure():
    checks={k:{'status':'PASS'} for k in r03.FA02_FAILURE_GATES}
    money={'available_credit_wei':r03.AMOUNT,'held_credit_wei':0,'spent_credit_wei':123}
    checks['fa02_failed_accounting'].update(terminal_status='failed',intentional_failure=True,hold_released=True,
                                           no_charge=True,no_earning=True,before=money,after=dict(money))
    checks['fa02_failure_replay'].update(same_session=True,balance_unchanged=True,empty_claim=True,execution_count=1)
    return {'schema':'mcel.worker.employment.acceptance.v1','network':'testnet','run_id':'a'*24,
            'scope':'deployed-testnet-intentional-worker-failure','status':'PASS_FA02_FAILED_WORK_ONLY',
            'paid_submission_attempted':True,'paid_outcome':'TERMINAL_FAILED','execution_mode':'deterministic_test_executor',
            'checks':checks,'msk_cleanup':{'org':'PASS','requester':'PASS'},
            'execution_diagnostics':{'executor':{'ai_inference_performed':False,'test_offer_count':1,
                'failure':{'reason':'FA02_INTENTIONAL_EXECUTION_FAILURE'}}}}


def test_failed_work_partial_not_full_gate(tmp_path):
    row=failure(); assert f.valid_failed_work(row)
    path=tmp_path/'runtime/reports/mcel_worker_employment_acceptance'/row['run_id']/'report.json'
    path.parent.mkdir(parents=True); path.write_text(json.dumps(row))
    out=release.evaluate_functional(tmp_path)
    assert 'fa02-failed-work' in out['evidence']
    assert out['gates']['P0-03']['subgates']['testnet-paid']['status']!='PASS'
    assert 'cancellation' in out['gates']['P0-03']['subgates']['testnet-paid']['remaining']


@pytest.mark.parametrize('change',[
    lambda r:r.update(network='mainnet'),
    lambda r:r['checks']['fa02_failed_accounting']['after'].update(held_credit_wei=1),
    lambda r:r['checks']['fa02_failure_replay'].update(empty_claim=False),
    lambda r:r['checks']['worker_withdrawal'].update(status='FAIL'),
])
def test_invalid_failed_work_refused(change):
    row=failure(); change(row); assert not f.valid_failed_work(row)


def test_negative_lane_needs_explicit_testnet_permission():
    with pytest.raises(SystemExit): r03.parse(['--network','mainnet','--authorize-paid-work','--fa02-failed-work'])
    with pytest.raises(SystemExit): r03.parse(['--network','testnet','--fa02-failed-work'])
    assert r03.parse(['--network','testnet','--authorize-paid-work','--fa02-failed-work']).requester_officer=='o0'
    with pytest.raises(SystemExit): f.main(['--suite','testnet-failure'])


def test_intentional_provider_only_fails_after_correlated_offer():
    ex=r03.RunExecutor('req_x','model-x','fixture.x','prompt','',r03.IntentionalFailureProvider(),deterministic=True)
    ex.armed=True
    with pytest.raises(r03.GateError,match='FA02_INTENTIONAL_EXECUTION_FAILURE'):
        ex({'request_id':'req_x','session_id':'sess_x','work':{'model':'model-x','capabilities':['chat.completions','fixture.x'],
                                'messages':[{'role':'user','content':'prompt'}]}})
    assert ex.calls==1 and ex.failure['stage']=='deterministic_execution'


def test_durability_assertions_against_transactional_store(monkeypatch):
    # Exercise the whole accounting assertion path offline, while expressly
    # leaving real FDB and process restart proof to the live isolated lab.
    from main_computer.hub_credit_indexer import wallet_account_id
    from main_computer.stable_hub_worker_sessions import StableHubPayoutLedgerDirectory
    from main_computer.stable_hub_topology import load_stable_hub_topology
    from pathlib import Path
    from test_stable_hub_crash_recovery import TransactionalMemoryStore
    topology=load_stable_hub_topology(Path('deploy/hub-topology/smoke-topology.json'))
    store=TransactionalMemoryStore(); wallet='0x'+'ab'*20; account=wallet_account_id(wallet)
    ledger=StableHubPayoutLedgerDirectory(topology=topology,hub_id=topology.hubs[0].hub_id,store=store)
    ledger.fund_account(account_id=account,wallet_address=wallet,credits='1',replace=True)
    price={'amount':'0.512','unit':'credit'}
    hold=ledger.create_hold(account_id=account,wallet_address=wallet,request_id='req_crash_fixture',
                            session_id='sess_crash_fixture',worker_id='conn_fixture',selected_price=price,
                            requester_max_price=price,partition='ring-2')
    released=ledger.release_hold(hold_id=hold['hold_id'],session_id=hold['session_id'])
    monkeypatch.setattr(f.crash,'stable_worker_session_store_from_topology',lambda *a,**k:store)
    monkeypatch.setattr(f.crash,'_balance',lambda *a:ledger.get_account(account))
    result=f.crash._durability(topology,store,ledger,wallet,'test-msk',released,lambda:{'old_pid':1,'new_pid':2})
    assert all(result[k] is True for k in f.crash.DURABILITY_CHECKS)
