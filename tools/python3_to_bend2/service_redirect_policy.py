"""Closed lowering for reviewed redirect-refusing urllib openers.

The URL ABI already disables redirects. Keep policy and exception selection
in generated Bend; never substitute an opener which can follow a redirect.
This first admission is limited to the audited SLH adapter. Arbitrary foreign
inheritance, custom handlers, proxy policies and opener introspection are not
part of this contract.
"""
from __future__ import annotations
import ast
import copy
import hashlib
from .syntax import TranslationError

SLH_PATH = 'main_computer/slh/coolify.py'
SLH_SHA256 = '713dbbff7ac7192205d8eaff4cb928e2d13deacad54f232807f40d1d61fbbc39'
METHOD = '_py3_redirect_refusing_open'


def refusing_method(refusal):
    """Lower one reviewed unconditional raising callback to a URL method.

    urllib calls redirect_request for these five statuses only, with Location
    (or legacy URI) and an allowed target scheme. Other errors retain their
    HTTPError identity. The native URL ABI never follows even a disallowed URL.
    """
    method = ast.parse(f'''def {METHOD}(self, request, *, timeout):
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        if error.code in (301, 302, 303, 307, 308):
            location = error.headers.get("Location")
            if location is None:
                location = error.headers.get("URI")
            if location is not None:
                if urlsplit(location).scheme in ("", "http", "https", "ftp"):
                    pass
        raise
''').body[0]
    # Preserve the source's exception class and exact message, rather than
    # synthesizing a generic HTTPError or inspecting remote error bodies.
    if not (isinstance(refusal, ast.Raise) and refusal.cause is None
            and isinstance(refusal.exc, ast.Call) and isinstance(refusal.exc.func, ast.Name)
            and len(refusal.exc.args) == 1 and not refusal.exc.keywords
            and isinstance(refusal.exc.args[0], ast.Constant)
            and type(refusal.exc.args[0].value) is str):
        raise ValueError("redirect policy requires a reviewed unconditional exception")
    class InsertRefusal(ast.NodeTransformer):
        def visit_Pass(self, node):
            return ast.copy_location(copy.deepcopy(refusal), node)
    return InsertRefusal().visit(method)


def lower(tree, path, source):
    if path.replace('\\', '/').removeprefix('./') != SLH_PATH:
        return tree
    if hashlib.sha256(source.encode('utf-8')).hexdigest() != SLH_SHA256:
        raise TranslationError('redirect-refusing opener source changed; binding review required', source=path)
    handler = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == '_NoRedirect')
    client = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CoolifyHTTP')
    callback = handler.body[0]
    handler.bases = []
    handler.body.append(ast.copy_location(refusing_method(callback.body[0]), callback))
    init = next(n for n in client.body if isinstance(n, ast.FunctionDef) and n.name == '__init__')
    assignment = next(n for n in init.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == 'self.opener')
    # The reviewed opener has exactly one unconditional refusal handler and
    # no custom proxy, cookie, auth, TLS or other opener configuration.
    assignment.value = assignment.value.args[0]
    request = next(n for n in client.body if isinstance(n, ast.FunctionDef) and n.name == 'request')
    context = next(n.items[0].context_expr for n in ast.walk(request) if isinstance(n, ast.With))
    context.func.attr = METHOD
    context._so_redirect_response = True
    return ast.fix_missing_locations(tree)
