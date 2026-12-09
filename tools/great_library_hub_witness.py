"""Disposable HTTP status witness backed by MC's actual Hub ledger implementation.
Never connects to an incumbent Hub, and never accepts a transfer submission over HTTP.
"""
from __future__ import annotations
import hmac
import json
import secrets
import threading
import uuid
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATUS_PATH='/api/hub/v1/credits/org-transfer-status'

class HubWitness:
    def __init__(self,repo:Path,store_path:Path,treasury:str):
        from main_computer.stable_hub_topology import load_stable_hub_topology
        from main_computer.stable_hub_worker_sessions import StableHubPayoutLedgerDirectory, JsonStableWorkerSessionStore
        base=load_stable_hub_topology(repo/'deploy/hub-topology/dev-topology.json')
        self.topology=replace(base,cluster_id='glr-disposable-'+uuid.uuid4().hex,storage={'backend':'local-json','path':str(store_path)})
        self.store=JsonStableWorkerSessionStore(store_path)
        self.directory=StableHubPayoutLedgerDirectory(topology=self.topology,hub_id='dev-hub1',store=self.store)
        self.cluster=self.directory.cluster_id
        self.chain=str(self.directory.topology.network['chain_id'])
        self.treasury=treasury
        self.token=secrets.token_hex(32)
        self.unavailable=False
        self.lookups=0
        self.lock=threading.Lock()
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                if self.path!=STATUS_PATH or not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+outer.token):
                    self.send_error(403); return
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=16384: raise ValueError('invalid length')
                    self.connection.settimeout(10)
                    body=json.loads(self.rfile.read(length))
                    if set(body)!={'intent','signature'} or body['intent']['recipient_wallet_address']!=outer.treasury:
                        raise ValueError('invalid status request')
                    with outer.lock:
                        outer.lookups+=1
                        if outer.unavailable:
                            self.send_error(503); return
                        from main_computer.wallet_portfolio import transfer_status
                        receipt=transfer_status(outer.directory,body['intent'],body['signature'])
                    raw=json.dumps(receipt,separators=(',',':')).encode()
                except (ValueError,TypeError,KeyError,OSError):
                    self.send_error(400); return
                self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
        # Docker Desktop reaches the host through host.docker.internal. This
        # short-lived listener is token-protected and has no debit/write route.
        self.server=ThreadingHTTPServer(('0.0.0.0',0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def env(self):
        return {'GLR_COMMERCE_FIXTURE':'1','GLR_FIXTURE_HUB_URL':'http://host.docker.internal:'+str(self.server.server_port),
                'GLR_FIXTURE_HUB_TOKEN':self.token,'GLR_FIXTURE_HUB_CLUSTER':self.cluster,
                'GLR_FIXTURE_HUB_CHAIN':self.chain,'GLR_FIXTURE_TREASURY':self.treasury}

    def seed(self,wallet,credits):
        from main_computer.hub_credit_indexer import wallet_account_id
        self.directory.fund_account(account_id=wallet_account_id(wallet),wallet_address=wallet,credits=str(credits),replace=True)

    def transfer(self,intent,signature):
        if intent['recipient_wallet_address']!=self.treasury: raise ValueError('wrong treasury')
        with self.lock:
            return self.directory.transfer_org_credits(intent=intent,signature=signature)

    def available(self,wallet):
        from main_computer.hub_credit_indexer import wallet_account_id
        account=self.directory.get_account(wallet_account_id(wallet))
        return int(account['available_credit_wei']) if account else 0

    def close(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=3)
