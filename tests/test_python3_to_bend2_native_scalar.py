"""Actual compiled C primitives and source/asset integrity tests.
Bend compilation is deliberately separate: host tests are not a kernel verdict.
"""
import argparse
import base64
import ctypes
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import time
from unittest.mock import patch
import pytest

from tools.python3_to_bend2 import translate, translate_project, TranslationError
from tools.python3_to_bend2 import native_scalar as scalar
from tools.python3_to_bend2.build import build, compile_native
from tools.python3_to_bend2.native_execution import Preflight

ROOT=Path(__file__).resolve().parents[1]/'tools'/'python3_to_bend2'
SOURCE='''import os
import hashlib
import base64
import secrets
import time
def digest(text:str)->str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
def main()->str:
    text=os.getenv("PY_BEND_TEST","fallback")
    a=time.time_ns()
    b=time.monotonic_ns()
    nonce=secrets.token_urlsafe(32)
    encoded=base64.b64encode(text.encode("ascii")).decode("ascii")
    decoded=base64.b64decode(encoded,validate=True).decode("ascii")
    return digest(decoded)+nonce
'''
ARGPARSE='''import argparse
import os
def main()->int:
    p=argparse.ArgumentParser(add_help=False,allow_abbrev=False)
    p.add_argument("--host",default=os.getenv("PY_BEND_TEST","localhost"))
    p.add_argument("--port",type=int,default=8080)
    args=p.parse_args()
    return args.port
'''

@pytest.fixture(scope='module')
def native_core(tmp_path_factory):
    if os.name!='posix' or not shutil.which('cc'):pytest.skip('Linux C toolchain required')
    p=tmp_path_factory.mktemp('scalar-core');c=p/'runtime.c'
    c.write_text('''#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
int call(unsigned op,const char*a,size_t n,const char*b,size_t m,char**o,size_t*l){return py3_scalar(op,a,n,b,m,o,l);}
void release(void *p){free(p);}
int main(void){
    char *s=NULL;size_t n=0;
    const char *schema="--port\\n--host\\tS\\n--port\\tI\\n";
    if(!py3_scalar(10,schema,strlen(schema),"8080",4,&s,&n))return 2;
    fwrite(s,1,n,stdout);free(s);return 0;
}
''')
    shared=p/'core.so';exe=p/'args'
    for target,flags in [(shared,['-shared','-fPIC']),(exe,[])]:
        result=subprocess.run(['cc','-std=gnu11','-O2','-Wall','-Wextra','-Werror','-I',str(ROOT),*flags,str(c),'-ldl','-o',str(target)],capture_output=True,text=True)
        assert result.returncode==0,result.stderr
    lib=ctypes.CDLL(str(shared));lib.call.argtypes=[ctypes.c_uint,ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(ctypes.c_size_t)];lib.call.restype=ctypes.c_int
    lib.release.argtypes=[ctypes.c_void_p];lib.release.restype=None
    def call(op,a=b'',b=b''):
        ptr=ctypes.c_void_p();n=ctypes.c_size_t()
        ok=lib.call(op,a,len(a),b,len(b),ctypes.byref(ptr),ctypes.byref(n))
        if not ok:
            assert not ptr.value and n.value==0
            return None
        try:return ctypes.string_at(ptr,n.value)
        finally:lib.release(ptr)
    return call,exe

@pytest.mark.parametrize('data',[b'',b'a',b'ab',b'abc',b'hello world',b'\x01\x7f',b'hello '*1000])
def test_actual_native_encoding_and_hash(native_core,data):
    call,_=native_core
    assert call(5,data)==hashlib.sha256(data).hexdigest().encode()
    assert call(6,data)==base64.b64encode(data)
    assert call(7,data)==base64.urlsafe_b64encode(data)
    assert call(8,base64.b64encode(data))==data

def test_native_time_nonce_env(native_core,monkeypatch):
    call,_=native_core
    for op,clock in [(2,time.monotonic_ns),(3,time.time_ns)]:
        before=clock();value=int(call(op));after=clock()
        assert before<=value<=after
    for size in (0,1,2,3,16,32,64,4096):
        token=call(4,str(size).encode());assert re.fullmatch(rb'[A-Za-z0-9_-]*',token)
        assert len(base64.urlsafe_b64decode(token+b'='*((-len(token))%4)))==size
    assert len({call(4,b'32') for _ in range(64)})==64
    monkeypatch.setenv('PY_BEND_SCALAR_TEST','runtime-value');assert call(1,b'PY_BEND_SCALAR_TEST',b'default')==b'runtime-value'
    monkeypatch.delenv('PY_BEND_SCALAR_TEST');assert call(1,b'PY_BEND_SCALAR_TEST',b'default')==b'default'
    monkeypatch.setenv('PY_BEND_SCALAR_TEST','');assert call(1,b'PY_BEND_SCALAR_TEST',b'default')==b''

@pytest.mark.parametrize('op,a,b',[(4,b'-1',b''),(4,b'4097',b''),(4,b'12a',b''),(5,b'\xff',b''),(6,b'\x00',b''),(8,b'!',b''),(8,b'Zg=',b''),(8,b'/w==',b''),(8,b'Zh==',b''),(1,b'x=y',b''),(99,b'',b'')])
def test_actual_native_failure(native_core,op,a,b):
    assert native_core[0](op,a,b) is None

@pytest.mark.parametrize('args',[[],['--port','-12'],['--port=9000'],['--host','somewhere','--port','+12'],['--port','1','--port','2'],['--host=']])
def test_native_arguments_match_python(native_core,args):
    _,exe=native_core
    p=argparse.ArgumentParser(add_help=False,allow_abbrev=False);p.add_argument('--host',default='localhost');p.add_argument('--port',type=int,default=8080)
    expected=p.parse_args(args).port
    r=subprocess.run([str(exe),*args],capture_output=True,text=True)
    assert r.returncode==0 and int(r.stdout)==expected

@pytest.mark.parametrize('args',[['--unknown','1'],['--port','x'],['--port'],['--host','--port','1'],['--por','1'],['--'],['positional']])
def test_native_argument_rejection(native_core,args):
    _,exe=native_core
    r=subprocess.run([str(exe),*args],capture_output=True,text=True)
    assert r.returncode==2 and not r.stdout

def test_scalar_emission_and_composition():
    code=translate(SOURCE,show_return=True)
    assert '<- PyHost.scalar_text(' in code and '<- PyHost.scalar_nonce(' in code and '<- PyHost.scalar_clock(' in code
    assert 'def py3_digest(' in code and '-> IO(PyHeap & PyValue):' in code
    assert 'def ProdInt.parse(' in code and 'import "./native_scalar_effects.c"' in code
    assert 'Process.run(' not in code
    assert set(scalar.assets(code))=={'native_scalar_effects.c','native_scalar_effects.js'}
    assert b'/* PY3_SCALAR_RUNTIME */' not in scalar.assets(code)['native_scalar_effects.c']

def test_argparse_lowering_uses_defaults_and_schema():
    code=translate(ARGPARSE,show_return=True)
    assert '<- PyHost.scalar_arg_int(' in code
    assert '<- PyHost.scalar_text(' in code
    assert 'def PyNative.scalar(' in code
    assert 'Process.run(' not in code

@pytest.mark.parametrize('source',[
    SOURCE.replace('text.encode("utf-8")','text.encode("utf-16")'),
    SOURCE.replace('secrets.token_urlsafe(32)','secrets.token_urlsafe()'),
    SOURCE.replace('base64.b64decode(encoded,validate=True)','base64.b64decode(encoded)'),
    SOURCE.replace('time.time_ns()','time.sleep(1)'),
    SOURCE.replace('def digest(text:str)','def digest(text:str, hashlib:str)'),
    ARGPARSE.replace('allow_abbrev=False','allow_abbrev=True'),
    ARGPARSE.replace('args=p.parse_args()','args=p.parse_args([])'),
    ARGPARSE.replace('return args.port','return args.unknown'),
    ARGPARSE.replace('return args.port','args.port=9\n    return args.port'),
    ARGPARSE.replace('return args.port','return p'),
    ARGPARSE.replace('type=int,default=8080','type=float,default=8080'),
])
def test_refuse_unimplemented_protocols(source):
    with pytest.raises(TranslationError):translate(source)

def test_project_uses_real_module_binding(tmp_path):
    p=tmp_path/'lib.py';p.write_text('import hashlib as h\ndef digest(text:str)->str:\n    return h.sha256(text.encode("ascii")).hexdigest()\n')
    e=tmp_path/'entry.py';e.write_text('from lib import digest\ndef main()->str:\n    return digest("hello")\n')
    assert '<- PyHost.scalar_text(' in translate_project(e,tmp_path)

def test_asset_staging_and_manifest(tmp_path):
    p=tmp_path/'entry.py';p.write_text(SOURCE)
    with patch('tools.python3_to_bend2.build.native.preflight',return_value=Preflight(False,'missing')):
        report=build(p,tmp_path/'report')
    assert report['status']=='NATIVE_UNAVAILABLE'
    for name,h in report['native_runtime_sha256'].items():assert hashlib.sha256((tmp_path/'report'/name).read_bytes()).hexdigest()==h
    code=(tmp_path/'report'/'program.bend').read_text()
    with patch('tools.python3_to_bend2.build.native._wsl') as run:
        compile_native(code,'bend',True,600)
        assert 'tar -xf -' in run.call_args.args[0]
        with tarfile.open(fileobj=io.BytesIO(run.call_args.kwargs['source'])) as tar:
            assert set(tar.getnames())=={'program.bend',*report['native_runtime_sha256']}
            assert tar.extractfile('program.bend').read()==code.encode()
            for name in report['native_runtime_sha256']:assert tar.extractfile(name).read()==(tmp_path/'report'/name).read_bytes()
