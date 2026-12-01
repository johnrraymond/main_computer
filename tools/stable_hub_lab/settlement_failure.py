"""Verify R05 payout recovery against a disposable local chain.

Recovery acceptance for the isolated fault scenarios, not deployed certification. Real R05 operator,
Captain signer, reserve Solidity contract and shared FoundationDB ledger. The
lab adapter calls the signed Hub settlement handler directly (no public Hub
HTTP/TLS). Inject errors only at the execute transaction's RPC boundary.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

from main_computer import captain_cli
from main_computer.hub_credit_bridge_completion import JsonRpcClient
from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message
from main_computer.stable_hub_topology import normalize_stable_hub_topology
from main_computer.stable_hub_worker_sessions import (
    StableHubPayoutLedgerDirectory, stable_worker_session_store_from_topology,
)
from main_computer import worker_earnings_settlement as settlement
from tools import worker_earnings_settlement as operator

ROOT = Path(__file__).resolve().parents[2]
CHAIN = settlement.CHAINS['testnet']  # protocol identity, NOT a public endpoint
AMOUNT = 50_000_000_000_000_000
REPORT = Path('runtime/reports/stable-hub-lab/settlement-failure.json')


def check(condition, reason):
    if not condition:
        raise AssertionError(reason)


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def local_port(url):
    p = urlsplit(url)
    check(p.scheme == 'http' and p.hostname == '127.0.0.1' and p.port and
          not p.username and not p.password and not p.query and not p.fragment and p.path in ('', '/'),
          'LAB_NONLOCAL_RPC_REFUSED')
    return p.port


def mine(rpc, count=settlement.CONFIRMATIONS):
    rpc.rpc('anvil_mine', [hex(count)])


class FaultProxy:
    """Loopback-only RPC forwarding. Only an armed execute call is faulted.

    Never record request bodies, keys or signed bytes. The receipt and reserve
    checks always read the unmodified upstream chain through a separate client.
    """
    def __init__(self, upstream):
        self.upstream_port = local_port(upstream)
        self.mode = None
        self.events = []
        self.injected = False
        self.simulated = False
        self.forwarded_hash = None
        self.last_estimate = None
        self.nonce_altered = False

    def arm(self, mode):
        check(mode in ('reject-send', 'stale-nonce', 'lose-send-response', 'lose-receipt'), 'LAB_UNKNOWN_FAULT')
        check(self.mode is None, 'LAB_FAULT_ALREADY_ARMED')
        self.mode, self.injected, self.simulated = mode, False, False
        self.forwarded_hash, self.last_estimate, self.events = None, None, []
        self.nonce_altered = False

    def forward(self, request):
        conn = http.client.HTTPConnection('127.0.0.1', self.upstream_port, timeout=30)
        try:
            conn.request('POST', '/', json.dumps(request), {'Content-Type':'application/json'})
            response = conn.getresponse()
            return response.status, response.read(2*1024*1024+1)
        finally:
            conn.close()

    def dispatch(self, request):
        method = request['method']
        # Only after actual preparation and gas estimation. Propose and second
        # calls, which also send raw transactions, are never armed.
        if self.mode and method == 'eth_sendRawTransaction' and not self.injected:
            check(self.last_estimate is not None, 'LAB_EXECUTE_ESTIMATE_NOT_OBSERVED')
            estimate = self.last_estimate
            check(str(estimate.get('data','')).startswith(settlement.topic('executePayout(uint256)')[:10]),
                  'LAB_NON_EXECUTE_MUTATION_REFUSED')
            status, body = self.forward({'jsonrpc':'2.0','id':1,'method':'eth_call','params':[estimate,'latest']})
            result = json.loads(body)
            check(status == 200 and result.get('result') == '0x' and not result.get('error'), 'LAB_CONTRACT_SIMULATION_FAILED')
            self.simulated = True
            if self.mode == 'reject-send':
                self.injected = True
                self.events.append({'method':method,'forwarded':False,'http_status':502})
                return 502, b'LAB_INJECTED_PRE_SUBMISSION_FAILURE'
        if self.mode == 'lose-receipt' and self.forwarded_hash and method == 'eth_getTransactionReceipt' and not self.injected:
            check(request['params'] == [self.forwarded_hash], 'LAB_RECEIPT_SCOPE_MISMATCH')
            self.injected = True
            self.events.append({'method':method,'forwarded':False,'http_status':504})
            return 504, b'LAB_INJECTED_RECEIPT_FAILURE'
        status, body = self.forward(request)
        parsed = json.loads(body) if status == 200 else {}
        if self.mode == 'stale-nonce' and method == 'eth_getTransactionCount' and parsed.get('result'):
            actual = int(parsed['result'],16)
            check(actual > 0 and not self.nonce_altered,'LAB_STALE_NONCE_PRECONDITION')
            self.nonce_altered = True
            self.events.append({'method':method,'actual_nonce':actual,'returned_nonce':actual-1})
            parsed['result'] = hex(actual-1)
            return status, json.dumps(parsed).encode('utf8')
        if self.mode == 'stale-nonce' and method == 'eth_sendRawTransaction' and parsed.get('error'):
            err = parsed['error']
            message = str(err.get('message','')).lower()
            check(self.nonce_altered and ('nonce' in message and ('low' in message or 'old' in message or 'already' in message)),
                  'LAB_EXPECTED_CHAIN_NONCE_REJECTION_NOT_OBSERVED')
            self.injected = True
            self.events.append({'method':method,'forwarded':True,'rpc_error_code':err.get('code'),
                                'rpc_error_classification':'nonce_too_low'})
        if self.mode and method == 'eth_estimateGas' and parsed.get('result'):
            self.last_estimate = request['params'][0]
            self.events.append({'method':method,'gas_estimate':parsed['result']})
        if method == 'eth_sendRawTransaction' and parsed.get('result'):
            # Anvil's automine commits the transaction. Add confirmations so
            # the production ReserveChain verifier sees canonical receipts.
            h = parsed['result']
            check(bool(re.fullmatch(r'0x[0-9a-fA-F]{64}',h)), 'LAB_INVALID_TRANSACTION_HASH')
            st, raw = self.forward({'jsonrpc':'2.0','id':1,'method':'anvil_mine','params':[hex(settlement.CONFIRMATIONS)]})
            check(st == 200 and not json.loads(raw).get('error'), 'LAB_CONFIRMATION_MINING_FAILED')
            if self.mode:
                self.forwarded_hash = h.lower()
                self.events.append({'method':method,'forwarded':True,'transaction_hash':self.forwarded_hash})
                if self.mode == 'lose-send-response' and not self.injected:
                    self.injected = True
                    self.events.append({'method':method,'http_status':504,'response_discarded':True})
                    return 504, b'LAB_INJECTED_POST_SUBMISSION_FAILURE'
        return status, body

    @contextmanager
    def serving(self):
        proxy = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                try:
                    n = int(self.headers['Content-Length'])
                    check(0 < n <= 2*1024*1024, 'LAB_RPC_BODY_SIZE')
                    status, body = proxy.dispatch(json.loads(self.rfile.read(n)))
                except Exception as exc:
                    proxy.events.append({'proxy_error_class':type(exc).__name__})
                    status, body = 500, b'LAB_PROXY_ERROR'
                self.send_response(status)
                self.send_header('Content-Type','application/json' if status == 200 else 'text/plain')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown(); server.server_close(); thread.join(5)


class LabHubs(operator.Hubs):
    """Use the same signed intents, response checks and cross-Hub agreement.

    Replace HTTPS transport/registry lookup only. Two real FDB clients; same
    production handler that Stable Hub dispatches for this route.
    """
    def __init__(self, directories, chain, wallet):
        self.chain, self.wallet = chain, wallet
        self.clients = {d.hub.hub_id:d for d in directories}
        self.cluster = directories[0].cluster_id
        self.entry = next(iter(self.clients))
        self.other = next(h for h in self.clients if h != self.entry)

    def post_signed(self, hub, body):
        directory = self.clients[hub]
        result = settlement.handle(directory,self.chain,body['intent'],body['signature'])
        return {'ok':True,'hub_id':hub,'cluster_id':self.cluster,'settlement':result}


def fixture_claim(directory, label, payer, worker):
    directory.fund_account(account_id=payer,wallet_address=payer,credits='1',replace=False)
    earning = directory.spend_request_credit(account_id=payer,wallet_address=payer,
        request_id='lab-'+label,session_id='lab-'+label,run_id='lab-'+label,
        worker_id='lab-worker-'+label,worker_account_id=worker,
        selected_price={'amount':'0.05','unit':'compute_credit'},
        requester_max_price={'amount':'0.05','unit':'compute_credit'},
        partition='ring-1',result={'status':'success'})['worker_earning']
    claim = directory.record_worker_claim(worker_id=worker,earning_ids=[earning['earning_id']],idempotency_key='lab-'+label)
    check(int(claim['claimed_credit_wei']) == AMOUNT,'LAB_CLAIM_AMOUNT_MISMATCH')
    return {'claim_id':claim['claim_id'],'earning_id':earning['earning_id'],
            'wallet_address':worker,'claimed_credit_wei':str(AMOUNT)}


def balance(rpc, address):
    return int(rpc.rpc('eth_getBalance',[address,'latest']),16)


def executed_events(chain, op):
    p = chain.verify_proposal(op,op['proposal_id'])
    return chain.rpc.rpc('eth_getLogs',[{'address':chain.reserve,'fromBlock':hex(p['created_block']),
         'toBlock':'latest','topics':[settlement.execution_event_topic(),'0x'+settlement.word(op['proposal_id'])]}])


def exercise_case(*, label, mode, expire, claim, hubs, chain, runtime, beta, root, proxy, direct, diagnostics=None):
    """Inject one failure and require exactly-once recovery and replay."""
    before = balance(direct,claim['wallet_address'])
    actual_send = captain_cli.send_captain_contract_transaction
    errors = []
    row = {} if diagnostics is None else diagnostics
    row.update(status='INCOMPLETE',claim_id=claim['claim_id'],mode=mode,suppressed_transaction_errors=errors)
    def trace_send(rt, **kwargs):
        is_execute = kwargs['function_signature'] == 'executePayout(uint256)'
        if is_execute and mode and not proxy.injected:
            proxy.arm(mode)
        try:
            return actual_send(rt,**kwargs)
        except Exception as exc:
            # Only disposable keys/loopback RPC in this lab. Do not dump
            # arbitrary RPC exceptions (could echo a signed tx). Record the
            # real Captain stage, known injected fault, and safe tx hash.
            message = str(exc)
            stage = re.search(r'failed during ([a-z ]+):',message)
            tx = re.search(r'Transaction hash: (0x[0-9a-fA-F]{64})',message)
            errors.append({'function':kwargs['function_signature'],'error_class':type(exc).__name__,
                'stage':stage.group(1) if stage else 'unclassified',
                'transaction_hash':tx.group(1).lower() if tx else None,
                'injected_fault':mode if is_execute else None})
            raise
        finally:
            if is_execute:
                proxy.mode = None
    caught = None
    result = None
    with patch.object(captain_cli,'send_captain_contract_transaction',trace_send):
        try:
            result = operator.settle_one(claim,hubs,chain,runtime,beta,root,15,attempts=1)
        except settlement.SettlementError as exc:
            caught = str(exc)
    op = hubs.status(claim)
    p = chain.verify_proposal(op,op['proposal_id'])
    row.update({'claim_id':claim['claim_id'],'proposal_id':op['proposal_id'],'mode':mode,
        'operator_error':caught,'suppressed_transaction_errors':errors,'proposal_state':p['state'],
        'claim_state':op['state'],'expiry_block':p['expires_block'],'observed_block':int(direct.rpc('eth_blockNumber'),16),
        'balance_delta_wei':str(balance(direct,claim['wallet_address'])-before),
        'execution_events':len(executed_events(chain,op)),'rpc_fault_events':list(proxy.events),
        'gas_estimate_and_eth_call_succeeded':proxy.simulated if mode else None})
    if mode:
        check(proxy.injected and proxy.simulated and len(errors)==1,'LAB_EXPECTED_EXECUTE_FAILURE_NOT_OBSERVED')
        check(errors[0]['stage'] == ('receipt confirmation' if mode=='lose-receipt' else 'submission'), 'LAB_WRONG_FAILURE_STAGE')
    if mode in ('reject-send','stale-nonce'):
        check(caught=='R05_PAYOUT_NOT_EXECUTED' and result is None and op['state']=='bound' and p['state']==1,
              'LAB_REPRODUCTION_MISMATCH')
        check(row['execution_events']==0 and row['balance_delta_wei']=='0','LAB_REJECTED_SEND_PAID')
        next_id = chain.uint('nextProposalId()')
        if expire:
            mine(direct,p['expires_block']-int(direct.rpc('eth_blockNumber'),16)+settlement.CONFIRMATIONS+1)
            row['effective_proposal_state'] = chain.uint('proposalState(uint256)',op['proposal_id'])
            check(row['effective_proposal_state']==5,'LAB_EFFECTIVE_EXPIRY_NOT_OBSERVED')
            # Simulate interruption after shared retirement and after the new
            # signed proposal hash is committed. Resume from ledger/journal.
            for action,state in [('retire','reserved'),('begin','proposing')]:
                real_change = hubs.change
                def interrupted(c,a,reference=''):
                    value = real_change(c,a,reference)
                    if a==action:
                        raise RuntimeError('LAB_INTERRUPTED_AFTER_'+action.upper())
                    return value
                with patch.object(hubs,'change',interrupted):
                    try:
                        operator.settle_one(claim,hubs,chain,runtime,beta,root,15)
                    except RuntimeError as exc:
                        check(str(exc)=='LAB_INTERRUPTED_AFTER_'+action.upper(),'LAB_WRONG_INTERRUPTION')
                    else:
                        check(False,'LAB_INTERRUPTION_NOT_OBSERVED')
                checkpoint=hubs.status(claim)
                check(checkpoint['state']==state and checkpoint['retired_proposals'][0]['proposal_id']==op['proposal_id']
                      and chain.uint('nextProposalId()')==next_id and not executed_events(chain,op)
                      and balance(direct,claim['wallet_address'])==before,'LAB_REPLACEMENT_CHECKPOINT_MISMATCH')
                row['interrupted_after_'+action+'_verified']=True
            result = operator.settle_one(claim,hubs,chain,runtime,beta,root,15)
            replacement=hubs.status(claim)
            check(replacement['proposal_id']!=op['proposal_id'] and chain.uint('nextProposalId()')==next_id+1
                  and not executed_events(chain,op),'LAB_EXPIRED_PROPOSAL_REPLACEMENT_MISMATCH')
            check(hubs.change(claim,'retire',op['proposal_tx_hash'])==replacement,'LAB_RETIRE_REPLAY_CHANGED_CLAIM')
            row.update(expired_proposal_replaced=True,replacement_proposal_id=replacement['proposal_id'],
                       retired_proposals=replacement['retired_proposals'],retire_replay_verified=True)
        else:
            result = operator.settle_one(claim,hubs,chain,runtime,beta,root,15)
            check(chain.uint('nextProposalId()')==next_id,'LAB_RESUME_CREATED_NEW_PROPOSAL')
            row['same_proposal_resumed']=True
    else:
        check(caught is None and result is not None,'LAB_EXPECTED_FINALIZATION_FAILED')
    paid = hubs.status(claim)
    check(result['balance_delta_exact'] and paid['state']=='paid' and paid['proposal_id']==(row['replacement_proposal_id'] if expire else op['proposal_id']) and
          balance(direct,claim['wallet_address'])-before==AMOUNT and len(executed_events(chain,paid))==1,
          'LAB_EXACTLY_ONCE_PAYMENT_NOT_VERIFIED')
    next_id = chain.uint('nextProposalId()')
    check(operator.settle_one(claim,hubs,chain,runtime,beta,root,15)==result and
          chain.uint('nextProposalId()')==next_id and len(executed_events(chain,paid))==1 and
          balance(direct,claim['wallet_address'])-before==AMOUNT,'LAB_REPLAY_CHANGED_PAYMENT')
    row.update(status='RECONCILED_EXACTLY_ONCE',final_claim_state='paid',final_balance_delta_wei=str(AMOUNT),
               final_execution_events=1,replay_verified=True)
    return row


def docker_local():
    docker = shutil.which('docker')
    check(docker,'LAB_DOCKER_REQUIRED')
    host = subprocess.check_output([docker,'context','inspect','--format','{{(index .Endpoints "docker").Host}}'],text=True,timeout=10).strip()
    check(all(h.startswith(('unix://','npipe://')) for h in (host,os.environ.get('DOCKER_HOST') or host)),
          'LAB_REMOTE_DOCKER_REFUSED')
    return docker


def deploy_reserve(rpc, root, offices):
    from eth_abi import encode
    from eth_utils import to_checksum_address
    from scripts.run_bridge_escrow_withdrawal_reconciliation_smoke import forge_command
    # Compile only the reserve source in the temporary workspace, not the
    # operator's deployment directory. Never use production keys or manifests.
    contracts = root/'contracts'; (contracts/'src').mkdir(parents=True)
    for rel in ('foundry.toml','src/XLagBridgeReserve.sol'):
        shutil.copy2(ROOT/'contracts'/rel,contracts/rel)
    cmd,_,cwd = forge_command(['inspect','src/XLagBridgeReserve.sol:XLagBridgeReserve','bytecode'],
        repo_root=root,rpc_url=rpc.rpc_url,no_docker=False)
    compiled = subprocess.run(cmd,cwd=cwd,capture_output=True,text=True,timeout=300)
    check(compiled.returncode==0,'LAB_RESERVE_COMPILATION_FAILED')
    codes = re.findall(r'0x[0-9a-fA-F]+',compiled.stdout)
    check(codes,'LAB_RESERVE_BYTECODE_MISSING')
    bytecode=max(codes,key=len)
    data=bytecode+encode(['address[4]','uint256','uint64','uint64'],
        [[to_checksum_address(x) for x in offices],10**18,0,0]).hex()
    # Unlocked account exists only on fresh, non-forked Anvil. Seed the reserve
    # using a real transfer; officer txs use actual production Python signing.
    sender = rpc.rpc('eth_accounts')[0]
    h = rpc.rpc('eth_sendTransaction',[{'from':sender,'data':data,'gas':hex(8_000_000)}])
    receipt = rpc.transaction_receipt(h)
    check(receipt and receipt['status']=='0x1','LAB_RESERVE_DEPLOYMENT_FAILED')
    reserve=receipt['contractAddress'].lower()
    h=rpc.rpc('eth_sendTransaction',[{'from':sender,'to':reserve,'value':hex(10*10**18)}])
    check(rpc.transaction_receipt(h)['status']=='0x1','LAB_RESERVE_FUNDING_FAILED')
    for office in offices:
        rpc.rpc('anvil_setBalance',[office,hex(10*10**18)])
    return reserve,hashlib.sha256((ROOT/'contracts/src/XLagBridgeReserve.sol').read_bytes()).hexdigest()


def run():
    from scripts import smoke_foundationdb_credit_ledger_primitives as fdb
    from scripts.run_bridge_escrow_withdrawal_reconciliation_smoke import docker_anvil_command
    run_id = secrets.token_hex(8)
    report={'schema':'main-computer.hub-lab.settlement-failure.v1','run_id':run_id,'status':'INCOMPLETE',
        'scope':'disposable-local-anvil-real-reserve-signed-handler-shared-fdb',
        'deployed_mutations':False,'live_financial_transactions':False,'temporal_used':False,'cases':{},
        'limitations':['Direct signed Hub handler, not deployed HTTP/TLS or actual Testnet RPC.',
            'Injected faults reproduce a failure class; they do not identify the historical transaction error.',
            'Expiry case requires confirmed unpaid retirement, interrupted replacement recovery and exactly-once payment.']}
    stage='preflight'; chain_started=fdb_started=False; docker=None; fdb_opts=None
    chain_name='hub-settlement-chain-'+run_id; fdb_name='hub-settlement-fdb-'+run_id
    with tempfile.TemporaryDirectory(prefix='hub-settlement-') as temp:
        root=Path(temp)
        try:
            docker=docker_local()
            import eth_account, eth_abi  # fail before provisioning if missing
            stage='local-chain'
            print('HUB_SETTLEMENT_LAB local-chain BEGIN',flush=True)
            p=port(); upstream=f'http://127.0.0.1:{p}'
            check(subprocess.run([docker,'container','inspect',chain_name],capture_output=True,timeout=10).returncode!=0,'LAB_CONTAINER_COLLISION')
            chain_started=True
            cmd=docker_anvil_command(docker=docker,port=p,chain_id=CHAIN,container_name=chain_name)
            subprocess.run(cmd,check=True,capture_output=True,timeout=300)
            direct=JsonRpcClient(upstream,timeout_s=2)
            deadline=time.monotonic()+60
            while True:
                try:
                    check(direct.chain_id()==CHAIN,'LAB_CHAIN_ID_MISMATCH')
                    break
                except (RuntimeError,OSError):
                    check(time.monotonic()<deadline,'LAB_CHAIN_START_TIMEOUT');time.sleep(0.5)
            check(int(direct.rpc('eth_blockNumber'),16)==0,'LAB_CHAIN_NOT_FRESH')
            keys=['0x'+secrets.token_hex(32) for _ in range(4)]
            offices=[private_key_to_address(k) for k in keys]
            stage='reserve-deployment'
            reserve,digest=deploy_reserve(direct,root,offices)
            report['reserve_source_sha256']=digest
            chain=settlement.ReserveChain(direct,reserve,CHAIN)
            check([chain.office(i) for i in range(4)]==offices,'LAB_OFFICERS_MISMATCH')
            stage='isolated-fdb'
            print('HUB_SETTLEMENT_LAB isolated-fdb BEGIN',flush=True)
            fdb_opts=fdb.parse_args(['--fdb-container-name',fdb_name,'--fdb-port',str(port()),'--cluster-file',str(root/'isolated.cluster')])
            check(fdb.docker_command(fdb_opts,'version') == ['docker','version'] or
                  fdb.docker_command(fdb_opts,'version') == [docker,'version'],'LAB_FDB_CONTAINER_OVERRIDE_REFUSED')
            fdb.ensure_native_client_from_nuget(fdb_opts)
            check(not fdb.container_exists(fdb_opts,fdb_name),'LAB_CONTAINER_COLLISION')
            fdb_started=True
            db=fdb.start_foundationdb_container(fdb_opts)
            base=json.loads((ROOT/'deploy/hub-topology/smoke-topology.json').read_text(encoding='utf8'))
            base['cluster_id']='hub-settlement-lab-'+run_id
            base['network'].update(network_key='testnet',network_kind='testnet',chain_id=str(CHAIN),chain_rpc_url=upstream)
            base['storage'].update(cluster_file=str(db.cluster_file),namespace='hub-settlement-lab-'+run_id)
            endpoints=Path(db.cluster_file).read_text(encoding='utf8').strip().split('@')[-1].split(',')
            check(all(x.startswith('127.0.0.1:') for x in endpoints),'LAB_NONLOCAL_FDB_REFUSED')
            topology=normalize_stable_hub_topology(base)
            directories=[StableHubPayoutLedgerDirectory(topology=topology,hub_id=node.hub_id,
                store=stable_worker_session_store_from_topology(topology,repo_root=ROOT)) for node in topology.hubs[:2]]
            check(all(callable(getattr(d.store,'atomic',None)) for d in directories),'LAB_REAL_ATOMIC_STORE_REQUIRED')
            captain=SimpleNamespace(address=offices[0],private_key=keys[0]); beta=SimpleNamespace(address=offices[2],private_key=keys[2])
            hubs=LabHubs(directories,chain,captain)
            for label,mode,expire in [('baseline',None,False),('send-rejection','reject-send',False),
                    ('stale-nonce','stale-nonce',False),('lost-send-response','lose-send-response',False),('lost-receipt','lose-receipt',False),
                    ('expired-bound-proposal','reject-send',True)]:
                stage=label
                print('HUB_SETTLEMENT_LAB',label,'BEGIN',flush=True)
                claim=fixture_claim(directories[0],label,private_key_to_address('0x'+secrets.token_hex(32)),
                                    private_key_to_address('0x'+secrets.token_hex(32)))
                proxy=FaultProxy(upstream)
                with proxy.serving() as rpc_url:
                    # Proposal signer uses the same local proxy to mine the
                    # required confirmations. Hub handler uses direct RPC.
                    signing_chain=settlement.ReserveChain(JsonRpcClient(rpc_url),reserve,CHAIN)
                    runtime=captain_cli.CaptainRuntime(config=None,deployment_path=root/'unused.json',deployment={},wallet=captain,
                        rpc_url=rpc_url,chain_id=CHAIN,xlag_address=reserve,network='testnet',bridge_escrow_address='',bridge_controller_address='')
                    row=report['cases'][label]={}
                    try:
                        exercise_case(label=label,mode=mode,expire=expire,claim=claim,hubs=hubs,chain=signing_chain,
                            runtime=runtime,beta=beta,root=root,proxy=proxy,direct=direct,diagnostics=row)
                    except Exception:
                        row['rpc_fault_events']=list(proxy.events)
                        raise
                print('HUB_SETTLEMENT_LAB',label,row['status'],flush=True)
            report['status']='PASS_RECOVERY'
        except Exception as exc:
            report.update(stage=stage,error_class=type(exc).__name__)
            # Only lab invariant codes, no raw exception payloads or secrets.
            if isinstance(exc,ModuleNotFoundError):
                report['missing_dependency']=exc.name
            if re.fullmatch(r'(?:LAB|R05|reserve|native_settlement)_[A-Za-z0-9_]+',str(exc)):
                report['reason']=str(exc)
        finally:
            cleanup={}
            if fdb_started:
                try:
                    fdb.stop_foundationdb_container(fdb_opts,fdb_name)
                    listing=subprocess.check_output([docker,'ps','-a','--format','{{.Names}}'],text=True,timeout=20)
                    cleanup['fdb']=fdb_name not in listing.splitlines()
                except Exception:
                    cleanup['fdb']=False
            if chain_started:
                try:
                    subprocess.run([docker,'rm','-f',chain_name],capture_output=True,timeout=30)
                    listing=subprocess.check_output([docker,'ps','-a','--format','{{.Names}}'],text=True,timeout=20)
                    cleanup['chain']=chain_name not in listing.splitlines()
                except Exception:
                    cleanup['chain']=False
            report['cleanup']=cleanup
            if report['status']=='PASS_RECOVERY' and cleanup!={'fdb':True,'chain':True}:
                report['status']='INCOMPLETE_CLEANUP'
    path=ROOT/REPORT; path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.partial');tmp.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf8');tmp.replace(path)
    print('HUB_SETTLEMENT_LAB',report['status'],'report='+str(path),flush=True)
    return report
