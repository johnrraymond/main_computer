"""SID02B: statically linked Python dotted foreign import semantics."""
import ast
import pytest
from tools.python3_to_bend2.service_objects import Compiler, Scope, TranslationError


@pytest.mark.parametrize('imports', [
    'import urllib.request\nimport urllib.error\nimport urllib.parse',
    'import urllib.parse, urllib.error, urllib.request',
    'import urllib.error\nimport urllib.request\nimport urllib.request\nimport urllib.parse',
])
def test_dotted_sibling_imports_emit_existing_url_abi(imports):
    source = imports + '''
def main():
    try:
        with urllib.request.urlopen(urllib.request.Request("https://localhost"), timeout=3) as response:
            return response.read()
    except urllib.error.URLError:
        return urllib.parse.quote("a b").encode("utf-8")
'''
    c = Compiler(source, 'entry.py')
    assert c.module.bindings == {'urllib', 'main'}
    assert c.has_url_domain()
    sc = Scope(c.module, top=True)
    for path, expected in [('urllib.request.Request', ('foreign','urllib.request','Request')),
                           ('urllib.error.URLError', ('foreign','urllib.error','URLError')),
                           ('urllib.parse.quote', ('foreign','urllib.parse','quote'))]:
        assert c.lookup_binding(ast.parse(path, mode='eval').body, sc) == expected
    code = c.compile(entry=True)
    for symbol in ('url_request', 'url_start', 'url_poll', 'url_close', 'url_quote', 'erris:URLError'):
        assert symbol in code


@pytest.mark.parametrize('imports,call', [
    ('import urllib.parse as parser', 'parser.quote("a b")'),
    ('import urllib.parse as urllib', 'urllib.quote("a b")'),
    ('from urllib.parse import quote', 'quote("a b")'),
    ('import urllib.parse', 'urllib.parse.quote("a b")'),
])
def test_alias_and_single_import_forms(imports, call):
    c = Compiler(imports + '\ndef main():\n    return ' + call + '\n', 'entry.py')
    assert 'url_quote' in c.compile(entry=True)


def test_nested_foreign_package_lookup():
    c = Compiler('import websockets.sync.server\nimport websockets.exceptions\ndef main(): return 0\n', 'entry.py')
    sc = Scope(c.module, top=True)
    for path, expected in [('websockets.sync.server.serve', ('foreign','websockets.sync.server','serve')),
                           ('websockets.exceptions.ConnectionClosed', ('foreign','websockets.exceptions','ConnectionClosed'))]:
        assert c.lookup_binding(ast.parse(path, mode='eval').body, sc) == expected
    assert c.has_websocket_domain()


@pytest.mark.parametrize('source,match', [
    ('import urllib.request\nimport urllib.unknown\ndef main(): pass', 'native foreign binding unavailable'),
    ('import urllib.request\ndef main(): return urllib.parse.quote("x")', 'unlinked foreign package member'),
    ('import urllib.request\ndef main(): return urllib.urlopen("x", timeout=3)', 'unlinked foreign package member'),
    ('import urllib.request\nimport urllib.error as urllib\ndef main(): pass', 'duplicate or reserved module binding'),
    ('import urllib.request as urllib\nimport urllib.error\ndef main(): pass', 'duplicate or reserved module binding'),
    ('import urllib.request\nurllib = 1\ndef main(): pass', 'duplicate or reserved module binding'),
    ('import urllib.request\ndef main(): return urllib', 'static callable/import escapes'),
])
def test_dotted_import_does_not_relax_static_boundary(source, match):
    with pytest.raises(TranslationError, match=match):
        Compiler(source, 'entry.py').compile(entry=True)
