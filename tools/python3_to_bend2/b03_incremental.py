"""Independent B03 compiler regressions, with no deployment or proof reruns."""
import argparse
import json
from pathlib import Path
import subprocess
import time
import uuid

from . import native_execution as native
from .b03_native_bindings import build, sha
from .b03d_records import records_gate
from .b03d_generator_import import generator_import_gate
from .compiler_semantics_gate import RUN_ELF
from .service_objects import Compiler
from .service_objects_gate import oracle

ROOT = Path(__file__).resolve().parents[2]
PROBE = r'''import hashlib, hmac, json
_MISSING = object()
def f(*, x=_MISSING):
    return x is _MISSING
def sentinel():
    return (f(), f(x=None), f(x=3), f(**{}), object() is _MISSING)
def numbers(a,b):
    return (divmod(a,b), int.from_bytes(b"\xff\x80", "big", signed=True), int.from_bytes(b"\xff\x80", "little", signed=True))
def mac():
    return hmac.new(b"\x00\xffkey",b"\x00message\xff",hashlib.sha256).hexdigest()
def serialize():
    return json.dumps({"z":2,"a":[1,True,None]},sort_keys=True,separators=(",",":"),ensure_ascii=False,default=str)
def reraised():
    try:
        raise ValueError("original")
    except ValueError:
        raise
def interrupt_type():
    try:
        raise KeyboardInterrupt("stop")
    except Exception:
        return "wrong"
    except KeyboardInterrupt:
        return "caught"
'''
CASES = [('sentinel',[]),('numbers',[-9,2]),('numbers',[9,-2]),('numbers',[1234567890123456789012345,123]),('mac',[]),('serialize',[]),('reraised',[]),('interrupt_type',[])]


def compiler_gate(root, folder, args, *, probe=PROBE, cases=CASES):
    folder.mkdir(parents=True,exist_ok=True)
    entry=folder/'probe.py';entry.write_text(probe,encoding='utf8')
    expected=oracle(entry,'',cases,folder,args.timeout)
    code=Compiler(probe,'probe.py').compile(cases=cases)
    row={'status':'COMPILER_REGRESSIONS_EMITTED_NOT_VERIFIED','cases':len(cases),'oracle':expected,'native_matches':0,'production_promotion':False}
    binary=build(code,folder,args,row)
    if binary is not None:
        if args.wsl:proc=native._wsl(RUN_ELF,args.bend,sha(binary),source=binary,timeout=args.timeout)
        else:
            elf=folder/'program.bin';elf.chmod(0o700)
            proc=subprocess.run([str(elf)],cwd=folder,capture_output=True,text=True,timeout=args.timeout)
        actual=proc.stdout.splitlines()
        row.update(exit=proc.returncode,actual=actual,stderr=proc.stderr,native_matches=sum(a==b for a,b in zip(expected,actual)))
        row['status']='COMPILER_REGRESSIONS_NATIVE_PASS' if proc.returncode==0 and not proc.stderr and actual==expected else 'COMPILER_REGRESSIONS_NATIVE_FAILED'
    return row


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wsl',action='store_true');p.add_argument('--source-only',action='store_true')
    p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600)
    p.add_argument('--only', choices=('financial_records','compiler_regressions','generator_import'),
                   help='Run one gate without rerunning previously certified gates.')
    args=p.parse_args(argv)
    folder=ROOT/'runtime/reports/python3_to_bend2_b03_incremental'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    folder.mkdir(parents=True,exist_ok=False)
    results={}
    gates=[('financial_records',records_gate),('compiler_regressions',compiler_gate),('generator_import',generator_import_gate)]
    if args.only:gates=[(name,gate) for name,gate in gates if name==args.only]
    for name,gate in gates:
        print('B03_INCREMENTAL',name,'BEGIN',flush=True)
        try:row=gate(ROOT,folder/name,args)
        except Exception as exc:row={'status':'ERROR','diagnostic':f'{type(exc).__name__}: {exc}'}
        results[name]=row
        print('B03_INCREMENTAL',name,row['status'],row.get('diagnostic',''),flush=True)
        (folder/'report.json').write_text(json.dumps({'production_promotion':False,'source_only':args.source_only,'gates':results},indent=2),encoding='utf8')
    print('REPORT',folder/'report.json',flush=True)
    expected=('FINANCIAL_RECORDS_EMITTED_NOT_VERIFIED','COMPILER_REGRESSIONS_EMITTED_NOT_VERIFIED','GENERATOR_IMPORT_SOURCE_EMITTED_NOT_VERIFIED') if args.source_only else ('FINANCIAL_RECORDS_NATIVE_DIFFERENTIAL_PASS','COMPILER_REGRESSIONS_NATIVE_PASS','GENERATOR_IMPORT_NATIVE_DIFFERENTIAL_PASS')
    expected_by_gate=dict(zip(('financial_records','compiler_regressions','generator_import'),expected))
    return 0 if all(row['status']==expected_by_gate[name] for name,row in results.items()) else 1


if __name__=='__main__':raise SystemExit(main())
