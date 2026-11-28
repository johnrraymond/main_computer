"""Owner authentication against the live-verified HTTP contract (local fixture)."""
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
from concurrent.futures import ThreadPoolExecutor

import pytest
from main_computer import gofer_service as g


@pytest.fixture
def gofer(tmp_path):
    state = {'posts': 0, 'rate': False, 'session': 'fixture-session', 'probe_error': False}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self):
            if self.path == '/login':
                self.send_response(200); self.end_headers()
                self.wfile.write(b'<form action="/login" method="post"><input name="identifier"><input name="password" type="password"></form>')
            elif self.path.startswith('/mail/search/ids?'):
                if state['probe_error']:
                    self.send_response(503); self.end_headers()
                elif 'owner='+state['session'] in self.headers.get('Cookie', ''):
                    self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers()
                    self.wfile.write(b'{"ids":[],"total":0}')
                else:
                    self.send_response(303); self.send_header('Location', '/login'); self.end_headers()
            else:
                self.send_response(404); self.end_headers()
        def do_POST(self):
            state['posts'] += 1
            assert self.path == '/login'
            fields = parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())
            if state['rate']:
                self.send_response(429); self.send_header('Retry-After', '480'); self.end_headers(); return
            if fields != {'identifier':['mc-owner'], 'password':['p'*64]}:
                self.send_response(200); self.end_headers(); return
            self.send_response(303); self.send_header('Location', '/')
            self.send_header('Set-Cookie', 'owner='+state['session']+'; HttpOnly; Path=/'); self.end_headers()
    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread = threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    record = {'installation':'a'*20,'port':server.server_port,'setup':'s'*64,'password':'p'*64,'initialized':True}
    path = tmp_path/'service.json'; g._replace_private(path,json.dumps(record).encode())
    try:
        yield state, record, path
    finally:
        server.shutdown(); server.server_close(); thread.join()


def test_single_post_and_persistent_session(gofer):
    state, record, path = gofer
    first = g.authenticated(path.parent,record,path)
    second = g.authenticated(path.parent,record,path)
    assert first is not second and second.valid() and state['posts']==1
    assert (path.parent/'owner-session.cookies').exists()
    # A server-side revocation is detected before the next operation.
    state['session']='rotated-session'
    assert g.authenticated(path.parent,record,path).valid()
    assert state['posts']==2


def test_parallel_clients_share_single_login(gofer):
    state, record, path = gofer
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert all(pool.map(lambda _: g.authenticated(path.parent,record,path).valid(),range(5)))
    assert state['posts']==1


def test_rate_limit_is_persisted_and_prevents_further_posts(gofer):
    state, record, path = gofer; state['rate']=True
    with pytest.raises(g.GoferRateLimited,match='RATE_LIMITED'):
        g.authenticated(path.parent,record,path)
    delay = g._load_json(path.parent/'owner-auth.json')['until'] - g.time.time()
    assert 475 < delay <= 480
    for _ in range(4):
        with pytest.raises(g.GoferError,match='AUTH_COOLDOWN'):
            g.authenticated(path.parent,record,path)
    assert state['posts']==1


def test_temporary_probe_failure_does_not_submit_password(gofer):
    state, record, path = gofer
    g.authenticated(path.parent,record,path)
    state['probe_error']=True
    with pytest.raises(g.GoferError,match='SESSION_PROBE_UNAVAILABLE'):
        g.authenticated(path.parent,record,path)
    assert state['posts']==1


def test_independent_process_reuses_session(gofer):
    state, record, path = gofer
    g.authenticated(path.parent,record,path)
    child = subprocess.run([sys.executable, '-c',
        "from pathlib import Path; from main_computer import gofer_service as g; "
        "import sys; p=Path(sys.argv[1]); assert g.authenticated(p.parent,g._load_json(p),p).valid()", str(path)],
        capture_output=True, timeout=60)
    assert child.returncode == 0
    assert state['posts']==1
