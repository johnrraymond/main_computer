"""Current Stable Hub wire contract, isolated loopback and fixture wallets only.

Reuse the existing hardening transport utilities, not their older wire payloads.
No actual inference is claimed by the fixture Worker; R03A supplies that witness.
"""
import queue
import threading
import socket

from main_computer import captain_cli as captain
from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
from test_stable_hub_hardening import (
    _free_port, _write_test_topology, _start_server, _issue_msk, _post_json_status,
    _ws_connect, _ws_send_json, _ws_recv_json, REQUESTER_PRIVATE_KEY,
    REQUESTER_USER_SLUG, WORKER_PRIVATE_KEY, WORKER_USER_SLUG,
)


def test_captain_private_continuation_uses_owner_and_token(monkeypatch):
    calls=[]
    def get(base,path,*,timeout_s,bearer_token):
        calls.append((base,path,bearer_token))
        return {'session_id':'sess_abc','status':'succeeded','accepted_session':{
            'status':'succeeded','worker_result':{'result':{'response':{'content':'ready'}}}}}
    monkeypatch.setattr(captain,'_get_hub_json',get)
    result=captain._poll_stable_work_session({'session_id':'sess_abc',
        'execution_hub':{'hub_url':'https://hub-c.example'},
        'continuation_url':'https://hub-c.example/api/hub/v1/work/sessions/sess_abc/stream',
        'continuation_token':'fixture-private-token'},timeout_s=3,poll_seconds=0)
    assert captain._extract_ai_response_text(result)=='ready'
    assert calls==[('https://hub-c.example','/api/hub/v1/work/sessions/sess_abc/stream','fixture-private-token')]


def test_native_requester_http_admission_reservation_and_replay(tmp_path):
    port=_free_port(); url=f'http://127.0.0.1:{port}'; path=tmp_path/'topology.json'
    _write_test_topology(path,hub1_url=f'http://127.0.0.1:{_free_port()}',hub3_url=url)
    store=InMemoryStableWorkerSessionStore()
    server,thread=_start_server(topology_path=path,hub_id='dev-hub3',bind_port=port,
        msk_store=InMemoryStableMultiSessionKeyStore(),worker_store=store)
    sock=None
    try:
        worker=_issue_msk(url,private_key=WORKER_PRIVATE_KEY,user_slug=WORKER_USER_SLUG,request_id='fa11-worker')['key']
        requester=_issue_msk(url,private_key=REQUESTER_PRIVATE_KEY,user_slug=REQUESTER_USER_SLUG,request_id='fa11-requester')['key']
        assert requester['account_id']!=worker['account_id']
        ledger=server.payout_ledger_directory
        ledger.fund_account(account_id=requester['account_id'],wallet_address=requester['wallet_address'],credits='0.04',replace=True)
        def balance():
            a=ledger.get_account(requester['account_id'])
            return tuple(int(a[k]) for k in ('available_credit_wei','held_credit_wei','spent_credit_wei'))
        def body(rid,key=requester['id'],price='0.05'):
            return captain.build_stable_hub_request_payload({'model':'fa11-fixture','ring':'ring-2',
                'messages':[{'role':'user','content':'fixture'}],
                'multisession_authorization':{'kind':'multisession_key','multisession_key_id':key}},
                request_id=rid,max_credits=price)
        def post(payload):return _post_json_status(url+'/api/hub/v1/work/requests',payload)
        baseline=balance()
        status,row=post(body('fa11-invalid','msk_missing_fa11'))
        assert status==401 and row['error']=='requester_msk_invalid' and balance()==baseline
        sock=_ws_connect('127.0.0.1',port,'/api/hub/v1/workers/live-session')
        _ws_send_json(sock,{'type':'worker.auth','execution_protocol':'durable-authorization-v1',
            'multisession_authorization':{'kind':'multisession_key','multisession_key_id':worker['id']},
            'market':{'models':['fa11-fixture'],'rings':['ring-2'],'capabilities':['chat.completions'],
                      'price':{'amount':'0.05','unit':'compute_credit'},'max_concurrency':1}})
        auth,ping=_ws_recv_json(sock),_ws_recv_json(sock)
        assert auth['type']=='hub.auth.accepted' and ping['type']=='hub.ping'
        _ws_send_json(sock,{'type':'worker.pong','connection_id':auth['connection_id'],'ping_id':ping['ping_id']})
        assert _ws_recv_json(sock)['type']=='hub.pong.accepted'
        status,row=post(body('fa11-over-price',price='0.01'))
        assert status==409 and balance()==baseline
        def offer(payload):
            results=queue.Queue()
            def submit():
                try:results.put(post(payload))
                except BaseException as exc:results.put(exc)
            t=threading.Thread(target=submit,daemon=True);t.start()
            frame=_ws_recv_json(sock)
            assert frame['type']=='hub.work.offer' and frame['request_id']==payload['request_id']
            assert frame['work']=={'execution_authorization_pending':True,'model':'fa11-fixture','operation':'chat.completions','capabilities':['chat.completions']}
            _ws_send_json(sock,{'type':'worker.work.accepted','session_id':frame['session_id'],'request_id':frame['request_id']})
            response=results.get(timeout=5);t.join(timeout=1)
            if isinstance(response,BaseException):raise response
            return frame,response
        frame,(status,row)=offer(body('fa11-insufficient'))
        assert status==402 and row['error']=='requester_funds_unavailable' and balance()==baseline
        assert server.accepted_work_session_directory.get_session(frame['session_id']) is None
        assert not store.load()['payout_holds'] and not store.load()['payout_charges']
        ledger.fund_account(account_id=requester['account_id'],wallet_address=requester['wallet_address'],credits='0.10',replace=True)
        payload=body('fa11-paid');frame,(status,row)=offer(payload)
        assert status==200 and row['session_id']==frame['session_id']
        authorized=_ws_recv_json(sock)
        assert authorized['type']=='hub.work.authorized' and authorized['work']==payload['work']
        assert balance()==(5*10**16,5*10**16,0)
        _ws_send_json(sock,{'type':'worker.work.result','session_id':frame['session_id'],
            'request_id':frame['request_id'],'run_id':frame['run_id'],
            'result':{'status':'success','response':{'model':'fa11-fixture','content':'fixture output'}}})
        assert _ws_recv_json(sock)['type']=='hub.work.result.accepted'
        after=balance();assert after==(5*10**16,0,5*10**16)
        status,replay=post(payload)
        assert status==200 and replay.get('session_id')==row['session_id'] and replay.get('idempotent') is True, replay
        changed=body('fa11-paid');changed['work']['messages'][0]['content']='different'
        status,conflict=post(changed)
        assert status==409 and conflict['error']=='duplicate_request_id_work_mismatch'
        assert balance()==after
        state=store.load();assert len(state['payout_charges'])==len(state['worker_earnings'])==1
        # The successful job must have been authorized exactly once; no new offer.
        sock.settimeout(.2)
        try:
            unexpected=_ws_recv_json(sock)
        except (TimeoutError,socket.timeout):pass
        else:raise AssertionError(f'unexpected replay frame {unexpected.get("type")}')
        sock.settimeout(3)
    finally:
        if sock is not None:
            try:_ws_send_json(sock,{'type':'worker.close'})
            except OSError:pass
            sock.close()
        server.shutdown();server.server_close();thread.join(timeout=2)
