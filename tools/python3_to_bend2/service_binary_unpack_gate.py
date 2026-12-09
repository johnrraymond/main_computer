"""Isolated fixed-arity binary unpack differential, including SLH header semantics."""
from __future__ import annotations
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import uuid
from .build import compile_native, unpack_native
from .declaration_order import reorder_bend_declarations
from .service_continuation_gc import instrument
from .service_objects import Compiler
from .docker_guest import atomic_json

ROOT=Path(__file__).resolve().parents[2]
SOURCE='''def exact_pair(values, mutable):
    data = bytearray(values) if mutable else bytes(values)
    try:
        first, second = data
    except ValueError:
        return "ValueError"
    return first, second

def frame_header(values):
    first, second = bytes(values)
    return bool(first & 128), first & 15, bool(second & 128), second & 127

def ordinary_pair(values):
    try:
        first, second = values
    except ValueError:
        return "ValueError"
    except TypeError:
        return "TypeError"
    return first, second
'''
CASES=[('exact_pair',[v,m]) for m in (False,True) for v in ([],[0],[0,255],[128,254],[1,2,3])]+[('frame_header',[v]) for v in ([129,133],[129,254],[129,255],[137,128],[1,128])]+[('ordinary_pair',[v]) for v in ([1,2],[1],[1,2,3],42)]

def encoded(v):
    if type(v) is bool:return 'B'+str(int(v))+';'
    if type(v) is int:return 'I'+str(v)+';'
    if type(v) is str:return 'S'+str(len(v))+':'+v
    if type(v) is tuple:return 'T['+''.join(encoded(x) for x in v)+']'
    raise TypeError(type(v))

def prepare():
    namespace={};exec(SOURCE,namespace)
    expected=['OK:'+encoded(namespace[name](*args)) for name,args in CASES]
    code=Compiler(SOURCE,'binary_unpack_fixture.py',share_helpers=False).compile(cases=CASES)
    return reorder_bend_declarations(instrument(code)),expected

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-only',action='store_true');p.add_argument('--timeout',type=int,default=600);a=p.parse_args(argv)
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('service_binary_unpack_gate',argv)
        if routed is not None:return routed
    folder=ROOT/'runtime/reports/service-binary-unpack'/uuid.uuid4().hex;folder.mkdir(parents=True)
    report={'status':'FAIL','production_promotion':False,'publication':False,'scope':'FIXED_ARITY_BINARY_UNPACK_SIMPLE_TARGETS_NOT_FULL_WEBSOCKET_CERTIFICATION'}
    try:
        code,expected=prepare();(folder/'program.bend').write_bytes(code.encode());report.update(expected=expected,cases=len(expected),bend_sha256=hashlib.sha256(code.encode()).hexdigest())
        if a.source_only:report['status']='SOURCE_EMITTED_NOT_NATIVE_CERTIFIED'
        else:
            result=compile_native(code,'bend',False,a.timeout);(folder/'compiler.stderr.log').write_text(result.stderr)
            binary,compiler,digest=unpack_native(result);exe=folder/'program.bin';exe.write_bytes(binary);exe.chmod(0o700)
            env=os.environ.copy();env.pop('PY3_SERVICE_SOURCE_ROOT',None);env.pop('PY3_SERVICE_EXCEPTION_TRACE',None);env.pop('PY3_SERVICE_GC_TRACE',None)
            proc=subprocess.run([str(exe)],cwd=folder,env=env,capture_output=True,text=True,timeout=a.timeout)
            (folder/'stdout.log').write_text(proc.stdout);(folder/'stderr.log').write_text(proc.stderr)
            actual=proc.stdout.splitlines();report.update(actual=actual,exit=proc.returncode,binary_sha256=digest,compiler_sha256=compiler,stderr=proc.stderr)
            if proc.returncode==0 and actual==expected and not proc.stderr:report['status']='NATIVE_BINARY_UNPACK_DIFFERENTIAL_PASS'
    except Exception as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    atomic_json(folder/'report.json',report);print('BINARY UNPACK',report['status'],folder/'report.json',report.get('diagnostic',''),flush=True)
    return 0 if report['status'] in ('NATIVE_BINARY_UNPACK_DIFFERENTIAL_PASS','SOURCE_EMITTED_NOT_NATIVE_CERTIFIED') else 1

if __name__=='__main__':raise SystemExit(main())
