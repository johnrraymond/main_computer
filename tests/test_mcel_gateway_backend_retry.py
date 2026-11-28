"""Real TLS gateway recovery while its authenticated upstream is unavailable."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r'''
import http.client
import json
import os
import socket
import ssl
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from main_computer.auth_bootstrap import BootstrapAuthority, BootstrapServer, generate_tls_certificate, provision
from main_computer.auth_bootstrap_service_deployment import RegisteredHandler
from main_computer.hardened_ingress import AssertionVerifier, admit
from tools.mcel_onlyoffice_cutover import ProbeHandler, running, auth_cookie, DEV

class App(ProbeHandler):
    def do_GET(self):
        if not admit(self, 'GET'): return
        body = b'<html><body><h1>Backend ready</h1></body></html>'
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

with TemporaryDirectory() as tmp:
    state = Path(tmp) / 'auth'
    proof = provision(state)
    cert, key, _ = generate_tls_certificate(state)
    authority = BootstrapAuthority(state)
    # Reserve a port without listening so the upstream is genuinely unavailable.
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        upstream = reservation.getsockname()[1]
        gateway = BootstrapServer(('127.0.0.1', 0), authority, cert=cert, key=key,
                                  isolated_backend_ports={'dev': upstream})
        gateway.RequestHandlerClass = RegisteredHandler
        with running(gateway):
            port = gateway.server_port
            origin = f'https://{DEV}:{port}'
            cookie = auth_cookie(gateway, proof, cert)
            class TLS(http.client.HTTPSConnection):
                def connect(self):
                    raw = socket.create_connection(('127.0.0.1', port), timeout=self.timeout)
                    self.sock = self._context.wrap_socket(raw, server_hostname=DEV)
            def request(path, *, method='GET', headers=None, authenticated=True):
                h = {'Host': f'{DEV}:{port}'}
                if authenticated: h['Cookie'] = cookie
                h.update(headers or {})
                body = None
                if method == 'POST':
                    h.update({'Origin': origin, 'Content-Type': 'application/json'})
                    body = b'{}'
                conn = TLS(DEV, port, context=ssl.create_default_context(cafile=str(cert)), timeout=10)
                try:
                    conn.request(method, path, body=body, headers=h)
                    response = conn.getresponse()
                    return response.status, dict(response.getheaders()), response.read()
                finally: conn.close()
            nav = {'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Dest': 'document', 'Accept': 'text/html'}
            route = '/applications/email?mcel-shell-child=1&test=preserved'
            status, headers, body = request(route, headers=nav)
            assert status == 503 and headers['Retry-After'] == '3', (status, headers)
            assert headers['Content-Type'].startswith('text/html') and headers['Cache-Control'] == 'no-store'
            assert b'http-equiv="refresh" content="3"' in body and b'few more seconds' in body
            assert b'test=preserved' not in body  # no user input interpolated into HTML
            assert headers['X-Frame-Options'] == 'SAMEORIGIN'
            assert "frame-ancestors 'self'" in headers['Content-Security-Policy']
            assert "default-src 'none'" in headers['Content-Security-Policy']
            status, headers, body = request(route, headers={**nav, 'Sec-Fetch-Dest': 'iframe'})
            assert status == 503 and headers['X-Frame-Options'] == 'SAMEORIGIN'
            status, headers, _ = request('/some-other-page', headers=nav)
            assert status == 503 and headers['X-Frame-Options'] == 'DENY'
            status, headers, _ = request(route, headers=nav, authenticated=False)
            assert status == 303 and headers['Location'].startswith('/auth/login?')
            for path, method, h in (
                ('/api/applications/email/accounts', 'GET', nav),
                ('/api', 'GET', nav),
                (route, 'GET', {'Accept': 'application/json'}),
                (route, 'GET', {'Accept': 'text/html', 'Sec-Fetch-Mode': 'cors', 'Sec-Fetch-Dest': 'empty'}),
                ('/scripts/example.js', 'GET', {'Sec-Fetch-Mode': 'no-cors', 'Sec-Fetch-Dest': 'script'}),
                (route, 'POST', nav),
            ):
                status, headers, body = request(path, method=method, headers=h)
                assert status == 502 and json.loads(body) == {'ok': False, 'error': 'MC_BACKEND_UNAVAILABLE'}, (path, status, body)
                assert 'Retry-After' not in headers and headers['X-Frame-Options'] == 'DENY'
            status, _, _ = request('/api/applications/email/accounts', authenticated=False)
            assert status == 401
            print('GATEWAY_RETRY_PROTOCOL_PASS', flush=True)

            # Optional actual Chromium exercise (explicit executable path).
            executable = os.environ.get('MC_GATEWAY_RETRY_BROWSER')
            if executable:
                from playwright.sync_api import sync_playwright
                browser_driver = sync_playwright().start()
                browser = browser_driver.chromium.launch(executable_path=executable, args=['--no-sandbox'])
                context = browser.new_context(ignore_https_errors=True)
                name, value = cookie.split('=', 1)
                context.add_cookies([{'name': name, 'value': value, 'url': origin, 'secure': True, 'httpOnly': True, 'sameSite': 'Strict'}])
                page = context.new_page()
                page.goto(origin + route)
                page.get_by_role('heading', name='Waiting for Main Computer').wait_for()
                frame_page = context.new_page()
                frame_page.route(origin + '/retry-fixture-shell', lambda r: r.fulfill(status=200, content_type='text/html', body=f'<iframe src="{route}"></iframe>'))
                frame_page.goto(origin + '/retry-fixture-shell')
                frame_page.frame_locator('iframe').get_by_role('heading', name='Waiting for Main Computer').wait_for()
                # Verify at least one actual automatic retry while still down.
                with page.expect_navigation(timeout=12000) as retry:
                    pass
                assert retry.value.status == 503

            reservation.close()
            with running(ThreadingHTTPServer(('127.0.0.1', upstream), App)) as app:
                app.mc_gateway_verifier = AssertionVerifier(authority)
                status, headers, body = request(route, headers=nav)
                assert status == 200 and b'Backend ready' in body and 'Retry-After' not in headers
                if executable:
                    try:
                        page.get_by_role('heading', name='Backend ready').wait_for(timeout=15000)
                        assert page.url == origin + route
                        frame_page.frame_locator('iframe').get_by_role('heading', name='Backend ready').wait_for(timeout=15000)
                        assert any(f.url == origin + route for f in frame_page.frames)
                        print('GATEWAY_RETRY_BROWSER_PASS', flush=True)
                    finally:
                        browser.close()
                        browser_driver.stop()
                authority.sessions.revoke(cookie.split('=', 1)[1])
                status, _, _ = request(route, headers=nav)
                assert status == 303
            print('GATEWAY_RETRY_RECOVERY_PASS', flush=True)
'''


def test_gateway_backend_retry():
    env = {**os.environ, 'MAIN_COMPUTER_HARDENED_CANDIDATE': '1',
           'MAIN_COMPUTER_PRIMARY_OWNER': 'dev', 'MAIN_COMPUTER_INSTALLATION_MODE': 'dev'}
    result = subprocess.run([sys.executable, '-c', SCRIPT], cwd=ROOT, env=env,
                            capture_output=True, text=True, timeout=180 if os.name != 'nt' else 900)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'GATEWAY_RETRY_PROTOCOL_PASS' in result.stdout
    assert 'GATEWAY_RETRY_RECOVERY_PASS' in result.stdout
    if os.environ.get('MC_GATEWAY_RETRY_BROWSER'):
        assert 'GATEWAY_RETRY_BROWSER_PASS' in result.stdout
