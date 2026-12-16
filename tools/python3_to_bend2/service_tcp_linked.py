"""Restricted linked socketserver classes over the shared native listener.

Only explicit loopback, daemon-thread TCP servers are supported. HTTP parsing
and WebSocket framing are never used by raw connections.
"""
import ast

from .service_http_linked import SERVER
from .service_http_source import WIRE_MODULE
from .syntax import TranslationError

HANDLER = '''
class _Py3TCPHandler:
    def __init__(self, request, client_address, server):
        self.request = request
        self.client_address = client_address
        self.server = server
        self.setup()
        try:
            self.handle()
        finally:
            self.finish()
    def setup(self):
        pass
    def handle(self):
        pass
    def finish(self):
        pass
'''


def lower(tree, path, *, linked):
    wanted = {'BaseRequestHandler': '_Py3TCPHandler', 'ThreadingTCPServer': '_Py3TCPServer'}
    direct = {}
    modules = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            modules.update(a.asname or a.name for a in node.names if a.name == 'socketserver')
        if isinstance(node, ast.ImportFrom) and not node.level and node.module == 'socketserver':
            for a in node.names:
                if a.name in wanted:
                    direct[a.asname or a.name] = a.name
    uses = set(direct.values())
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in modules and node.attr in wanted:
            uses.add(node.attr)
    if not uses:
        return tree
    def fail(node, why):
        raise TranslationError('TCP stdlib binding: ' + why, node, path)
    if not linked:
        fail(tree, 'requires linked project backend')
    for node in ast.walk(tree):
        name = node.id if isinstance(node, ast.Name) else node.name if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) else node.arg if isinstance(node, ast.arg) else node.asname or node.name if isinstance(node, ast.alias) else ''
        if name.startswith('_Py3TCP'):
            fail(node, 'reserved TCP binding name')
        if name in modules | direct.keys() and (isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)) or isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.arg))):
            fail(node, 'shadowed socketserver binding')
    class Rewrite(ast.NodeTransformer):
        def visit_Attribute(self, node):
            if isinstance(node.value, ast.Name) and node.value.id in modules and node.attr in wanted:
                return ast.copy_location(ast.Name(id=wanted[node.attr], ctx=ast.Load()), node)
            return self.generic_visit(node)
        def visit_Name(self, node):
            if node.id in direct:
                return ast.copy_location(ast.Name(id=wanted[direct[node.id]], ctx=ast.Load()), node)
            return node
    tree = Rewrite().visit(tree)
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and not node.level and node.module == 'socketserver':
            node.names = [a for a in node.names if a.name not in wanted]
    tree.body = [node for node in tree.body if not isinstance(node, ast.ImportFrom) or node.names]
    generated = []
    if 'BaseRequestHandler' in uses:
        handler = ast.parse(HANDLER).body[0]
        handler._so_http_kind = 'tcp_handler'
        generated.append(handler)
    if 'ThreadingTCPServer' in uses:
        sock, server = ast.parse(SERVER).body
        sock.name = '_Py3TCPSocket'
        sock.body.extend(ast.parse('def getpeername(self):\n    return _py3_http_wire.socket_peer(self.wire)\ndef getsockname(self):\n    return _py3_http_wire.socket_local(self.wire)').body)
        server.name = '_Py3TCPServer'
        server._so_http_kind = 'tcp_server'
        server.body[0] = ast.parse('allow_reuse_address = False').body[0]
        server.body.insert(2, ast.parse('daemon_threads = False').body[0])
        for method in server.body:
            if not isinstance(method, ast.FunctionDef):
                continue
            if method.name == '__init__':
                method.body = ast.parse('''if not self.daemon_threads:
    raise ValueError("native TCP server requires daemon_threads=True")
self._native_handler_factory = RequestHandlerClass
self._wire = _py3_http_wire.raw_listen_policy(server_address[0], server_address[1], self._native_accept, self._native_process, 320, 32, 320, 65536, 2097152, 8000, 15000, 20000, self.allow_reuse_address)
self.server_address = _py3_http_wire.address(self._wire)''').body
            elif method.name == '_native_accept':
                method.body[0].value.func.id = '_Py3TCPSocket'
            elif method.name == 'serve_forever':
                method.body = ast.parse('''if poll_interval < 0:
    raise ValueError("negative poll interval")
_py3_http_wire.raw_serve_begin(self._wire)
try:
    return _py3_http_wire.linked_serve(self._wire)
finally:
    _py3_http_wire.raw_serve_done(self._wire)''').body
            elif method.name == 'shutdown':
                method.body = ast.parse('return _py3_http_wire.raw_shutdown(self._wire)').body
            elif method.name == 'server_close':
                method.body = ast.parse('return _py3_http_wire.raw_server_close(self._wire)').body
        generated.extend([sock, server])
    index = 0
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant) and isinstance(tree.body[0].value.value, str):
        index += 1
    while index < len(tree.body) and isinstance(tree.body[index], ast.ImportFrom) and tree.body[index].module == '__future__':
        index += 1
    wire = [] if any(isinstance(n, ast.Import) and any(a.name == WIRE_MODULE for a in n.names) for n in tree.body) else [ast.Import(names=[ast.alias(name=WIRE_MODULE, asname=None)])]
    tree.body[index:index] = wire + generated
    return ast.fix_missing_locations(tree)
