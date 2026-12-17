"""Constructor-linked dataclass replacement: Python oracle, source and native bag."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store
from test_python3_to_bend2_sid02_wrapper_reflection import module

SOURCE='''from __future__ import annotations
from dataclasses import dataclass, field, replace, InitVar
from functools import wraps

@dataclass(frozen=True)
class Record:
    count: int
    items: list = field(default_factory=list)
    def __post_init__(self):
        if self.count == 0:
            raise ValueError('zero')

@dataclass
class Other:
    count: int

@dataclass
class WithInitVar:
    count: int
    seed: InitVar[int]

def install(cls):
    original = cls.__init__
    @wraps(original)
    def checked(self, *args, **kwargs):
        original(self, *args, **kwargs)
        if self.count < 0:
            raise ValueError('negative')
    cls.__init__ = checked

def revise(obj, **changes):
    return replace(obj, **changes)

def run():
    install(Record)
    r = Record(3)
    q = revise(r, count=4)
    other = replace(Other(7), count=8)
    plain = replace(r)
    return (r.count, q.count, q.items is r.items, plain is not r, other.count)

def reject(count):
    install(Record)
    try:
        revise(Record(3), count=count)
    except ValueError:
        return True
    return False

def bad_keyword():
    install(Record)
    try:
        replace(Record(3), unknown=5)
    except TypeError:
        return True
    return False
'''


def test_constructor_linkage_and_oracle(monkeypatch):
    m=module(SOURCE,monkeypatch)
    assert m.run()==(3,4,True,True,8)
    assert m.reject(-1) and m.reject(0) and m.bad_keyword()
    out=Compiler(SOURCE,'fixture.py').compile(cases=[('run',[]),('reject',[-1]),('bad_keyword',[])])
    for marker in ('record_replace_arguments','type_of','SOCallback.callPacked','record_type_allocate','record_type_finish','record_post_init_enter','call_kw_merge','record_initialize:fixture.Record'):
        assert marker in out,marker
    assert '"record_replace"' not in out and '"record_replace_map"' not in out


def test_static_replace_unchanged():
    out=Compiler('from __future__ import annotations\nfrom dataclasses import dataclass, replace\n@dataclass\nclass R:\n    x:int\ndef f(): return replace(R(1),x=2)\n','fixture.py').compile(cases=[('f',[])])
    assert '"record_replace"' in out and 'record_replace_arguments' not in out


def test_native_replacement_argument_bag(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame');original=op('callback:original',root);wrapped=op('callback:wrapped',root)
    a,b,extra=(c('text',k) for k in ('count','items','extra'))
    one,two=(c('integer',k) for k in ('1','2'))
    nil=op('none');missing=op('dataclass_missing',root);items=op('list',one)
    op('record_fields_declare:fixture.R',root,a,missing,nil,c('text','int'),b,missing,nil,c('text','list'))
    op('record_type_declare:2:fixture.R',root,original)
    t=op('record_type_get:fixture.R',root)
    pending=op('record_type_allocate',t)
    assert probe('record_replace_arguments',root,pending,op('dict')).startswith('ERR:TypeError:')
    op('record_initialize:fixture.R',root,pending,a,one,b,items)
    obj=op('record_type_finish',pending,nil)
    # Native records currently reject arbitrary attribute additions.
    op('attrset:__init__',t,wrapped)
    kw=op('dict',a,two)
    bag=op('record_replace_arguments',root,obj,kw)
    assert probe('index',bag,a)=='OK:I2;'
    assert op('index',bag,b)==items
    assert probe('attr:count',obj)=='OK:I1;'
    assert c('probe',kw)=='OK:D[S5:countI2;]'
    assert probe('index',bag,extra).startswith('ERR:KeyError:')
    assert op('attr:__init__',op('type_of',root,obj))==wrapped
    empty=op('record_replace_arguments',root,obj,op('dict'))
    assert probe('index',empty,a)=='OK:I1;'
    unknown=op('record_replace_arguments',root,obj,op('dict',extra,two))
    assert probe('index',unknown,extra)=='OK:I2;'
    assert probe('record_replace_arguments',root,op('dict'),kw).startswith('ERR:TypeError:')
    assert probe('record_replace_arguments',root,obj,op('dict',one,two)).startswith('ERR:TypeError:')
    op('record_fields_declare:fixture.WithInitVar',root,a,missing,nil,c('text','int'))
    op('record_type_declare:17:fixture.WithInitVar',root,original)
    initvar_obj=op('record_type_allocate',op('record_type_get:fixture.WithInitVar',root))
    op('record_initialize:fixture.WithInitVar',root,initvar_obj,a,one)
    assert probe('record_replace_arguments',root,initvar_obj,op('dict')).startswith('ERR:TypeError:replace with InitVar')
    op('put:obj',root,obj);op('put:bag',root,bag)
    assert c('flag',op('collect_quiescent',root))=='1'
    assert op('index',op('get:bag',root),c('text','items'))==op('attr:items',op('get:obj',root))
