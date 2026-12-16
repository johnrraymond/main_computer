"""Closed-schema exception records: source, CPython oracle, native store."""
import sys
import types
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE='''from __future__ import annotations
from dataclasses import dataclass, InitVar, fields, is_dataclass, asdict
@dataclass(frozen=True, slots=True)
class Failure(Exception):
    code: str
    message: str
    extra: InitVar[str] = 'default'
    def __post_init__(self, extra):
        if extra == 'invalid': raise ValueError('invalid')
        for name in ('message',):
            object.__setattr__(self, name, getattr(self,name) + extra)
        Exception.__init__(self, f'{self.code}: {self.message}')
    def __str__(self): return f'{self.code}: {self.message}'
def run(extra):
    f = Failure('E', 'message-', extra)
    d = Failure('E', 'message-')
    return (str(f), f.args, f.extra, Failure.extra, getattr(f,'extra'), is_dataclass(f),
            isinstance(f, Exception), isinstance(f, Failure), type(f).__name__,
            tuple(x.name for x in fields(f)), asdict(d))
def caught():
    try: raise Failure('E','bad-','context')
    except Failure as e: return (str(e), e.message, is_dataclass(e), isinstance(e,Exception))
def cause():
    try: raise ValueError('reason')
    except ValueError as original:
        try: raise Failure('E','bad-','context') from original
        except Exception as e: return (str(e), e.__cause__ is original)
def invalid():
    try: Failure('E','bad-','invalid')
    except ValueError: return True
    return False
'''

def test_exception_record_source_and_cpython(monkeypatch):
    module=types.ModuleType('exception_record_oracle');monkeypatch.setitem(sys.modules,module.__name__,module)
    exec(SOURCE,module.__dict__)
    assert module.run('ok')==('E: message-ok',('E: message-ok',),'default','default','default',True,True,True,'Failure',('code','message'),{'code':'E','message':'message-default'})
    assert module.caught()==('E: bad-context','bad-context',True,True)
    assert module.cause()==('E: bad-context',True) and module.invalid()
    compiler=Compiler(SOURCE,'fixture.py');out=compiler.compile(cases=[('run',['ok']),('caught',[]),('cause',[]),('invalid',[])])
    for op in ('record_exception_slots:fixture.Failure','record_exception_init','record_exception_raise','record_init_set_dynamic','record_fields_instance','exception_base_is:Exception','erris:Failure'):
        assert op in out,op
    assert compiler.module.frozen_records['Failure'][0]==['code','message']
    assert compiler.module.record_initvars['Failure']==['extra']
    assert 'extra' in compiler.module.class_constants['Failure']


def test_exception_record_unsupported_semantics():
    for source in (SOURCE.replace("Exception.__init__(self, f'{self.code}: {self.message}')",'pass'),SOURCE.replace("def __str__(self): return f'{self.code}: {self.message}'","def __str__(self): return 'other'"),SOURCE.replace("for name in ('message',):","if extra == 'early': return\n        for name in ('message',):")):
        with pytest.raises(TranslationError):Compiler(source,'fixture.py').compile(cases=[])


def test_frozen_slots_and_default_initvar(monkeypatch):
    source='''from __future__ import annotations
from dataclasses import dataclass,InitVar,fields
@dataclass(frozen=True,slots=True)
class R:
    x:int
    seed:InitVar[int]=4
    def __post_init__(self,seed):object.__setattr__(self,'x',self.x+seed)
def run(name):
    r=R(2)
    return (r.x, R.seed, getattr(r,name), tuple(f.name for f in fields(r)))
'''
    mod=types.ModuleType('slot_record_oracle');monkeypatch.setitem(sys.modules,mod.__name__,mod);exec(source,mod.__dict__)
    assert mod.run('seed')==(6,4,4,('x',))
    out=Compiler(source,'fixture.py').compile(cases=[('run',['seed'])]);assert 'record_slots:fixture.R' in out and 'record_getattr_dynamic_context' in out


def test_native_exception_record_identity_and_fields(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    def probe(cmd,*args):return c('probe',op(cmd,*args))
    frame=op('frame');code=c('text','code');message=c('text','message');value=c('text','E');msg=c('text','bad');rendered=c('text','E: bad')
    obj=op('record_exception_slots:fixture.Failure',code,value,message,msg)
    assert probe('record_exception_raise',obj).startswith('ERR:TypeError:')
    assert probe('record_exception_init',obj,rendered,code,message)=='OK:N;'
    assert probe('str',obj)=='OK:S6:E: bad'
    assert probe('attr:args',obj)=='OK:T[S6:E: bad]'
    assert probe('type_name',obj)=='OK:S7:Failure'
    assert probe('exception_base_is:Exception',obj)=='OK:B1;'
    assert probe('record_asdict',obj)=='OK:D[S4:codeS1:ES7:messageS3:bad]'
    schema=op('record_fields_instance',frame,obj);assert probe('len',schema)=='OK:I2;'
    err=op('record_exception_raise',obj);assert err.startswith('e')
    assert probe('erris:Failure',err)=='OK:B1;';assert probe('erris:Exception',err)=='OK:B1;'
    assert op('catch',err)==obj and op('catch',err)==obj
    assert probe('attrset:message',obj,msg).startswith('ERR:FrozenInstanceError:')
    assert probe('record_init_set_dynamic',obj,message,msg).startswith('ERR:FrozenInstanceError:')
    assert probe('weakref_new',obj).startswith('ERR:TypeError:')
    original=op('catch',op('error:ValueError',c('text','reason')))
    assert op('catch',op('record_exception_raise',obj,original))==obj
    assert op('attr:__cause__',obj)==original
    assert probe('record_getattr_dynamic_context',frame,obj,code)=='OK:S1:E'
    seed=c('text','seed');default=c('integer','4');op('putg:fixture.__so_class_constant_Failure.seed',frame,default)
    assert op('record_getattr_dynamic_context',frame,obj,seed)==default
    # The carrier must retain the actual record and all hidden exception
    # edges, not merely its displayed message, across native tracing GC.
    carrier=op('record_exception_raise',obj,original)
    op('put:held',frame,carrier)
    assert c('flag',op('collect_quiescent',frame))=='1'
    surviving=op('catch',op('get:held',frame))
    assert surviving==obj
    assert probe('str',surviving)=='OK:S6:E: bad'
    assert probe('attr:args',surviving)=='OK:T[S6:E: bad]'
    assert op('attr:__cause__',surviving)==original


def test_cross_module_exception_record(tmp_path):
    (tmp_path/'records.py').write_text(SOURCE,encoding='utf8')
    entry='''from records import Failure
def run():
    try: raise Failure('E','bad-')
    except Failure as e: return (e.message, isinstance(e,Failure))
'''
    (tmp_path/'entry.py').write_text(entry,encoding='utf8')
    out=Compiler(entry,'entry.py',project_root=tmp_path).compile(cases=[('run',[])])
    assert 'record_exception_slots:records.Failure' in out and 'erris:Failure' in out
