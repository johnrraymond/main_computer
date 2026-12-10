"""Exercise the GLR06C navigation probe without Docker or React dependencies."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace

import pytest

from tools import great_library_public_frontend as frontend


@pytest.fixture
def site():
    state = {'page_status': 200, 'api_status': 200, 'requests': [], 'html': b'<html><div id="root"></div></html>'}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            accept = self.headers.get('Accept', '')
            state['requests'].append((self.path, accept))
            if self.path == '/books':
                status = state['page_status'] if 'text/html' in accept else 404
                mime, data = 'text/html', state['html']
            else:
                status = state['api_status']
                mime, data = 'application/json', json.dumps({'items': [{}, {}]}).encode()
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.end_headers()
            self.wfile.write(data)
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}', state
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_browser_navigation_and_api_separate(site):
    base, state = site
    assert frontend.frontend_probe(base)['catalogue_status'] == 200
    assert 'text/html' in state['requests'][0][1]
    assert state['requests'][1][0].startswith('/glr-api/v1/publications?')
    assert 'text/html' not in state['requests'][1][1]


def test_page_404_is_identified(site):
    base, state = site
    state['page_status'] = 404
    with pytest.raises(RuntimeError, match=r'GET /books .*HTTP 404'):
        frontend.frontend_probe(base)
    assert len(state['requests']) == 1


def test_api_404_is_identified(site):
    base, state = site
    state['api_status'] = 404
    with pytest.raises(RuntimeError, match=r'GET /glr-api/v1/publications.*HTTP 404'):
        frontend.frontend_probe(base)


def test_wrong_html_refused(site):
    base, state = site
    state['html'] = b'<html>Not React</html>'
    with pytest.raises(RuntimeError, match='expected React HTML shell'):
        frontend.frontend_probe(base)


def test_compile_failure_terminal(tmp_path):
    log = tmp_path / 'frontend.log'
    log.write_text('Failed to compile.')
    with pytest.raises(frontend.FrontendStartupError, match='compilation failed'):
        frontend.wait_frontend(SimpleNamespace(poll=lambda: None), log, 'http://127.0.0.1:1', 60)


def test_exited_process_terminal(tmp_path):
    with pytest.raises(frontend.FrontendStartupError, match='exited with code 1'):
        frontend.wait_frontend(SimpleNamespace(poll=lambda: 1), tmp_path / 'frontend.log', 'http://127.0.0.1:1', 60)


def test_compiled_site_ready(tmp_path, site):
    base, _ = site
    log = tmp_path / 'frontend.log'
    log.write_text('Compiled with warnings.')
    assert frontend.wait_frontend(SimpleNamespace(poll=lambda: None), log, base, 5)['page_status'] == 200
