"""Restricted source-linked WSGI server on the existing native HTTP wire.

The bounded wire remains the only socket engine. Only direct imports and
statically resolved server classes are linked. Application callbacks run in
Bend. This is not a general socketserver or arbitrary WSGI implementation.
"""
import ast

from .syntax import TranslationError
from .service_http_source import WIRE_MODULE

SOURCE = '''
import sys as _Py3WSGISys
class _Py3WSGIInput:
    def __init__(self, wire):
        self.wire = wire
    def read(self, size=-1):
        return _py3_http_wire.wsgi_read(self.wire, size)
class _Py3WSGIErrors:
    def write(self, message):
        return _Py3WSGISys.stderr.write(message)
    def flush(self):
        return _Py3WSGISys.stderr.flush()
    def writelines(self, messages):
        for message in messages:
            self.write(message)
class _Py3WSGIReply:
    def __init__(self, wire):
        self.wire = wire
        self.started = False
        self.sent = False
        self.status = None
        self.headers = None
    def _wsgi_start_response(self, status, headers, exc_info=None):
        if exc_info is not None:
            raise RuntimeError("WSGI exc_info replacement not linked")
        if self.started:
            raise RuntimeError("WSGI start_response already called")
        _py3_http_wire.wsgi_validate_response(self.wire, status, headers)
        self.status = status
        self.headers = list(headers)
        self.started = True
        return getattr(self, "_wsgi_write", None)
    def _wsgi_send_headers(self):
        if not self.started:
            raise RuntimeError("WSGI start_response not called")
        if not self.sent:
            _py3_http_wire.wsgi_stage_response(self.wire, self.status, self.headers)
            _py3_http_wire.end_headers(self.wire)
            self.sent = True
    def _wsgi_write(self, data):
        if not isinstance(data, bytes):
            raise TypeError("WSGI application must return bytes")
        self._wsgi_send_headers()
        _py3_http_wire.wsgi_write(self.wire, data)
    def _wsgi_finish(self):
        self._wsgi_send_headers()
        _py3_http_wire.wsgi_finish(self.wire)
class _Py3WSGIBase:
    allow_reuse_address = True
    allow_reuse_port = False
    _wsgi_multithread = False
    def __init__(self, server_address, application):
        _py3_http_wire.wsgi_application(application)
        self._wsgi_application = application
        self.server_address = server_address
        self.server_bind()
        try:
            self.setup_environ()
        except BaseException:
            _py3_http_wire.shutdown(self._wire)
            raise
    def server_bind(self):
        self._wire = _py3_http_wire.linked_listen_policy(self.server_address[0], self.server_address[1], self._native_accept, self._native_process, 320, 32, 320, 65536, 2097152, 8000, 15000, 20000, self.allow_reuse_address)
        self.server_address = _py3_http_wire.address(self._wire)
        self.server_port = self.server_address[1]
        self.server_name = self.server_address[0]
    def setup_environ(self):
        self.base_environ = {"SERVER_NAME": self.server_name, "SERVER_PORT": str(self.server_port), "GATEWAY_INTERFACE": "CGI/1.1", "REMOTE_HOST": "", "SCRIPT_NAME": "", "CONTENT_LENGTH": "", "wsgi.multithread": self._wsgi_multithread}
    def _native_accept(self, wire, client_address):
        self.process_request(wire, client_address)
    def _native_process(self, wire, client_address):
        self.process_request_thread(wire, client_address)
    def process_request(self, wire, client_address):
        self.process_request_thread(wire, client_address)
    def process_request_thread(self, wire, client_address):
        try:
            self.finish_request(wire, client_address)
        except Exception:
            _py3_http_wire.wsgi_abort(wire, 500)
            _Py3WSGISys.stderr.write("WSGI request failed\\n")
        finally:
            _py3_http_wire.socket_close(wire)
    def finish_request(self, wire, client_address):
        try:
            request = _py3_http_wire.request(wire)
        except (ConnectionError, TimeoutError):
            return
        if request.expect:
            _py3_http_wire.continue_response(wire)
        reader = _Py3WSGIInput(wire)
        errors = _Py3WSGIErrors()
        environ = dict(self.base_environ)
        try:
            environ.update(_py3_http_wire.wsgi_environ(wire, request, reader, errors, self._wsgi_multithread))
        except ValueError:
            _py3_http_wire.wsgi_abort(wire, 400)
            return
        reply = _Py3WSGIReply(wire)
        start_response = getattr(reply, "_wsgi_start_response", None)
        result = self._wsgi_application(environ, start_response)
        if not isinstance(result, list) and not isinstance(result, tuple):
            raise TypeError("WSGI result requires a bounded list or tuple of bytes")
        for data in result:
            if not isinstance(data, bytes):
                raise TypeError("WSGI application must return bytes")
            if data:
                reply._wsgi_write(data)
        reply._wsgi_finish()
    def serve_forever(self, poll_interval=0.5):
        if poll_interval < 0:
            raise ValueError("negative poll interval")
        return _py3_http_wire.linked_serve(self._wire)
    def shutdown(self):
        return _py3_http_wire.shutdown(self._wire)
    def server_close(self):
        return _py3_http_wire.shutdown(self._wire)
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        self.server_close()
        return False
'''


def lower(tree, path, *, linked):
    """Materialize the reviewed stdlib class, leaving application code intact."""
    imports = [n for n in tree.body if isinstance(n, ast.ImportFrom) and not n.level
               and n.module in ('wsgiref.simple_server', 'socketserver')]
    if not imports:
        return tree
    def fail(n, reason):
        raise TranslationError('WSGI stdlib binding: '+reason, n, path)
    if not linked:
        fail(imports[0], 'requires the linked project backend')
    aliases = {}
    for n in imports:
        allowed = {'WSGIServer', 'make_server'} if n.module == 'wsgiref.simple_server' else {'ThreadingMixIn'}
        for a in n.names:
            if a.name not in allowed or a.name in aliases:
                fail(n, 'unsupported or duplicate WSGI binding')
            aliases[a.name] = a.asname or a.name
    for n in ast.walk(tree):
        name = n.id if isinstance(n, ast.Name) else n.name if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) else n.arg if isinstance(n, ast.arg) else n.asname or n.name if isinstance(n, ast.alias) else ''
        if name.startswith('_Py3WSGI'):
            fail(n, 'reserved WSGI name')
        if name in aliases.values() and (isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)) or isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.arg))):
            fail(n, 'shadowed WSGI binding')
    base = aliases.get('WSGIServer')
    make = aliases.get('make_server')
    # A default class is needed only where the static factory uses one.
    if base is None and make and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == make and len(n.args) == 3 and not n.keywords for n in ast.walk(tree)):
        base = '_Py3WSGIDefault'
    generated = []
    class_import = next((n for n in imports if n.module == 'wsgiref.simple_server' and any(a.name == 'WSGIServer' for a in n.names)), None)
    if class_import is None and base:
        class_import = next(n for n in imports if n.module == 'wsgiref.simple_server' and any(a.name == 'make_server' for a in n.names))
    if base:
        generated = ast.parse(SOURCE).body
        cls = generated[-1]
        cls.name = base
        cls._so_http_kind = 'wsgi_server'
    # Replace only the WSGIServer import. make_server and ThreadingMixIn
    # retain ordinary static foreign identities for compiler-side checking.
    for n in imports:
        if n.module == 'wsgiref.simple_server':
            n.names = [a for a in n.names if a.name != 'WSGIServer']
    if generated or 'ThreadingMixIn' in aliases:
        first = tree.body.index(imports[0])
        wire = [] if any(isinstance(n, ast.Import) and any(a.name == WIRE_MODULE for a in n.names) for n in tree.body) else [ast.Import(names=[ast.alias(name=WIRE_MODULE, asname=None)])]
        tree.body[first:first] = wire
        if generated:
            pos = tree.body.index(class_import)
            tree.body[pos:pos] = generated
    tree.body = [n for n in tree.body if not (isinstance(n, ast.ImportFrom) and not n.names)]
    return ast.fix_missing_locations(tree)


def prepare_mixin(c, mod, node, scope):
    """Link the supported daemon/nonblocking-close mixin in MRO order.

    A generic ThreadingMixIn is not interchangeable with a WSGI server.
    The first base must be the actual stdlib marker and the second a linked
    WSGI class. Restrict lifecycle overrides rather than losing their effects.
    """
    refs = [c.lookup_binding(x, scope) for x in node.bases]
    marker = ('foreign', 'socketserver', 'ThreadingMixIn')
    if marker not in refs:
        return
    def fail(reason):
        c.fail(node, 'WSGI ThreadingMixIn: '+reason, mod)
    if len(refs) != 2 or refs[0] != marker or not refs[1] or refs[1][0] not in ('class', 'local_export'):
        fail('requires ThreadingMixIn followed by a linked WSGIServer')
    bm = c.modules[refs[1][1]]
    if bm.http_kinds.get(refs[1][2]) != 'wsgi_server':
        fail('non-WSGI base not linked')
    flags = {}
    for st in node.body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            if st.targets[0].id in ('daemon_threads', 'block_on_close'):
                flags[st.targets[0].id] = st.value.value if isinstance(st.value, ast.Constant) else None
        if isinstance(st, ast.FunctionDef) and st.name in ('process_request', 'process_request_thread', 'server_close', '__init__', 'finish_request'):
            fail('custom mixin lifecycle override not linked')
    if flags.get('daemon_threads') is not True or flags.get('block_on_close') is not False:
        fail('requires daemon_threads=True and block_on_close=False')
    # The actual mixin's dispatch operation is linked explicitly, with the
    # existing native scheduler retaining task lifetime and resource bounds.
    node.bases = [node.bases[1]]
    added = ast.parse('''_wsgi_multithread = True
def process_request(self, wire, client_address):
    _py3_http_wire.spawn(wire)
''').body
    node.body.extend(added)
    c.parents.update({child: parent for st in added for parent in ast.walk(st) for child in ast.iter_child_nodes(parent)})
    for st in added:
        c.parents[st] = node
    node._so_wsgi_mixin = True
