"""Declaration metadata and sentinel identity; no inferred defaults."""
import sys
import types
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE='''from __future__ import annotations
from dataclasses import MISSING as absent, dataclass, fields, field, InitVar
from typing import ClassVar as CV
import dataclasses as dc
VERSION=1
DEFAULT=5
def make(): return [3]
@dataclass(frozen=True, slots=True)
class Record:
    version: CV[int] = VERSION
    required:int = field()
    number:int = field(default=DEFAULT)
    nil:object = None
    items:list = field(default_factory=make)
    ephemeral: InitVar[int] = 7
def run():
    global DEFAULT, VERSION
    DEFAULT=9
    VERSION=2
    r=Record(1)
    fs=fields(Record)
    ins=fields(r)
    factory=fs[3].default_factory
    return (absent is dc.MISSING, tuple(f.name for f in fs),
            fs[0].default is absent,fs[0].default_factory is absent,
            fs[1].default,fs[2].default is None,fs[3].default is absent,
            factory is make,factory(),fs[0] is ins[0],r.version,Record.version,
            r.number,r.items,fs[0].init,fs[1].type,fs[1].repr,fs[1].compare,fs[1].hash,fs[1].kw_only)
'''

def test_metadata_oracle_and_emission(monkeypatch):
    module=types.ModuleType('sid02_metadata_oracle');monkeypatch.setitem(sys.modules,module.__name__,module)
    exec(SOURCE,module.__dict__)
    assert module.run()==(True,('required','number','nil','items'),True,True,5,True,True,True,[3],True,1,1,5,[3],True,'int',True,True,None,False)
    compiler=Compiler(SOURCE,'fixture.py');out=compiler.compile(cases=[('run',[])])
    for op in ('dataclass_missing','record_fields_declare:fixture.Record','record_fields_schema:fixture.Record','record_fields_instance','module_callback:','__so_class_constant_Record.version','attr:default_factory'):
        assert op in out,op
    assert compiler.module.frozen_records['Record'][0]==['required','number','nil','items']
    assert compiler.module.record_initvars['Record']==['ephemeral']


def test_imported_sentinel_and_classvar(tmp_path):
    (tmp_path/'consts.py').write_text('from dataclasses import MISSING as absent\nVERSION=3\n',encoding='utf8')
    source='''from __future__ import annotations
from consts import absent, VERSION
import dataclasses
import typing
@dataclasses.dataclass(frozen=True)
class R:
    version: typing.ClassVar[int] = VERSION
    x:int
    y:int=2
def run():
    return (absent is dataclasses.MISSING,R.version,dataclasses.fields(R)[0].default is absent)
'''
    out=Compiler(source,'fixture.py',project_root=tmp_path).compile(cases=[('run',[])])
    assert 'dataclass_missing' in out and 'record_fields_declare:fixture.R' in out


def test_builtin_and_lambda_factory_descriptors(monkeypatch):
    source='''from __future__ import annotations
from dataclasses import dataclass,field,fields,MISSING
@dataclass(frozen=True)
class R:
    x:list=field(default_factory=list)
    y:list=field(default_factory=list)
    z:list=field(default_factory=lambda:[1])
def run():
    r=R()
    f,g,h=fields(r)
    factory=f.default_factory
    other=h.default_factory
    return (f.default is MISSING, f.default_factory is g.default_factory, factory(), other())
'''
    module=types.ModuleType('sid02_factory_oracle');monkeypatch.setitem(sys.modules,module.__name__,module);exec(source,module.__dict__)
    assert module.run()==(True,True,[],[1])
    out=Compiler(source,'fixture.py').compile(cases=[('run',[])])
    assert 'record_fields_declare:fixture.R' in out and 'dataclass_missing' in out and 'module_handle:@record_factory' in out


def test_native_metadata_and_gc(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    def probe(cmd,*args):return c('probe',op(cmd,*args))
    root=op('frame');child=op('frame',root)
    missing=op('dataclass_missing',root)
    assert missing==op('dataclass_missing',child)
    assert probe('type_name',missing)=='OK:S13:_MISSING_TYPE'
    nil=op('none');number=c('integer','5');zero=c('integer','0');one=c('integer','1');two=c('integer','2');three=c('integer','3')
    names=[c('text',n) for n in ('required','nil','factory','unknown')]
    mod=op('module_handle:fixture',root);cb=op('module_callback:factory',mod)
    assert probe('record_fields_declare:fixture.R',root,names[0],missing,missing,c('text','int'),names[1],nil,missing,c('text','object'),names[2],missing,cb,c('text','list'),names[3],missing,nil,c('text','list'))=='OK:N;'
    fs=op('record_fields_schema:fixture.R',root,*names)
    fields=[op('index',fs,i) for i in (zero,one,two,three)]
    assert op('attr:default',fields[0])==missing
    assert op('attr:default_factory',fields[0])==missing
    assert probe('attr:default',fields[1])=='OK:N;'
    assert op('attr:default_factory',fields[2])==cb
    assert probe('attr:default_factory',fields[3]).startswith('ERR:AttributeError:')
    assert probe('attr:init',fields[0])=='OK:B1;'
    assert probe('attr:type',fields[0])=='OK:S3:int'
    assert probe('attr:kw_only',fields[0])=='OK:B0;'
    assert probe('attr:hash',fields[0])=='OK:N;'
    assert probe('attrset:default',fields[0],number).startswith('ERR:AttributeError:')
    op('put:held',root,fs)
    assert c('flag',op('collect_quiescent',root))=='1'
    held=op('get:held',root);first=op('index',held,c('integer','0'))
    assert first==fields[0] and op('attr:default',first)==op('dataclass_missing',root)
    # Querying the class and instance returns the same descriptors.
    k=[c('text',n) for n in ('required','nil','factory','unknown')]
    record=op('record:fixture.R',*[x for name in k for x in (name,c('integer','7'))])
    assert op('index',op('record_fields_instance',root,record),c('integer','0'))==first
    # Failed module initialization removes only that module's field schema.
    other=op('record_fields_schema:fixture.child.R',root,c('text','x'))
    old_other=op('index',other,c('integer','0'))
    assert probe('module_init_failed:fixture',root)=='OK:N;'
    fresh=op('record_fields_schema:fixture.R',root,*k)
    assert op('index',fresh,c('integer','0'))!=first
    assert op('index',op('record_fields_schema:fixture.child.R',root,c('text','x')),c('integer','0'))==old_other
    assert op('dataclass_missing',root)==missing


def test_explicit_missing_is_required(monkeypatch):
    source='''from __future__ import annotations
from dataclasses import dataclass,field,fields,MISSING
@dataclass(frozen=True, slots=True)
class R:
    a:int=field(default=MISSING)
    b:int=field(default_factory=MISSING)
    c:int=MISSING
    d:int=2
def sentinel(value=MISSING): return value is MISSING
def run():
    r=R(1,2,3)
    return (tuple(f.default is MISSING for f in fields(r)),sentinel())
'''
    module=types.ModuleType('sid02_missing_oracle');monkeypatch.setitem(sys.modules,module.__name__,module);exec(source,module.__dict__)
    assert module.run()==((True,True,True,False),True)
    c=Compiler(source,'fixture.py');out=c.compile(cases=[('run',[])])
    assert list(c.module.frozen_records['R'][1])==['d']
    assert 'dataclass_missing' in out


def test_metadata_generated_bend_differential(tmp_path):
    import os, shutil, subprocess
    from tools.python3_to_bend2.service_objects_gate import oracle
    from tools.python3_to_bend2.build import compile_native, unpack_native
    bend=shutil.which('bend')
    if not bend or os.name!='posix':pytest.skip('POSIX Bend toolchain required')
    source=tmp_path/'fixture.py';source.write_text(SOURCE,encoding='utf8')
    cases=[('run',[])]
    expected=oracle(source,'',cases,tmp_path,30)
    compiled=compile_native(Compiler(SOURCE,'fixture.py').compile(cases=cases),bend,False,300)
    binary,_,_=unpack_native(compiled);exe=tmp_path/'program.bin';exe.write_bytes(binary);exe.chmod(0o700)
    proc=subprocess.run([str(exe)],cwd=tmp_path,capture_output=True,text=True,timeout=60)
    assert proc.returncode==0 and not proc.stderr and proc.stdout.splitlines()==expected
