"""Mother model protocol fixtures: CPython oracles, lowering, native store."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store
from test_python3_to_bend2_sid02_wrapper_reflection import module, CONSTRUCTOR

MAPPING='''from __future__ import annotations
from typing import Mapping
from types import MappingProxyType
from dataclasses import dataclass
class View(Mapping[str,int]):
    __slots__=('data',)
    def __init__(self):
        self.data=MappingProxyType({'a':2})
    def __getitem__(self,key):
        return self.data[key]
    def __len__(self):
        return len(self.data)
    def __iter__(self):
        return iter(self.data)
    def __repr__(self):
        return f"View({dict(self.data)!r})"
    def __hash__(self):
        return hash(tuple(sorted(self.data.items())))
@dataclass(frozen=True)
class Record:
    view: Mapping[str,int]=View()
def run():
    a=Record()
    b=Record()
    return repr(a.view),hash(a.view)==hash(b.view),a.view is b.view
'''
DICT='''from __future__ import annotations
class Ordered(dict[str,int]):
    __slots__=('order',)
    def __init__(self,values):
        base={'tag':1}
        base.update((k,v) for k,v in values.items() if k!='tag')
        super().__init__(base)
        self.order=('tag',*tuple(values))
    def __iter__(self):
        return iter(self.order)
    def __len__(self):
        return len(self.order)
def run():
    o=Ordered({'tag':7,'a':2})
    return list(o),list(o.keys()),len(o),o['tag'],isinstance(o,dict)
'''
INSTALL=CONSTRUCTOR.replace('def run():\n    install(Record)','registry={"Record":Record}\nfor cls in registry.values():\n    install(cls)\ndef run():')
POST='''from __future__ import annotations
from dataclasses import dataclass
def adjust(instance,n):
    object.__setattr__(instance,'x',n)
@dataclass(frozen=True,slots=True)
class Record:
    x:int
    def __post_init__(self):
        adjust(self,self.x+1)
def run():
    return Record(3).x
'''
@pytest.mark.parametrize('source,expected,markers',[
    (MAPPING,("View({'a': 2})",True,True),('object_mapping:1:','protocol_hash_result','protocol_repr_result','record_default')),
    (DICT,(['tag','tag','a'],['tag','a'],3,1,True),('object_mapping:2:','dict_base_init','dict_update')),
    (INSTALL,(3,4,2,True,True),('callback_wraps','attrset:__init__','record_type_allocate')),
    (POST,4,('record_post_init_enter','record_post_init_set','record_post_init_leave')),
])
def test_model_oracle_and_emission(source,expected,markers,monkeypatch):
    assert module(source,monkeypatch).run()==expected
    out=Compiler(source,'fixture.py').compile(cases=[('run',[])])
    for marker in markers:assert marker in out,marker

def test_native_model_protocols(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame');a=c('text','a');tag=c('text','tag');one=c('integer','1');two=c('integer','2')
    d=op('dict',tag,one,a,two)
    v=op('object_mapping:1:fixture.View:data')
    op('attrset:data',v,op('mappingproxy_new',d))
    assert op('record_default',v)==v
    assert probe('hash',one)=='OK:I1;'
    assert probe('protocol_hash_result',c('integer','-1'))=='OK:I-2;'
    assert probe('protocol_hash_result',a).startswith('ERR:TypeError:')
    assert probe('protocol_repr_result',one).startswith('ERR:TypeError:')
    assert probe('repr',d)=="OK:S18:{'tag': 1, 'a': 2}"
    o=op('object_mapping:2:fixture.Ordered:order')
    assert probe('dict_base_init',o,d)=='OK:N;'
    order=op('tuple',tag,tag,a)
    op('attrset:order',o,order)
    assert op('tuple_from',o)!=order
    assert probe('len',o)=='OK:I3;'
    assert probe('list_from',o)=='OK:L[S3:tagS3:tagS1:a]'
    assert probe('index',o,tag)=='OK:I1;'
    assert probe('isinstance:dict',o)=='OK:B1;'
    assert probe('eq',o,d)=='OK:B1;'
    assert probe('itemset',o,a,one)=='OK:N;'
    assert probe('index',o,a)=='OK:I1;'
    assert probe('index',d,a)=='OK:I2;'
    r=op('record_slots:fixture.Record',a,one)
    assert probe('record_post_init_set',root,r,a,two).startswith('ERR:')
    assert probe('record_post_init_enter',root,r)=='OK:N;'
    assert probe('record_post_init_set',root,r,a,two)=='OK:N;'
    assert probe('record_post_init_leave',root,r)=='OK:N;'
    assert probe('attr:a',r)=='OK:I2;'
    assert probe('record_post_init_set',root,r,a,one).startswith('ERR:')
    cause=op('catch',op('error:ValueError',a))
    raised=op('error_from:TypeError',tag,cause)
    assert op('attr:__cause__',op('catch',raised))==cause
    assert probe('error_from:TypeError',tag,one).startswith('ERR:TypeError:')
    op('put:o',root,o);op('put:v',root,v);op('put:cause_error',root,raised)
    assert c('flag',op('collect_quiescent',root))=='1'
    assert probe('index',op('get:o',root),c('text','a'))=='OK:I1;'
    assert probe('str',op('attr:__cause__',op('catch',op('get:cause_error',root))))=='OK:S1:a'

def test_indexed_exception_cause_emission():
    source='''def run():
    failures=[]
    try:
        raise ValueError("original")
    except ValueError as exc:
        failures.append(exc)
    try:
        raise TypeError("wrapped") from failures[-1]
    except TypeError as exc:
        return exc.__cause__ is failures[-1]
'''
    ns={};exec(source,ns);assert ns['run']()
    assert 'error_from:TypeError' in Compiler(source,'fixture.py').compile(cases=[('run',[])])
