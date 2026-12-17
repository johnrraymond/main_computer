"""Regression gates for the ten successive SLH lowering blockers."""
import datetime
import re
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store


def compile_source(source):
    return Compiler(source, 'fixture.py').compile(cases=[])


def test_dynamic_context_manager():
    code=compile_source('''from contextlib import contextmanager
class A:
    @contextmanager
    def db(self):
        yield 1
class B:
    @contextmanager
    def db(self):
        yield 2
def f(x):
    with x.db() as y:
        return y
''')
    assert 'isclass:' in code and 'fixture.A' in code and 'fixture.B' in code


def test_mixed_commit_dispatch():
    code=compile_source('''import sqlite3
import fdb
def f(x):
    return x.commit()
''')
    assert 'sqlite_commit' in code and 'fdb_commit' in code and 'is_fdb_transaction' in code


def test_capture_and_formats():
    code=compile_source('''import re
P=re.compile(r'^/a/([A-Za-z0-9][A-Za-z0-9_.-]{0,63})(/one|/two)?$')
def f(s, n, dt):
    m=P.fullmatch(s)
    return (m.groups(), f'{n:03d}', f'{dt:%y-%m-%d}')
''')
    for token in ('regex_groups','format_decimal_width','datetime_format_ymd'):
        assert token in code


def test_frozen_records_nested_initializer():
    code=compile_source('''from __future__ import annotations
from dataclasses import dataclass
@dataclass(frozen=True)
class Item:
    name: str
items=[Item('a'),Item('b')]
def f(): return items
''')
    assert 'Item' in code


def test_optional_fields_and_thread_targets():
    code=compile_source('''import threading
class A:
    def __init__(self, cb=None):
        self.cb=cb or (lambda x: x+1)
        self.handler=None
        self.listener=None
    def work(self,x):
        if callable(self.handler): self.handler(x)
        if callable(self.listener): threading.Thread(target=self.listener,args=(x,),daemon=True).start()
        return self.cb(x)
''')
    assert 'SOCallback.call1' in code and 'SOCallback.thread1' in code


def test_extrema_and_copy():
    code=compile_source('''def f(items):
    return (min(items,key=lambda x:x[1]),max(items,key=lambda x:x[1]),items.copy())
''')
    assert 'extrema_lt' in code and 'extrema_gt' in code and 'container_copy' in code


def test_native_operations(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    def val(cmd,*args):return c('probe',op(cmd,*args))
    def text(s):return c('text_hex',s.encode().hex())
    def integer(n):return c('integer',str(n))
    pattern=r'^/a/([A-Za-z0-9][A-Za-z0-9_.-]{0,63})(/one|/two)?$'
    compiled=op('regex_compile',text(pattern))
    for s in ('/a/x','/a/abc-1/one','/a/x/two','/a/', '/a/x/three','/a/x\n','/a/x\0','/a/é','/a/'+64*'x','/a/'+65*'x'):
        m=re.fullmatch(pattern,s);r=op('regex_fullmatch_compiled',compiled,text(s))
        assert val('isnone',r)==('OK:B0;' if m else 'OK:B1;'),s
        if m:
            expected=op('tuple',*[text(v) if v is not None else op('none') for v in m.groups()])
            assert val('regex_groups',r)==c('probe',expected)
            assert val('regex_groupdict',r)==c('probe',op('dict'))
    for n in (-12345678901234567890,-123,-1,0,1,123,12345678901234567890):
        for w in (1,3,25):
            assert val('format_decimal_width',integer(n),integer(w))==c('probe',text(f'{n:0{w}d}'))
    for s in ('1969-12-31T23:59:59.9Z','2026-12-31T23:59:59-08:00','2000-01-01T00:00:01+05:30','0001-01-01T00:00:00'):
        assert val('datetime_format_ymd',op('datetime_parse',text(s)))==c('probe',text(datetime.datetime.fromisoformat(s).strftime('%y-%m-%d')))
    a=op('tuple',integer(1),integer(3));b=op('tuple',integer(1),integer(4))
    assert val('extrema_lt',a,b)=='OK:B1;' and val('extrema_gt',b,a)=='OK:B1;'
    assert val('extrema_lt',a,a)=='OK:B0;'
    nested=op('list',integer(1));d=op('dict');op('itemset',d,text('a'),nested);copy=op('container_copy',d)
    assert copy!=d
    op('itemset',d,text('b'),integer(2));assert val('len',copy)=='OK:I1;'
    assert op('index',copy,text('a'))==nested
