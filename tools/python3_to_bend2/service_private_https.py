"""Reviewed lowering of the Hub's urllib HTTPSConnection dial override.

Keep the original routing policy and exception handling in Bend. Only the
closed stdlib adapter (a connection factory, a TCP address override and a
ProxyHandler({})) is replaced with the equivalent bounded native URL ABI.
Any change to the adapter source requires review; no generic custom opener
or arbitrary default_open callback is accepted by this lowering.
"""
from __future__ import annotations
import ast
import hashlib
from .syntax import TranslationError

PRIVATE_MODULE = '_py3_private_https_wire'
REVIEWED_SHA256 = '010f8c2c06d0dc1d1094a4a0d8b9cf2981b650c3d2629d47ae606d1c62979da0'


def lower(tree, path, source):
    if path.replace('\\', '/').removeprefix('./') != 'main_computer/hub_private_https.py':
        return tree
    if hashlib.sha256(source.encode('utf8')).hexdigest() != REVIEWED_SHA256:
        raise TranslationError('private HTTPS dial adapter source changed; binding review required', source=path)
    body = []
    for n in tree.body:
        if isinstance(n, ast.Import) and n.names[0].name in ('http.client', 'socket'):
            continue
        if isinstance(n, ast.ImportFrom) and n.module == 'urllib.request':
            n.names = [x for x in n.names if x.name in ('Request', 'urlopen')]
        if isinstance(n, ast.ClassDef) and n.name == '_PinnedHTTPSHandler':
            continue
        if isinstance(n, ast.FunctionDef) and n.name == '_private_address':
            # ipaddress.IPv4Address.__str__ is its canonical compressed text.
            last = n.body[-1]
            last.value = ast.copy_location(ast.Attribute(value=ast.Name(id='ip',ctx=ast.Load()), attr='compressed', ctx=ast.Load()), last.value)
        if isinstance(n, ast.FunctionDef) and n.name == 'open_internal_https':
            n.args.kwonlyargs = n.args.kwonlyargs[:1]
            n.args.kw_defaults = n.args.kw_defaults[:1]
            n.body = n.body[:2] + [ast.copy_location(ast.parse('return _py3_private_https_wire.open_route(request, timeout, ip)').body[0],n.body[-1])]
            n._so_private_https = True
        body.append(n)
    # Preserve the compiler's original source hash; this is a lowering only.
    body.insert(2, ast.parse('import '+PRIVATE_MODULE).body[0])
    tree.body = body
    return ast.fix_missing_locations(tree)
