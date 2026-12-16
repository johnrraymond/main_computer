"""Source wrapper, reflected record constructor and native read-only primitives.

Source-emission probes are distinct from native primitive execution.
"""
import sys
import types
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

WRAPPER='''from __future__ import annotations
from functools import wraps as retain

def original(value, *, offset=2):
    """original doc"""
    return value+offset

def decorate(fn):
    @retain(fn)
    def validated(*args, **kwargs):
        result=fn(*args, **kwargs)
        if result < 0:
            raise ValueError("negative result")
        return result+10
    return validated

def run():
    wrapped=decorate(original)
    underlying=wrapped.__wrapped__
    return (wrapped(3,offset=4),underlying(3),underlying is original,
            wrapped.__name__,wrapped.__qualname__,wrapped.__doc__,wrapped.__module__)

def reject():
    wrapped=decorate(original)
    try:
        wrapped(-5)
    except ValueError:
        return True
    return False
'''
REFLECTION='''from __future__ import annotations
from dataclasses import dataclass, fields, is_dataclass
from types import MappingProxyType
from collections.abc import Mapping

@dataclass(frozen=True, slots=True)
class Record:
    count:int

def run():
    r=Record(3)
    t=type(r)
    d={"a": 1}
    p=MappingProxyType(d)
    d["b"]=2
    try:
        p["a"]=4
    except TypeError:
        rejected=True
    else:
        rejected=False
    return (t is type(r),type(r) is Record,is_dataclass(t),fields(t)[0].name,
            t.__name__,type(1.0) is float,isinstance(True,type(1)),
            isinstance(p,Mapping),not isinstance(p,dict),p["b"],p.get("z",7),
            len(p),tuple(p.keys()),dict(p)==d,rejected,d["a"])
'''

def module(source,monkeypatch):
    mod=types.ModuleType('fixture');monkeypatch.setitem(sys.modules,mod.__name__,mod)
    exec(source,mod.__dict__);return mod


def test_wrapper_oracle_and_emission(monkeypatch):
    mod=module(WRAPPER,monkeypatch)
    assert mod.run()==(17,5,True,'original','original','original doc','fixture')
    assert mod.reject()
    out=Compiler(WRAPPER,'fixture.py').compile(cases=[('run',[]),('reject',[])])
    for marker in ('callback_wraps','callback_metadata','SOCallback.callPacked','attr:__wrapped__','attr:__qualname__','error:ValueError'):
        assert marker in out,marker


def test_type_and_proxy_oracle_and_emission(monkeypatch):
    mod=module(REFLECTION,monkeypatch)
    assert mod.run()==(True,True,True,'count','Record',True,True,True,True,2,7,2,('a','b'),True,True,1)
    out=Compiler(REFLECTION,'fixture.py').compile(cases=[('run',[])])
    for marker in ('type_of','type_ref:fixture.Record','type_instance','is_dataclass_reflected','record_fields_instance','mappingproxy_new','itemset'):
        assert marker in out,marker


def test_wrapper_and_class_replacement_boundaries():
    with pytest.raises(TranslationError):
        Compiler(WRAPPER.replace('@retain(fn)','@retain(fn, assigned=())'),'fixture.py').compile(cases=[('run',[])])
    with pytest.raises(TranslationError):
        Compiler('class Record:\n    pass\ndef replacement(self): pass\ndef run():\n    Record.__init__=replacement\n','fixture.py').compile(cases=[('run',[])])


def test_native_wrapper_type_proxy_and_gc(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame');frame=op('frame',root)
    orig=op('callback:original',frame);wrapped=op('callback:wrapper',frame)
    assert op('callback_metadata',orig,c('text','original'),c('text','outer.<locals>.original'),c('text','fixture'),c('text','original doc'))==orig
    assert op('callback_wraps',wrapped,orig)==wrapped
    assert op('callback_frame',wrapped)==frame
    assert c('flag',op('callback_is:wrapper',wrapped))=='1'
    assert c('flag',op('callback_is:original',wrapped))=='0'
    assert op('attr:__wrapped__',wrapped)==orig
    assert probe('attr:__qualname__',wrapped)=='OK:S23:outer.<locals>.original'
    assert probe('callback_wraps',wrapped,c('integer','1')).startswith('ERR:TypeError:')
    k=c('text','count');one=c('integer','1');two=c('integer','2')
    absent=op('dataclass_missing',root)
    op('record_fields_declare:fixture.Record',root,k,absent,absent,c('text','int'))
    r=op('record_slots:fixture.Record',k,one)
    t=op('type_of',root,r)
    assert t==op('type_ref:fixture.Record',frame)
    assert probe('attr:__name__',t)=='OK:S6:Record'
    assert probe('is_dataclass_reflected',root,t)=='OK:B1;'
    fields=op('record_fields_instance',root,t)
    assert op('index',fields,c('integer','0'))==op('index',op('record_fields_instance',root,r),c('integer','0'))
    assert probe('type_instance',op('true'),op('type_of',root,one))=='OK:B1;'
    assert probe('type_instance',one,t)=='OK:B0;'
    d=op('dict',k,one);p=op('mappingproxy_new',d)
    assert probe('isinstance:Mapping',p)=='OK:B1;' and probe('isinstance:dict',p)=='OK:B0;'
    op('itemset',d,k,two)
    assert probe('index',p,k)=='OK:I2;'
    assert probe('itemset',p,k,one).startswith('ERR:TypeError:')
    assert probe('itemdel',p,k).startswith('ERR:TypeError:')
    assert probe('dict_pop',p,k).startswith('ERR:AttributeError:')
    assert probe('dictcopy',p)=='OK:D[S5:countI2;]'
    assert probe('eq',d,p)=='OK:B1;'
    assert probe('in',k,p)=='OK:B1;'
    op('put:wrapped',root,wrapped);op('put:proxy',root,p)
    assert c('flag',op('collect_quiescent',root))=='1'
    assert op('attr:__wrapped__',op('get:wrapped',root))==orig
    assert probe('index',op('get:proxy',root),c('text','count'))=='OK:I2;'
    assert op('type_ref:fixture.Record',root)==t

CONSTRUCTOR='''from __future__ import annotations
from dataclasses import dataclass
from functools import wraps
@dataclass(frozen=True,slots=True)
class Record:
    count:int
    offset:int=2

def install(cls):
    original_init=cls.__init__
    @wraps(original_init)
    def checked(self,*args,**kwargs):
        original_init(self,*args,**kwargs)
        if self.count<0:
            raise ValueError("negative")
    cls.__init__=checked

def run():
    install(Record)
    r=Record(3)
    cls=type(r)
    q=cls(count=4)
    try:
        Record(-1)
    except ValueError:
        rejected=True
    else:
        rejected=False
    return (r.count,q.count,q.offset,rejected,cls is type(q))
'''

def test_constructor_wrapper_oracle_and_emission(monkeypatch):
    assert module(CONSTRUCTOR,monkeypatch).run()==(3,4,2,True,True)
    out=Compiler(CONSTRUCTOR,'fixture.py').compile(cases=[('run',[])])
    for marker in ('record_type_declare:5:fixture.Record','record_type_get:fixture.Record','record_type_allocate','record_initialize:fixture.Record','record_type_finish','callback_wraps','attrset:__init__','SOCallback.callPacked'):
        assert marker in out,marker

def test_native_record_constructor_descriptor(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame');original=op('callback:original',root);wrapper=op('callback:wrapper',root)
    k=c('text','count');value=c('integer','7');missing=op('dataclass_missing',root)
    op('record_fields_declare:fixture.Record',root,k,missing,missing,c('text','int'))
    assert probe('record_type_get:fixture.Record',root).startswith('ERR:NameError:')
    assert probe('record_type_declare:5:fixture.Record',root,original)=='OK:N;'
    t=op('record_type_get:fixture.Record',root)
    assert probe('record_type_callable',t)=='OK:B1;'
    assert op('attr:__init__',t)==original
    assert probe('attrset:__init__',t,wrapper)=='OK:N;'
    assert op('attr:__init__',t)==wrapper
    assert probe('attrset:__init__',t,value).startswith('ERR:AttributeError:')
    obj=op('record_type_allocate',t);none=op('none')
    assert probe('record_type_finish',obj,none).startswith('ERR:TypeError:')
    assert probe('record_initialize:fixture.Record',root,obj,k,value)=='OK:N;'
    assert op('record_type_finish',obj,none)==obj
    assert probe('record_type_finish',obj,value).startswith('ERR:TypeError:')
    assert op('type_of',root,obj)==t
    assert probe('attr:count',obj)=='OK:I7;'
    assert probe('attrset:count',obj,value).startswith('ERR:FrozenInstanceError:')
    assert probe('record_initialize:fixture.Record',root,obj,k,value).startswith('ERR:TypeError:')
    op('put:record',root,obj)
    assert c('flag',op('collect_quiescent',root))=='1'
    assert op('attr:__init__',op('record_type_get:fixture.Record',root))==wrapper
    assert probe('attr:count',op('get:record',root))=='OK:I7;'
