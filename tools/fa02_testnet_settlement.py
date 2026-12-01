"""FA02: settle one existing Testnet earning using the R05 native rail.

No new job, inference, deposit or Mainnet signing. Verify the actual prior
escrow deposit before replaying its completion. Resume the same claim and
bound proposal with the existing R05 durable journal.
"""
from __future__ import annotations

from pathlib import Path
import re
from urllib.parse import urlencode

from main_computer.worker_earnings_settlement import CHAINS, ReserveChain, require, topic
from main_computer.hub_credit_bridge_completion import HubCreditBridgeContractClient, JsonRpcClient
from tools import mcel_worker_employment_acceptance as r03
from tools import worker_earnings_settlement as native

CHAIN = CHAINS['testnet']
HUB = 'testnetb-hub1'
SCHEMA = 'main-computer.fa02.testnet-settlement.v1'
BASE = Path('runtime/reports/fa02-financial-acceptance')
EMP = Path('runtime/reports/mcel_worker_employment_acceptance')
HASH = re.compile(r'0x[0-9a-f]{64}\Z')


def sources(root, source_run, funding_run):
    from tools.worker_consolidated_acceptance import validate_employment, read
    from tools.fa02_financial_acceptance import valid_failed_work
    from tools.worker_settlement_preflight import _address
    require(all(isinstance(x,str) and re.fullmatch('[0-9a-f]{24}',x) for x in (source_run,funding_run))
            and source_run != funding_run, 'FA02_INVALID_SOURCE_IDS')
    source, sha = validate_employment(root,root/EMP/source_run/'report.json','R03A')
    checks = source['checks']; claim = checks['org_earning_claim']
    wallet = _address(checks['org_wallet_and_msk']['wallet_address'])
    payer = _address(checks['requester_funding']['wallet_address'])
    require(wallet != payer and claim.get('settlement_status') == 'NOT_SETTLED'
            and re.fullmatch(r'wclaim_[0-9a-f]+',claim['claim_id'])
            and re.fullmatch(r'earn_[0-9a-f]+',claim['earning_id'])
            and source.get('msk_cleanup') == {'org':'PASS','requester':'PASS'}, 'FA02_CLAIM_CHECKPOINT_INVALID')
    checkpoint = {'source_run_id':source_run,'source_sha256':sha,'claim_id':claim['claim_id'],
                  'earning_id':claim['earning_id'],'wallet_address':wallet,'requester_wallet':payer,
                  'claimed_credit_wei':str(r03.AMOUNT),'session_id':source['session_id']}
    funding, funding_sha = read(root/EMP/funding_run/'report.json')
    require(funding.get('run_id') == funding_run and valid_failed_work(funding), 'FA02_FUNDING_SOURCE_INVALID')
    f = funding['requester_replenishment']; balance = funding['checks']['fa02_failed_accounting']['before']
    require(f['status']=='funded' and HASH.fullmatch(f['depositId']) and
            funding['checks']['requester_funding']['wallet_address'].lower() == payer and
            int(f['topUpCreditWei']) > 0 and int(f['initial_credit_wei'])+int(f['topUpCreditWei']) ==
            balance['available_credit_wei'] == int(funding['checks']['requester_funding']['available_credit_wei']),
            'FA02_HISTORICAL_DEPOSIT_DELTA_UNVERIFIED')
    deposit = {'source_run_id':funding_run,'source_sha256':funding_sha,'deposit_id':f['depositId'],
               'wallet_address':payer,'amount_wei':str(int(f['topUpCreditWei'])),
               'available_before_wei':str(int(f['initial_credit_wei'])),
               'available_after_wei':str(balance['available_credit_wei'])}
    return checkpoint,deposit


def canonical_receipt(rpc, tx, escrow):
    require(isinstance(tx,str) and HASH.fullmatch(tx), 'FA02_BRIDGE_RECEIPT_HASH_INVALID')
    receipt = rpc.transaction_receipt(tx)
    require(isinstance(receipt,dict) and receipt.get('transactionHash')==tx and
            str(receipt.get('to','')).lower()==escrow and int(receipt.get('status','0x0'),16)==1,
            'FA02_BRIDGE_RECEIPT_UNVERIFIED')
    block = rpc.rpc('eth_getBlockByNumber',[receipt['blockNumber'],False])
    require(isinstance(block,dict) and block.get('hash')==receipt['blockHash'] and
            HASH.fullmatch(receipt['blockHash']) and int(rpc.rpc('eth_blockNumber'),16)>=
            int(receipt['blockNumber'],16)+native.CONFIRMATIONS,'FA02_BRIDGE_RECEIPT_NOT_FINAL')
    return receipt


def event(receipt, escrow, signature, topics, amount):
    rows=[log for log in receipt.get('logs',[]) if not log.get('removed') and
          str(log.get('address','')).lower()==escrow and log.get('topics',[])[:len(topics)+1]==[topic(signature),*topics]]
    require(len(rows)==1 and len(rows[0]['topics'])==4 and
            isinstance(rows[0].get('data'),str) and len(rows[0]['data'])>=66 and
            int(rows[0]['data'][2:66],16)==amount, 'FA02_BRIDGE_EVENT_MISMATCH')
    return rows[0]


def bridge_proof(runtime, chain, client, deposit):
    from main_computer.contract_config import load_contract_config, get_contract_address
    from main_computer.hub_credit_indexer import wallet_account_id
    _,config=load_contract_config('testnet',required=True)
    escrow = get_contract_address(config,'hub_credit_bridge_escrow').lower()
    wallet = deposit['wallet_address']; did=deposit['deposit_id']; amount=int(deposit['amount_wei'])
    require(runtime.network=='testnet' and runtime.chain_id==chain.chain_id==CHAIN and
            runtime.bridge_escrow_address.lower()==escrow and runtime.wallet.address.lower()==wallet and
            chain.rpc.chain_id()==CHAIN,'FA02_BRIDGE_NETWORK_OR_WALLET_MISMATCH')
    path='/api/hub/v1/credits/bridge-deposit?'+urlencode({'chain_id':CHAIN,'contract_address':escrow,
                    'deposit_id':did,'wallet_address':wallet})
    provenance=client.request('GET',path); credit=provenance['credit']
    require(all(provenance.get(k) is True for k in ('ok','readOnly','found','completed')) and
            provenance['chain_id']==CHAIN and provenance['deposit_id']==did and
            provenance['wallet_address']==wallet and provenance['contract_address']==escrow and
            provenance['intent']['status']=='finalized' and credit['status']=='bridge_completed' and
            credit['account_id']==wallet_account_id(wallet) and
            int(credit['amount_credit_wei'])==int(credit['credits_granted_wei'])==amount,
            'FA02_BRIDGE_LEDGER_RECORD_UNVERIFIED')
    f=canonical_receipt(chain.rpc,credit['funding_tx_hash'],escrow)
    c=canonical_receipt(chain.rpc,credit['completion_tx_hash'],escrow)
    w='0x'+wallet[2:].rjust(64,'0')
    event(f,escrow,'CreditDeposited(bytes32,address,address,uint256,string)',[did,w,w],amount)
    completed=event(c,escrow,'CreditDepositCompleted(bytes32,address,uint256,uint256,address)',[did,w],amount)
    # Historical controller identity is the canonical transaction sender and
    # indexed completer. The current manifest intentionally omits that key.
    controller=str(c.get('from','')).lower()
    require(re.fullmatch(r'0x[0-9a-f]{40}',controller) and controller!=native.ZERO and
            len(completed['data'])==130 and completed['topics'][3]=='0x'+controller[2:].rjust(64,'0')
            and f['transactionHash']!=c['transactionHash'] and int(f['blockNumber'],16)<=int(c['blockNumber'],16),
            'FA02_BRIDGE_COMPLETION_EVENT_MISMATCH')
    # Read-only contract views: no controller private key is needed.
    bridge=HubCreditBridgeContractClient(rpc_url=runtime.rpc_url,contract_address=escrow,chain_id=CHAIN,
               admin_private_key='',admin_address=controller,rpc_client=chain.rpc)
    record=bridge.deposit_record(did)
    require(record.exists and record.completed and record.account==record.payer==wallet and
            record.amount_units==amount,'FA02_BRIDGE_DEPOSIT_RECORD_MISMATCH')
    cumulative=int(completed['data'][66:130],16)
    require(cumulative>=amount and bridge.completed_deposit_units(wallet)>=cumulative,'FA02_BRIDGE_COMPLETED_TOTAL_MISMATCH')
    return {'chain_id':CHAIN,'escrow':escrow,'deposit_id':did,'wallet_address':wallet,'amount_wei':str(amount),
            'funding_tx_hash':f['transactionHash'],'funding_block_hash':f['blockHash'],
            'completion_tx_hash':c['transactionHash'],'completion_block_hash':c['blockHash'],
            'ledger_credit_wei':str(amount),'deposit_completed':True,'receipt_events_verified':True,
            'historical_delta_verified':True},path,provenance


def bridge_replay(runtime, client, profile, proof, path, provenance):
    from main_computer.hub_cli_live_session import issue_cli_multisession_authorization
    from main_computer.hub_credit_indexer import wallet_account_id
    wallet=proof['wallet_address']; url=r03.hub_url(HUB,'testnet')
    hub=r03.identity(client,profile,HUB)
    auth=issue_cli_multisession_authorization(url,wallet=runtime.wallet,stable_identity=hub,
                   post_json=lambda p,b:client.request('POST',p,b),origin='fa02-testnet-bridge-replay')
    key=auth['multisession_key_id']
    def balance():
        from urllib.parse import quote
        row=client.request('GET','/api/hub/v1/credits/balance?wallet_address='+quote(wallet,safe=''),bearer_token=key)
        account=row['account']
        require(row['ok'] is True and row['wallet_address']==account['wallet_address']==wallet and
                row['account_id']==account['account_id']==wallet_account_id(wallet),'FA02_BRIDGE_BALANCE_SCOPE')
        result={k:int(account[k]) for k in ('available_credit_wei','held_credit_wei','spent_credit_wei','bridge_completed_credit_wei')}
        require(all(v>=0 for v in result.values()) and result['held_credit_wei']==0,'FA02_BRIDGE_BALANCE_BUSY')
        return result
    try:
        before=balance()
        require(client.request('GET',path)==provenance,'FA02_BRIDGE_RECORD_CHANGED_BEFORE_REPLAY')
        result=client.request('POST','/api/hub/v1/credits/wallet-funding/complete',{
             'deposit_id':proof['deposit_id'],'wallet_address':wallet,'tx_hash':proof['funding_tx_hash'],
             'contract_address':proof['escrow'],'chain_id':CHAIN})
        after=balance()
        require(result['ok'] is True and result['deposit_id']==proof['deposit_id'] and
                result['wallet_address']==wallet and result['idempotent'] is True and
                result['completion_sent'] is False and int(result['delta_credit_wei'])==0 and
                before==after and client.request('GET',path)==provenance,'FA02_BRIDGE_REPLAY_MUTATED_ACCOUNTING')
    finally:
        r03.revoke(client,wallet,runtime.wallet.private_key,key,hub)
    return {'before':before,'after':after,'delta_credit_wei':'0','completion_sent':False,
            'idempotent':True,'disposable_msk_revoked':True}


def valid_report(root,row):
    try:
        if not (row['schema']==SCHEMA and row['status']=='PASS' and row['network']=='testnet' and
                row['chain_id']==CHAIN and row['paid_work'] is False and row['new_deposit'] is False and
                row['mainnet_mutations'] is False and row['settlement_authorized'] is True): return False
        claim,dep=sources(root,row['source_claim']['source_run_id'],row['source_deposit']['source_run_id'])
        b=row['bridge']; replay=row['bridge_replay']; p=row['payout']; receipt=p['payout']; gov=row['governance']
        return (row['source_claim']==claim and row['source_deposit']==dep and row['hub_ids']==[HUB]
                and all(gov[k] is True for k in ('captain_verified','beta_verified'))
                and all(b[k] is True for k in ('deposit_completed','receipt_events_verified','historical_delta_verified'))
                and b['chain_id']==CHAIN and all(b[k]==dep[k] for k in ('deposit_id','wallet_address','amount_wei'))
                and b['ledger_credit_wei']==dep['amount_wei'] and b['funding_tx_hash']!=b['completion_tx_hash']
                and all(HASH.fullmatch(b[k]) for k in ('funding_tx_hash','completion_tx_hash','funding_block_hash','completion_block_hash'))
                and replay['before']==replay['after'] and replay['before']['held_credit_wei']==0
                and set(replay['before'])=={'available_credit_wei','held_credit_wei','spent_credit_wei','bridge_completed_credit_wei'}
                and all(type(v) is int and v>=0 for v in replay['before'].values())
                and replay['delta_credit_wei']=='0' and replay['completion_sent'] is False
                and replay['idempotent'] is replay['disposable_msk_revoked'] is True
                and all(p[k]==claim[k] for k in ('claim_id','earning_id','wallet_address'))
                and p['verified_hub_ids']==[HUB] and all(p[k] is True for k in ('balance_delta_exact','finalization_replay_verified','single_proposal_executed'))
                and receipt['chain_id']==CHAIN and receipt['wallet_address']==claim['wallet_address']
                and receipt['reserve']==gov['reserve'] and type(receipt['proposal_id']) is int and receipt['proposal_id']>0
                and type(receipt['block_number']) is int and receipt['block_number']>0
                and all(HASH.fullmatch(receipt[k]) for k in ('transaction_hash','block_hash'))
                and int(p['balance_after_wei'])-int(p['balance_before_wei'])==int(p['balance_delta_wei'])==
                    int(receipt['native_wei'])==int(claim['claimed_credit_wei'])==r03.AMOUNT)
    except (OSError,KeyError,TypeError,ValueError,AttributeError,RuntimeError): return False


def run(source_run,funding_run,*,execute=False,root=None,timeout=180):
    from tools.fa02_financial_acceptance import save
    from tools.worker_consolidated_acceptance import exclusive
    from tools.worker_captain_reserve_siphon import _runtime
    from main_computer.captain_cli import resolve_captain_wallet
    from main_computer.contract_config import load_contract_config,get_contract_address
    from main_computer.hub_networks import load_hub_network_registry,resolve_profile_runtime_defaults
    import json
    root=Path(root or r03.ROOT); target=root/BASE/('testnet-settlement.json' if execute else 'testnet-settlement-preflight.json')
    report={'schema':SCHEMA,'status':'BLOCKED','network':'testnet','chain_id':CHAIN,'paid_work':False,
            'new_deposit':False,'mainnet_mutations':False,'settlement_authorized':execute,'mutation_attempted':False}
    with exclusive(root/BASE/'testnet-settlement.lock'):
        # Do not replace or switch a checkpoint after any uncertain payout.
        previous=json.loads(target.read_text(encoding='utf-8')) if target.exists() else None
        if previous and valid_report(root,previous):
            require((source_run,funding_run)==(previous['source_claim']['source_run_id'],previous['source_deposit']['source_run_id']),
                    'FA02_EXISTING_SETTLEMENT_DIFFERENT_SOURCE')
            print('FA02 PASS_REUSED report='+str(target),flush=True)
            return previous
        try:
            claim,deposit=sources(root,source_run,funding_run)
            report.update(source_claim=claim,source_deposit=deposit)
            if previous and previous.get('mutation_attempted'):
                require(previous.get('source_claim')==claim and previous.get('source_deposit')==deposit,
                        'FA02_RECONCILE_PREVIOUS_SETTLEMENT_FIRST')
                report['mutation_attempted']=True
            save(target,report)
            report['stage']='testnet-identity-and-claim'
            runtime=_runtime(root)
            profile=resolve_profile_runtime_defaults(load_hub_network_registry().get('testnet'),repo_root=root)
            _,cfg=load_contract_config('testnet',repo_root=root,required=True)
            require(runtime.network==profile.network_key=='testnet' and runtime.chain_id==profile.chain_id==CHAIN and
                    runtime.rpc_url==profile.chain_rpc_url and runtime.xlag_address.lower()==get_contract_address(cfg,'xlag-bridge-reserve').lower() and
                    runtime.wallet.address.lower()==claim['requester_wallet'],'FA02_TESTNET_RUNTIME_MISMATCH')
            chain=ReserveChain(JsonRpcClient(runtime.rpc_url),runtime.xlag_address,CHAIN)
            require(runtime.wallet.private_key and runtime.wallet.address.lower()==chain.office(0),'FA02_CAPTAIN_UNVERIFIED')
            hubs=native.Hubs(profile,chain,runtime.wallet)
            require(list(hubs.clients)==[HUB],'FA02_TESTNET_HUB_SET_MISMATCH')
            client=hubs.clients[HUB]; report['hub_ids']=list(hubs.clients)
            op=hubs.status(claim); report['initial_claim_state']=op['state']
            report['stage']='bridge-receipts'
            proof,path,provenance=bridge_proof(runtime,chain,client,deposit); report['bridge']=proof
            report['stage']='reserve-governance'
            beta=resolve_captain_wallet('o2',deployment=runtime.deployment,deployment_path=runtime.deployment_path,network='testnet')
            require(beta.private_key and beta.address.lower()==chain.office(2) and beta.address.lower()!=runtime.wallet.address.lower(),
                    'FA02_BETA_UNVERIFIED')
            due=0 if op['state']=='paid' or (op['state']=='bound' and chain.verify_proposal(op,op['proposal_id'])['state']==4) else r03.AMOUNT
            require(due<=chain.uint('maxPayoutWei()') and due<=int(chain.rpc.rpc('eth_getBalance',[chain.reserve,'latest']),16),
                    'FA02_RESERVE_CAPACITY_INSUFFICIENT')
            report['governance']={'reserve':chain.reserve,'captain_verified':True,'beta_verified':True}
            if not execute:
                report['status']='PASS_PREFLIGHT_ONLY'
            else:
                report['mutation_attempted']=True; report['stage']='bridge-replay'; save(target,report)
                report['bridge_replay']=bridge_replay(runtime,client,profile,proof,path,provenance)
                report['stage']='native-earnings-settlement'; save(target,report)
                report['transaction_diagnostics']=[]
                report['payout']=native.settle_one(claim,hubs,chain,runtime,beta,root,timeout,
                    diagnostics=report['transaction_diagnostics'])
                report['status']='PASS'; report['stage']='complete'
                require(valid_report(root,report),'FA02_SETTLEMENT_POSTCONDITIONS_UNVERIFIED')
        except Exception as exc:
            report['status']='BLOCKED'; report['error_class']=type(exc).__name__
            code=getattr(exc,'code',None)
            if isinstance(code,str) and re.fullmatch('[A-Z0-9_]{1,100}',code): report['reason']=code
            # Preserve an earlier uncertain transaction checkpoint, never replace it with an unrelated run.
            if previous and previous.get('mutation_attempted') and (report.get('source_claim')!=previous.get('source_claim') or report.get('source_deposit')!=previous.get('source_deposit')):
                raise
        save(target,report)
    print('FA02',report['status'],'stage='+report.get('stage','intake'),'report='+str(target),flush=True)
    return report
