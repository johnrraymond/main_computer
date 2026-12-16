"""Source emission and native-oracle gates for direct single-yield contexts."""
import ast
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

ROOT=Path(__file__).resolve().parents[1]
SOURCE='''from contextlib import contextmanager
import contextlib as ctx
import threading

@ctx.contextmanager
def manager(log, value=7):
    log.append('enter')
    try:
        yield value
        log.append('commit')
    except BaseException:
        log.append('rollback')
        raise
    finally:
        log.append('close')

@contextmanager
def fails(log, phase):
    if phase == 0:
        raise ValueError('entry')
    try:
        yield 1
    finally:
        log.append('cleanup')
        if phase == 1:
            raise ValueError('cleanup')
        if phase == 2:
            raise StopIteration('manager')

class Authority:
    def __init__(self):
        self.lock = threading.RLock()
        self.log = []
    @contextmanager
    def guarded(self):
        with self.lock:
            self.log.append('acquire')
            try:
                yield self.log
            finally:
                self.log.append('release')
    def work(self, mode):
        with self.lock, self.guarded() as log:
            with manager(log) as value:
                log.append(value)
                if mode == 1:
                    raise ValueError('body')
                return value
    def read(self):
        with self.lock:
            return self.log

def normal():
    log=[]
    with manager(log, value=8) as value:
        log.append(value)
    return (value,log)

def loop_flow():
    log=[]
    for i in range(3):
        with manager(log,i) as value:
            log.append(value)
            if i==0:
                continue
            break
    return log

def method(mode):
    a=Authority()
    try:
        value=a.work(mode)
    except ValueError:
        value=-1
    return (value,a.read())

def failing(phase):
    log=[]
    try:
        with fails(log,phase):
            if phase==3:
                raise StopIteration('body')
            return (7,log)
    except ValueError:
        return ('value',log)
    except RuntimeError:
        return ('runtime',log)
    except StopIteration:
        return ('iteration',log)

def assignment_failure():
    log=[]
    try:
        with manager(log, [1]) as (a,b):
            log.append('unexpected')
    except ValueError:
        pass
    return log

def nested():
    log=[]
    with manager(log,1) as a, manager(log,2) as b:
        log.append(a+b)
    return log
'''
CASES=[('normal',[]),('loop_flow',[]),('method',[0]),('method',[1]),
       *[('failing',[i]) for i in range(4)],('assignment_failure',[]),('nested',[])]


def test_structured_context_emission_and_python_oracle(tmp_path):
    path=tmp_path/'entry.py';path.write_text(SOURCE,encoding='utf8')
    c=Compiler(SOURCE,'entry.py');code=c.compile(cases=CASES)
    for op in ('put:__so_cm_caller','put:__so_cm_flow','put:__so_cm_value',
               'get:__so_cm_error','erris:StopIteration','error_from:RuntimeError',
               'lock_poll','task_lock_release','SFContinue{}','SFBreak{}'):
        assert op in code
    assert 'gen_new:' not in code
    assert c.module.functions['manager']._so_contextmanager_yield is not None
    rows=oracle(path,'',CASES,tmp_path,30)
    assert rows==[
        'OK:T[I8;L[S5:enterI8;S6:commitS5:close]]',
        'OK:L[S5:enterI0;S6:commitS5:closeS5:enterI1;S6:commitS5:close]',
        'OK:T[I7;L[S7:acquireS5:enterI7;S6:commitS5:closeS7:release]]',
        'OK:T[I-1;L[S7:acquireS5:enterI7;S8:rollbackS5:closeS7:release]]',
        'OK:T[S5:valueL[]]', 'OK:T[S5:valueL[S7:cleanup]]',
        'OK:T[S7:runtimeL[S7:cleanup]]','OK:T[S9:iterationL[S7:cleanup]]',
        'OK:L[S5:enterS8:rollbackS5:close]',
        'OK:L[S5:enterS5:enterI3;S6:commitS5:closeS6:commitS5:close]',
    ]


def test_native_context_differential_when_toolchain_available(tmp_path):
    bend=shutil.which('bend')
    if not bend or os.name!='posix':pytest.skip('POSIX Bend toolchain required; source emission is not native execution')
    source=tmp_path/'entry.py';source.write_text(SOURCE,encoding='utf8')
    expected=oracle(source,'',CASES,tmp_path,30)
    code=Compiler(SOURCE,'entry.py').compile(cases=CASES)
    result=compile_native(code,bend,False,300)
    binary,_,_=unpack_native(result)
    exe=tmp_path/'program.bin';exe.write_bytes(binary);exe.chmod(0o700)
    proc=subprocess.run([str(exe)],cwd=tmp_path,capture_output=True,text=True,timeout=60)
    assert proc.returncode==0 and not proc.stderr
    assert proc.stdout.splitlines()==expected


@pytest.mark.parametrize('body,reason',[
    ('    pass\n','exactly one'),
    ('    yield 1\n    yield 2\n','exactly one'),
    ('    yield from [1]\n','exactly one'),
    ('    x=yield 1\n','standalone'),
    ('    if True:\n        yield 1\n','unconditional'),
    ('    try:\n        yield 1\n    except ValueError:\n        pass\n','bare raise'),
    ('    yield 1\n    return\n','non-returning'),
])
def test_unsupported_manager_fails_closed(body,reason):
    source='from contextlib import contextmanager\n@contextmanager\ndef cm():\n'+body
    with pytest.raises(TranslationError,match=reason):Compiler(source,'entry.py').compile(cases=[])


def test_direct_calls_outside_with_refused():
    source='from contextlib import contextmanager\n@contextmanager\ndef cm():\n    yield 1\ndef f():\n    return cm()\n'
    with pytest.raises(TranslationError,match='direct with invocation'):Compiler(source,'entry.py').compile(cases=[])


def test_bound_descriptor_escape_refused():
    source='from contextlib import contextmanager\nclass C:\n    @contextmanager\n    def cm(self):\n        yield 1\n    def f(self):\n        return self.cm\n'
    with pytest.raises(TranslationError,match='descriptor escapes'):Compiler(source,'entry.py').compile(cases=[])


def test_imported_manager_uses_declaring_module(tmp_path):
    (tmp_path/'resource.py').write_text('from contextlib import contextmanager\nVALUE=7\n@contextmanager\ndef cm():\n    yield VALUE\n',encoding='utf8')
    source='from resource import cm\nVALUE=99\ndef f():\n    with cm() as x:\n        return x\n'
    c=Compiler(source,'entry.py',project_root=tmp_path);code=c.compile(cases=[('f',[])])
    assert 'getg:resource.VALUE' in code and 'put:__so_cm_caller' in code


def test_native_frame_preserves_error_handle_and_task_identity(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    root=c('frame');caller=op('frame',root);manager=op('frame',op('module',caller))
    assert op('module',manager)==op('module',caller)==root
    err=op('error:StopIteration',c('text','body'))
    op('put:__so_cm_error',manager,err)
    assert op('get:__so_cm_error',manager)==err
    assert op('probe',err)=='ERR:StopIteration:body'
    assert op('probe',op('error_from:RuntimeError',c('text','generator raised StopIteration'),op('catch',err)))=='ERR:RuntimeError:generator raised StopIteration'


def test_real_slh_authority_sqlite_context_oracle(tmp_path):
    # This is the unchanged application's CPython behavior, not a compiled
    # SQLite binding. Exercise rollback, close and lock reuse directly.
    import sqlite3
    from main_computer.slh.authority import SLHAuthority
    authority=SLHAuthority(tmp_path/'state')
    with authority._lock, authority._db() as conn:
        conn.execute('CREATE TABLE sid02e_probe(value INTEGER)')
        conn.execute('INSERT INTO sid02e_probe VALUES(1)')
    with pytest.raises(sqlite3.ProgrammingError):conn.execute('SELECT 1')
    with pytest.raises(ValueError):
        with authority._lock, authority._db() as conn:
            conn.execute('INSERT INTO sid02e_probe VALUES(2)')
            raise ValueError('rollback')
    with pytest.raises(sqlite3.ProgrammingError):conn.execute('SELECT 1')
    with authority._lock, authority._db() as conn:
        assert [r['value'] for r in conn.execute('SELECT value FROM sid02e_probe')]==[1]
