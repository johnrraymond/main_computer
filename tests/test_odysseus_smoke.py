import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import pytest
from tools import odysseus_smoke as smoke


def config(tmp_path):
    name = 'mc-odysseus-smoke-example'
    services = {n: {} for n in smoke.SERVICES}
    services['odysseus'] = {'ports': [{'host_ip': '127.0.0.1', 'published': '17011', 'target': 7000}], 'environment': {'AUTH_ENABLED': 'true', 'LOCALHOST_BYPASS': 'false'}, 'volumes': [{'type': 'bind', 'source': str(tmp_path / 'data')}]}
    return {'name': name, 'services': services, 'volumes': {'test': {'name': name + '_test'}}}


def test_valid_config(tmp_path):
    smoke.validate_config(config(tmp_path), tmp_path, 17011)


@pytest.mark.parametrize('mutation', ['outside', 'public', 'privileged', 'bypass', 'auxiliary'])
def test_refuses_unsafe_config(tmp_path, mutation):
    c = config(tmp_path)
    s = c['services']['odysseus']
    if mutation == 'outside': s['volumes'][0]['source'] = str(tmp_path.parent)
    if mutation == 'public': s['ports'][0]['host_ip'] = '0.0.0.0'
    if mutation == 'privileged': s['privileged'] = True
    if mutation == 'bypass': s['environment']['LOCALHOST_BYPASS'] = 'true'
    if mutation == 'auxiliary': c['services']['ntfy']['ports'] = [{}]
    with pytest.raises(RuntimeError):
        smoke.validate_config(c, tmp_path, 17011)


def test_blocked_report(tmp_path, monkeypatch):
    monkeypatch.setattr(smoke.shutil, 'which', lambda _: None)
    assert smoke.main(['--root', str(tmp_path)]) == 2
    report, = (tmp_path / 'runtime/reports/odysseus_smoke').glob('*.json')
    assert json.loads(report.read_text())['status'] == 'BLOCKED'


@pytest.mark.parametrize('revoke', [True, False])
def test_auth_http(revoke):
    active = set()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def reply(self, code, body, cookie=None):
            self.send_response(code)
            if cookie: self.send_header('Set-Cookie', cookie)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())
        def do_GET(self):
            if self.headers.get('Cookie') in active:
                self.reply(200, {'users': ['admin']})
            else:
                self.reply(403, {})
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.path.endswith('/login'):
                if body['password'] != 'test-password':
                    self.reply(401, {})
                else:
                    active.add('odysseus_session=token')
                    self.reply(200, {'ok': True, 'username': 'admin'}, 'odysseus_session=token; Path=/; HttpOnly; SameSite=Lax; Max-Age=1000')
            else:
                if revoke: active.clear()
                self.reply(200, {'ok': True}, 'odysseus_session=; Path=/; Max-Age=0')
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    marks = []
    try:
        args = (f'http://127.0.0.1:{server.server_port}', 'test-password', marks.append, lambda: None, lambda: None)
        if revoke:
            smoke.auth_smoke(*args)
            assert len(marks) == 7
        else:
            with pytest.raises(RuntimeError, match='revoked token'):
                smoke.auth_smoke(*args)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()



def test_compose_plugin_preferred(monkeypatch):
    monkeypatch.setattr(smoke.shutil, 'which', lambda _: '/standalone/docker-compose')
    calls = []
    def run(cmd):
        calls.append(cmd)
        return 'Docker Compose version v2.40.0'
    assert smoke.discover_compose(run)[0] == ['docker', 'compose']
    assert calls == [['docker', 'compose', 'version']]


def test_compose_standalone_fallback(monkeypatch):
    monkeypatch.setattr(smoke.shutil, 'which', lambda _: '/standalone/docker-compose')
    calls = []
    def run(cmd):
        calls.append(cmd)
        if cmd[0] == 'docker':
            raise RuntimeError('unknown command: docker compose')
        return 'Docker Compose version v2.40.0'
    assert smoke.discover_compose(run) == (['/standalone/docker-compose'], 'Docker Compose version v2.40.0')
    assert calls == [['docker', 'compose', 'version'], ['/standalone/docker-compose', 'version']]


def test_compose_explicit():
    assert smoke.discover_compose(lambda cmd: 'version', 'C:/custom/docker-compose.exe') == (['C:/custom/docker-compose.exe'], 'version')


def test_compose_unavailable(monkeypatch):
    monkeypatch.setattr(smoke.shutil, 'which', lambda _: None)
    def run(cmd):
        raise RuntimeError('unknown command')
    with pytest.raises(smoke.Blocked, match='No working Docker Compose'):
        smoke.discover_compose(run)
