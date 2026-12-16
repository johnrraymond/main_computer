"""Enum singleton semantics; compiler source and native C checked separately."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE='''from enum import Enum
class State(Enum):
    OPEN = "open"
    ALIAS = "open"
    CLOSED = "closed"
class Other(Enum):
    OPEN = "open"
def run():
    t=State
    v=t("open")
    return (v is State.ALIAS, v is State.OPEN, v != Other.OPEN,
            v.name, v.value, isinstance(v, State), isinstance(v, Enum),
            issubclass(State, Enum), issubclass(type(v), Enum), type(v) is State,
            isinstance(t,type), callable(t))
def reject():
    try:
        State("unknown")
    except ValueError:
        return True
    return False
'''

def test_enum_emission_and_cpython():
    scope={};exec(SOURCE,scope)
    assert scope['run']()==(True,True,True,'OPEN','open',True,True,True,True,True,True,True)
    assert scope['reject']()
    out=Compiler(SOURCE,'fixture.py').compile(cases=[('run',[]),('reject',[])])
    for marker in ('enum_declare:fixture.State','enum_member_get:fixture.State:ALIAS','enum_convert','enum_subclass','type_of','type_instance'):
        assert marker in out,marker


def test_enum_boundaries():
    with pytest.raises(TranslationError):Compiler('from enum import Enum\nclass X(Enum):\n    A=[]\n','fixture.py').compile(cases=[])


def test_native_enum_identity_and_gc(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame');name=c('text','OPEN');alias=c('text','ALIAS');closed=c('text','CLOSED');value=c('text','open');other=c('text','closed')
    assert probe('enum_declare:fixture.State',root,name,value,alias,value,closed,other)=='OK:N;'
    assert probe('enum_declare:fixture.Other',root,name,value)=='OK:N;'
    t=op('enum_type_get:fixture.State',root);member=op('enum_member_get:fixture.State:OPEN',root)
    assert member==op('enum_member_get:fixture.State:ALIAS',root)==op('enum_convert',t,value)
    assert probe('attr:name',member)=='OK:S4:OPEN'
    assert op('attr:value',member)==value
    assert probe('eq',member,op('enum_member_get:fixture.Other:OPEN',root))=='OK:B0;'
    assert probe('is',member,value)=='OK:B0;'
    assert probe('type_instance',member,t)=='OK:B1;'
    assert probe('type_instance',value,t)=='OK:B0;'
    assert probe('isinstance:Enum',member)=='OK:B1;'
    assert probe('enum_subclass',t)=='OK:B1;'
    assert probe('isinstance:type',t)=='OK:B1;'
    assert probe('callable',t)=='OK:B1;'
    assert op('type_of',root,member)==t
    assert probe('enum_convert',t,c('text','unknown')).startswith('ERR:ValueError:')
    assert probe('attrset:value',member,other).startswith('ERR:AttributeError:')
    d=op('dict',member,other)
    assert op('index',d,op('enum_member_get:fixture.State:ALIAS',root))==other
    assert c('flag',op('collect_quiescent',root))=='1'
    assert op('enum_member_get:fixture.State:OPEN',root)==member

REFLECTION='''from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Mapping, ClassVar, TypeVar, get_origin, get_args, get_type_hints
from types import UnionType
from collections.abc import Mapping as ABCMapping
T = TypeVar("T")
@dataclass(frozen=True)
class Entry:
    count: int
    label: str | None
    items: tuple[str, ...]
    options: Mapping[str, Any]
    version: ClassVar[int] = 1

def run():
    hints = get_type_hints(Entry)
    label = hints["label"]
    items = hints["items"]
    mapping = hints["options"]
    return (hints["count"] is int, get_origin(label) is UnionType,
            get_args(label)[0] is str, get_args(label)[1] is type(None),
            get_origin(items) is tuple, get_args(items)[0] is str,
            get_origin(mapping) is ABCMapping, get_args(mapping)[1] is Any,
            get_origin(hints["version"]) is ClassVar, get_origin(int) is None,
            len(get_args(int)), T.__name__, label == (None | str),
            isinstance(label,type), repr(label))
'''

def test_annotation_reflection_oracle_and_emission():
    import sys, types
    mod=types.ModuleType('fixture');sys.modules['fixture']=mod
    try:exec(REFLECTION,mod.__dict__);assert mod.run()==(True,True,True,True,True,True,True,True,True,True,0,'T',True,False,'str | None')
    finally:sys.modules.pop('fixture',None)
    out=Compiler(REFLECTION,'fixture.py').compile(cases=[('run',[])])
    for marker in ('annotation_typevar','annotation_union','annotation_generic','annotation_origin','annotation_args','type_is:fixture.Entry','type_ref:types.UnionType'):
        assert marker in out,marker


def test_native_type_annotations(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame');st=op('type_ref:builtins.str',root);nt=op('type_ref:builtins.NoneType',root);ut=op('type_ref:types.UnionType',root)
    union=op('annotation_union',root,st,nt)
    assert op('annotation_origin',root,union)==ut
    args=op('annotation_args',root,union)
    assert op('index',args,c('integer','0'))==st
    assert op('index',args,c('integer','1'))==nt
    assert probe('eq',union,op('annotation_union',root,nt,st))=='OK:B1;'
    assert op('annotation_union',root,st,st)==st
    assert probe('len',op('annotation_args',root,op('annotation_union',root,union,st)))=='OK:I2;'
    assert probe('repr',union)=='OK:S10:str | None'
    assert probe('isinstance:type',union)=='OK:B0;'
    assert op('type_of',root,union)==ut
    ellipsis=op('annotation_ellipsis',root);tuple_type=op('type_ref:builtins.tuple',root)
    alias=op('annotation_generic',root,tuple_type,st,ellipsis)
    assert op('annotation_origin',root,alias)==tuple_type
    assert op('index',op('annotation_args',root,alias),c('integer','1'))==ellipsis
    assert probe('repr',alias)=='OK:S15:tuple[str, ...]'
    assert probe('annotation_origin',root,st)=='OK:N;'
    assert probe('annotation_args',root,st)=='OK:T[]'
    mapping=op('type_ref:typing.Mapping',root);abc=op('type_ref:collections.abc.Mapping',root);any_type=op('type_ref:typing.Any',root)
    generic=op('annotation_generic',root,mapping,st,any_type)
    assert op('annotation_origin',root,generic)==abc
    assert op('index',op('annotation_args',root,generic),c('integer','1'))==any_type
    var=op('annotation_typevar',c('text','T'))
    assert probe('attr:__name__',var)=='OK:S1:T'
    assert probe('is',var,op('annotation_typevar',c('text','T')))=='OK:B0;'
    op('put:generic',root,generic);op('put:union',root,union)
    assert c('flag',op('collect_quiescent',root))=='1'
    assert op('annotation_origin',root,op('get:generic',root))==abc
    assert op('index',op('annotation_args',root,op('get:union',root)),c('integer','0'))==st
