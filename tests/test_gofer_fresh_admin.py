"""Fresh administrative owner session against an independent HTTP witness."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest
from main_computer import gofer_service as g


@pytest.fixture
def service(tmp_path, monkeypatch):
    info = {'sessions': set(), 'logins': 0, 'logouts': [], 'privileged': True,
            'refuse_logout': False, 'rate': False}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def token(self):
            return self.headers.get('Cookie', '').removeprefix('owner=')
        def response(self, status, body=b'', **headers):
            self.send_response(status)
            for k, v in headers.items(): self.send_header(k.replace('_', '-'), v)
            self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            token = self.token()
            if self.path == '/login':
                self.response(200, b'<form action="/login" method="post"></form>')
            elif self.path.startswith('/mail/search/ids?'):
                if token in info['sessions']:
                    self.response(200, b'{"ids":[]}', Content_Type='application/json')
                else: self.response(303, Location='/login')
            elif self.path == '/settings/security' and token in info['sessions']:
                html = '<form action="/auth/logout" method="post"><input type="hidden" name="_csrf" value="logout-secret"></form>'
                if info['privileged'] and token != 'session-1':
                    html += '<form action="/settings/security/mail/private-target" method="post"></form>'
                self.response(200, html.encode())
            else: self.response(403)
        def do_POST(self):
            fields = parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())
            if self.path == '/login':
                assert fields == {'identifier':['mc-owner'], 'password':['p'*64]}
                info['logins'] += 1
                if info['rate']:
                    self.response(429, Retry_After='480'); return
                token = 'session-'+str(info['logins']); info['sessions'].add(token)
                self.response(303, Location='/', Set_Cookie='owner='+token+'; HttpOnly; Path=/')
            elif self.path == '/auth/logout':
                assert fields == {'_csrf':['logout-secret']}
                assert self.headers['X-CSRF-Token'] == 'logout-secret'
                token = self.token(); info['logouts'].append(token)
                if not info['refuse_logout']: info['sessions'].discard(token)
                # A lying logout that clears the local cookie must still fail.
                self.response(303, Location='/login', Set_Cookie='owner=; Max-Age=0; Path=/')
            else: self.response(404)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    record = {'installation':'a'*20,'port':server.server_port,'setup':'s'*64,'password':'p'*64,'initialized':True}
    path = tmp_path/'service.json'; g._replace_private(path, json.dumps(record).encode())
    monkeypatch.setattr(g, 'state', lambda root: (path, record))
    monkeypatch.setattr(g, 'inspect', lambda *a, **kw: {'Id':'fixture'})
    try: yield info, record, path
    finally: server.shutdown(); server.server_close(); thread.join()


def test_separate_admin_session_and_verified_logout(service):
    info, record, path = service
    ordinary = g.authenticated(path.parent, record, path)
    saved = (path.parent/'owner-session.cookies').read_bytes()
    for _ in range(2):
        with g.fresh_private_target_admin(path.parent) as admin:
            assert admin is not ordinary and admin.session_status()
            assert g._PRIVATE_TARGET_FORM in admin.forms.forms
            assert ordinary.session_status()
        assert not len(admin.jar)
    assert info['logouts'] == ['session-2','session-3']
    assert info['sessions'] == {'session-1'}
    assert ordinary.session_status() and g.authenticated(path.parent,record,path).session_status()
    assert (path.parent/'owner-session.cookies').read_bytes() == saved
    assert info['logins'] == 3


def test_missing_authority_revokes_fresh_session(service):
    info, record, path = service
    ordinary = g.authenticated(path.parent,record,path); info['privileged'] = False
    with pytest.raises(g.GoferError, match='ADMIN_PRIVATE_TARGET_UNAVAILABLE'):
        with g.fresh_private_target_admin(path.parent): pytest.fail('restricted session yielded')
    assert info['logouts'] == ['session-2'] and ordinary.session_status()


def test_operation_exception_still_revokes(service):
    info, record, path = service
    g.authenticated(path.parent,record,path)
    with pytest.raises(ValueError,match='operation failed'):
        with g.fresh_private_target_admin(path.parent): raise ValueError('operation failed')
    assert info['sessions'] == {'session-1'} and info['logouts'] == ['session-2']


def test_cookie_clear_without_server_revocation_is_failure(service):
    info, record, path = service
    ordinary = g.authenticated(path.parent,record,path); info['refuse_logout'] = True
    with pytest.raises(g.GoferError,match='ADMIN_LOGOUT_UNVERIFIED'):
        with g.fresh_private_target_admin(path.parent) as admin: pass
    assert not len(admin.jar) and ordinary.session_status()
    assert 'session-2' in info['sessions']


def test_rate_limit_does_not_retry_or_replace_ordinary_cookie(service):
    info, record, path = service
    ordinary = g.authenticated(path.parent,record,path); info['rate'] = True
    saved = (path.parent/'owner-session.cookies').read_bytes()
    with pytest.raises(g.GoferRateLimited):
        with g.fresh_private_target_admin(path.parent): pytest.fail('unexpected')
    with pytest.raises(g.GoferError,match='AUTH_COOLDOWN'):
        with g.fresh_private_target_admin(path.parent): pytest.fail('unexpected')
    assert info['logins']==2 and ordinary.session_status()
    assert (path.parent/'owner-session.cookies').read_bytes()==saved


def test_uninitialized_owner_never_enters_setup(service):
    info, record, path = service
    record['initialized'] = False; g._replace_private(path,json.dumps(record).encode())
    with pytest.raises(g.GoferError,match='ADMIN_OWNER_NOT_INITIALIZED'):
        with g.fresh_private_target_admin(path.parent): pytest.fail('unexpected')
    assert info['logins']==0
