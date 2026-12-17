"""Differential tests for bounded dynamic named-segment expressions."""
import ast
import json
import re
from pathlib import Path

import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = r'''import re
def f(pattern, path):
    expression = '^' + re.sub(r'\{([a-z]+)\}', r'(?P<\1>[^/]+)', pattern) + '$'
    match = re.match(expression, path)
    return match.groupdict() if match else None
'''


def test_lowering():
    code = Compiler(SOURCE, 'fixture.py').compile(cases=[])
    for op in ('regex_named_segments_sub','regex_named_segments_match','regex_groupdict'):
        assert op in code
    for body in (r"return re.sub('a+', r'\1', x)", "return re.match(x, x, flags=1)", "return re.search(x, x)"):
        with pytest.raises(TranslationError):
            Compiler('import re\ndef f(x):\n    '+body, 'fixture.py').compile(cases=[])


def test_native_named_segments(native_store):
    c = native_store
    def op(name, *refs): return c(name, ','.join(refs))
    def value(s): return c('text_hex', s.encode().hex())
    def probe(ref): return c('probe',ref)
    def json_value(x): return op('jsonloads', c('text',json.dumps(x,ensure_ascii=True)))
    def expression(template): return '^'+re.sub(r'\{([a-z]+)\}',r'(?P<\1>[^/]+)',template)+'$'
    for template in ('','{a}', '{{name}}', '{A}{n2}{x}', '/é/{id}\0/{other}', '/x/{first}/{second}'):
        assert probe(op('regex_named_segments_sub',value(template))) == probe(value(expression(template)[1:-1]))
    templates = ['/', '/a', '/a/', '/a//b', '/a/{name}', '/a/{name}/b', '/{first}/{second}', '/a/{first}/{second}/b']
    # Every production endpoint template is tested against both its positive
    # fixture and nonmatching variants; no dependency on live services.
    root = Path(__file__).resolve().parents[1]
    api = root/'main_computer/slh/api.py'
    if api.is_file():
        for node in ast.walk(ast.parse(api.read_text(encoding='utf-8'))):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='Endpoint' and len(node.args)>=2 and isinstance(node.args[1],ast.Constant):
                templates.append(node.args[1].value)
    for template in dict.fromkeys(templates):
        pat = expression(template)
        path = re.sub(r'\{([a-z]+)\}', 'example', template)
        cases = [path, path+'\n', path+'\n\n', path+'/', path+'/extra', path+'x', 'x'+path, '', path[:-1]]
        if '{' in template:
            cases.extend(re.sub(r'\{([a-z]+)\}', lambda _: s, template) for s in ('','雪é','a/b','a\0b','\n','a\n','a b'))
        for sample in cases:
            expected = re.match(pat,sample)
            ref = op('regex_named_segments_match',value(pat),value(sample))
            assert probe(op('isnone',ref)) == ('OK:B0;' if expected else 'OK:B1;'),(template,sample)
            if expected:
                assert probe(op('truth',ref)) == 'OK:B1;'
                assert probe(op('regex_groupdict',ref)) == probe(json_value(expected.groupdict())),(template,sample)
                for index in range(len(expected.groups())+1):
                    assert probe(op('regex_group',ref,c('integer',str(index)))) == probe(value(expected.group(index)))
                for name, val in expected.groupdict().items():
                    assert probe(op('regex_group',ref,value(name))) == probe(value(val))
                assert probe(op('regex_group',ref,value('missing'))).startswith('ERR:IndexError:')
    for pattern in ('abc','^/a.*$','^/(?P<id>[^/]+)/(?P<id>[^/]+)$','^/(?P<id>[^/]+)x$','^/a\0$','^/a$|^/b$'):
        assert probe(op('regex_named_segments_match',value(pattern),value('/a'))).startswith('ERR:ValueError:')
    assert probe(op('regex_groupdict',c('none'))).startswith('ERR:AttributeError:')
    legacy = op('common_regex_match',value('ab'),value('abcd'))
    assert probe(op('regex_groupdict',legacy)) == probe(json_value({}))
    assert probe(op('regex_group',legacy,c('integer','0'))) == probe(value('ab'))
