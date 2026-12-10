"""WS10A: real disposable TLS gateway, narrowly scoped bookmark redirect."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r'''
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from main_computer.auth_bootstrap import BootstrapAuthority, BootstrapServer, generate_tls_certificate, provision
from main_computer.auth_bootstrap_service_deployment import RegisteredHandler
from main_computer.hardened_ingress import AssertionVerifier, admit
from main_computer.web_studio_retirement import handle_retired_website_builder
from tools.mcel_onlyoffice_cutover import ProbeHandler, running, request, auth_cookie, DEV

class App(ProbeHandler):
    mode = 'normal'
    def do_GET(self):
        if not admit(self, 'GET'): return
        path = urlsplit(self.path).path
        if path == '/applications/web-studio':
            body = b'<html><body>Web Studio</body></html>'
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        if path == '/api/unrelated' or (self.server.mode != 'normal' and 'website-builder' in path):
            self.send_response(302)
            if self.server.mode == 'duplicate':
                self.send_header('Location', '/applications/web-studio?site=hub-site')
            if self.server.mode != 'missing':
                self.send_header('Location', '/applications/web-studio?site=other' if self.server.mode == 'wrong-site' else
                                 '/applications/web-studio?site=hub-site' if self.server.mode in ('duplicate', 'nonempty') else
                                 'https://example.invalid/escape')
            body = b'Unexpected redirect body' if self.server.mode == 'nonempty' else b''
            self.send_header('Content-Length', str(len(body))); self.end_headers()
            if body: self.wfile.write(body)
            return
        if handle_retired_website_builder(self, method='GET'): return
        self._send_json({'ok': False}, 404)

with TemporaryDirectory() as tmp:
    state = Path(tmp) / 'auth'
    proof = provision(state); cert, key, _ = generate_tls_certificate(state)
    authority = BootstrapAuthority(state)
    with running(ThreadingHTTPServer(('127.0.0.1', 0), App)) as app:
        app.mode = 'normal'; app.mc_gateway_verifier = AssertionVerifier(authority)
        with running(BootstrapServer(('127.0.0.1', 0), authority, cert=cert, key=key,
                                    isolated_backend_ports={'dev': app.server_port})) as gateway:
            gateway.RequestHandlerClass = RegisteredHandler
            port = gateway.server_port
            cookie = auth_cookie(gateway, proof, cert)
            def get(path, authenticated=True):
                return request(DEV, port, cert, path, cookie=cookie if authenticated else None)
            for prefix in ('applications', 'apps', 'app'):
                for suffix, target in (('', '/applications/web-studio'),
                    ('/hub-site?site=other', '/applications/web-studio?site=hub-site')):
                    status, headers, body = get(f'/{prefix}/website-builder'+suffix)
                    assert status == 303 and headers.get('Location') == target and not body, (status, headers)
                    assert headers['Cache-Control'] == 'no-store'
                    status, headers, body = get(target)
                    assert status == 200 and b'Web Studio' in body and headers['Content-Type'].startswith('text/html')
            # Login admission remains authoritative.
            status, headers, body = get('/applications/website-builder/hub-site', False)
            assert status in (401, 303) and not headers.get('Location','').startswith('/applications/web-studio')
            for mode in ('foreign', 'duplicate', 'missing', 'wrong-site', 'nonempty'):
                app.mode = mode
                status, headers, body = get('/applications/website-builder/hub-site')
                assert status == 502 and 'Location' not in headers and b'INVALID_RETIRED_APPLICATION_REDIRECT' in body
            app.mode = 'normal'
            status, headers, _ = get('/api/unrelated')
            assert status == 302 and 'Location' not in headers
            status, headers, body = get('/api/applications/websites/sites')
            assert status == 410 and b'WEBSITE_BUILDER_RETIRED' in body
            print('WS10A_GATEWAY_REDIRECT_PASS', flush=True)
'''


def test_ws10a_gateway_bookmark_redirect():
    env = {**os.environ, 'MAIN_COMPUTER_HARDENED_CANDIDATE': '1',
           'MAIN_COMPUTER_PRIMARY_OWNER': 'dev', 'MAIN_COMPUTER_INSTALLATION_MODE': 'dev'}
    result = subprocess.run([sys.executable, '-c', SCRIPT], cwd=ROOT, env=env,
                            capture_output=True, text=True, timeout=180 if os.name != 'nt' else 900)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'WS10A_GATEWAY_REDIRECT_PASS' in result.stdout
