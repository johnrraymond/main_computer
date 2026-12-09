import json
import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from tools.great_library_runtime_publication import Client,asset,verify_reader_after_restart
from tools.great_library_compose import Stack


def test_asset_wire_digest():
    assert asset('content',b'\x00\xff')=={'role':'content','media_type':'text/plain','sha256':hashlib.sha256(b'\x00\xff').hexdigest(),'data_base64':'AP8='}


def test_disposable_scope_and_operators(tmp_path,monkeypatch):
    monkeypatch.setenv('GLR_NETWORK_SCOPE','incumbent')
    monkeypatch.setenv('GLR_OPERATOR_WALLETS','incumbent')
    s=Stack(SimpleNamespace(),tmp_path,'mc-glr04-'+'a'*32+'-peer',tmp_path,operators=['0x'+'1'*40])
    try:
        assert s.env['GLR_NETWORK_SCOPE']=='disposable-test'
        assert s.env['GLR_OPERATOR_WALLETS']=='0x'+'1'*40
        assert json.loads(s.override.read_text())['services']['great-library']['ports']==['127.0.0.1::8080']
    finally:
        s.temp.cleanup()


def test_http_client_handles_bytes_status_and_bearer():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            if self.path=='/api/v1/raw':
                self.send_response(200)
                self.send_header('Content-Disposition','attachment; filename="content"')
                self.send_header('X-Content-Type-Options','nosniff')
                self.end_headers();self.wfile.write(b'\x00\xff')
            else:
                self.send_response(403)
                self.end_headers();self.wfile.write(b'{"detail":"denied"}')
        def do_POST(self):
            assert self.headers['Authorization']=='Bearer fixture'
            assert json.loads(self.rfile.read(int(self.headers['Content-Length'])))=={'a':1}
            self.send_response(200);self.end_headers();self.wfile.write(b'{"ok":true}')
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try:
            c=Client('http://127.0.0.1:'+str(server.server_port))
            assert c.call('GET','/raw',raw=True)==b'\x00\xff'
            assert c.call('GET','/denied',expect=403)=={'detail':'denied'}
            assert c.call('POST','/auth',{'a':1},token='fixture')=={'ok':True}
            with pytest.raises(RuntimeError,match='expected 200, got 403'):
                c.call('GET','/denied')
        finally:
            server.shutdown();worker.join()


def test_restart_reader_authentication_and_entitlement_are_distinct():
    revoked, fresh, address = 'revoked', 'fresh', '0x' + '1' * 40
    path = '/editions/example/content'
    calls = []
    class Witness:
        def __init__(self):
            self.valid = set()
        def call(self, method, route, *, token=None, expect=200):
            calls.append((method, route, token, expect))
            if method == 'POST' and route == '/auth/logout':
                assert token in self.valid
                self.valid.remove(token)
                status = 200
            elif token not in self.valid and token is not None:
                status = 401
            elif route == '/auth/me':
                status = 200
            else:
                status = 403
            assert status == expect
            return {'wallet_address': address}
    witness = Witness()
    def login():
        witness.valid.add(fresh)
        return fresh
    def access(token):
        assert token == fresh
        witness.call('GET',path,expect=403)
        witness.call('GET',path,token=token,expect=403)
    verify_reader_after_restart(witness,revoked,login,address,path,access)
    assert calls == [
        ('GET','/auth/me',revoked,401),
        ('GET',path,revoked,401),
        ('GET','/auth/me',fresh,200),
        ('GET',path,None,403),
        ('GET',path,fresh,403),
        ('POST','/auth/logout',fresh,200),
        ('GET','/auth/me',fresh,401),
        ('GET',path,revoked,401),
    ]
    assert not witness.valid
