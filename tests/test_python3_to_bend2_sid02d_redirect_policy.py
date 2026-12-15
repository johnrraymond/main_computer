"""Reviewed SLH opener lowering; isolated local policy and native wire gates."""
import ast
import http.server
import io
import os
from pathlib import Path
import shutil
import subprocess
import threading
import types
import urllib.error
import urllib.request
from email.message import Message
from urllib.parse import urlsplit

import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.service_redirect_policy import lower, METHOD, SLH_PATH
from tools.python3_to_bend2.syntax import TranslationError

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / SLH_PATH).read_text(encoding='utf-8-sig')
MESSAGE = 'Coolify API redirect refused; token will not be forwarded'


def test_actual_module_emits_existing_url_abi(tmp_path):
    # Isolate the real adapter from the still-uncompiled SLH package init.
    # SEHTarget is an explicit fixture stub, not a substitute for production.
    p = tmp_path / SLH_PATH
    p.parent.mkdir(parents=True)
    p.write_text(SOURCE, encoding='utf-8')
    (p.parent.parent / '__init__.py').touch()
    (p.parent / '__init__.py').touch()
    (p.parent / 'config.py').write_text('class SEHTarget:\n    def to_dict(self): return {}\n', encoding='utf-8')
    compiler = Compiler(SOURCE, SLH_PATH, project_root=tmp_path)
    assert METHOD in compiler.module.classes['_NoRedirect']
    contexts = [n for n in ast.walk(compiler.module.tree) if getattr(n, '_so_redirect_response', False)]
    assert len(contexts) == 1
    code = compiler.compile(cases=[])
    for symbol in ('url_start', 'url_poll', 'url_close', 'url_split', 'url_request',
                   'erris:HTTPError', 'error:SEHDeploymentError', 'Coolify API redirect refused'):
        assert symbol in code
    assert 'build_opener' not in code


def test_changed_reviewed_source_refused():
    source = SOURCE.replace('token will not be forwarded', 'token may be forwarded')
    with pytest.raises(TranslationError, match='binding review required'):
        lower(ast.parse(source), SLH_PATH, source)


def test_unreviewed_foreign_handler_not_admitted():
    source = 'import urllib.request\nclass H(urllib.request.HTTPRedirectHandler):\n    pass\n'
    tree = ast.parse(source)
    assert lower(tree, 'other.py', source) is tree
    with pytest.raises(TranslationError):
        Compiler(source, 'other.py').compile(cases=[])


def policy_class(lowered, opener):
    tree = lower(ast.parse(SOURCE), SLH_PATH, SOURCE) if lowered else ast.parse(SOURCE)
    selected = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name in ('SEHDeploymentError', '_NoRedirect')]
    # Supply the existing no-follow wire semantics as a test double. This
    # executes lowered Python AST, not a native Bend binary.
    ns = dict(urllib=types.SimpleNamespace(request=types.SimpleNamespace(
        HTTPRedirectHandler=urllib.request.HTTPRedirectHandler, urlopen=opener),
        error=urllib.error), urlsplit=urlsplit)
    exec(compile(ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[])), '<policy-fixture>', 'exec'), ns)
    return ns['_NoRedirect'], ns['SEHDeploymentError']


@pytest.mark.parametrize('status,header,value,refused', [
    *[(n, 'Location', '/other', True) for n in (301, 302, 303, 307, 308)],
    (302, 'Location', 'https://elsewhere.invalid/', True),
    (302, 'Location', 'ftp://elsewhere.invalid/', True),
    (302, 'URI', '/legacy', True),
    (302, 'Location', '', True),
    (302, 'Location', 'file:///not-allowed', False),
    (302, None, None, False), (304, 'Location', '/other', False),
    (403, 'Location', '/other', False),
])
def test_policy_exception_differential(status, header, value, refused):
    headers = Message()
    if header is not None:
        headers[header] = value
    req = urllib.request.Request('https://localhost/api/v1/test', data=b'{}', method='POST')
    original, error_type = policy_class(False, None)
    source_handler = original()
    # Exercise stdlib's actual dispatch (not redirect_request in isolation).
    if status in (301, 302, 303, 307, 308):
        if refused:
            with pytest.raises(error_type, match=MESSAGE):
                source_handler.http_error_302(req, io.BytesIO(b''), status, 'response', headers)
        elif header is not None:
            with pytest.raises(urllib.error.HTTPError):
                source_handler.http_error_302(req, io.BytesIO(b''), status, 'response', headers)
        else:
            assert source_handler.http_error_302(req, io.BytesIO(b''), status, 'response', headers) is None
    original_error = urllib.error.HTTPError(req.full_url, status, 'response', headers, io.BytesIO(b''))
    calls = []
    def open_once(request, *, timeout):
        calls.append((request, timeout))
        raise original_error
    candidate, candidate_error = policy_class(True, open_once)
    with pytest.raises(candidate_error if refused else urllib.error.HTTPError) as exc:
        getattr(candidate(), METHOD)(req, timeout=3)
    assert calls == [(req, 3)]
    if refused:
        assert str(exc.value) == MESSAGE
    else:
        assert exc.value is original_error


def test_successful_response_preserved():
    result = object()
    candidate, _ = policy_class(True, lambda request, *, timeout: result)
    assert getattr(candidate(), METHOD)('http://localhost', timeout=3) is result


def test_native_wire_refuses_redirect_without_forwarding_or_replay(tmp_path):
    cc = shutil.which('cc')
    if os.name != 'posix' or not cc:
        pytest.skip('POSIX C compiler required for the native wire gate')
    executable = tmp_path / 'redirect-wire'
    fixture = ROOT / 'tests/fixtures/python3_to_bend2/redirect_policy_wire.c'
    subprocess.run([cc, '-std=gnu11', '-O2', '-pthread', '-I', str(ROOT / 'tools/python3_to_bend2'),
                    str(fixture), '-ldl', '-lm', '-o', str(executable)], check=True, capture_output=True)
    arrivals, forwarded = [], []
    class Sink(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def record(self):
            forwarded.append((self.command, self.path, self.headers.get('Authorization')))
            self.send_response(200); self.end_headers()
        do_GET = do_POST = record
    sink = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Sink)
    class Origin(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_POST(self):
            body = self.rfile.read(int(self.headers['Content-Length']))
            arrivals.append((self.path, self.headers.get('Authorization'), body))
            status = int(self.path.rsplit('/', 1)[-1])
            self.send_response(status)
            self.send_header('Location', f'http://127.0.0.1:{sink.server_port}/forbidden')
            self.send_header('Content-Length', '0'); self.end_headers()
    origin = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Origin)
    for server in (sink, origin):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env = {k: v for k, v in os.environ.items() if not k.lower().endswith('_proxy') and not k.startswith('MAIN_COMPUTER_HUB_PRIVATE_HTTPS') and k != 'MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES'}
        env['NO_PROXY'] = '*'
        proc = subprocess.run([str(executable), f'http://127.0.0.1:{origin.server_port}'], env=env, capture_output=True, text=True, timeout=20)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == 'SID02D_REDIRECT_WIRE_PASS'
        assert arrivals == [(f'/api/v1/{n}', 'Bearer SID02D-lab-token', b'{}') for n in (301, 302, 303, 307, 308)]
        assert forwarded == []
    finally:
        for server in (origin, sink):
            server.shutdown(); server.server_close()
