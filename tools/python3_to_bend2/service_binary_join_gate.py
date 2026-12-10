"""Isolated literal bytes.join differential, including chunked JSON reconstruction."""
from __future__ import annotations
import argparse
import hashlib
import json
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
SOURCE='''import json

def join_chunks(values, separated, mutable, tuple_input):
    parts = [bytearray(v) if mutable else bytes(v) for v in values]
    if tuple_input:
        parts = tuple(parts)
    if separated:
        return b"\\x00\\xff".join(parts)
    return b"".join(parts)

def decode_document(values):
    parts = [bytes(v) for v in values]
    payload = json.loads(b"".join(parts).decode("utf-8"))
    return payload["worker"]

def decode_document_bytes(values):
    return decode_document(values).encode("utf-8")

def reject_item():
    try:
        return b"".join([b"a", 9])
    except TypeError:
        return "TypeError"
'''
CASES=[('join_chunks',[v,s,m,t]) for v in ([],[[]],[[0,255],[],[128,1]]) for s in (False,True) for m in (False,True) for t in (False,True)]+[('decode_document',[[list(b'{"worker":"'),[195],[169],list(b'"}')]]),('reject_item',[])]
# Retain all original cases, then independently certify UTF-8 and escaped JSON.
for value in ('ascii', '\u00e9', '\u03c0', '\U0001f600', 'a\0b'):
    for ascii_only in (True, False):
        doc=json.dumps({'worker':value},ensure_ascii=ascii_only).encode('utf-8')
        CASES.append(('decode_document_bytes',[[[v] for v in doc]]))

def encoded(v):
    if type(v) is bool:return 'B'+str(int(v))+';'
    if type(v) is int:return 'I'+str(v)+';'
    if type(v) is bytes:return 'Y'+str(len(v))+':'+v.hex()
    if type(v) is str:return 'S'+str(len(v))+':'+v
    if type(v) is tuple:return 'T['+''.join(encoded(x) for x in v)+']'
    raise TypeError(type(v))

def prepare():
    namespace={};exec(SOURCE,namespace)
    expected=['OK:'+encoded(namespace[name](*args)) for name,args in CASES]
    code=Compiler(SOURCE,'binary_join_fixture.py',share_helpers=False).compile(cases=CASES)
    return reorder_bend_declarations(instrument(code)),expected

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-only',action='store_true');p.add_argument('--timeout',type=int,default=600);a=p.parse_args(argv)
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('service_binary_join_gate',argv)
        if routed is not None:return routed
    folder=ROOT/'runtime/reports/service-binary-join'/uuid.uuid4().hex;folder.mkdir(parents=True)
    report={'status':'FAIL','production_promotion':False,'publication':False,'scope':'LITERAL_BYTES_JOIN_BOUNDED_SEQUENCES_NOT_FULL_WORKER_CERTIFICATION'}
    try:
        code,expected=prepare();(folder/'program.bend').write_bytes(code.encode());report.update(expected=expected,cases=len(expected),bend_sha256=hashlib.sha256(code.encode()).hexdigest())
        if a.source_only:report['status']='SOURCE_EMITTED_NOT_NATIVE_CERTIFIED'
        else:
            result=compile_native(code,'bend',False,a.timeout);(folder/'compiler.stderr.log').write_text(result.stderr)
            binary,compiler,digest=unpack_native(result);exe=folder/'program.bin';exe.write_bytes(binary);exe.chmod(0o700)
            env=os.environ.copy();env.pop('PY3_SERVICE_SOURCE_ROOT',None);env.pop('PY3_SERVICE_EXCEPTION_TRACE',None);env.pop('PY3_SERVICE_GC_TRACE',None);env['PY3_SERVICE_FAILURE_TRACE']='1'
            proc=subprocess.run([str(exe)],cwd=folder,env=env,capture_output=True,text=True,timeout=a.timeout)
            (folder/'stdout.log').write_text(proc.stdout);(folder/'stderr.log').write_text(proc.stderr)
            actual=proc.stdout.splitlines();report.update(actual=actual,exit=proc.returncode,binary_sha256=digest,compiler_sha256=compiler,stderr=proc.stderr)
            if proc.returncode==0 and actual==expected and not proc.stderr:report['status']='NATIVE_BINARY_JOIN_DIFFERENTIAL_PASS'
    except Exception as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    atomic_json(folder/'report.json',report);print('BINARY JOIN',report['status'],folder/'report.json',report.get('diagnostic',''),flush=True)
    return 0 if report['status'] in ('NATIVE_BINARY_JOIN_DIFFERENTIAL_PASS','SOURCE_EMITTED_NOT_NATIVE_CERTIFIED') else 1

if __name__=='__main__':raise SystemExit(main())
