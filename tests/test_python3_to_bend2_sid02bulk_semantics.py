"""Shared declaration, linked HTTP and bounded scalar semantics."""
import email.utils
import re
import time
from http import HTTPStatus
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

SRC=r'''import re
from http import HTTPStatus
def main(x):
    return (re.match(r"^(?:[A-Za-z]:\\|\\\\)",x), x.split(), x.split(None,1), f"{3.14159265:g}")
def status(x=HTTPStatus.NOT_FOUND):
    return int(HTTPStatus(x))
'''

def test_scalar_source():
    code=Compiler(SRC,'entry.py').compile(cases=[])
    for name in ('regex_first_match','split','format_general','status_enum_value'):
        assert name in code,name


def test_linked_inheritance(tmp_path):
    src='''from http.server import BaseHTTPRequestHandler
class Parent(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Demo/1"
    sys_version = ""
class Child(Parent):
    pass
def headers(h):
    return h.get_all("x")
'''
    (tmp_path/'entry.py').write_text(src)
    code=Compiler(src,'entry.py',project_root=tmp_path).compile(cases=[])
    assert 'http_date' in code
    assert 'get_all' in code or 'url_get_all' in code
    bad=src.replace('protocol_version = "HTTP/1.1"','protocol_version = "HTTP/1.0"')
    (tmp_path/'entry.py').write_text(bad)
    with pytest.raises(TranslationError):Compiler(bad,'entry.py',project_root=tmp_path).compile(cases=[])


def test_named_module_probe(tmp_path):
    pkg=tmp_path/'pkg';pkg.mkdir();(pkg/'__init__.py').write_text('from .cfg import N\n')
    src='N=7\ndef main(): return N\n';(pkg/'cfg.py').write_text(src)
    with pytest.raises(TranslationError,match='separate __main__ identity'):Compiler(src,'pkg/cfg.py',project_root=tmp_path)
    compiler=Compiler(src,'pkg/cfg.py',project_root=tmp_path,named_module_probe=True)
    assert compiler.compile(cases=[])
    with pytest.raises((TranslationError,ValueError)):compiler.compile(entry=True)


def test_callable_alias_default():
    src='''from __future__ import annotations
from collections.abc import Callable
Runner=Callable[[int],int]
class C:
    def __init__(self, runner:Runner|None=None):
        self.runner=runner or self.default
    def default(self,x): return x+1
    def run(self,x): return self.runner(x)
def main(): return (C().run(2),C(lambda x:x*2).run(5))
'''
    ns={};exec(src,ns);assert ns['main']()==(3,10)
    code=Compiler(src,'entry.py').compile(cases=[])
    assert 'SOCallback.call1' in code


@pytest.fixture(scope='module')
def store(tmp_path_factory):
    return native_store.__wrapped__(tmp_path_factory.mktemp('sid02semantics'))


def test_native_scalars(store):
    c=store
    def op(n,*args):return c(n,','.join(args))
    def probe(r):return c('probe',r)
    def txt(s):return c('text_hex',s.encode().hex())
    def integer(n):return c('integer',str(n))
    def result(s):return 'OK:S'+str(len(s))+':'+s
    for text in ['  a  b  ','a\u2003b\u00a0c','', ' \n\t ', 'é  λ']:
        for k in [-1,0,1,2]:
            expected=text.split(None,k)
            r=probe(op('split',txt(text),c('none'),integer(k)))
            assert r=='OK:L['+''.join(result(x)[3:] for x in expected)+']',(text,k,r)
    for x in [0,1,-1,1000000,123456789,10**30]:
        assert probe(op('format_general',integer(x)))==result(format(x,'g'))
    table=op('tuple',integer(200),integer(404))
    assert probe(op('status_enum_value',integer(404),table))=='OK:I404;'
    assert probe(op('status_enum_value',integer(299),table)).startswith('ERR:ValueError:')


def test_native_regex_date(store):
    c=store
    def op(n,*args):return c(n,','.join(args))
    def probe(r):return c('probe',r)
    txt=lambda s:c('text',s)
    arms=[r'^[A-Za-z]:\\',r'^\\\\']
    pat=op('list',*(txt(x) for x in arms))
    for text in ['C:\\tmp','\\\\server','not a path']:
        expected=re.match(r'^(?:[A-Za-z]:\\|\\\\)',text)
        r=op('regex_first_match',pat,txt(text))
        if not expected:assert probe(r)=='OK:N;'
        else:
            m=expected.group(0);assert probe(op('regex_group',r,c('integer','0')))=='OK:S'+str(len(m))+':'+m
    r=op('regex_fullmatch',txt(r'abc\.json'),txt('abcXjson'))
    assert probe(r)=='OK:N;'
    r=probe(c('http_date'));assert r.startswith('OK:S29:')
    assert abs(email.utils.parsedate_to_datetime(r.split(':',2)[2]).timestamp()-time.time())<10
