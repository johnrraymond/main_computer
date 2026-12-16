"""Project HTTP stdlib binding through the ordinary class linker.

The shared native wire owns hard resource ceilings and parsing. Source classes
own lifecycle dispatch. Only the explicitly implemented socket/handler surface
is admitted; no Python fallback or substitution of Hub admission methods.
"""
import ast
from .syntax import TranslationError
from .service_http_source import BASE, WIRE_MODULE

# A socket wrapper is created once per accepted connection, before invoking
# process_request. The same object reaches the worker and every handler method.
HANDLER = '''
class _Py3LinkedHandler:
    def __init__(self, request, client_address, server):
        self.request = request
        self.connection = request
        self.client_address = client_address
        self.server = server
        self._wire = request.wire
        self.close_connection = True
        self.protocol_version = "HTTP/1.1"
        self.setup()
        try:
            self.handle()
        finally:
            self.finish()
    def setup(self):
        self.rfile = _Py3HTTPReader(self._wire)
        self.wfile = _Py3HTTPWriter(self._wire)
    def finish(self):
        pass
    def handle(self):
        self.handle_one_request()
        while _py3_http_wire.finish_request(self._wire, self.close_connection):
            self.handle_one_request()
    def handle_one_request(self):
        try:
            self._native_request = _py3_http_wire.request(self._wire)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
            return
        if not self.parse_request():
            self.close_connection = True
            return
        if self.command == "GET":
            self.do_GET()
        elif self.command == "POST":
            self.do_POST()
        else:
            self.send_response(501)
            self.send_header("Content-Length", "0")
            self.end_headers()
            self.close_connection = True
    def parse_request(self):
        request = self._native_request
        self.path = request.path
        self.command = request.method
        self.request_version = request.version
        self.headers = _Py3HTTPHeaders(request.headers)
        self.close_connection = request.close
        if request.expect:
            return self.handle_expect_100()
        return True
    def do_GET(self):
        self.send_response(501)
        self.send_header("Content-Length", "0")
        self.end_headers()
        self.close_connection = True
    def do_POST(self):
        self.send_response(501)
        self.send_header("Content-Length", "0")
        self.end_headers()
        self.close_connection = True
'''
# A source-shaped implementation of the stdlib 4xx/5xx error reply. The
# response table is static data from the compiler-host stdlib, never a runtime
# Python import. The wire enforces its ordinary status/header/body bounds.
def error_reply_method():
    from http import HTTPStatus
    from http.server import DEFAULT_ERROR_MESSAGE
    rows = {int(code): (code.phrase, code.description) for code in HTTPStatus if 400 <= int(code) <= 599}
    # Preserve the exact ASCII HTML template and HTML escaping. Replacement
    # text is not interpreted as a second format template.
    template = DEFAULT_ERROR_MESSAGE.replace('%(code)d','{code}').replace('%(code)s','{code}').replace('%(message)s','{escaped_message}').replace('%(explain)s','{escaped_explain}')
    src = f'''def send_error(self, code, message=None, explain=None):
    if code < 400 or code > 599:
        raise ValueError("HTTP error reply requires 4xx/5xx status")
    shortmsg, longmsg = {rows!r}.get(code, ("???", "???"))
    if message is None:
        message = shortmsg
    if explain is None:
        explain = longmsg
    self.send_response(code, message)
    self.close_connection = True
    self.send_header("Connection", "close")
    escaped_message = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    escaped_explain = explain.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = f{template!r}.encode("utf-8")
    self.send_header("Content-Type", "text/html;charset=utf-8")
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    if self.command != "HEAD":
        self.wfile.write(body)
'''
    return ast.parse(src).body[0]


SERVER = '''
class _Py3HTTPSocket:
    def __init__(self, wire):
        self.wire = wire
    def settimeout(self, value):
        return _py3_http_wire.timeout_set(self.wire, value)
    def setblocking(self, flag):
        if flag:
            return _py3_http_wire.timeout_set(self.wire, None)
        return _py3_http_wire.timeout_set(self.wire, 0)
    def recv(self, size):
        return _py3_http_wire.socket_recv(self.wire, size)
    def sendall(self, data):
        return _py3_http_wire.socket_sendall(self.wire, data)
    def gettimeout(self):
        return _py3_http_wire.timeout_get(self.wire)
    def shutdown(self, how):
        return _py3_http_wire.socket_shutdown(self.wire, how)
    def close(self):
        return _py3_http_wire.socket_close(self.wire)
class _Py3LinkedServer:
    allow_reuse_address = True
    allow_reuse_port = False
    def __init__(self, server_address, RequestHandlerClass):
        self._native_handler_factory = RequestHandlerClass
        self.daemon_threads = True
        self._wire = _py3_http_wire.linked_listen_policy(server_address[0], server_address[1], self._native_accept, self._native_process, 320, 32, 320, 65536, 2097152, 8000, 15000, 20000, self.allow_reuse_address)
        self.server_address = _py3_http_wire.address(self._wire)
    def _native_accept(self, wire, client_address):
        request = _Py3HTTPSocket(wire)
        _py3_http_wire.socket_bind(wire, request)
        self.process_request(request, client_address)
    def _native_process(self, wire, client_address):
        request = _py3_http_wire.socket_object(wire)
        self.process_request_thread(request, client_address)
    def process_request(self, request, client_address):
        _py3_http_wire.spawn(request.wire)
    def process_request_thread(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        finally:
            self.shutdown_request(request)
    def finish_request(self, request, client_address):
        self._native_handler_factory(request, client_address, self)
    def shutdown_request(self, request):
        _py3_http_wire.socket_close(request.wire)
    def close_request(self, request):
        _py3_http_wire.socket_close(request.wire)
    def serve_forever(self, poll_interval=0.5):
        if poll_interval < 0:
            raise ValueError("negative poll interval")
        return _py3_http_wire.linked_serve(self._wire)
    def shutdown(self):
        return _py3_http_wire.shutdown(self._wire)
    def server_close(self):
        return _py3_http_wire.shutdown(self._wire)
'''

# These stdlib methods have no linked call boundary. Fail before emission if a
# subclass overrides them rather than silently dropping its behavior.
UNLINKED_SERVER = {'get_request','verify_request','handle_request','service_actions','handle_error','server_bind','server_activate','fileno','__enter__','__exit__'}
UNLINKED_HANDLER = {'send_error','send_response_only','flush_headers','version_string','date_time_string','log_message','log_request','log_error','address_string'}


def lower_project(tree, path, imports, aliases):
    def fail(n, why):raise TranslationError('HTTP stdlib binding: '+why,n,path)
    generated=[]
    # Helpers are private to their declaring module. Server and handler may
    # reside in different modules and share only the native wire handle.
    if 'BaseHTTPRequestHandler' in aliases:
        helpers=ast.parse(BASE).body
        base=helpers.pop();helpers=[x for x in helpers if x.name!='_Py3HTTPSocket']
        h=ast.parse(HANDLER).body[0]
        h.body.extend(m for m in base.body if isinstance(m,ast.FunctionDef) and m.name!='__init__')
        h.body.append(error_reply_method())
        # Keep the server identity in the ordinary linked class namespace.
        # send_response owns the stdlib Server and Date headers; they are
        # emitted through the same bounded native response-header path.
        from http.server import BaseHTTPRequestHandler
        h.body[0:0]=ast.parse(f"server_version = {BaseHTTPRequestHandler.server_version!r}\nsys_version = {BaseHTTPRequestHandler.sys_version!r}").body
        response=next(m for m in h.body if isinstance(m,ast.FunctionDef) and m.name=='send_response')
        response.body[-1:]=ast.parse("""_py3_http_wire.response(self._wire, code, message)
self.send_header("Server", self.server_version + " " + self.sys_version)
self.send_header("Date", _py3_http_wire.date())
return None""").body
        # Expose get_all for callers outside the handler's self.headers syntax.
        headers=next(x for x in helpers if x.name=='_Py3HTTPHeaders')
        headers.body.extend(ast.parse('def get_all(self, name, failobj=None):\n    return self._native_get_all(name, failobj)').body)
        # Retain an application's explicit logging override. This linked
        # parser admits only canonical single-space request lines; the
        # reconstruction is exact for that wire domain.
        log_overrides=[(cls,m) for cls in tree.body if isinstance(cls,ast.ClassDef) for m in cls.body if isinstance(m,ast.FunctionDef) and m.name=='log_message']
        if log_overrides:
            for cls,m in log_overrides:
                if len(cls.bases)!=1 or not isinstance(cls.bases[0],ast.Name) or cls.bases[0].id!=aliases['BaseHTTPRequestHandler']:
                    fail(m,'logging override must belong to a direct linked handler')
            if any(isinstance(cls,ast.ClassDef) and len(cls.bases)==1 and isinstance(cls.bases[0],ast.Name) and cls.bases[0].id==aliases['BaseHTTPRequestHandler'] and not any(c is cls for c,_ in log_overrides) for cls in tree.body):
                fail(imports[0],'mixed default and custom logging handlers not linked')
            for _,m in log_overrides:m._so_http_log_linked=True
            error=next(m for m in h.body if isinstance(m,ast.FunctionDef) and m.name=='send_error')
            index=next(i for i,st in enumerate(error.body) if isinstance(st,ast.Expr) and isinstance(st.value,ast.Call) and isinstance(st.value.func,ast.Attribute) and st.value.func.attr=='send_response')
            error.body.insert(index,ast.parse('self.log_message("code %d, message %s", code, message)').body[0])
            response=next(m for m in h.body if isinstance(m,ast.FunctionDef) and m.name=='send_response')
            response.body.insert(0,ast.parse("""self.log_message('"%s" %s %s', self.command + " " + self.path + " " + self.request_version, str(code), "-")""").body[0])
        h.name=aliases['BaseHTTPRequestHandler'];h._so_http_kind='handler'
        generated.extend([*helpers,h])
    if 'ThreadingHTTPServer' in aliases:
        sock,server=ast.parse(SERVER).body
        server.name=aliases['ThreadingHTTPServer'];server._so_http_kind='server'
        generated.extend([sock,server])
    # Header dispatch is virtual and checked by receiver identity in the
    # ordinary compiler. Rewrite the reviewed header methods only when the
    # receiver is an explicit self.headers expression, as in the old binding.
    class Rewrite(ast.NodeTransformer):
        def visit_Call(self,n):
            n=self.generic_visit(n)
            if 'BaseHTTPRequestHandler' in aliases and isinstance(n.func,ast.Attribute) and n.func.attr in ('get','get_all','items') and isinstance(n.func.value,ast.Attribute) and n.func.value.attr=='headers' and isinstance(n.func.value.value,ast.Name) and n.func.value.value.id=='self':n.func.attr='_native_'+n.func.attr
            return n
    tree=Rewrite().visit(tree)
    first=tree.body.index(imports[0]);tree.body=[n for n in tree.body if n not in imports]
    tree.body[first:first]=[ast.Import(names=[ast.alias(name=WIRE_MODULE,asname=None)]),*generated]
    return ast.fix_missing_locations(tree)
