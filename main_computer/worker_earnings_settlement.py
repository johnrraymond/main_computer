"""Wallet-owned earnings -> native reserve payout. No internal credit mint.

The shared Stable ledger reserves one claim, then binds one Captain proposal
transaction and proposal ID before Beta approval. Only canonical reserve-chain
evidence can finalize. Network calls are outside retryable FDB transactions.
The deployed reserve enforces single execution of the bound proposal. Reserve
signers must use this protocol, not independently approve other proposals for
an entitlement (the existing contract has no claim-ID uniqueness constraint).
"""
from __future__ import annotations

import hashlib
import json
import re
import time

from main_computer.contract_config import get_contract_address, load_contract_config
from main_computer.hub_credit_bridge_completion import JsonRpcClient
from main_computer.multisession_key_signing import keccak256, recover_personal_sign_address
from main_computer.stable_hub_worker_sessions import utc_now

SCHEMA = 'main-computer.worker-native-settlement.v1'
ADDRESS = re.compile(r'0x[0-9a-f]{40}\Z')
HASH = re.compile(r'0x[0-9a-f]{64}\Z')
CLAIM = re.compile(r'wclaim_[0-9a-f]{1,100}\Z')
ZERO = '0x'+'0'*40
ACTIONS = {'status', 'prepare', 'begin', 'bind', 'finalize', 'retire'}
CHAIN = 42424240  # Mainnet compatibility for R05.
CHAINS = {'mainnet': CHAIN, 'testnet': 42424241}


def directory_chain_id(directory):
    network = directory.topology.network
    key = network.get('network_key')
    require(key in CHAINS and key == network.get('network_kind')
            and str(network.get('chain_id')) == str(CHAINS[key]),
            'native_settlement_network_scope_invalid')
    return CHAINS[key]
# Existing bridge convention: one native base unit per compute-credit atom.
# Require additional canonical blocks before recording a chain payment.
CONFIRMATIONS = 2


class SettlementError(ValueError):
    def __init__(self, reason):
        super().__init__(reason)
        self.code = reason.upper()


def require(ok, reason):
    if not ok:
        raise SettlementError(reason)


def canonical_intent(intent):
    fields = {'schema','action','cluster_id','chain_id','reserve','claim_id','wallet_address',
              'credit_wei','reference','expires_at'}
    require(type(intent) is dict and set(intent) == fields and intent['schema'] == SCHEMA,
            'native_settlement_invalid_intent')
    require(isinstance(intent['action'], str) and intent['action'] in ACTIONS and type(intent['chain_id']) is int and
            isinstance(intent['cluster_id'], str) and bool(re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', intent['cluster_id'])),
            'native_settlement_invalid_scope')
    for field in ('reserve','wallet_address'):
        require(isinstance(intent[field], str) and ADDRESS.fullmatch(intent[field]) and intent[field] != ZERO,
                'native_settlement_invalid_address')
    require(isinstance(intent['claim_id'], str) and CLAIM.fullmatch(intent['claim_id']), 'native_settlement_invalid_claim')
    require(isinstance(intent['credit_wei'], str) and re.fullmatch(r'[1-9][0-9]{0,76}', intent['credit_wei'])
            and int(intent['credit_wei']) < 2**256, 'native_settlement_invalid_amount')
    ref = intent['reference']
    require(isinstance(ref, str) and (bool(HASH.fullmatch(ref)) if intent['action'] in ('begin','finalize','retire') else ref == ''),
            'native_settlement_invalid_reference')
    require(type(intent['expires_at']) is int, 'native_settlement_invalid_expiry')
    return json.dumps(intent, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def memo_for(intent):
    scope = [intent[k] for k in ('cluster_id','chain_id','reserve','claim_id','wallet_address','credit_wei')]
    return 'mc-worker-native-v1:' + hashlib.sha256(json.dumps(scope,separators=(',',':')).encode()).hexdigest()


def topic(signature):
    return '0x'+keccak256(signature.encode()).hex()


def word(n):
    return f'{int(n):064x}'


def address_word(value):
    require(len(value) == 64 and int(value[:24],16) == 0, 'reserve_invalid_address_word')
    return '0x'+value[-40:].lower()


def proposal_event_topic():
    return topic('PayoutProposed(uint256,address,address,uint256,string,uint64)')


def execution_event_topic():
    return topic('PayoutExecuted(uint256,address,uint256)')


class ReserveChain:
    def __init__(self, rpc, reserve, chain_id=CHAIN):
        self.rpc, self.reserve, self.chain_id = rpc, reserve.lower(), int(chain_id)
        require(ADDRESS.fullmatch(self.reserve) and self.reserve != ZERO, 'reserve_configuration_invalid')
        require(int(rpc.rpc('eth_chainId'),16) == self.chain_id, 'reserve_chain_mismatch')
        require(rpc.rpc('eth_getCode',[self.reserve,'latest']) not in (None,'0x','0x0'), 'reserve_code_missing')

    @classmethod
    def from_directory(cls, directory):
        network = directory.topology.network
        chain_id = directory_chain_id(directory)
        require(directory.topology.storage.get('backend') == 'foundationdb' and callable(getattr(directory.store,'atomic',None)),
                'native_settlement_shared_ledger_required')
        _, config = load_contract_config(network['network_key'], required=True)
        url = str(network.get('chain_rpc_url') or '')
        # Internal deployments use a private HTTP RPC supplied by the Hub
        # topology; the client never supplies an RPC endpoint.
        from urllib.parse import urlsplit
        parsed = urlsplit(url)
        require(parsed.scheme in ('http','https') and parsed.hostname and not parsed.username and
                not parsed.password and not parsed.query and not parsed.fragment, 'native_settlement_trusted_rpc_required')
        return cls(JsonRpcClient(url), get_contract_address(config,'xlag-bridge-reserve'), chain_id)

    def call(self, signature, *args):
        result = self.rpc.eth_call(to=self.reserve, data=topic(signature)[:10]+''.join(word(v) for v in args))
        require(isinstance(result,str) and result.startswith('0x') and len(result) >= 66,
                'reserve_call_invalid')
        return result[2:].lower()

    def uint(self, signature, *args):
        raw = self.call(signature,*args)
        require(len(raw) == 64, 'reserve_uint_invalid')
        return int(raw,16)

    def office(self, index):
        return address_word(self.call('getOffice(uint8)',index))

    def proposal(self, proposal_id):
        raw = self.call('getPayoutProposal(uint256)',proposal_id)
        # A single ABI dynamic tuple: first word is offset to its 13-word head.
        require(int(raw[:64],16) == 32 and len(raw) >= 64*15, 'reserve_proposal_abi_invalid')
        data = raw[64:]
        w = [data[i*64:(i+1)*64] for i in range(13)]
        offset = int(w[5],16)*2
        require(offset == 13*64 and len(data) >= offset+64, 'reserve_proposal_memo_offset_invalid')
        length = int(data[offset:offset+64],16)
        require(length <= 512 and len(data) >= offset+64+length*2, 'reserve_proposal_memo_invalid')
        memo = bytes.fromhex(data[offset+64:offset+64+length*2]).decode('utf-8')
        require(int(w[0],16) == proposal_id and int(w[1],16) == 1, 'reserve_proposal_identity_invalid')
        return {'proposal_id':proposal_id,'captain':address_word(w[2]),'recipient':address_word(w[3]),
                'amount_wei':str(int(w[4],16)),'memo':memo,'created_block':int(w[6],16),
                'executable_block':int(w[7],16),'expires_block':int(w[8],16),
                'seconded_by':address_word(w[9]),'belayed_by':address_word(w[10]),
                'contested_by':address_word(w[11]),'state':int(w[12],16)}

    def verify_proposal(self, op, proposal_id):
        p = self.proposal(proposal_id)
        require(p['recipient'] == op['wallet_address'] and p['amount_wei'] == op['credit_wei']
                and p['memo'] == op['memo'], 'reserve_proposal_entitlement_mismatch')
        return p

    def receipt(self, tx_hash):
        require(bool(HASH.fullmatch(tx_hash)), 'reserve_receipt_hash_invalid')
        r = self.rpc.transaction_receipt(tx_hash)
        require(isinstance(r,dict) and str(r.get('transactionHash','')).lower() == tx_hash
                and str(r.get('to','')).lower() == self.reserve and int(r.get('status','0x0'),16) == 1,
                'reserve_receipt_not_successful')
        block = self.rpc.rpc('eth_getBlockByNumber',[r['blockNumber'],False])
        require(isinstance(block,dict) and block.get('hash') == r.get('blockHash') and
                int(self.rpc.rpc('eth_blockNumber'),16) >= int(r['blockNumber'],16)+CONFIRMATIONS,
                'reserve_receipt_not_canonical_confirmed')
        return r

    def event(self, receipt, signature, count):
        logs = [x for x in receipt.get('logs',[]) if isinstance(x,dict) and
                str(x.get('address','')).lower() == self.reserve and isinstance(x.get('topics'),list)
                and x['topics'] and str(x['topics'][0]).lower() == signature]
        require(len(logs) == 1 and len(logs[0]['topics']) == count and not logs[0].get('removed',False),
                'reserve_receipt_event_mismatch')
        return logs[0]

    def bound_proposal(self, op):
        r = self.receipt(op['proposal_tx_hash'])
        event = self.event(r,proposal_event_topic(),4)
        pid = int(event['topics'][1],16)
        p = self.verify_proposal(op,pid)
        raw = str(event.get('data',''))
        require(raw.startswith('0x') and len(raw) >= 194 and
                str(event['topics'][2]).lower() == '0x'+p['captain'][2:].rjust(64,'0') and
                str(event['topics'][3]).lower() == '0x'+op['wallet_address'][2:].rjust(64,'0') and
                int(raw[2:66],16) == int(op['credit_wei']) and p['created_block'] == int(r['blockNumber'],16),
                'reserve_proposal_receipt_mismatch')
        require(p['state'] == 1 and p['seconded_by'] == ZERO and p['belayed_by'] == ZERO and
                p['contested_by'] == ZERO and p['captain'] == self.office(0) and
                int(self.rpc.rpc('eth_blockNumber'),16) < p['expires_block'], 'reserve_proposal_not_bindable')
        return pid

    def expired_unpaid(self, op):
        """Only a canonically expired, never executed bound proposal is replaceable.

        Effective expiry is a contract rule, not a local timer. Verify after
        additional blocks, and check the entire possible execution interval.
        Governance refusals (including belay/contest) are never recycled.
        """
        pid = op['proposal_id']
        p = self.verify_proposal(op, pid)
        checkpoint = p['expires_block'] + 1
        require(p['state'] in (1,5) and p['belayed_by'] == p['contested_by'] == ZERO,
                'reserve_expiry_not_replaceable')
        require(int(self.rpc.rpc('eth_blockNumber'),16) >= checkpoint + CONFIRMATIONS,
                'reserve_expiry_not_confirmed')
        block = self.rpc.rpc('eth_getBlockByNumber',[hex(checkpoint),False])
        require(isinstance(block,dict) and isinstance(block.get('hash'),str) and HASH.fullmatch(block['hash']),
                'reserve_expiry_block_unverified')
        require(self.uint('proposalState(uint256)',pid) == 5,'reserve_proposal_not_expired')
        for start in range(p['created_block'],p['expires_block']+1,1000):
            logs = self.rpc.rpc('eth_getLogs',[{'address':self.reserve,'fromBlock':hex(start),
                'toBlock':hex(min(p['expires_block'],start+999)),
                'topics':[execution_event_topic(),'0x'+word(pid)]}])
            require(isinstance(logs,list) and not logs,'reserve_expired_execution_unverified')
        require(self.verify_proposal(op,pid) == p and self.uint('proposalState(uint256)',pid) == 5 and
                self.rpc.rpc('eth_getBlockByNumber',[hex(checkpoint),False]) == block,
                'reserve_expiry_proof_changed')
        return {'proposal_id':pid,'proposal_tx_hash':op['proposal_tx_hash'],
                'expires_block':p['expires_block'],'proof_block':checkpoint,
                'proof_block_hash':block['hash'],'reason':'expired_unpaid'}

    def execution(self, op, tx_hash):
        p = self.verify_proposal(op,op['proposal_id'])
        require(p['state'] == 4, 'reserve_proposal_not_executed')
        r = self.receipt(tx_hash)
        event = self.event(r,execution_event_topic(),3)
        require(int(event['topics'][1],16) == op['proposal_id'] and
                str(event['topics'][2]).lower() == '0x'+op['wallet_address'][2:].rjust(64,'0') and
                str(event.get('data','')).lower() == '0x'+word(op['credit_wei']), 'reserve_execution_receipt_mismatch')
        # Canonical block check again after reading proposal and event.
        block = self.rpc.rpc('eth_getBlockByNumber',[r['blockNumber'],False])
        require(isinstance(block,dict) and block.get('hash') == r['blockHash'], 'reserve_receipt_block_changed')
        return {'transaction_hash':tx_hash,'block_number':int(r['blockNumber'],16),'block_hash':r['blockHash'],
                'proposal_id':op['proposal_id'],'reserve':self.reserve,'wallet_address':op['wallet_address'],
                'native_wei':op['credit_wei'],'chain_id':self.chain_id}

    def execution_hash(self, op):
        p = self.verify_proposal(op,op['proposal_id'])
        require(p['state'] == 4,'reserve_proposal_not_executed')
        # Bound expiry limits the log query; use chunks for RPC providers.
        end = min(p['expires_block'],int(self.rpc.rpc('eth_blockNumber'),16))
        matches = []
        for start in range(p['created_block'],end+1,1000):
            logs = self.rpc.rpc('eth_getLogs',[{'address':self.reserve,'fromBlock':hex(start),
                    'toBlock':hex(min(end,start+999)), 'topics':[execution_event_topic(),'0x'+word(op['proposal_id'])]}])
            require(isinstance(logs,list),'reserve_execution_log_query_failed')
            matches.extend(logs)
        require(len(matches)==1,'reserve_execution_log_not_unique')
        tx = str(matches[0].get('transactionHash','')).lower()
        require(bool(HASH.fullmatch(tx)),'reserve_execution_log_hash_invalid')
        return tx


def authorize(intent, signature, directory, chain, *, now=None):
    message = canonical_intent(intent)
    now = int(time.time()) if now is None else now
    require(intent['cluster_id'] == directory.cluster_id and intent['chain_id'] == chain.chain_id == directory_chain_id(directory)
            and intent['reserve'] == chain.reserve and now < intent['expires_at'] <= now+600,
            'native_settlement_scope_or_expiry')
    require(isinstance(signature,str) and re.fullmatch(r'0x[0-9a-fA-F]{130}',signature)
            and recover_personal_sign_address(message,signature).lower() == chain.office(0),
            'native_settlement_captain_signature_required')


def _atomic(directory, fn):
    def apply():
        with directory._lock:
            data = directory.store.load()
            return fn(data)
    atomic = getattr(directory.store,'atomic',None)
    return atomic(apply) if callable(atomic) else apply()


def _claim(data, intent):
    claim = data.get('worker_claims',{}).get(intent['claim_id'])
    require(isinstance(claim,dict) and claim.get('worker_id') == intent['wallet_address']
            and str(claim.get('claimed_credit_wei')) == intent['credit_wei']
            and claim.get('unit') in ('compute_credit','credit'), 'native_settlement_claim_ownership_or_amount')
    ids = claim.get('earning_ids')
    require(isinstance(ids,list) and ids and len(set(ids)) == len(ids), 'native_settlement_invalid_earnings')
    op = claim.get('native_settlement')
    if op is not None:
        require(isinstance(op,dict) and op['memo'] == memo_for(intent) and op['wallet_address'] == intent['wallet_address']
                and op['credit_wei'] == intent['credit_wei'] and op['reserve'] == intent['reserve'], 'native_settlement_scope_conflict')
    # Never pay claims already batched or internally credited, including an
    # inconsistent legacy batch whose claim state was not updated.
    require(not any(intent['claim_id'] in (b.get('claim_ids') or []) for b in data.get('payout_settlements',{}).values()
                    if isinstance(b,dict)), 'native_settlement_claim_already_batched')
    require((op is None and claim.get('status') == 'claimed' and claim.get('settlement_status') == 'not_settled') or
            (op is not None and ((op['state'] == 'paid' and claim.get('status') == 'settled' and claim.get('settlement_status') == 'paid_onchain') or
             (op['state'] in ('reserved','proposing','bound') and claim.get('status') == 'claimed' and claim.get('settlement_status') == 'onchain_reserved'))),
            'native_settlement_claim_not_eligible')
    require(not any(set(ids).intersection(other.get('earning_ids') or [])
                    for key,other in data['worker_claims'].items() if key != intent['claim_id'] and
                    isinstance(other,dict)), 'native_settlement_earning_claim_conflict')
    total = 0
    for eid in ids:
        e = data.get('worker_earnings',{}).get(eid) or {}
        c = data.get('payout_charges',{}).get(e.get('charge_id')) or {}
        amount = int(e.get('earned_credit_wei') or 0)
        paid = op is not None and op['state'] == 'paid'
        require(e.get('worker_id') == intent['wallet_address'] and e.get('claim_status') == 'claimed' and
                e.get('status') == ('paid' if paid else 'earned') and
                e.get('settlement_status') == ('paid' if paid else 'not_settled') and
                amount > 0 and c.get('status') == 'charged' and c.get('worker_earning_id') == eid and
                c.get('worker_id') == intent['wallet_address'] and int(c.get('charged_credit_wei') or 0) == amount,
                'native_settlement_earning_charge_mismatch')
        total += amount
    require(total == int(intent['credit_wei']), 'native_settlement_earning_total_mismatch')
    return claim, op


def _proposal_records(claim):
    op = claim.get('native_settlement')
    return [op,*op.get('retired_proposals',[])] if isinstance(op,dict) else []


def handle(directory, chain, intent, signature):
    """Only this entry point accepts untrusted API inputs; proof is verified here."""
    authorize(intent,signature,directory,chain)
    action = intent['action']; cid = intent['claim_id']
    def status(data):
        claim, op = _claim(data,intent)
        return dict(op) if op else {'state':'eligible','claim_id':cid,'wallet_address':intent['wallet_address'],
                'credit_wei':intent['credit_wei'],'reserve':chain.reserve,'memo':memo_for(intent),
                'earning_ids':list(claim['earning_ids'])}
    before = _atomic(directory,status)
    if action == 'status':
        return before
    proof = None
    if action == 'bind' and before['state'] == 'proposing':
        proof = chain.bound_proposal(before)
    if action == 'retire' and before['state'] == 'bound' and before['proposal_tx_hash'] == intent['reference']:
        proof = chain.expired_unpaid(before)
    if action == 'finalize' and before['state'] == 'bound':
        proof = chain.execution(before,intent['reference'])
    def mutate(data):
        claim, op = _claim(data,intent)
        if action == 'prepare':
            if op is not None:
                return dict(op)
            op = {**before,'state':'reserved','reserved_at':utc_now()}
            claim['settlement_status'] = 'onchain_reserved'
        elif action == 'begin':
            require(op is not None,'native_settlement_not_reserved')
            if op['state'] != 'reserved':
                require(op.get('proposal_tx_hash') == intent['reference'],'native_settlement_proposal_tx_conflict')
                return dict(op)
            require(not any(row.get('proposal_tx_hash') == intent['reference']
                    for other in data['worker_claims'].values()
                    for row in _proposal_records(other)), 'native_settlement_proposal_tx_reused')
            op = {**op,'state':'proposing','proposal_tx_hash':intent['reference']}
        elif action == 'bind':
            require(op is not None,'native_settlement_not_reserved')
            if op['state'] in ('bound','paid'):
                return dict(op)
            require(op['state'] == 'proposing' and op == before and type(proof) is int and proof > 0,
                    'native_settlement_proposal_unverified')
            require(not any(row.get('proposal_id') == proof
                    for other in data['worker_claims'].values()
                    if isinstance(other.get('native_settlement'),dict) and other['native_settlement'].get('reserve') == chain.reserve
                    for row in _proposal_records(other)), 'native_settlement_proposal_reused')
            op = {**op,'state':'bound','proposal_id':proof}
        elif action == 'retire':
            require(op is not None,'native_settlement_not_reserved')
            history = op.get('retired_proposals',[])
            # Signed reference binds retirement to ONE specific old proposal.
            # Replay after a concurrent replacement must not retire the new one.
            if any(row['proposal_tx_hash'] == intent['reference'] for row in history):
                return dict(op)
            require(op['state'] == 'bound' and op == before and isinstance(proof,dict)
                    and op['proposal_tx_hash'] == intent['reference'], 'native_settlement_expiry_unverified')
            op = {k:v for k,v in op.items() if k not in ('proposal_id','proposal_tx_hash')}
            op.update(state='reserved',retired_proposals=[*history,proof])
        elif action == 'finalize':
            require(op is not None,'native_settlement_not_reserved')
            if op['state'] == 'paid':
                require(op['receipt']['transaction_hash'] == intent['reference'],'native_settlement_receipt_conflict')
                return dict(op)
            require(op['state'] == 'bound' and op == before and isinstance(proof,dict), 'native_settlement_execution_unverified')
            op = {**op,'state':'paid','receipt':proof,'settled_at':utc_now()}
            claim.update(status='settled',settlement_status='paid_onchain')
            for eid in claim['earning_ids']:
                data['worker_earnings'][eid].update(status='paid',settlement_status='paid',batch_id=cid)
            directory._transaction(data,transaction_type='worker_native_settlement',account_id=intent['wallet_address'],
                    credit_wei=intent['credit_wei'],worker_id=intent['wallet_address'],batch_id=cid,
                    transaction_id='native_settlement_'+cid, memo='Reserve native payout; no internal credit issued',
                    metadata={'claim_id':cid,'receipt':proof})
        claim['native_settlement'] = op
        data['worker_claims'][cid] = claim
        directory.store.save(data)
        return dict(op)
    return _atomic(directory,mutate)
