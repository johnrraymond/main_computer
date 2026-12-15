"""SID02I: object lowering, source oracle and existing native object ABI."""
import ast
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store


def emit(source, root=None):
    return Compiler(source,'entry.py',project_root=root).compile(cases=[('main',[])])


def oracle(source):
    ns={};exec(source,ns);return ns['main']()


ERROR='''class StatusError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status

def main():
    try:
        raise StatusError("denied", status=503)
    except StatusError as exc:
        return (str(exc), exc.code, exc.status)
'''


def test_parallel_exception_fields_match_sequential_lowering():
    sequential=ERROR.replace('self.code, self.status = code, status','self.code = code\n        self.status = status')
    message_last=ERROR.replace('super().__init__(code)\n        self.code, self.status = code, status','self.code, self.status = code, status\n        super().__init__(code)')
    assert oracle(ERROR)==oracle(sequential)==oracle(message_last)==('denied','denied',503)
    assert emit(ERROR)==emit(sequential)==emit(message_last)


@pytest.mark.parametrize('assignment', ['self.code, self.status = code, status.upper()', 'self.code, self.status = code, code, status','self.code, other.status = code, status','self.code, self.code = code, status','self.code, *self.status = code, status'])
def test_exception_assignment_refuses_unreviewed_shapes(assignment):
    with pytest.raises(TranslationError,match='exception field|duplicate exception field'):
        emit(ERROR.replace('self.code, self.status = code, status',assignment))


def test_exception_before_base_call_refuses_effects():
    source=ERROR.replace('super().__init__(code)\n        self.code, self.status = code, status','self.code = code.upper()\n        self.status = status\n        super().__init__(code)')
    with pytest.raises(TranslationError,match='before base message'):
        emit(source)


CONSTANTS='''class Base:
    LIMIT = 30 * 60
    TAG = "base"
    def __init__(self):
        pass
class Child(Base):
    LIMIT = 10
    @property
    def label(self):
        return self.TAG

def main():
    b = Base()
    c = Child()
    first = (Base.LIMIT, Child.LIMIT, c.label, getattr(c, "LIMIT", 99))
    c.LIMIT = 25
    return (first, c.LIMIT, b.LIMIT, getattr(c,"LIMIT",99))
'''


def test_class_constants_inheritance_and_instance_override(tmp_path):
    assert oracle(CONSTANTS)==((1800,10,'base',10),25,1800,25)
    code=emit(CONSTANTS,tmp_path)
    for marker in ('putg:entry.__so_class_constant_Base.LIMIT','getg:entry.__so_class_constant_Child.LIMIT','getg:entry.__so_class_constant_Base.TAG','getattr_default','attrset:LIMIT','isclass:entry.Child'):
        assert marker in code,marker


@pytest.mark.parametrize('change', ['LIMIT = []','LIMIT = dict()','LIMIT = 1\n    LIMIT = 2'])
def test_mutable_and_rebound_class_constants_refused(tmp_path,change):
    with pytest.raises(TranslationError,match='class attribute needs'):
        emit(CONSTANTS.replace('LIMIT = 30 * 60',change),tmp_path)


def test_class_mutation_not_silently_lowered(tmp_path):
    with pytest.raises(TranslationError,match='static callable/import escapes'):
        emit(CONSTANTS.replace('c.LIMIT = 25','Child.LIMIT = 25'),tmp_path)


STATIC='''class Base:
    @staticmethod
    def scale(value, /, *, n=3):
        return value * n
class Child(Base):
    pass

def main():
    obj = Child()
    return (Base.scale(2), Child.scale(4, n=2), obj.scale(5))
'''


def test_static_methods_class_and_instance_dispatch(tmp_path):
    assert oracle(STATIC)==(6,8,15)
    compiler=Compiler(STATIC,'entry.py',project_root=tmp_path)
    code=compiler.compile(cases=[('main',[])])
    assert 'scale' in compiler.module.static_methods['Base']
    fn=compiler.module.classes['Base']['scale']
    assert fn.args.posonlyargs[0].arg=='self'
    assert compiler.label(compiler.module,'Base.@staticmethod:scale') in code
    assert compiler.label(compiler.module,'Base.scale') in code


ABC='''from __future__ import annotations
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Literal
Role = Literal["user", "assistant"]
class Provider(ABC):
    @abstractmethod
    def chat(self, messages: Sequence[str]) -> str:
        """Required provider method."""
class Concrete(Provider):
    def chat(self, messages: Sequence[str]) -> str:
        return messages[0]

def main():
    provider = Concrete()
    return (provider.chat(["ok"]), isinstance(["ok"], Sequence))
'''


def test_abstract_methods_and_annotation_only_aliases(tmp_path):
    assert oracle(ABC)==('ok',True)
    c=Compiler(ABC,'entry.py',project_root=tmp_path)
    assert c.module.abstract_methods=={'Provider':{'chat'},'Concrete':set()}
    assert c.module.imports['Role'][0]=='type_only'
    assert 'isinstance:Sequence' in c.compile(cases=[('main',[])])


def test_abstract_instantiation_refused(tmp_path):
    with pytest.raises(TranslationError,match='cannot construct abstract class'):
        emit(ABC.replace('provider = Concrete()','provider = Provider()'),tmp_path)


def test_alias_runtime_escape_refused(tmp_path):
    with pytest.raises(TranslationError,match='static callable/import escapes'):
        emit(ABC.replace('return (provider.chat(["ok"]), isinstance(["ok"], Sequence))','return Role'),tmp_path)


SCHEMAS='''def schema(required=(), fields=None):
    return {"required": list(required), "fields": fields or {}}
DEFAULT = schema()
OTHER = schema(("id",), {"id": "string"})
def default(required=("a", "b")):
    return required

def main():
    return (DEFAULT, OTHER, default() is default())
'''


def test_closed_schema_factory_and_tuple_default():
    assert oracle(SCHEMAS)==({'required':[],'fields':{}},{'required':['id'],'fields':{'id':'string'}},True)
    code=emit(SCHEMAS)
    assert 'record_default' in code and 'putg:entry.__so_tuple_default_' in code and 'getg:entry.__so_tuple_default_' in code
    assert 'putg:entry.DEFAULT' in code and 'putg:entry.OTHER' in code


@pytest.mark.parametrize('source', ['X = f()\ndef f():\n    return 1\ndef main():\n    return X\n','def f():\n    return X\nY = f()\nX = 1\ndef main():\n    return Y\n','def helper():\n    return 1\ndef f():\n    return helper()\nX = f()\ndef main():\n    return X\n'])
def test_unsafe_declaration_order_still_refused(source):
    with pytest.raises(TranslationError,match='initializer calling a source function'):
        emit(source)


def test_value_library_scalar_exports(tmp_path):
    (tmp_path/'units.py').write_text('from __future__ import annotations\nfrom decimal import Decimal\nUNIT = 10**18\ndef amount(x):\n    return int(Decimal(x))\n')
    source='from units import UNIT, amount\nimport units\ndef main():\n    return (UNIT, units.UNIT, amount("2"))\n'
    code=emit(source,tmp_path)
    assert 'putg:units.UNIT' in code and 'getg:units.UNIT' in code and 'putg:entry.UNIT' in code
    assert '1000000000000000000' in code


def test_native_existing_object_fields_and_defaults(native_store):
    c=native_store
    def call(cmd,*args):return c(cmd,','.join(args))
    text=lambda v:c('text',v)
    num=lambda v:c('integer',str(v))
    err=call('source_error:StatusError',text('denied'),text('code'),text('denied'),text('status'),num(503))
    caught=call('catch',err)
    assert call('probe',call('attr:code',caught))=='OK:S6:denied'
    assert call('probe',call('attr:status',caught))=='OK:I503;'
    frame=call('frame');obj=call('object:entry.Child');default=num(10)
    call('putg:entry.__so_class_constant_Child.LIMIT',frame,default)
    assert call('getg:entry.__so_class_constant_Child.LIMIT',frame)==default
    assert call('getattr_default',obj,text('LIMIT'),default)==default
    call('attrset:LIMIT',obj,num(25))
    assert call('probe',call('getattr_default',obj,text('LIMIT'),default))=='OK:I25;'
    tup=call('tuple',text('a'),text('b'))
    assert call('record_default',tup)==tup
    call('putg:entry.__so_tuple_default_test',frame,tup)
    assert call('getg:entry.__so_tuple_default_test',frame)==tup
