"""Local regression of the fault boundary; actual Anvil/FDB is the lab gate."""
from dataclasses import dataclass
import json
from types import SimpleNamespace

import pytest

from main_computer import captain_cli
from main_computer.hub_credit_bridge_completion import JsonRpcClient
from main_computer import worker_earnings_settlement as s
from tools.stable_hub_lab import settlement_failure as lab
from tools.stable_hub_lab import run_lab
from tests import test_r05_native_earnings_settlement as old


@pytest.mark.parametrize('mode',['reject-send','stale-nonce','lose-send-response','lose-receipt'])
def test_actual_http_rpc_failure_boundary(mode,monkeypatch):
    proxy=lab.FaultProxy('http://127.0.0.1:12345')
    methods=[]
    def upstream(request):
        method=request['method']; methods.append(method)
        values={'eth_getTransactionCount':'0x2','eth_estimateGas':'0x100','eth_call':'0x',
                'eth_sendRawTransaction':old.EXEC_TX,'anvil_mine':None,'eth_getTransactionReceipt':{'status':'0x1'}}
        obj={'jsonrpc':'2.0','id':request['id'],'result':values[method]}
        if mode=='stale-nonce' and method=='eth_sendRawTransaction':
            obj={'jsonrpc':'2.0','id':request['id'],'error':{'code':-32000,'message':'nonce too low'}}
        return 200,json.dumps(obj).encode()
    monkeypatch.setattr(proxy,'forward',upstream)
    proxy.arm(mode)
    with proxy.serving() as url:
        rpc=JsonRpcClient(url,timeout_s=2)
        assert rpc.get_transaction_count(old.CAPTAIN)==(1 if mode=='stale-nonce' else 2)
        assert rpc.estimate_gas({'data':s.topic('executePayout(uint256)')[:10]+s.word(17)})==256
        if mode=='lose-receipt':
            assert rpc.send_raw_transaction(b'fake')==old.EXEC_TX
            with pytest.raises(RuntimeError,match='HTTP 504'):
                rpc.transaction_receipt(old.EXEC_TX)
        else:
            with pytest.raises(RuntimeError,match={'reject-send':'HTTP 502','stale-nonce':'nonce too low','lose-send-response':'HTTP 504'}[mode]):
                rpc.send_raw_transaction(b'fake')
    assert proxy.injected and proxy.simulated
    assert ('eth_sendRawTransaction' in methods)==(mode!='reject-send')
    assert ('anvil_mine' in methods)==(mode in ('lose-receipt','lose-send-response'))
    assert 'fake' not in json.dumps(proxy.events)


def test_proxy_refuses_wrong_mutation(monkeypatch):
    proxy=lab.FaultProxy('http://127.0.0.1:12345')
    proxy.arm('reject-send')
    proxy.last_estimate={'data':s.topic('secondPayout(uint256)')[:10]+s.word(17)}
    monkeypatch.setattr(proxy,'forward',lambda _:pytest.fail('non-execute request reached chain'))
    with pytest.raises(AssertionError,match='NON_EXECUTE'):
        proxy.dispatch({'method':'eth_sendRawTransaction','params':['0x00']})


@pytest.mark.parametrize('url',['https://127.0.0.1:1234','http://greatlibrary.io:1234','http://127.0.0.1:1234/?x=1','http://x@127.0.0.1:1234'])
def test_nonlocal_or_ambiguous_rpc_refused(url):
    with pytest.raises(AssertionError,match='NONLOCAL'):
        lab.FaultProxy(url)


@dataclass
class Runtime:
    wallet: object


@pytest.mark.parametrize('mode,expire',[(None,False),('reject-send',False),('stale-nonce',False),('lose-send-response',False),('lose-receipt',False),('reject-send',True)])
def test_production_operator_bound_claim_reproduction(tmp_path,monkeypatch,mode,expire):
    # Existing production ABI/receipt fixture; real ledger handler/operator.
    a,b,claim=old.fixture()
    class RPC(old.FakeRPC):
        def eth_call(self,*,to,data):
            if data==s.topic('nextProposalId()')[:10]: return '0x'+s.word(18)
            if data==s.topic('proposalState(uint256)')[:10]+s.word(self.proposal_id):
                return '0x'+s.word(5 if self.state==1 and self.height>400 else self.state)
            return super().eth_call(to=to,data=data)
        def rpc(self,method,params=None):
            if method=='eth_getBalance' and params[1]=='latest': return hex(old.AMOUNT if self.state==4 else 0)
            if method=='anvil_mine': self.height+=int(params[0],16);return None
            if method=='eth_call':
                if self.height>400: raise RuntimeError('expired')
                return '0x'
            return super().rpc(method,params)
    # Replacement proposal uses a different signed hash and ID. Model the old
    # proposal separately so its proof and execution log can still be queried.
    replacement_raw='0xabcdef'
    replacement_hash='0x'+s.keccak256(bytes.fromhex(replacement_raw[2:])).hex()
    class ReplacementRPC(RPC):
        def __init__(self):
            super().__init__(); self.retired=None; self.created=100; self.expires=400
            self.paid_block=110; self.next_id=18
        def eth_call(self,*,to,data):
            if data==s.topic('nextProposalId()')[:10]: return '0x'+s.word(self.next_id)
            if data==s.topic('proposalState(uint256)')[:10]+s.word(17) and self.retired:
                return '0x'+s.word(5)
            if data==s.topic('getPayoutProposal(uint256)')[:10]+s.word(17) and self.retired:
                return self.retired
            if data==s.topic('getPayoutProposal(uint256)')[:10]+s.word(self.proposal_id):
                raw=super().eth_call(to=to,data=data)
                # Tuple head has a leading offset word.
                words=[raw[i:i+64] for i in range(2,len(raw),64)]
                words[7]=s.word(self.created); words[8]=s.word(self.created+1); words[9]=s.word(self.expires)
                return '0x'+''.join(words)
            return super().eth_call(to=to,data=data)
        def rpc(self,method,params=None):
            if method=='eth_getLogs' and self.retired and params[0]['topics'][1]=='0x'+s.word(17): return []
            if method=='eth_getBalance' and params[1]!='latest': return hex(old.AMOUNT if params[1]==hex(self.paid_block) else 0)
            return super().rpc(method,params)
        def transaction_receipt(self,h):
            r=super().transaction_receipt(h)
            if r and h==self.proposal_hash:
                r['blockNumber']=hex(self.created)
            if r and h==old.EXEC_TX: r['blockNumber']=hex(self.paid_block)
            return r
        def send_raw_transaction(self,raw):
            assert raw==replacement_raw and self.proposal_id==17
            self.retired=self.eth_call(to=old.RESERVE,data=s.topic('getPayoutProposal(uint256)')[:10]+s.word(17))
            self.proposal_hash=replacement_hash; self.proposal_id=18; self.next_id=19
            self.created=self.height+1; self.expires=self.created+250; self.height+=3
            self.state=1; self.seconded=s.ZERO
            return replacement_hash
    rpc=ReplacementRPC(); chain=s.ReserveChain(rpc,old.RESERVE)
    old.reserved(a,b,claim,chain,rpc); rpc.seconded=old.BETA
    captain=SimpleNamespace(address=old.CAPTAIN,private_key=old.KEY)
    beta=SimpleNamespace(address=old.BETA,private_key=old.BETA_KEY)
    hubs=lab.LabHubs([a,b],chain,captain)
    proxy=lab.FaultProxy('http://127.0.0.1:12345')
    writes=[]
    def sender(runtime,**kwargs):
        writes.append(kwargs['function_signature'])
        if kwargs['function_signature']=='secondPayout(uint256)':
            rpc.seconded=old.BETA; return
        assert kwargs['function_signature']=='executePayout(uint256)'
        if proxy.mode:
            proxy.injected=proxy.simulated=True
            if mode in ('lose-send-response','lose-receipt'): rpc.state=4
            stage='receipt confirmation' if mode=='lose-receipt' else 'submission'
            raise captain_cli.CaptainCliError(f'Captain transaction failed during {stage}: injected. Transaction hash: {old.EXEC_TX}.')
        rpc.state=4
        if rpc.retired:
            rpc.paid_block=rpc.height+1; rpc.height+=3
    monkeypatch.setattr(lab.operator,'sign_proposal',lambda *a:{'raw_transaction':replacement_raw,'transaction_hash':replacement_hash})
    monkeypatch.setattr(captain_cli,'send_captain_contract_transaction',sender)
    report=lab.exercise_case(label='case',mode=mode,expire=expire,claim=claim,hubs=hubs,chain=chain,
                            runtime=Runtime(captain),beta=beta,root=tmp_path,proxy=proxy,direct=rpc)
    if expire:
        assert report['status']=='RECONCILED_EXACTLY_ONCE'
        assert report['operator_error']=='R05_PAYOUT_NOT_EXECUTED'
        assert report['expired_proposal_replaced'] and report['retire_replay_verified']
        assert report['interrupted_after_retire_verified'] and report['interrupted_after_begin_verified']
        assert hubs.status(claim)['state']=='paid' and len(writes)==3
    else:
        assert report['status']=='RECONCILED_EXACTLY_ONCE' and report['replay_verified']
        assert len(writes)==(2 if mode in ('reject-send','stale-nonce') else 1)
        assert hubs.status(claim)['state']=='paid'


def test_new_cli_branch_does_not_start_normal_hubs(monkeypatch):
    monkeypatch.setattr(lab,'run',lambda:{'status':'PASS_RECOVERY'})
    monkeypatch.setattr(run_lab,'serve_cluster',lambda **kw:pytest.fail('normal cluster started'))
    assert run_lab.main(['--reproduce-settlement-failure'])==0
    monkeypatch.setattr(lab,'run',lambda:{'status':'INCOMPLETE'})
    assert run_lab.main(['--reproduce-settlement-failure'])==1


class ExpiryRPC(old.FakeRPC):
    """ABI fixture for the old proposal; a refusal must leave both Hubs unchanged."""
    def __init__(self):
        super().__init__()
        self.expiry_events=[]
        self.expiry_state=5

    def eth_call(self,*,to,data):
        if data==s.topic('proposalState(uint256)')[:10]+s.word(self.proposal_id):
            return '0x'+s.word(self.expiry_state)
        return super().eth_call(to=to,data=data)

    def rpc(self,method,params=None):
        if method=='eth_getLogs': return self.expiry_events
        return super().rpc(method,params)


@pytest.mark.parametrize('failure', ['unconfirmed','executed','contested','not_expired','execution_log','unavailable_logs','wrong_reference','wrong_signer'])
def test_retire_requires_canonical_unpaid_expiry(failure):
    a,b,claim=old.fixture(); rpc=ExpiryRPC(); chain=s.ReserveChain(rpc,old.RESERVE)
    op=old.reserved(a,b,claim,chain,rpc); rpc.seconded=old.BETA; rpc.height=403
    reference=op['proposal_tx_hash']; key=old.KEY
    if failure=='unconfirmed': rpc.height=402
    elif failure=='executed': rpc.state=4
    elif failure=='contested': rpc.state=3
    elif failure=='not_expired': rpc.expiry_state=1
    elif failure=='execution_log': rpc.expiry_events=[{'transactionHash':old.EXEC_TX}]
    elif failure=='unavailable_logs': rpc.expiry_events=None
    elif failure=='wrong_reference': reference='0x'+'99'*32
    elif failure=='wrong_signer': key=old.BETA_KEY
    before=a.store.load()
    with pytest.raises(s.SettlementError): old.call(b,chain,claim,'retire',reference,key=key)
    assert a.store.load()==before and old.call(a,chain,claim,'status')==op


def test_retirement_preserves_obligation_and_rejects_old_proposal_hash(tmp_path):
    a,b,claim=old.fixture(); rpc=ExpiryRPC(); chain=s.ReserveChain(rpc,old.RESERVE)
    op=old.reserved(a,b,claim,chain,rpc); rpc.seconded=old.BETA; rpc.height=403
    path=lab.operator.journal_path(tmp_path,op)
    lab.operator.create_journal(path,op,{'raw_transaction':old.RAW,'transaction_hash':old.PROPOSE_TX})
    retired=old.call(b,chain,claim,'retire',old.PROPOSE_TX)
    assert retired['state']=='reserved' and retired['retired_proposals'][0]['proposal_id']==17
    assert retired['credit_wei']==op['credit_wei'] and retired['earning_ids']==op['earning_ids']
    assert old.call(a,chain,claim,'retire',old.PROPOSE_TX)==retired
    assert lab.operator.journal_path(tmp_path,retired)!=path and path.exists()
    with pytest.raises(s.SettlementError,match='proposal_tx_reused'):
        old.call(a,chain,claim,'begin',old.PROPOSE_TX)
    replacement=old.call(a,chain,claim,'begin','0x'+'99'*32)
    assert old.call(b,chain,claim,'retire',old.PROPOSE_TX)==replacement
    assert old.call(a,chain,claim,'status')==replacement
    assert a.store.load()['worker_claims'][claim['claim_id']]['settlement_status']=='onchain_reserved'


def test_automatic_retry_resumes_bound_proposal_and_preserves_diagnostics(tmp_path,monkeypatch):
    a,b,claim=old.fixture(); rpc=old.FakeRPC(); chain=s.ReserveChain(rpc,old.RESERVE)
    old.reserved(a,b,claim,chain,rpc); rpc.seconded=old.BETA
    captain=SimpleNamespace(address=old.CAPTAIN,private_key=old.KEY)
    beta=SimpleNamespace(address=old.BETA,private_key=old.BETA_KEY)
    hubs=lab.LabHubs([a,b],chain,captain); writes=[]; diagnostics=[]
    def send(runtime,**kwargs):
        assert kwargs['function_args']==['17']
        writes.append(kwargs['function_signature'])
        if len(writes)==1:
            raise captain_cli.CaptainCliError(f'Captain transaction failed during submission: HTTP 502. Transaction hash: {old.EXEC_TX}.')
        rpc.state=4
    monkeypatch.setattr(captain_cli,'send_captain_contract_transaction',send)
    monkeypatch.setattr(lab.operator.time,'sleep',lambda _:None)
    result=lab.operator.settle_one(claim,hubs,chain,Runtime(captain),beta,tmp_path,2,diagnostics=diagnostics)
    assert result['balance_delta_exact'] and result['payout']['proposal_id']==17
    assert len(writes)==2 and diagnostics[0]['http_status']==502 and diagnostics[0]['transaction_hash']==old.EXEC_TX
    assert hubs.status(claim)['state']=='paid'
