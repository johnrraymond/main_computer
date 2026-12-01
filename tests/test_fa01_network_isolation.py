"""Real isolated HTTP/WebSocket refusal with distinct network ledgers."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import threading
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from main_computer.stable_hub import create_stable_hub_server
from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
from main_computer.stable_hub_topology import normalize_stable_hub_topology
from main_computer.multisession_key_signing import build_personal_sign_blob, private_key_to_address
from tests.test_stable_hub_worker_live_session import _ws_connect, _ws_send_json, _ws_recv_json, _post_json
from tests.test_stable_hub_hardening import _valid_request_body, _post_json_status


def test_foreign_wallet_authorization_and_credits_are_isolated():
    key = '0x'+'33'*32  # public test key, never a real wallet
    wallet = private_key_to_address(key)
    servers=[]
    def start(network, chain):
        doc=json.loads(Path('deploy/hub-topology/dev-topology.json').read_text())
        doc['network'].update(network_key=network,network_kind=network,chain_id=str(chain))
        doc['cluster_id']='fa01-'+network
        doc['storage']['namespace']='fa01-'+network
        server=create_stable_hub_server(topology=normalize_stable_hub_topology(doc),hub_id='dev-hub1',bind_host='127.0.0.1',bind_port=0,multisession_key_store=InMemoryStableMultiSessionKeyStore(),worker_session_store=InMemoryStableWorkerSessionStore())
        thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start(); servers.append((server,thread))
        return server, f'http://127.0.0.1:{server.server_port}'
    def signed(chain):
        now=datetime.now(timezone.utc)
        return build_personal_sign_blob(message={'purpose':'request_multi_session_key','wallet_address':wallet,'chain_id':str(chain),'request_id':'fa01-'+str(chain),'issued_at':now.isoformat(),'expires_at':(now+timedelta(minutes=5)).isoformat(),'origin':'fa01-isolated','user_slug':'user_slug_'+'a'*40},private_key=key,wallet_address=wallet,chain_id=str(chain))
    def balance(base, msk):
        req=Request(base+'/api/hub/v1/credits/balance?wallet_address='+wallet,headers={'Authorization':'Bearer '+msk})
        try:
            with urlopen(req,timeout=5) as response: return response.status,json.load(response)
        except HTTPError as exc: return exc.code,json.load(exc)
    sock=None
    try:
        a,ua=start('dev',42424242); b,ub=start('test',42424241)
        issued=_post_json(ua+'/api/hub/v1/credits/multisession-keys/request',{'signed_request':signed(42424242)})['key']
        foreign=issued['id']
        a.payout_ledger_directory.fund_account(account_id=issued['account_id'],wallet_address=wallet,credits='1',replace=True)
        assert balance(ua,foreign)[1]['account']['available_credit_wei']==str(10**18)
        status,row=_post_json_status(ub+'/api/hub/v1/credits/multisession-keys/request',{'signed_request':signed(42424242)})
        assert status==400 and row['ok'] is False
        request=_valid_request_body(foreign); request['work']['model']='fa01'
        status,row=_post_json_status(ub+'/api/hub/v1/work/requests',request)
        assert status==401 and row['error']=='requester_msk_invalid'
        sock=_ws_connect('127.0.0.1',b.server_port,'/api/hub/v1/workers/live-session')
        _ws_send_json(sock,{'type':'worker.auth','execution_protocol':'durable-authorization-v1','multisession_authorization':{'kind':'multisession_key','multisession_key_id':foreign},'market':{'models':['fa01'],'rings':['ring-2'],'price':{'amount':'0.05','unit':'credit'},'capabilities':['python'],'max_concurrency':1}})
        row=_ws_recv_json(sock); assert row['type']=='hub.auth.rejected' and row['ok'] is False
        assert balance(ub,foreign)[0]==403
        own=_post_json(ub+'/api/hub/v1/credits/multisession-keys/request',{'signed_request':signed(42424241)})['key']
        assert balance(ub,own['id'])[1]['account']['available_credit_wei']=='0'
        assert b.payout_ledger_directory.get_account(issued['account_id']) is None
        assert balance(ua,foreign)[1]['account']['available_credit_wei']==str(10**18)
    finally:
        if sock: sock.close()
        for server,thread in reversed(servers):
            server.shutdown(); server.server_close(); thread.join(timeout=3)
