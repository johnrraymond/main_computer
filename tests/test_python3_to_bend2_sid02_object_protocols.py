"""Integrated source protocol regressions; native execution is a separate gate."""
import os
from pathlib import Path
import shutil
import subprocess
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from tools.python3_to_bend2.service_objects_gate import oracle
from tools.python3_to_bend2.build import compile_native, unpack_native
from test_python3_to_bend2_service_objects import native_store

CONTEXT='''class Manager:
    def __init__(self, log, mode):
        self.log=log
        self.mode=mode
    def __enter__(self):
        self.log.append('enter')
        if self.mode==1: raise ValueError('enter')
        return 7
    def __exit__(self, typ, exc, tb):
        self.log.append('normal' if typ is None else 'error')
        if self.mode==2: raise RuntimeError('exit')
        return self.mode==3

def run(mode):
    log=[]
    result=0
    try:
        with Manager(log,mode) as x:
            log.append(x)
            if mode>=3: raise ValueError('body')
            result=x
    except ValueError:
        result=-1
    except RuntimeError:
        result=-2
    return (result,log)

def return_flow():
    log=[]
    with Manager(log,0):
        return log

def unpack_failure():
    log=[]
    try:
        with Manager(log,0) as (a,b):
            pass
    except TypeError:
        pass
    return log
'''
CASES=[('run',[i]) for i in range(5)]+[('return_flow',[]),('unpack_failure',[])]

def emit(source,root=None,cases=()):
    if root is not None:(root/'entry.py').write_text(source,encoding='utf8')
    return Compiler(source,'entry.py',project_root=root).compile(cases=cases)


def test_custom_context_flow_oracle_and_emission():
    ns={};exec(CONTEXT,ns)
    assert [ns['run'](i) for i in range(5)]==[(7,['enter',7,'normal']),(-1,['enter']),(-2,['enter',7,'normal']),(0,['enter',7,'error']),(-1,['enter',7,'error'])]
    assert ns['return_flow']()==['enter','normal'] and ns['unpack_failure']()==['enter','error']
    c=Compiler(CONTEXT,'entry.py');code=c.compile(cases=CASES)
    assert c.label(c.module,'Manager.__enter__') in code and c.label(c.module,'Manager.__exit__') in code
    for marker in ('isclass:entry.Manager','Service.truth(exit','SFError{err}','SFReturn{'):
        assert marker in code


def test_custom_context_exception_observation_rejected():
    with pytest.raises(TranslationError,match='exception-type None tests'):
        emit(CONTEXT.replace("self.log.append('normal' if typ is None else 'error')","self.log.append(tb)"))


def test_custom_context_native_differential(tmp_path):
    bend=shutil.which('bend')
    if not bend or os.name!='posix':pytest.skip('POSIX Bend toolchain required')
    source=tmp_path/'entry.py';source.write_text(CONTEXT,encoding='utf8')
    expected=oracle(source,'',CASES,tmp_path,30)
    compiled=compile_native(Compiler(CONTEXT,'entry.py').compile(cases=CASES),bend,False,300)
    binary,_,_=unpack_native(compiled);exe=tmp_path/'program.bin';exe.write_bytes(binary);exe.chmod(0o700)
    proc=subprocess.run([str(exe)],cwd=tmp_path,capture_output=True,text=True,timeout=60)
    assert proc.returncode==0 and not proc.stderr and proc.stdout.splitlines()==expected


GENERATOR='''from contextlib import contextmanager
class C:
    @contextmanager
    def db(self):
        yield 5
class D:
    def db(self): return 7
def main():
    c=C()
    with c.db() as x:
        return x+D().db()
'''

def test_generator_receiver_and_name_collision():
    ns={};exec(GENERATOR,ns);assert ns['main']()==12
    assert 'put:__so_cm_caller' in emit(GENERATOR,cases=[('main',[])])
    with pytest.raises(TranslationError,match='direct with invocation'):
        emit(GENERATOR.replace('with c.db() as x:\n        return x+D().db()','return c.db()'))


CALLBACK='''from __future__ import annotations
from typing import Callable
def add(x): return x+1
class Owner:
    def __init__(self, fn:Callable[[int],int]): self.fn=fn
class Consumer:
    def __init__(self, owner): self.owner=owner
    def run(self): return self.owner.fn(3)
def main(): return Consumer(Owner(add)).run()
'''

def test_nested_callback_receiver():
    ns={};exec(CALLBACK,ns);assert ns['main']()==4
    code=emit(CALLBACK,cases=[('main',[])])
    assert 'SOCallback.call1' in code and 'attr:fn' in code


CLASSES='''VALUE=('a','b')
class Base:
    CAP=VALUE
    @classmethod
    def new(cls): return cls()
class Derived(Base): pass
def reset():
    global VALUE
    VALUE=('c',)
def main():
    reset()
    return (Base.CAP,Derived.CAP,isinstance(Derived.new(),Derived),Base.CAP is Derived.CAP)
'''

def test_class_declaration_and_inherited_factory(tmp_path):
    ns={};exec(CLASSES,ns);assert ns['main']()==(('a','b'),('a','b'),True,True)
    c=Compiler(CLASSES,'entry.py',project_root=tmp_path)
    code=c.compile(cases=[('main',[])])
    assert 'putg:entry.__so_class_constant_Base.CAP' in code
    assert c.label(c.module,'Derived.@classmethod:new') in code
    with pytest.raises(TranslationError,match='class mutation'):
        emit(CLASSES.replace('return (Base.CAP','Derived.CAP=25\n    return (Base.CAP'),tmp_path)


RECORD='''from __future__ import annotations
from dataclasses import dataclass,InitVar,asdict
@dataclass(frozen=True)
class C:
    x:int
    seed:InitVar[int]
    def __post_init__(self, seed):
        object.__setattr__(self,'x',self.x+seed)
def main():
    return asdict(C(2,seed=3))
def expanded():
    return asdict(C(*[2],**{'seed':3}))
'''

def test_initvar_constructor_and_postinit():
    # dataclasses uses sys.modules when annotations are postponed; execute
    # the oracle with the actual module globals, not a detached namespace.
    import types,sys
    name='sid02_protocol_oracle';mod=types.ModuleType(name);sys.modules[name]=mod
    try:
        exec(RECORD,mod.__dict__);assert mod.main()==mod.expanded()=={'x':5}
    finally:sys.modules.pop(name,None)
    c=Compiler(RECORD,'entry.py');code=c.compile(cases=[('main',[]),('expanded',[])])
    assert c.module.frozen_records['C'][0]==['x'] and c.module.record_initvars['C']==['seed']
    assert 'record:entry.C' in code and 'record_init_set:x' in code
    with pytest.raises(TranslationError,match='replace with InitVar'):
        emit(RECORD.replace('dataclass,InitVar,asdict','dataclass,InitVar,asdict,replace')+'\ndef f(): return replace(C(1,2),x=9)\n')


REFLECT='''class C:
    def __init__(self): self.x=1
def main(key):
    c=C()
    if hasattr(c,key): setattr(c,key,3)
    return getattr(c,key,None)
'''

def test_dynamic_ordinary_fields():
    ns={};exec(REFLECT,ns);assert ns['main']('x')==3 and ns['main']('missing') is None
    code=emit(REFLECT,cases=[('main',['x']),('main',['missing'])])
    assert all(op in code for op in ('object_field_has','object_field_set','object_field_get_default'))
    with pytest.raises(TranslationError):emit(REFLECT.replace('def main(key):','    @property\n    def y(self): return 2\ndef main(key):'))


def test_native_dynamic_fields(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    obj=c('object:entry.C');key=c('text','x');missing=c('text','missing');v=c('integer','3');default=c('none')
    assert c('probe',op('object_field_has',obj,key))=='OK:B0;'
    assert c('probe',op('object_field_set',obj,key,v))=='OK:N;'
    assert op('object_field_get',obj,key)==v
    assert op('object_field_get_default',obj,missing,default)==default
    assert c('probe',op('object_field_has',obj,key))=='OK:B1;'
    assert c('probe',op('object_field_set',obj,c('text','__class__'),v)).startswith('ERR:TypeError:')
    root=op('frame');a=op('thread:one',root);b=op('thread:two',root)
    op('thread_begin',a);op('thread_begin',b)
    zero=c('integer','0');fa=op('frame',op('thread_arg',a,zero));fb=op('frame',op('thread_arg',b,zero))
    lock=op('rlock')
    for _ in range(2):assert c('probe',op('task_lock_try',lock,fa))=='OK:B1;'
    assert c('probe',op('task_lock_try',lock,fb))=='OK:B0;'
    assert c('probe',op('task_lock_release',lock,fb)).startswith('ERR:RuntimeError:')
    op('task_lock_release',lock,fa);assert c('probe',op('task_lock_try',lock,fb))=='OK:B0;'
    op('task_lock_release',lock,fa);assert c('probe',op('task_lock_try',lock,fb))=='OK:B1;'
    op('task_lock_release',lock,fb)
    for t in (a,b):op('thread_done',t,op('none'))


def test_actual_wallet_transaction_context(tmp_path):
    import ast,sqlite3,threading
    source=Path(__file__).resolve().parents[1]/'main_computer/slh/organization_wallet.py'
    text=source.read_text(encoding='utf8')
    cls=next(x for x in ast.parse(text).body if isinstance(x,ast.ClassDef) and x.name=='_DBContext')
    definition=ast.get_source_segment(text,cls)
    ns={};exec(definition,ns);manager=ns['_DBContext'];path=tmp_path/'wallet.db';lock=threading.RLock()
    db=sqlite3.connect(path)
    with manager(db,lock) as conn:conn.execute('CREATE TABLE events(value INTEGER)')
    with manager(sqlite3.connect(path),lock) as conn:conn.execute('INSERT INTO events VALUES(1)')
    with pytest.raises(ValueError):
        with manager(sqlite3.connect(path),lock) as conn:
            conn.execute('INSERT INTO events VALUES(2)')
            raise ValueError('rollback')
    with manager(sqlite3.connect(path),lock) as conn:assert conn.execute('SELECT value FROM events').fetchall()==[(1,)]
    code=emit('import sqlite3\nimport threading\n'+definition+'''\ndef run(path):
    lock=threading.RLock()
    with _DBContext(sqlite3.connect(path),lock) as conn:
        conn.execute('CREATE TABLE events(value INTEGER)')
''')
    assert 'isclass:entry._DBContext' in code and 'sqlite_execute' in code


def test_explicit_lock_methods_and_source_collision():
    src='''import threading
class Other:
    def release(self): return 7
def main():
    lock=threading.RLock()
    ok=lock.acquire(blocking=False)
    lock.acquire()
    lock.release()
    lock.release()
    return (ok,Other().release())
'''
    ns={};exec(src,ns);assert ns['main']()==(True,7)
    code=emit(src,cases=[('main',[])])
    assert all(x in code for x in ('task_lock_try','lock_poll','task_lock_release',Compiler(src,'entry.py').label(Compiler(src,'entry.py').module,'Other.release')))
