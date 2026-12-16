"""Current source witnesses and independent transactional regression controls."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pytest
from tools.python3_to_bend2 import law_stable_hub as law
from tools.python3_to_bend2 import proof_stable_hub
from main_computer.stable_hub_worker_sessions import StableHubWorkerSessionError
from test_stable_hub_fdb_atomic_accounting import _two_hubs, _reserve, _receipt_kwargs

ROOT=Path(__file__).resolve().parents[1]

def test_new_financial_witnesses_and_independent_mutants():
    rows,controls=law.witnesses(ROOT)
    assert len(rows)==24
    assert all(x['matches'] for x in rows),[x for x in rows if not x['matches']]
    assert len(controls)==12
    assert all(x['status']=='COUNTEREXAMPLE_OBSERVED' for x in controls.values()),controls


def test_source_linked_new_guards_are_enrolled():
    _,_,_,meta=proof_stable_hub.inventory(ROOT)
    assert {x['name'] for x in meta['decision_contracts']} >= {'hold_full_intention','charge_reserved_intention','claim_full_intention'}


def test_concurrent_conflicting_hold_intentions_commit_only_one():
    db,stores,a,b=_two_hubs()
    a.fund_account(account_id='account-one',wallet_address='0x'+'ab'*20,credits='2',replace=True)
    db.force_collision()
    def attempt(pair):
        l,run=pair
        try:return l.create_hold(account_id='account-one',wallet_address='0x'+'ab'*20,request_id='intent-race',session_id='intent-session',worker_id='worker-one',run_id=run,partition='ring-1',selected_price={'amount':'0.75','unit':'credit'},requester_max_price={'amount':'1','unit':'credit'})
        except StableHubWorkerSessionError as exc:return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(attempt,[(a,'run-a'),(b,'run-b')]))
    assert db.conflicts>=1
    assert results.count('request_hold_intent_conflict')==1
    d=stores[0].load();assert len(d['payout_holds'])==1
    account=d['payout_accounts']['account-one']
    assert account['held_credit_wei']=='750000000000000000'
    assert account['available_credit_wei']=='1250000000000000000'


def test_concurrent_claim_selection_conflict_commits_one_original_selection():
    db,stores,a,b=_two_hubs()
    a.fund_account(account_id='account-one',wallet_address='0x'+'ab'*20,credits='2',replace=True)
    one=a.spend_request_credit(**_receipt_kwargs())['worker_earning']['earning_id']
    two=a.spend_request_credit(**{**_receipt_kwargs(),'request_id':'other-request','run_id':'other-run'})['worker_earning']['earning_id']
    db.force_collision()
    def attempt(pair):
        l,eid=pair
        try:return l.record_worker_claim(worker_id='worker-one',earning_ids=[eid],idempotency_key='claim-race')
        except StableHubWorkerSessionError as exc:return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,[(a,one),(b,two)]))
    assert db.conflicts>=1
    assert results.count('worker_claim_idempotency_conflict')==1
    d=stores[0].load();assert len(d['worker_claims'])==1
    claim=next(iter(d['worker_claims'].values()))
    assert len(claim['earning_ids'])==1
    assert claim['requested_earning_ids']==claim['earning_ids']
    assert sum(e['claim_status']=='claimed' for e in d['worker_earnings'].values())==1
    before=stores[0].load()
    assert b.record_worker_claim(worker_id='worker-one',earning_ids=claim['earning_ids'],idempotency_key='claim-race')==claim
    assert stores[0].load()==before


def test_new_plan_transfers_only_exact_stock_c_references():
    from tools.python3_to_bend2.b03v9_certify_and_build import matching_stock_c
    old={'parts':[{'id':i,'source_sha256':'old','asset_sha256':{'effect.c':'x'}} for i in range(4)]}
    new={'parts':[old['parts'][0],{**old['parts'][1],'source_sha256':'changed'},
                   {**old['parts'][2],'asset_sha256':{'effect.c':'changed'}},
                   {**old['parts'][3],'id':4}]}
    assert matching_stock_c(old,new,{'0':'c0','1':'c1','2':'c2','3':'c3'})=={'0':'c0'}


def test_target_emitter_requires_unchanged_historical_certificate(tmp_path):
    from tools.python3_to_bend2 import b03v9_certify_and_build as v9
    from tools.python3_to_bend2 import b03v7_bend_perf_smoke as v7
    old=tmp_path/'historical.json';v7.save(old,{'status':v9.GOOD})
    target=tmp_path/'target.json';v7.save(target,{'status':v9.GOOD,'historical_certification':str(old),'historical_certification_sha256':v7.digest(old)})
    emitter=v9.Emitter(['bun'],{}, {},tmp_path,{},target,{})
    emitter.check_ready()
    v7.save(old,{'status':'FAILED'})
    with pytest.raises(ValueError,match='historical emitter certificate changed'):emitter.check_ready()
