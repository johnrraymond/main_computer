"""Regression against the production Python relay, not generated Bend/C."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import base64
import json
import threading
import time

import pytest
from websockets.sync.client import connect
from main_computer.seh import relay as module
from main_computer.seh.relay import SEHRelay
from main_computer.seh.stream_writer import SharedWriteBudget, StreamWriter
from main_computer.slh.authenticator import generate_identity, sign_object


def wait(predicate, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.01)
    assert predicate(), 'timed out waiting for relay state'


@pytest.fixture
def relay(monkeypatch):
    private, public = generate_identity()
    # Force identical stream nonces without weakening challenge randomness.
    original = module.secrets.token_urlsafe
    monkeypatch.setattr(module.secrets, 'token_urlsafe', lambda n: 'A'*24 if n == 18 else original(n))
    server = SEHRelay(slh_public_key=public, port=0).start()
    try:
        yield server, private
    finally:
        server.stop()


def ws(server, path):
    return connect(f'ws://127.0.0.1:{server.port}{path}', open_timeout=3, close_timeout=1)


def tunnel(server, private, stack, lab=None):
    path = '/v1/seh/slh' if lab is None else '/v1/seh/lab/slh/id/'+lab
    conn = stack.enter_context(ws(server, path))
    challenge = json.loads(conn.recv(timeout=3))
    conn.send(json.dumps({'type':'seh.auth.proof','signature':sign_object(private, challenge['statement'])}))
    assert json.loads(conn.recv(timeout=3)) == {'type':'seh.auth.accepted'}
    return conn


def stream(server, t, stack, lab=None, admin=False):
    path = ('/v1/seh/admin' if admin else '/v1/seh/client') if lab is None else '/v1/seh/lab/client/id/'+lab
    conn = stack.enter_context(ws(server, path))
    opened = json.loads(t.recv(timeout=3))
    assert opened['op'] == 'open'
    assert opened['purpose'] == ('admin' if admin else 'worker')
    sid = opened['id']
    assert sid[:25] == 'A'*24+'-' and len(sid) == 41
    return conn, sid


def send(t, sid, op, **fields):
    t.send(json.dumps({'op':op,'id':sid,**fields}))


def barrier(t, client, sid, payload=b'barrier'):
    send(t,sid,'data',data=base64.b64encode(payload).decode())
    assert client.recv(timeout=3) == payload


def test_allocator_same_nonce_concurrent_and_exhaustion(monkeypatch):
    monkeypatch.setattr(module.secrets, 'token_urlsafe', lambda n: 'A'*24)
    # Use an independent bounded fixture for exhaustion; never touch a live server.
    monkeypatch.setattr(module, '_stream_sequence', 0)
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: module._new_stream_id(), range(256)))
    assert len(set(ids)) == 256
    assert sorted(int(s[25:],16) for s in ids) == list(range(1,257))
    monkeypatch.setattr(module, '_stream_sequence', module._STREAM_SEQUENCE_MAX-1)
    assert module._new_stream_id() == 'A'*24+'-ffffffffffffffff'
    assert module._new_stream_id() is None
    assert module._new_stream_id() is None
    assert module._stream_sequence == module._STREAM_SEQUENCE_MAX


@pytest.mark.parametrize('lab', [None,'a'*32])
def test_stale_auth_data_close_cannot_affect_replacement(relay, lab):
    server, private = relay
    with ExitStack() as stack:
        t=tunnel(server,private,stack,lab)
        a,old=stream(server,t,stack,lab)
        send(t,old,'authenticated');barrier(t,a,old)
        a.close();assert json.loads(t.recv(timeout=3)) == {'op':'close','id':old}
        b,new=stream(server,t,stack,lab)
        assert int(new[25:],16)>int(old[25:],16)
        send(t,old,'authenticated');send(t,old,'data',data='b2xk');send(t,old,'close')
        # A cancelled timer may already be executing. Its old key must be inert.
        server._expire_pending((lab,old))
        barrier(t,b,new,b'new')
        with server._lock:
            assert (lab,new) in server._pending_clients
            assert (lab,old) not in server._client_tunnels
        send(t,new,'authenticated');barrier(t,b,new)
        with server._lock: assert (lab,new) not in server._pending_clients
        b.send(b'upstream');assert json.loads(t.recv(timeout=3)) == {'op':'data','id':new,'data':'dXBzdHJlYW0='}
        b.close();assert json.loads(t.recv(timeout=3)) == {'op':'close','id':new}
        wait(lambda: not server._client_tunnels)
        wait(lambda: server._client_write_budget.snapshot()['used_bytes']==0)


@pytest.mark.parametrize('lab',[None,'b'*32])
def test_reconnect_old_cleanup_and_frames_cannot_touch_new_tunnel(relay,monkeypatch,lab):
    server,private=relay
    deferred=threading.Event(); release=threading.Event()
    original=server._schedule_client_close
    def delay_old_close(client,*,code,reason=''):
        if reason=='SLH_DISCONNECTED' and not deferred.is_set():
            deferred.set(); assert release.wait(5)
        original(client,code=code,reason=reason)
    monkeypatch.setattr(server,'_schedule_client_close',delay_old_close)
    try:
        with ExitStack() as stack:
            old_t=tunnel(server,private,stack,lab)
            a,old=stream(server,old_t,stack,lab)
            old_t.close();assert deferred.wait(3)
            new_t=tunnel(server,private,stack,lab)
            b,new=stream(server,new_t,stack,lab)
            # Old handler still alive. Its upstream and cleanup must not be
            # routed to the replacement authenticated tunnel.
            a.send(b'late')
            wait(lambda: (lab,old) not in server._client_tunnels)
            send(new_t,old,'authenticated');send(new_t,old,'close')
            barrier(new_t,b,new)
            with pytest.raises(TimeoutError): new_t.recv(timeout=.2)
            release.set()
            with server._lock: assert (lab,new) in server._pending_clients
            send(new_t,new,'authenticated');barrier(new_t,b,new,b'healthy')
            b.close();assert json.loads(new_t.recv(timeout=3))=={'op':'close','id':new}
    finally: release.set()


def test_old_inflight_credit_not_released_twice_or_transferred():
    budget=SharedWriteBudget(18);started=threading.Event();release=threading.Event()
    def send_old(data): started.set();assert release.wait(3)
    old=StreamWriter(send_old,lambda:None,shared_budget=budget)
    new=StreamWriter(lambda data:None,lambda:None,shared_budget=budget)
    try:
        assert old.offer(b'a'*7);assert started.wait(2)
        assert old.offer(b'b'*4)
        old.close();old.close()
        assert budget.snapshot()['used_bytes']==7 # in-flight old credit retained
        assert new.offer(b'c'*11)
        wait(lambda: budget.snapshot()['used_bytes']==7)
        release.set();wait(lambda: budget.snapshot()['used_bytes']==0)
        old.close();assert budget.snapshot()['used_bytes']==0
    finally:
        release.set();old.close();new.close()


def test_exhausted_allocator_refuses_without_registration(relay,monkeypatch):
    server,private=relay
    monkeypatch.setattr(module,'_stream_sequence',module._STREAM_SEQUENCE_MAX)
    with ExitStack() as stack:
        t=tunnel(server,private,stack)
        from websockets.exceptions import ConnectionClosed
        with ws(server,'/v1/seh/client') as c:
            with pytest.raises(ConnectionClosed) as err:c.recv(timeout=3)
            assert err.value.rcvd.code==1013
        with server._lock:
            assert not server._clients and not server._client_tunnels and not server._pending_clients
        with pytest.raises(TimeoutError):t.recv(timeout=.2)
