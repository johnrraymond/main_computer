"""Testnet uses the existing rail; cancellation is real preacceptance expiry."""
import json
import http.client
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from main_computer import worker_earnings_settlement as s
from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
from main_computer.worker_live_session import _WorkerHubLiveSessionClient
from tools import fa02_financial_acceptance as fa
from tools import fa02_testnet_settlement as settlement
from tools import mcel_worker_employment_acceptance as r03
from tools import release_acceptance as acceptance
from tools import worker_earnings_settlement as operator
from tests import test_r05_native_earnings_settlement as old
from tests import test_stable_hub_hardening as h


def test_testnet_same_rail_and_mainnet_signature_rejected():
    a,_,claim=old.fixture()
    a.topology=replace(a.topology,network={**a.topology.network,'network_key':'testnet','network_kind':'testnet','chain_id':'42424241'})
    class RPC(old.FakeRPC):
        def rpc(self,method,params=None):
            return hex(settlement.CHAIN) if method=='eth_chainId' else super().rpc(method,params)
    rpc=RPC(); chain=s.ReserveChain(rpc,old.RESERVE,settlement.CHAIN)
    def call(action,ref=''):
        return old.call(a,chain,claim,action,ref,chain_id=settlement.CHAIN)
    assert call('status')['state']=='eligible'
    with pytest.raises(ValueError,match='scope_or_expiry'):
        old.call(a,chain,claim,'prepare')
    op=call('prepare'); assert op['state']=='reserved'
    op=call('begin',old.PROPOSE_TX); rpc.memo=op['memo']; rpc.state=1
    op=call('bind'); assert op['proposal_id']==17
    rpc.state=4; rpc.seconded=old.BETA
    paid=call('finalize',old.EXEC_TX)
    assert paid['receipt']['chain_id']==settlement.CHAIN and paid['receipt']['native_wei']==str(old.AMOUNT)
    assert paid==call('finalize',old.EXEC_TX)==call('prepare')


def test_live_isolated_offer_expiry_and_late_ack(tmp_path,monkeypatch):
    port=h._free_port(); url=f'http://127.0.0.1:{port}'; path=tmp_path/'topo.json'
    h._write_test_topology(path,hub1_url=f'http://127.0.0.1:{h._free_port()}',hub3_url=url)
    server,thread=h._start_server(topology_path=path,hub_id='dev-hub3',bind_port=port,
        msk_store=InMemoryStableMultiSessionKeyStore(),worker_store=InMemoryStableWorkerSessionStore(),work_offer_timeout_seconds=0.5)
    slot=None
    try:
        worker=h._issue_msk(url,private_key=h.WORKER_PRIVATE_KEY,user_slug=h.WORKER_USER_SLUG,request_id='fa02-worker')['key']
        payer=h._issue_msk(url,private_key=h.REQUESTER_PRIVATE_KEY,user_slug=h.REQUESTER_USER_SLUG,request_id='fa02-payer')['key']
        server.payout_ledger_directory.fund_account(account_id=payer['account_id'],wallet_address=payer['wallet_address'],credits='1',replace=True)
        executed=[]
        slot=_WorkerHubLiveSessionClient(hub_url=url,worker_id='fa02-worker',auth_message={
            'type':'worker.auth','worker_id':'fa02-worker','multisession_authorization':{'kind':'multisession_key','multisession_key_id':worker['id']},
            'market':{'models':['fa02'],'rings':['ring-2'],'price':{'amount':'0.05','unit':'credit'},'capabilities':['python'],'max_concurrency':1}},work_executor=lambda offer:executed.append(offer))
        slot.start()
        payload=h._valid_request_body(payer['id'],request_id='fa02-cancel'); payload['work']['model']='fa02'
        def balance():
            row=server.payout_ledger_directory.get_account(payer['account_id'])
            return {k:int(row[k]) for k in ('available_credit_wei','held_credit_wei','spent_credit_wei')}
        def empty():
            return not server.payout_ledger_directory.store.load().get('worker_earnings')
        monkeypatch.setattr(r03,'HTTPSConnection',http.client.HTTPConnection)
        checkpoints=[]
        proof=r03.probe_cancelled_offer(slot,SimpleNamespace(host='127.0.0.1',port=port),payload=payload,owner='dev-hub3',cluster=server.topology.cluster_id,
            before=balance(),read_balance=balance,read_claim=empty,execution_count=lambda:len(executed),timeout=5,submit_checkpoint=lambda:checkpoints.append(True))
        assert checkpoints==[True] and proof['late_ack_refused'] and proof['before']==proof['after']
        assert not server.accepted_work_session_directory.get_session(proof['offer_id'])
        assert empty() and not executed
    finally:
        if slot: slot.close()
        server.shutdown(); server.server_close(); thread.join(timeout=3)


def cancel_report():
    money={'available_credit_wei':r03.AMOUNT,'held_credit_wei':0,'spent_credit_wei':123}
    checks={k:{'status':'PASS'} for k in r03.FA02_CANCEL_GATES}
    checks['fa02_cancelled_offer'].update(scope='preacceptance-offer-expiry',http_status=504,reason='worker_offer_timeout',offer_id='sess_example',
        offer_expired=True,no_accepted_session=True,late_ack_refused=True,no_charge=True,no_earning=True,empty_claim=True,
        execution_count=0,before=money,after=dict(money),ai_inference_performed=False)
    return {'schema':'mcel.worker.employment.acceptance.v1','network':'testnet','scope':'deployed-testnet-preacceptance-offer-cancellation',
        'status':'PASS_FA02_CANCELLED_OFFER_ONLY','paid_submission_attempted':True,'paid_outcome':'OFFER_CANCELLED','execution_mode':'deterministic_test_executor',
        'checks':checks,'msk_cleanup':{'org':'PASS','requester':'PASS'},'execution_diagnostics':{'executor':{'ai_inference_performed':False,'test_offer_count':0,'result_ready':False}}}


@pytest.mark.parametrize('field,value',[('http_status',200),('late_ack_refused',False),('execution_count',1),('empty_claim',False),('no_accepted_session',False)])
def test_cancellation_evidence_fail_closed(field,value):
    row=cancel_report(); assert fa.valid_cancelled_offer(row)
    row['checks']['fa02_cancelled_offer'][field]=value
    assert not fa.valid_cancelled_offer(row)


def test_composite_acceptance_requires_all_three_work_proofs(tmp_path):
    found={k:{} for k in ('R03A','fa02-failed-work','fa02-cancelled-offer')}
    row=acceptance.evaluate_functional(tmp_path,observations=(found,[]))['gates']['P0-03']['subgates']
    assert row['testnet-paid']['status']=='PASS' and row['testnet-settlement']['status']!='PASS'
    assert 'postacceptance' in row['testnet-paid']['limitations'][0]
    for k in found:
        part={x:y for x,y in found.items() if x!=k}
        assert acceptance.evaluate_functional(tmp_path,observations=(part,[]))['gates']['P0-03']['subgates']['testnet-paid']['status']!='PASS'


def test_explicit_network_permissions_and_settlement_preflight(monkeypatch):
    with pytest.raises(SystemExit): fa.main(['--suite','testnet-cancellation'])
    with pytest.raises(SystemExit): fa.main(['--suite','testnet-settlement','--authorize-testnet-settlement'])
    with pytest.raises(SystemExit): r03.parse(['--network','mainnet','--authorize-paid-work','--fa02-cancelled-offer'])
    calls=[]
    monkeypatch.setattr(settlement,'run',lambda a,b,execute: calls.append((a,b,execute)) or {'status':'PASS_PREFLIGHT_ONLY'})
    assert fa.main(['--suite','testnet-settlement','--source-run','a','--funding-run','b'])==0
    assert calls==[('a','b',False)]


def test_canonical_receipt_and_event_reject_wrong_amount_and_reorg():
    escrow=old.RESERVE; tx='0x'+'aa'*32; bh='0x'+'bb'*32; did='0x'+'cc'*32; w='0x'+old.addr(old.WALLET)
    sig='CreditDeposited(bytes32,address,address,uint256,string)'
    receipt={'transactionHash':tx,'to':escrow,'status':'0x1','blockNumber':'0x64','blockHash':bh,'logs':[{
        'address':escrow,'topics':[s.topic(sig),did,w,w],'data':'0x'+s.word(old.AMOUNT)}]}
    class RPC:
        def transaction_receipt(self,h): return receipt
        def rpc(self,method,params=None): return {'hash':bh} if method=='eth_getBlockByNumber' else '0x70'
    rpc=RPC(); assert settlement.canonical_receipt(rpc,tx,escrow)==receipt
    assert settlement.event(receipt,escrow,sig,[did,w,w],old.AMOUNT)
    with pytest.raises(ValueError,match='EVENT_MISMATCH'): settlement.event(receipt,escrow,sig,[did,w,w],old.AMOUNT+1)
    receipt['blockHash']='0x'+'dd'*32
    with pytest.raises(ValueError,match='NOT_FINAL'): settlement.canonical_receipt(rpc,tx,escrow)


def test_settlement_report_requires_exact_historical_sources_and_replay(tmp_path):
    from test_worker_consolidated_acceptance import managed, put
    from tests.test_fa02_financial_acceptance import failure
    path=managed(tmp_path); source=json.loads(path.read_text()); source['msk_cleanup']={'org':'PASS','requester':'PASS'}
    source['checks']['org_earning_claim']['settlement_status']='NOT_SETTLED'; put(path,source)
    failed=failure(); failed['run_id']='b'*24
    payer=source['checks']['requester_funding']['wallet_address']
    failed['checks']['requester_funding'].update(wallet_address=payer,available_credit_wei=str(r03.AMOUNT))
    failed['requester_replenishment']={'status':'funded','depositId':'0x'+'de'*32,'topUpCreditWei':str(r03.AMOUNT),'initial_credit_wei':'0'}
    funding=put(tmp_path/settlement.EMP/failed['run_id']/'report.json',failed)
    claim,dep=settlement.sources(tmp_path,source['run_id'],failed['run_id'])
    money={'available_credit_wei':r03.AMOUNT,'held_credit_wei':0,'spent_credit_wei':0,'bridge_completed_credit_wei':r03.AMOUNT}
    receipt={'chain_id':settlement.CHAIN,'wallet_address':claim['wallet_address'],'reserve':old.RESERVE,'proposal_id':1,'block_number':100,
             'native_wei':str(r03.AMOUNT),'transaction_hash':'0x'+'ab'*32,'block_hash':'0x'+'cd'*32}
    row={'schema':settlement.SCHEMA,'status':'PASS','network':'testnet','chain_id':settlement.CHAIN,'paid_work':False,'new_deposit':False,
         'mainnet_mutations':False,'settlement_authorized':True,'mutation_attempted':True,'source_claim':claim,'source_deposit':dep,
         'hub_ids':[settlement.HUB],'governance':{'reserve':old.RESERVE,'captain_verified':True,'beta_verified':True},
         'bridge':{**dep,'chain_id':settlement.CHAIN,'ledger_credit_wei':dep['amount_wei'],'funding_tx_hash':'0x'+'12'*32,
             'completion_tx_hash':'0x'+'34'*32,'funding_block_hash':'0x'+'56'*32,'completion_block_hash':'0x'+'78'*32,
             'deposit_completed':True,'receipt_events_verified':True,'historical_delta_verified':True},
         'bridge_replay':{'before':money,'after':dict(money),'delta_credit_wei':'0','completion_sent':False,'idempotent':True,'disposable_msk_revoked':True},
         'payout':{**claim,'verified_hub_ids':[settlement.HUB],'balance_delta_exact':True,'finalization_replay_verified':True,
             'single_proposal_executed':True,'payout':receipt,'balance_before_wei':'0','balance_after_wei':str(r03.AMOUNT),'balance_delta_wei':str(r03.AMOUNT)}}
    assert settlement.valid_report(tmp_path,row)
    saved=put(tmp_path/settlement.BASE/'testnet-settlement.json',row)
    assert acceptance.evaluate_functional(tmp_path)['gates']['P0-03']['subgates']['testnet-settlement']['status']=='PASS'
    row['bridge_replay']['after']['available_credit_wei']+=1
    assert not settlement.valid_report(tmp_path,row)
    row['bridge_replay']['after']=dict(money); row['payout']['payout']['chain_id']=s.CHAIN
    assert not settlement.valid_report(tmp_path,row)
    row['payout']['payout']['chain_id']=settlement.CHAIN
    funding.write_text(funding.read_text()+'\n')
    assert not settlement.valid_report(tmp_path,row)
    assert acceptance.evaluate_functional(tmp_path)['gates']['P0-03']['subgates']['testnet-settlement']['status']!='PASS'
