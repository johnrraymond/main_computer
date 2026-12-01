"""R05 operator: existing Mainnet claims, two-officer reserve governance.

No requester spend, Worker setup, or inference. Explicit authorization is
required for reserve signing/broadcast. Resume the same shared proposal hash
and ID after interruption. A missing/replaced proposal transaction is blocked,
not silently replaced. Do not use the ordinary Captain reserve siphon here.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
import re
import http.client
from pathlib import Path
import secrets
import time
import sys

from main_computer.worker_earnings_settlement import (
    CHAIN, CHAINS, SCHEMA, CONFIRMATIONS, ZERO, ReserveChain, SettlementError, canonical_intent, memo_for, require,
)
from main_computer.multisession_key_signing import keccak256, sign_personal_message
from tools import mcel_worker_employment_acceptance as r03
from tools.worker_settlement_preflight import LANES, read_checkpoint

PATH = '/api/hub/v1/credits/worker-native-settlement'
STATE = Path('runtime/state/worker-native-settlement')


def make_intent(claim, *, cluster, reserve, action, reference='', now=None, chain_id=CHAIN):
    now = int(time.time()) if now is None else now
    return dict(schema=SCHEMA, action=action, cluster_id=cluster, chain_id=chain_id,
                reserve=reserve, claim_id=claim['claim_id'], wallet_address=claim['wallet_address'],
                credit_wei=claim['claimed_credit_wei'], reference=reference, expires_at=now+120)


class Hubs:
    def __init__(self, profile, chain, wallet):
        self.chain, self.wallet = chain, wallet
        self.clients = {}
        network = profile.network_key
        require(network in CHAINS and profile.chain_id == chain.chain_id == CHAINS[network],
                'R05_OPERATOR_NETWORK_MISMATCH')
        for hub in r03.MEMBERS[network]:
            client = r03.reader(r03.hub_url(hub,network))
            identity = r03.identity(client,profile,hub)
            self.clients[hub] = client
            self.cluster = identity['cluster_id']
        self.entry = next(iter(self.clients))
        self.other = next((hub for hub in self.clients if hub != self.entry), None)

    def post_signed(self, hub, body):
        # The same concrete HTTPS endpoint whose identity was verified above.
        # Preserve bounded, sanitized API refusal codes in the functional report.
        client = self.clients[hub]
        conn = http.client.HTTPSConnection(client.host, client.port, timeout=30)
        try:
            conn.request('POST', PATH, json.dumps(body), {'Content-Type':'application/json','Accept':'application/json','Connection':'close'})
            response = conn.getresponse()
            raw = response.read(1024*1024+1)
            require(len(raw) <= 1024*1024,'R05_HUB_RESPONSE_TOO_LARGE')
            if response.status != 200:
                try: error = json.loads(raw).get('error','')
                except (ValueError,AttributeError): error = ''
                if isinstance(error,str) and re.fullmatch(r'(?:native_settlement|reserve)_[a-z0-9_]{1,75}',error):
                    require(False,error)
                require(False,'R05_HUB_HTTP_'+str(response.status))
            return json.loads(raw)
        finally:
            conn.close()

    def call(self, hub, claim, action, reference=''):
        intent = make_intent(claim,cluster=self.cluster,reserve=self.chain.reserve,action=action,reference=reference,chain_id=self.chain.chain_id)
        result = self.post_signed(hub,{'intent':intent,
                    'signature':sign_personal_message(canonical_intent(intent),self.wallet.private_key)})
        require(result.get('ok') is True and result.get('hub_id') == hub and result.get('cluster_id') == self.cluster,
                'R05_HUB_RESPONSE_SCOPE_MISMATCH')
        op = result['settlement']
        require(op['claim_id'] == claim['claim_id'] and op['wallet_address'] == claim['wallet_address'] and
                op['credit_wei'] == claim['claimed_credit_wei'] and op['reserve'] == self.chain.reserve and
                op['earning_ids'] == [claim['earning_id']] and op['memo'] == memo_for(intent),
                'R05_LIVE_CLAIM_CHECKPOINT_MISMATCH')
        return op

    def status(self, claim):
        a = self.call(self.entry,claim,'status')
        for hub in self.clients:
            if hub != self.entry:
                require(a == self.call(hub,claim,'status'),'R05_HUB_SETTLEMENT_STATE_DISAGREEMENT')
        return a

    def change(self, claim, action, reference=''):
        self.call(self.entry,claim,action,reference)
        return self.status(claim)


def sign_proposal(runtime, chain, op):
    """Sign without broadcasting; the exact hash is committed before send."""
    from eth_account import Account
    from eth_abi import encode
    from eth_utils import to_checksum_address
    signer = Account.from_key(runtime.wallet.private_key)
    require(signer.address.lower() == chain.office(0) == runtime.wallet.address.lower(), 'R05_CAPTAIN_KEY_MISMATCH')
    rpc = chain.rpc
    now = int(rpc.rpc('eth_blockNumber'),16)
    delay = chain.uint('payoutDelayBlocks()')
    expiry = now+max(256,delay+128)
    sig = 'proposePayout(address,uint256,string,uint64)'
    data = '0x'+(keccak256(sig.encode())[:4]+encode(['address','uint256','string','uint64'],
           [to_checksum_address(op['wallet_address']),int(op['credit_wei']),op['memo'],expiry])).hex()
    contract = to_checksum_address(chain.reserve)
    gas_price = rpc.gas_price()
    gas = rpc.estimate_gas({'from':signer.address,'to':contract,'value':'0x0','data':data,'gasPrice':hex(gas_price)})
    require(gas > 0 and gas_price >= 0,'R05_PROPOSAL_GAS_INVALID')
    signed = Account.sign_transaction({'chainId':chain.chain_id,'nonce':rpc.get_transaction_count(signer.address),
              'to':contract,'value':0,'data':data,'gas':(gas*120+99)//100+10000,'gasPrice':gas_price},runtime.wallet.private_key)
    raw = bytes(signed.raw_transaction)
    return {'raw_transaction':'0x'+raw.hex(),'transaction_hash':'0x'+keccak256(raw).hex()}


def journal_path(root, op):
    from main_computer.slh.storage import secure_machine_state_dir
    # The claim-derived memo contains only a safe hex digest. Journal is
    # persistent, not a report; never put a signed transaction in a report.
    directory = secure_machine_state_dir(root/STATE)
    # Never overwrite or reuse the previous signed transaction journal. The
    # shared ledger selects the generation, including after a lost retire reply.
    history = op.get('retired_proposals',[])
    suffix = '-after-'+history[-1]['proposal_tx_hash'][2:] if history else ''
    return directory/(op['memo'].split(':')[-1]+suffix+'.json')


def read_journal(path, op):
    require(not path.is_symlink(),'R05_PROPOSAL_JOURNAL_UNSAFE')
    if not path.exists():
        return None
    row = json.loads(path.read_text(encoding='utf8'))
    require(row['memo'] == op['memo'] and row['transaction_hash'] == '0x'+keccak256(bytes.fromhex(row['raw_transaction'][2:])).hex(),
            'R05_PROPOSAL_JOURNAL_INVALID')
    return row


def create_journal(path, op, signed):
    # O_EXCL avoids two writers generating competing proposal transactions.
    # If interrupted during write, refuse malformed state; no send occurred.
    row = {**signed,'memo':op['memo']}
    try:
        fd = os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:
        return read_journal(path,op)
    with os.fdopen(fd,'w',encoding='utf8') as f:
        json.dump(row,f,sort_keys=True); f.flush(); os.fsync(f.fileno())
    from main_computer.slh.storage import secure_private_state_file
    secure_private_state_file(path)
    if os.name == 'posix':
        fd = os.open(path.parent,os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    return row


def wait_receipt(chain, tx_hash, timeout):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        receipt = chain.rpc.transaction_receipt(tx_hash)
        if receipt is not None:
            require(int(receipt.get('status','0x0'),16) == 1,'R05_PROPOSAL_OR_EXECUTION_REVERTED')
            if int(chain.rpc.rpc('eth_blockNumber'),16) >= int(receipt['blockNumber'],16)+CONFIRMATIONS:
                return chain.receipt(tx_hash)
        time.sleep(1)
    raise RuntimeError('R05_TRANSACTION_CONFIRMATION_PENDING')


def recover_or_send_proposal(chain, op, path, timeout):
    tx_hash = op['proposal_tx_hash']
    receipt = chain.rpc.transaction_receipt(tx_hash)
    if receipt is None:
        row = read_journal(path,op)
        require(row is not None and row['transaction_hash'] == tx_hash,'R05_BOUND_PROPOSAL_JOURNAL_UNAVAILABLE')
        # Rebroadcast the exact signed bytes only; a retry cannot create a
        # different proposal. An uncertain/replaced nonce remains blocked.
        try:
            returned = chain.rpc.send_raw_transaction(row['raw_transaction'])
            require(returned.lower() == tx_hash,'R05_PROPOSAL_HASH_MISMATCH')
        except RuntimeError:
            # "already known", a lost response, or a real error: only the
            # authoritative receipt decides. Never sign a replacement here.
            pass
    return wait_receipt(chain,tx_hash,timeout)


def transaction_diagnostic(exc, action, op):
    # Do not emit raw RPC bodies (may contain a signed transaction or credentials).
    message = str(exc)
    stage = re.search(r'failed during ([a-zA-Z ]+):',message)
    tx = re.search(r'Transaction hash: (0x[0-9a-fA-F]{64})',message)
    http = re.search(r'HTTP (\d{3})',message)
    categories = ('nonce too low','nonce too high','already known','insufficient funds',
                  'replacement transaction underpriced','execution reverted','timed out','timeout')
    reason = next((x.replace(' ','_') for x in categories if x in message.lower()),'unclassified')
    return {'action':action,'proposal_id':op['proposal_id'],'error_class':type(exc).__name__,
            'stage':stage.group(1) if stage else 'unclassified','reason':reason,
            'http_status':int(http.group(1)) if http else None,
            'transaction_hash':tx.group(1).lower() if tx else None}


def record_transaction_error(exc, action, op, diagnostics):
    row = transaction_diagnostic(exc,action,op)
    diagnostics.append(row)
    print('R05_TRANSACTION_DIAGNOSTIC '+json.dumps(row,sort_keys=True),file=sys.stderr,flush=True)


def settle_one(claim, hubs, chain, runtime, beta, root, timeout, *, attempts=3, diagnostics=None):
    """Bounded automatic resumption using the authoritative shared operation.

    Never retry an authorization/governance refusal or ambiguous proposal hash.
    Once this authorized operator exits, re-invocation resumes the durable state;
    the Hub does not possess the two officer signing keys.
    """
    diagnostics = [] if diagnostics is None else diagnostics
    require(type(attempts) is int and 1 <= attempts <= 5,'R05_RETRY_LIMIT_INVALID')
    for attempt in range(attempts):
        try:
            return _settle_once(claim,hubs,chain,runtime,beta,root,timeout,diagnostics)
        except SettlementError as exc:
            if str(exc) not in ('R05_PAYOUT_NOT_EXECUTED','R05_BETA_APPROVAL_NOT_VERIFIED',
                                'R05_RESERVE_PROPOSAL_EXPIRED','reserve_expiry_not_confirmed') or attempt+1 == attempts:
                raise
            time.sleep(min(2**attempt,4))


def _settle_once(claim, hubs, chain, runtime, beta, root, timeout, diagnostics):
    from main_computer.captain_cli import send_captain_contract_transaction
    op = hubs.status(claim)
    if op['state'] == 'eligible':
        op = hubs.change(claim,'prepare')
    if op['state'] == 'bound':
        p = chain.verify_proposal(op,op['proposal_id'])
        if p['state'] in (1,5) and int(chain.rpc.rpc('eth_blockNumber'),16) > p['expires_block']:
            # Both operator and Hub independently verify the expired unpaid proof.
            require(runtime.wallet.address.lower() == chain.office(0) and beta.address.lower() == chain.office(2),
                    'R05_RESERVE_GOVERNANCE_CHANGED')
            chain.expired_unpaid(op)
            op = hubs.change(claim,'retire',op['proposal_tx_hash'])
    path = journal_path(root,op)
    if op['state'] == 'reserved':
        row = read_journal(path,op)
        if row is None:
            row = create_journal(path,op,sign_proposal(runtime,chain,op))
        op = hubs.change(claim,'begin',row['transaction_hash'])
        require(op['proposal_tx_hash'] == row['transaction_hash'],'R05_PROPOSAL_HASH_CONFLICT')
    if op['state'] == 'proposing':
        recover_or_send_proposal(chain,op,path,timeout)
        op = hubs.change(claim,'bind')
    if op['state'] == 'bound':
        # The shared immutable proposal ID must be visible on both Hubs
        # before either officer may advance it. Contract state is authoritative.
        require(hubs.status(claim) == op,'R05_BOUND_STATE_CHANGED')
        p = chain.verify_proposal(op,op['proposal_id'])
        require(p['state'] in (1,4),'R05_PROPOSAL_NOT_EXECUTABLE')
        if p['state'] == 1:
            require(p['captain'] == chain.office(0) == runtime.wallet.address.lower() and
                    beta.address.lower() == chain.office(2) and
                    p['belayed_by'] == p['contested_by'] == ZERO,'R05_RESERVE_GOVERNANCE_CHANGED')
            if p['seconded_by'] == ZERO:
                try:
                    send_captain_contract_transaction(replace(runtime,wallet=beta),contract_address=chain.reserve,
                       private_key=beta.private_key,function_signature='secondPayout(uint256)',
                       function_args=[str(op['proposal_id'])],timeout_s=timeout)
                except Exception as exc:
                    # A response can be lost after submission. Check on-chain.
                    record_transaction_error(exc,'second',op,diagnostics)
                p = chain.verify_proposal(op,op['proposal_id'])
            require(p['state'] == 4 or p['seconded_by'] in (chain.office(2),chain.office(3)), 'R05_BETA_APPROVAL_NOT_VERIFIED')
            deadline = time.monotonic()+timeout
            while p['state'] == 1 and int(chain.rpc.rpc('eth_blockNumber'),16) < p['executable_block']:
                require(time.monotonic() < deadline,'R05_RESERVE_DELAY_PENDING')
                time.sleep(1); p = chain.verify_proposal(op,op['proposal_id'])
            if p['state'] == 1:
                require(int(chain.rpc.rpc('eth_blockNumber'),16) <= p['expires_block'],'R05_RESERVE_PROPOSAL_EXPIRED')
                require(hubs.status(claim) == op,'R05_BOUND_STATE_CHANGED')
                try:
                    send_captain_contract_transaction(runtime,contract_address=chain.reserve,
                       private_key=runtime.wallet.private_key,function_signature='executePayout(uint256)',
                       function_args=[str(op['proposal_id'])],timeout_s=timeout)
                except Exception as exc:
                    record_transaction_error(exc,'execute',op,diagnostics)
            p = chain.verify_proposal(op,op['proposal_id'])
        require(p['state'] == 4,'R05_PAYOUT_NOT_EXECUTED')
        tx_hash = chain.execution_hash(op)
        wait_receipt(chain,tx_hash,timeout)
        op = hubs.change(claim,'finalize',tx_hash)
    require(op['state'] == 'paid','R05_SETTLEMENT_NOT_FINALIZED')
    receipt = chain.execution(op,op['receipt']['transaction_hash'])
    require(receipt == op['receipt'],'R05_RECEIPT_RECONCILIATION_MISMATCH')
    # Explicit replay through both Hubs; no additional chain mutation.
    for hub in hubs.clients:
        require(hubs.call(hub,claim,'finalize',receipt['transaction_hash']) == op,'R05_FINALIZATION_REPLAY_MISMATCH')
        require(hubs.call(hub,claim,'prepare') == op,'R05_RESERVATION_REPLAY_MISMATCH')
    block = receipt['block_number']; wallet = claim['wallet_address']
    before = int(chain.rpc.rpc('eth_getBalance',[wallet,hex(block-1)]),16)
    after = int(chain.rpc.rpc('eth_getBalance',[wallet,hex(block)]),16)
    block_again = chain.rpc.rpc('eth_getBlockByNumber',[hex(block),False])
    require(block_again.get('hash') == receipt['block_hash'],'R05_BALANCE_BLOCK_CHANGED')
    return {'claim_id':claim['claim_id'],'earning_id':claim['earning_id'],'wallet_address':wallet,
            'payout':receipt,'balance_before_wei':str(before),'balance_after_wei':str(after),
            'balance_delta_wei':str(after-before),'balance_delta_exact':after-before==int(claim['claimed_credit_wei']),
            **({'both_hubs_agree':True} if len(hubs.clients) == 2 else
               {'verified_hub_ids':list(hubs.clients)}),
            'finalization_replay_verified':True,'single_proposal_executed':True,
            **({'retired_proposals':op['retired_proposals']} if op.get('retired_proposals') else {})}


def run(run_ids, *, execute=False, timeout=180, root=None):
    from main_computer.captain_cli import (build_captain_options_parser,build_captain_runtime,
          _apply_captain_network_defaults,resolve_captain_wallet)
    from main_computer.config import MainComputerConfig
    from main_computer.hub_networks import load_hub_network_registry,resolve_profile_runtime_defaults
    from main_computer.hub_credit_bridge_completion import JsonRpcClient
    root = r03.ROOT if root is None else Path(root)
    report = {'schema':'mcel.worker.employment.acceptance.v1','run_id':secrets.token_hex(12),'network':'mainnet',
              'scope':'r05-mainnet-native-earnings-settlement','status':'BLOCKED','paid_submission_attempted':False,
              'settlement_mutation_attempted':False,'r03_complete':False,'checks':{name:{'status':'NOT_RUN'} for name in
                  ('r05_live_claim_status','r05_reserve_governance','r05_resident_payout','r05_cross_hub_payout')},
              'limitations':['No AI or new work. Existing reserve officers authorize a direct 1:1 native payout, not an internal credit.',
                 'Both Hubs must run the new API and share one durable ledger. No independent officer approval of other proposals for the same claim.',
                 'Uncertain/replaced proposal transactions are never replaced automatically. Resume with the same retained signed journal.',
                 'A concurrent wallet transaction in the receipt block can obscure an exact native balance delta.']}
    claims = []; profile = chain = runtime = beta = hubs = None
    def intake():
        nonlocal claims,profile,chain,runtime,hubs
        claims = [read_checkpoint(root,rid,lane) for rid,lane in zip(run_ids,LANES,strict=True)]
        require(len({c['claim_id'] for c in claims}) == len({c['wallet_address'] for c in claims}) == 2,'R05_CLAIMS_NOT_DISTINCT')
        profile = resolve_profile_runtime_defaults(load_hub_network_registry().get('mainnet'),repo_root=root)
        config = MainComputerConfig.from_env()
        options = build_captain_options_parser().parse_args(['--network','mainnet'])
        _apply_captain_network_defaults(options,base_config=config,cwd=root)
        runtime = build_captain_runtime(config,options=options,selector='captain',cwd=root)
        require(runtime.network == 'mainnet' and runtime.chain_id == CHAIN and runtime.rpc_url == profile.chain_rpc_url,
                'R05_MAINNET_RUNTIME_MISMATCH')
        chain = ReserveChain(JsonRpcClient(runtime.rpc_url),runtime.xlag_address,CHAIN)
        require(runtime.wallet.address.lower() == chain.office(0) and runtime.wallet.private_key,'R05_CAPTAIN_OFFICE_MISMATCH')
        hubs = Hubs(profile,chain,runtime.wallet)
        states = [hubs.status(c) for c in claims]
        report['source_claims'] = claims; report['live_claim_states'] = states
        return {'claim_count':2,'both_hubs_agree':True,'states':[s['state'] for s in states]}
    if not r03.gate(report,'r05_live_claim_status',intake): return report
    def governance():
        nonlocal beta
        beta = resolve_captain_wallet('o2',deployment=runtime.deployment,deployment_path=runtime.deployment_path,network='mainnet')
        require(beta.private_key and beta.address.lower() == chain.office(2) and beta.address.lower() != runtime.wallet.address.lower(),
                'R05_BETA_OFFICE_MISMATCH')
        due = []
        for c in claims:
            op = hubs.status(c)
            if op['state'] == 'paid': continue
            if op['state'] == 'bound' and chain.verify_proposal(op,op['proposal_id'])['state'] == 4: continue
            due.append(int(c['claimed_credit_wei']))
        cap = chain.uint('maxPayoutWei()'); reserve_balance = int(chain.rpc.rpc('eth_getBalance',[chain.reserve,'latest']),16)
        require(all(0 < n <= cap for n in due) and sum(due) <= reserve_balance,'R05_RESERVE_CAPACITY_INSUFFICIENT')
        return {'reserve':chain.reserve,'captain_office_verified':True,'beta_office_verified':True,
                'reserve_balance_wei':str(reserve_balance),'required_native_wei':str(sum(due)),'max_payout_wei':str(cap)}
    if not r03.gate(report,'r05_reserve_governance',governance): return report
    if not execute:
        report['status']='PASS_R05_NATIVE_SETTLEMENT_PREFLIGHT_ONLY'; return report
    report['settlement_mutation_attempted']=True
    r03.save_report(report)
    for name,claim in zip(('r05_resident_payout','r05_cross_hub_payout'),claims,strict=True):
        def payout():
            diagnostics = report.setdefault('transaction_diagnostics',{}).setdefault(claim['claim_id'],[])
            result = settle_one(claim,hubs,chain,runtime,beta,root,timeout,diagnostics=diagnostics)
            report.setdefault('payout_evidence',{})[claim['claim_id']] = result
            r03.require(result['balance_delta_exact'],'R05_RECEIPT_VERIFIED_BALANCE_DELTA_NOT_ISOLATED','BLOCKED')
            return result
        if not r03.gate(report,name,payout):
            report['status']='BLOCKED_R05_RECONCILE_EXISTING_SETTLEMENT'; return report
    report['status']='PASS_R05_NATIVE_EARNINGS_SETTLED'
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--network',required=True,choices=['mainnet'])
    p.add_argument('--source-runs',nargs=2,required=True,metavar=('RESIDENT_RUN','CROSS_HUB_RUN'))
    p.add_argument('--authorize-mainnet-settlement',action='store_true')
    p.add_argument('--timeout',type=int,default=180)
    args=p.parse_args(argv)
    if not 1 <= args.timeout <= 600: p.error('--timeout must be 1..600')
    report=run(args.source_runs,execute=args.authorize_mainnet_settlement,timeout=args.timeout)
    path=r03.save_report(report)
    print('R05',report['status'],'report='+str(path),flush=True)
    return 0 if report['status'].startswith('PASS_') else 2

if __name__=='__main__':
    raise SystemExit(main())
