"""Differential acceptance for continuation interning, not whole-service proof."""
from __future__ import annotations
import argparse, json, os, subprocess, tempfile, time, uuid
from pathlib import Path
from .service_objects import Compiler
from .service_objects_gate import oracle
from .b03_native_bindings import build
from .b03_incremental import PROBE, CASES
from .docker_toolchain import route_campaign

ROOT=Path(__file__).resolve().parents[2]
EXTRA='''
def effect_order(n):
    a = []
    for i in range(n):
        a.append(i)
        a.append(i)
    return a

def effects_on_error(n):
    a = []
    try:
        a.append(1)
        if n:
            raise ValueError("stop")
        a.append(2)
    except ValueError:
        a.append(3)
    finally:
        a.append(4)
    return a

def literal_helper_name():
    return "SOG.f3"
'''


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-only',action='store_true');p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    if not a.source_only:
        routed=route_campaign('b03v_sharing_acceptance',argv)
        if routed is not None:return routed
    a.wsl=False;a.bend='bend'
    folder=ROOT/'runtime/reports/python3_to_bend2_b03v_sharing'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    folder.mkdir(parents=True,exist_ok=False)
    report={'production_promotion':False,'source_only':a.source_only,'status':'FAILED','variants':{}}
    try:
        source=PROBE+EXTRA; cases=[*CASES,('effect_order',[0]),('effect_order',[4]),('effects_on_error',[False]),('effects_on_error',[True]),('literal_helper_name',[])]
        path=folder/'probe.py';path.write_text(source,encoding='utf8')
        expected=oracle(path,'',cases,folder,a.timeout);report['oracle']=expected
        for enabled in (False,True):
            tag='shared' if enabled else 'baseline';dest=folder/tag;dest.mkdir()
            c=Compiler(source,'probe.py',share_helpers=enabled);code=c.compile(cases=cases)
            row={'sharing':c.helper_sharing,'bytes':len(code.encode())};report['variants'][tag]=row
            print('B03V_SHARING',tag,'EMITTED',row['sharing'],flush=True)
            binary=build(code,dest,a,row)
            if binary is not None:
                elf=dest/'program.bin';elf.chmod(0o700)
                env=dict(os.environ);env.pop('PY3_SERVICE_SOURCE_ROOT',None)
                with tempfile.TemporaryDirectory(prefix='b03v-share-') as td:
                    proc=subprocess.run([str(elf)],cwd=td,env=env,capture_output=True,text=True,timeout=a.timeout)
                row.update(exit=proc.returncode,actual=proc.stdout.splitlines(),stderr=proc.stderr)
                if proc.returncode or proc.stderr or row['actual']!=expected:raise ValueError(tag+' native oracle mismatch')
        if report['variants']['shared']['sharing']['removed_helpers']<=0:raise ValueError('sharing not exercised')
        report['status']='SOURCE_EMITTED_NOT_NATIVE_VERIFIED' if a.source_only else 'B03V_SHARING_NATIVE_DIFFERENTIAL_PASS'
    except Exception as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print('B03V_SHARING',report['status'],report.get('diagnostic',''),flush=True);print('REPORT',folder/'report.json',flush=True)
    return int(report['status']=='FAILED')

if __name__=='__main__':raise SystemExit(main())
