from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import time

import pytest

from main_computer import worker_earnings_settlement as s
from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message, keccak256
from main_computer.stable_hub_topology import load_stable_hub_topology
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore, StableHubPayoutLedgerDirectory
from tools import worker_earnings_settlement as operator

KEY = '0x'+'01'*32
BETA_KEY = '0x'+'02'*32
CAPTAIN = private_key_to_address(KEY)
BETA = private_key_to_address(BETA_KEY)
WALLET = '0x'+'13'*20
PAYER = '0x'+'14'*20
RESERVE = '0x'+'15'*20
AMOUNT = 50_000_000_000_000_000
RAW = '0x123456'
PROPOSE_TX = '0x'+keccak256(bytes.fromhex(RAW[2:])).hex()
EXEC_TX = '0x'+'ab'*32
BLOCK_HASH = '0x'+'cd'*32

def addr(a): return a[2:].rjust(64,'0')

def fixture():
    topo = load_stable_hub_topology(Path('deploy/hub-topology/mainnet-topology.json'))
    store = InMemoryStableWorkerSessionStore()
    a,b = [StableHubPayoutLedgerDirectory(topology=topo,hub_id=h,store=store) for h in topo.hub_ids()[:2]]
    a.fund_account(account_id=PAYER,wallet_address=PAYER,credits='3',replace=True)
    earned = a.spend_request_credit(account_id=PAYER,wallet_address=PAYER,request_id='r05-test',
        session_id='r05-session',run_id='r05-run',worker_id='disposable',worker_account_id=WALLET,
        selected_price={'amount':'0.05','unit':'compute_credit'},requester_max_price={'amount':'0.05','unit':'compute_credit'},
        partition='ring-1',result={'status':'success'})['worker_earning']
    c = a.record_worker_claim(worker_id=WALLET,earning_ids=[earned['earning_id']],idempotency_key='r05-claim')
    checkpoint = {'claim_id':c['claim_id'],'earning_id':earned['earning_id'],'wallet_address':WALLET,'claimed_credit_wei':str(AMOUNT)}
    return a,b,checkpoint


class FakeRPC:
    """Encode the deployed ABI and receipts, not the verifier's output shapes."""
    def __init__(self):
        self.state=0; self.memo=''; self.seconded=s.ZERO; self.proposal_hash=PROPOSE_TX
        self.recipient=WALLET; self.amount=AMOUNT; self.sent=[]; self.block_hash=BLOCK_HASH
        self.bad_execution=None; self.height=120; self.proposal_id=17
    def eth_call(self, *, to, data):
        assert to==RESERVE
        for i,a in enumerate((CAPTAIN,'0x'+'16'*20,BETA,'0x'+'17'*20)):
            if data==s.topic('getOffice(uint8)')[:10]+s.word(i): return '0x'+addr(a)
        if data==s.topic('getPayoutProposal(uint256)')[:10]+s.word(self.proposal_id):
            raw=self.memo.encode(); memo_tail=s.word(len(raw))+raw.hex().ljust((len(raw)+31)//32*64,'0')
            return '0x'+s.word(32)+''.join((s.word(self.proposal_id),s.word(1),addr(CAPTAIN),addr(self.recipient),
                  s.word(self.amount),s.word(13*32),s.word(100),s.word(101),s.word(400),addr(self.seconded),
                  addr(s.ZERO),addr(s.ZERO),s.word(self.state)))+memo_tail
        raise AssertionError(data)
    def rpc(self, method, params=None):
        if method=='eth_chainId': return hex(s.CHAIN)
        if method=='eth_getCode': return '0x1234'
        if method=='eth_blockNumber': return hex(self.height)
        if method=='eth_getBlockByNumber': return {'hash':self.block_hash}
        if method=='eth_getLogs':
            return [{'transactionHash':EXEC_TX}] if self.state==4 else []
        if method=='eth_getBalance': return hex(AMOUNT if params[1]==hex(110) else 0)
        raise AssertionError(method)
    def transaction_receipt(self, h):
        if h==self.proposal_hash and self.state:
            event={'address':RESERVE,'topics':[s.proposal_event_topic(),'0x'+s.word(self.proposal_id),'0x'+addr(CAPTAIN),'0x'+addr(self.recipient)],
                'data':'0x'+s.word(self.amount)+s.word(96)+s.word(400)+s.word(len(self.memo))+self.memo.encode().hex().ljust(192,'0')}
            return {'transactionHash':h,'to':RESERVE,'status':'0x1','blockNumber':hex(100),'blockHash':BLOCK_HASH,'logs':[event]}
        if h==EXEC_TX and self.state==4:
            event={'address':RESERVE,'topics':[s.execution_event_topic(),'0x'+s.word(self.proposal_id),'0x'+addr(self.recipient)],'data':'0x'+s.word(self.amount)}
            r={'transactionHash':h,'to':RESERVE,'status':'0x1','blockNumber':hex(110),'blockHash':BLOCK_HASH,'logs':[event]}
            if self.bad_execution=='amount': event['data']='0x'+s.word(self.amount+1)
            if self.bad_execution=='recipient': event['topics'][2]='0x'+addr(PAYER)
            if self.bad_execution=='contract': event['address']=PAYER
            if self.bad_execution=='failed': r['status']='0x0'
            if self.bad_execution=='id': event['topics'][1]='0x'+s.word(self.proposal_id+1)
            return r
        return None
    def send_raw_transaction(self, raw):
        assert raw==RAW
        self.sent.append(raw); self.state=1
        raise RuntimeError('lost submission response')


def call(directory,chain,claim,action,reference='',key=KEY,**changes):
    i=operator.make_intent(claim,cluster=directory.cluster_id,reserve=RESERVE,action=action,reference=reference)
    i.update(changes)
    return s.handle(directory,chain,i,sign_personal_message(s.canonical_intent(i),key))


def reserved(a,b,claim,chain,rpc):
    op=call(a,chain,claim,'prepare'); assert op==call(b,chain,claim,'prepare')
    op=call(b,chain,claim,'begin',PROPOSE_TX); rpc.memo=op['memo']; rpc.state=1
    op=call(a,chain,claim,'bind'); assert op['proposal_id']==17
    return op


def test_cross_hub_exactly_once_and_no_internal_credit():
    a,b,c=fixture(); rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE)
    initial=a.get_account(PAYER)
    assert call(a,chain,c,'status')['state']=='eligible'
    op=reserved(a,b,c,chain,rpc)
    with pytest.raises(ValueError,match='proposal_tx_conflict'):
        call(b,chain,c,'begin','0x'+'aa'*32)
    with pytest.raises(ValueError,match='worker_claim_already_batched'):
        b.create_worker_settlement_batch(worker_id=WALLET,claim_ids=[c['claim_id']],idempotency_key='other-rail')
    rpc.state=4; rpc.seconded=BETA
    result=call(b,chain,c,'finalize',EXEC_TX)
    assert result['state']=='paid' and result['receipt']['native_wei']==str(AMOUNT)
    assert call(a,chain,c,'finalize',EXEC_TX)==result==call(b,chain,c,'prepare')
    with pytest.raises(ValueError,match='receipt_conflict'):
        call(a,chain,c,'finalize','0x'+'bb'*32)
    data=a.store.load(); rows=[x for x in data['payout_transactions'].values() if x['transaction_type']=='worker_native_settlement']
    assert len(rows)==1 and rows[0]['credit_wei']==str(AMOUNT)
    assert data['worker_claims'][c['claim_id']]['settlement_status']=='paid_onchain'
    assert data['worker_earnings'][c['earning_id']]['status']=='paid'
    assert a.get_account(WALLET) is None and a.get_account(PAYER)==initial


@pytest.mark.parametrize('mutation', ['amount','recipient','contract','failed','id','reorg','unconfirmed'])
def test_rejects_forged_or_unconfirmed_receipts(mutation):
    a,b,c=fixture(); rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE)
    reserved(a,b,c,chain,rpc); rpc.state=4; rpc.seconded=BETA
    if mutation=='reorg': rpc.block_hash='0x'+'ff'*32
    elif mutation=='unconfirmed': rpc.height=111
    else: rpc.bad_execution=mutation
    before=a.store.load()
    with pytest.raises(ValueError): call(b,chain,c,'finalize',EXEC_TX)
    assert a.store.load()==before


@pytest.mark.parametrize('mutation', ['wrong_signer','expired','wrong_chain','wrong_claim_amount','wrong_wallet','bad_charge','internal_batch'])
def test_authorization_and_eligibility_refusal(mutation):
    a,b,c=fixture(); rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE); kwargs={}
    if mutation=='wrong_signer': kwargs['key']=BETA_KEY
    elif mutation=='expired': kwargs['expires_at']=int(time.time())-1
    elif mutation=='wrong_chain': kwargs['chain_id']=1
    elif mutation=='wrong_claim_amount': kwargs['credit_wei']='1'
    elif mutation=='wrong_wallet': kwargs['wallet_address']=PAYER
    elif mutation=='bad_charge':
        d=a.store.load(); next(iter(d['payout_charges'].values()))['charged_credit_wei']='1'; a.store.save(d)
    elif mutation=='internal_batch':
        batch=a.create_worker_settlement_batch(worker_id=WALLET,claim_ids=[c['claim_id']]); a.settle_worker_settlement_batch(batch_id=batch['batch_id'])
    before=a.store.load()
    with pytest.raises(ValueError): call(a,chain,c,'prepare',**kwargs)
    assert before==a.store.load()


def test_no_approval_before_verified_binding():
    a,b,c=fixture(); rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE)
    op=call(a,chain,c,'prepare'); call(b,chain,c,'begin',PROPOSE_TX)
    rpc.memo=op['memo']; rpc.state=1; rpc.seconded=BETA
    with pytest.raises(ValueError,match='not_bindable'): call(a,chain,c,'bind')
    assert call(b,chain,c,'status')['state']=='proposing'


def test_cross_hub_racing_proposal_hashes():
    a,b,c=fixture(); rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE)
    call(a,chain,c,'prepare')
    def begin(pair):
        directory,h=pair
        try: return call(directory,chain,c,'begin',h)
        except ValueError: return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(begin,[(a,PROPOSE_TX),(b,'0x'+'99'*32)]))
    assert sum(r is not None for r in results)==1
    assert call(a,chain,c,'status')==call(b,chain,c,'status')


def test_operator_recovers_same_proposal_and_replays_without_new_transactions(tmp_path,monkeypatch):
    from main_computer import captain_cli
    a,b,c=fixture(); rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE)
    class Hubs:
        clients={'a':a,'b':b}
        def call(self,hub,claim,action,reference=''): return call(self.clients[hub],chain,claim,action,reference)
        def status(self,claim):
            x=self.call('a',claim,'status'); assert x==self.call('b',claim,'status'); return x
        def change(self,claim,action,reference=''):
            self.call('a',claim,action,reference); return self.status(claim)
    hubs=Hubs()
    # Simulate interruption after proposal hash is committed but before send.
    op=hubs.change(c,'prepare'); rpc.memo=op['memo']
    journal=operator.journal_path(tmp_path,op)
    operator.create_journal(journal,op,{'raw_transaction':RAW,'transaction_hash':PROPOSE_TX})
    hubs.change(c,'begin',PROPOSE_TX)
    class Runtime:
        pass
    from dataclasses import dataclass
    @dataclass
    class RT:
        wallet:object
    captain=SimpleNamespace(address=CAPTAIN,private_key=KEY); beta=SimpleNamespace(address=BETA,private_key=BETA_KEY)
    def send(runtime,**kwargs):
        sig=kwargs['function_signature']; assert kwargs['function_args']==['17']
        if sig.startswith('second'): rpc.seconded=BETA
        elif sig.startswith('execute'): rpc.state=4
        else: raise AssertionError(sig)
        writes.append(sig)
        raise RuntimeError('lost response after transaction')
    writes=[]; monkeypatch.setattr(captain_cli,'send_captain_contract_transaction',send)
    result=operator.settle_one(c,hubs,chain,RT(captain),beta,tmp_path,2)
    assert result['balance_delta_exact'] and result['both_hubs_agree']
    assert rpc.sent==[RAW] and len(writes)==2
    assert operator.settle_one(c,hubs,chain,RT(captain),beta,tmp_path,2)==result
    assert rpc.sent==[RAW] and len(writes)==2


def test_proposal_journal_missing_refuses_replacement(tmp_path):
    a,b,c=fixture(); rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE)
    op=call(a,chain,c,'prepare'); op=call(b,chain,c,'begin',PROPOSE_TX)
    with pytest.raises(ValueError,match='JOURNAL_UNAVAILABLE'):
        operator.recover_or_send_proposal(chain,op,tmp_path/'missing.json',1)
    assert rpc.sent==[]


def test_new_operator_flags_exclude_other_financial_operations():
    from tools import mcel_worker_employment_acceptance as r03
    args = ['--network','mainnet','--settle-earnings','1'*24,'2'*24]
    assert not r03.parse(args).authorize_mainnet_settlement
    assert r03.parse(args+['--authorize-mainnet-settlement']).authorize_mainnet_settlement
    for bad in [args+['--authorize-paid-work'],args+['--resident-org'],
                args+['--settlement-preflight','1'*24,'2'*24],
                ['--network','mainnet','--authorize-mainnet-settlement']]:
        with pytest.raises(SystemExit): r03.parse(bad)


def test_http_route_requires_signed_captain_intent(monkeypatch):
    import http.client
    import json
    import threading
    from main_computer.stable_hub import create_stable_hub_server
    a,b,c=fixture(); rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE)
    monkeypatch.setattr(s.ReserveChain,'from_directory',classmethod(lambda cls,directory: chain))
    server=create_stable_hub_server(topology=a.topology,hub_id=a.hub.hub_id,bind_host='127.0.0.1',bind_port=0,
                                    worker_session_store=a.store)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    def post(body):
        conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
        try:
            conn.request('POST',operator.PATH,json.dumps(body),{'Content-Type':'application/json'})
            r=conn.getresponse(); return r.status,json.loads(r.read())
        finally: conn.close()
    try:
        i=operator.make_intent(c,cluster=a.cluster_id,reserve=RESERVE,action='prepare')
        before=a.store.load()
        status,_=post({'intent':i,'signature':sign_personal_message(s.canonical_intent(i),BETA_KEY)})
        assert status==400 and before==a.store.load()
        status,_=post({'intent':i,'signature':'0x'+'00'*65,'settlement_reference':'forged'})
        assert status==400 and before==a.store.load()
        status,result=post({'intent':i,'signature':sign_personal_message(s.canonical_intent(i),KEY)})
        assert status==200 and result['settlement']['state']=='reserved'
    finally:
        server.shutdown();server.server_close();thread.join(3)


def test_fdb_conflict_retries_preserve_one_cross_hub_proposal_hash():
    import threading
    from test_stable_hub_fdb_atomic_accounting import _two_hubs
    memory,_,c=fixture()
    db,stores,a,b=_two_hubs()
    # Use the real FDB store's retry boundary with the existing fake DB,
    # distinct locks, and a real Mainnet topology in both directories.
    topo=memory.topology
    a=StableHubPayoutLedgerDirectory(topology=topo,hub_id=topo.hub_ids()[0],store=stores[0])
    b=StableHubPayoutLedgerDirectory(topology=topo,hub_id=topo.hub_ids()[1],store=stores[1]); b._lock=threading.Lock()
    stores[0].atomic(lambda: stores[0].save(memory.store.load()))
    rpc=FakeRPC(); chain=s.ReserveChain(rpc,RESERVE)
    call(a,chain,c,'prepare'); db.force_collision()
    def begin(pair):
        directory,h=pair
        try: return call(directory,chain,c,'begin',h)
        except ValueError: return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(begin,[(a,PROPOSE_TX),(b,'0x'+'98'*32)]))
    assert db.conflicts>=1 and sum(r is not None for r in results)==1
    assert call(a,chain,c,'status')==call(b,chain,c,'status')
