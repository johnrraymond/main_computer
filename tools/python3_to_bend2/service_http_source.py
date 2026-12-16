"""Closed stdlib HTTP handler lowering to the shared native wire ABI.

No production source replacement: the compiler materializes the reviewed
BaseHTTPRequestHandler interface for a statically identified subclass. Custom
server lifecycle/handler parsing overrides and dynamic class factories remain
explicit rejections until their semantics can be linked. The original source
can run on CPython without the adapter.
"""
import ast
from .syntax import TranslationError

WIRE_MODULE = '_py3_http_wire'
WIRE = {
    'listen': (11, 'http_listen'), 'serve': (1, 'serve'),
    'address': (1, 'ws_sockname'), 'shutdown': (1, 'http_shutdown'),
    'date': (0, 'http_date'),
    'header_get': (3, 'http_header_get'), 'header_all': (3, 'http_header_all'),
    'read': (2, 'http_read_poll'), 'write': (2, 'http_write_poll'),
    'response': (3, 'http_response'), 'response_header': (3, 'http_response_header'),
    'end_headers': (1, 'http_end_headers_poll'), 'continue_response': (1, 'http_continue_poll'),
    'timeout_set': (2, 'http_timeout_set'), 'timeout_get': (1, 'http_timeout_get'),
    'upgrade': (1, 'http_upgrade'), 'ws_authenticated': (1, 'http_ws_authenticated'),
    'linked_listen': (12, 'http_linked_listen'),
    'linked_listen_policy': (13, 'http_linked_listen_policy'),
    'raw_listen_policy': (13, 'http_raw_listen_policy'),
    'raw_serve_begin': (1, 'http_raw_serve_begin'), 'raw_serve_done': (1, 'http_raw_serve_done'),
    'raw_shutdown': (1, 'http_raw_shutdown_poll'), 'raw_server_close': (1, 'http_raw_server_close'),
    'socket_local': (1, 'http_socket_local'), 'socket_peer': (1, 'http_socket_peer'),
    'wsgi_application': (1, 'http_wsgi_application'),
    'wsgi_validate_response': (3, 'http_wsgi_validate_response'),
    'wsgi_read': (2, 'http_wsgi_read_poll'),
    'wsgi_write': (2, 'http_wsgi_write_poll'),
    'wsgi_finish': (1, 'http_wsgi_finish'),
    'wsgi_abort': (2, 'http_wsgi_abort'),
    'wsgi_environ': (5, 'http_wsgi_environ'),
    'wsgi_stage_response': (3, 'http_wsgi_stage_response'),
    'linked_serve': (1, 'http_linked_serve'),
    'request': (1, 'http_request_poll'), 'finish_request': (2, 'http_finish'),
    'socket_bind': (2, 'http_socket_bind'), 'socket_object': (1, 'http_socket_object'),
    'socket_close': (1, 'http_socket_close'), 'socket_shutdown': (2, 'http_socket_shutdown'),
    'socket_recv': (2, 'http_socket_recv_poll'), 'socket_sendall': (2, 'http_socket_sendall_poll'),
    'spawn': (1, 'http_spawn'),
}

BASE = '''
class _Py3HTTPHeaders:
    def __init__(self, rows):
        self.rows = rows
    def _native_get(self, name, default=None):
        return _py3_http_wire.header_get(self.rows, name, default)
    def _native_get_all(self, name, failobj=None):
        return _py3_http_wire.header_all(self.rows, name, failobj)
    def _native_items(self):
        return list(self.rows)
class _Py3HTTPReader:
    def __init__(self, wire):
        self.wire = wire
    def read(self, size):
        return _py3_http_wire.read(self.wire, size)
class _Py3HTTPWriter:
    def __init__(self, wire):
        self.wire = wire
    def write(self, data):
        return _py3_http_wire.write(self.wire, data)
    def flush(self):
        # The wire write polls until every byte has been sent. There is no
        # Python-side output buffer to drain, just as for SocketWriter.
        return None
class _Py3HTTPSocket:
    def __init__(self, wire):
        self.wire = wire
    def settimeout(self, value):
        return _py3_http_wire.timeout_set(self.wire, value)
    def gettimeout(self):
        return _py3_http_wire.timeout_get(self.wire)
class _Py3HTTPBase:
    def __init__(self, wire, request, server):
        self._wire = wire
        self.server = server
        self.path = request.path
        self.command = request.method
        self.request_version = request.version
        self.headers = _Py3HTTPHeaders(request.headers)
        self.rfile = _Py3HTTPReader(wire)
        self.wfile = _Py3HTTPWriter(wire)
        self.connection = _Py3HTTPSocket(wire)
        self.close_connection = request.close
    def send_response(self, code, message=None):
        if message is None:
            message = ""
        return _py3_http_wire.response(self._wire, code, message)
    def send_header(self, keyword, value):
        return _py3_http_wire.response_header(self._wire, keyword, value)
    def end_headers(self):
        return _py3_http_wire.end_headers(self._wire)
    def handle_expect_100(self):
        _py3_http_wire.continue_response(self._wire)
        return True
'''

SERVER = '''
class _Py3HTTPServer:
    def __init__(self, address):
        self._wire = _py3_http_wire.listen(address[0], address[1], self._dispatch, 320, 32, 320, 65536, 2097152, 8000, 15000, 20000)
        self.server_address = _py3_http_wire.address(self._wire)
    def _dispatch(self, wire, request):
        handler = HANDLER(wire, request, self)
        if request.expect:
            if not handler.handle_expect_100():
                return True
        if request.method == "GET":
            handler.do_GET()
        elif request.method == "POST":
            handler.do_POST()
        else:
            handler.send_response(501)
            handler.send_header("Content-Length", "0")
            handler.end_headers()
            return True
        return handler.close_connection
    def serve_forever(self):
        return _py3_http_wire.serve(self._wire)
    def server_close(self):
        return _py3_http_wire.shutdown(self._wire)
    def shutdown(self):
        return _py3_http_wire.shutdown(self._wire)
'''


def lower(tree, path, *, linked=False):
    for n in ast.walk(tree):
        if isinstance(n,ast.Import) and any(a.name==WIRE_MODULE for a in n.names) or isinstance(n,ast.ImportFrom) and n.module==WIRE_MODULE:
            raise TranslationError('HTTP wire namespace is compiler-owned',n,path)
    imports = [n for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == 'http.server' and not n.level]
    if not imports:
        return tree
    def fail(n, why):
        raise TranslationError('HTTP stdlib binding: '+why, n, path)
    aliases = {}
    for n in imports:
        for a in n.names:
            if a.name not in ('BaseHTTPRequestHandler', 'ThreadingHTTPServer') or a.name in aliases:
                fail(n, 'only direct BaseHTTPRequestHandler/ThreadingHTTPServer imports reviewed')
            aliases[a.name] = a.asname or a.name
    base, server = aliases.get('BaseHTTPRequestHandler'), aliases.get('ThreadingHTTPServer')
    for n in ast.walk(tree):
        name = n.id if isinstance(n,ast.Name) else n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef)) else n.arg if isinstance(n,ast.arg) else n.asname or n.name if isinstance(n,ast.alias) else ''
        if name.startswith(('_Py3HTTP','_py3_http_wire')):
            fail(n,'reserved native HTTP binding')
        if isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) and name in (base,server) or isinstance(n,(ast.FunctionDef,ast.ClassDef,ast.arg)) and name in (base,server):
            fail(n,'shadowed HTTP class binding')
    if linked:
        from .service_http_linked import lower_project
        return lower_project(tree,path,imports,aliases)
    if set(aliases) != {'BaseHTTPRequestHandler','ThreadingHTTPServer'}:
        fail(imports[0], 'cross-module/custom HTTP server inheritance requires general lifecycle linkage')
    handlers = [n for n in tree.body if isinstance(n,ast.ClassDef) and len(n.bases)==1 and isinstance(n.bases[0],ast.Name) and n.bases[0].id==base]
    if len(handlers)!=1:fail(imports[0],'one statically bound handler subclass required')
    handler=handlers[0];methods={n.name:n for n in handler.body if isinstance(n,ast.FunctionDef)}
    if handler.decorator_list or handler.keywords:fail(handler,'dynamic handler class unsupported')
    if any(name.startswith('_native_') or name=='_wire' for name in methods):fail(handler,'reserved HTTP method binding')
    if not {'do_GET','do_POST'} <= methods.keys():fail(handler,'explicit GET and POST handlers required in this subset')
    if set(methods)&{'__init__','setup','finish','handle','handle_one_request','parse_request','send_error','send_response_only','flush_headers','version_string','date_time_string','send_response','send_header','end_headers','handle_expect_100'}:
        fail(handler,'custom handler lifecycle overrides require full superclass linkage')
    if any(isinstance(n,ast.Name) and n.id=='super' for n in ast.walk(handler)):fail(handler,'custom HTTP superclass dispatch not yet linked')
    # The base's explicit class defaults are not silently erased: only the
    # HTTP/1.1 literal is admitted, and all other class state stays rejected.
    http11=False
    for n in handler.body[:]:
        if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='protocol_version' and isinstance(n.value,ast.Constant) and n.value.value=='HTTP/1.1':
            handler.body.remove(n);http11=True
        elif not (isinstance(n,(ast.FunctionDef,ast.Pass)) or isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str)):
            fail(n,'unsupported executable HTTP handler class body')
    if not http11:fail(handler,'explicit HTTP/1.1 protocol_version required')
    parents={c:p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    for n in ast.walk(tree):
        if isinstance(n,ast.Name) and n.id in (base,server,handler.name):
            p=parents.get(n)
            if n.id==base and p is handler and n in handler.bases:continue
            if n.id==server and isinstance(p,ast.Call) and p.func is n and len(p.args)==2 and not p.keywords and isinstance(p.args[1],ast.Name) and p.args[1].id==handler.name:continue
            if n.id==handler.name and isinstance(p,ast.Call) and len(p.args)==2 and p.args[1] is n and isinstance(p.func,ast.Name) and p.func.id==server:continue
            fail(n,'HTTP class object escapes static constructor binding')
    handler_nodes=set(ast.walk(handler))
    class Rewrite(ast.NodeTransformer):
        def visit_Call(self,n):
            n=self.generic_visit(n)
            if isinstance(n.func,ast.Name) and n.func.id==server:
                n.func.id='_Py3HTTPServer';n.args=n.args[:1]
            if n in handler_nodes and isinstance(n.func,ast.Attribute) and n.func.attr in ('get','get_all','items') and isinstance(n.func.value,ast.Attribute) and n.func.value.attr=='headers' and isinstance(n.func.value.value,ast.Name) and n.func.value.value.id=='self':
                n.func.attr='_native_'+n.func.attr
            return n
    tree=Rewrite().visit(tree)
    helpers=ast.parse(BASE).body
    # Materialize only the reviewed base methods. User dispatch stays in its
    # own class and the existing object emitter handles self/method identity.
    base_cls=helpers.pop();handler.bases=[];handler.body=base_cls.body+handler.body
    generated=ast.parse(SERVER.replace('HANDLER',handler.name)).body
    insert=next(i for i,n in enumerate(tree.body) if n is handler)
    tree.body[insert:insert]=helpers
    tree.body.insert(tree.body.index(handler)+1,generated[0])
    first=tree.body.index(imports[0]);tree.body=[n for n in tree.body if n not in imports]
    tree.body.insert(first,ast.Import(names=[ast.alias(name=WIRE_MODULE,asname=None)]))
    return ast.fix_missing_locations(tree)
