"""Native linked HTTP listener restart: kernel TIME_WAIT and active-owner refusal."""
from __future__ import annotations
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import uuid
from .docker_guest import atomic_json
ROOT=Path(__file__).resolve().parents[2]
HEADER=ROOT/'tools/python3_to_bend2'
FIXTURE=ROOT/'tests/fixtures/python3_to_bend2/http_restart_wire.c'

def run_gate(folder, timeout=120):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    report={'status':'FAIL','scope':'NATIVE_LINKED_HTTP_PRIMITIVE_TIME_WAIT_NOT_FULL_SLH_CERTIFICATION','production_promotion':False,'publication':False}
    try:
        compiler=shutil.which('cc') or shutil.which('clang')
        if not compiler:raise RuntimeError('native C compiler unavailable')
        exe=folder/'restart.bin'
        cmd=[compiler,'-std=gnu11','-O2','-pthread','-I',str(HEADER),str(FIXTURE),'-ldl','-lm','-o',str(exe)]
        report['inputs_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (FIXTURE,*(HEADER/n for n in ('service_objects.h','service_websocket.h','service_http.h')))}
        built=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
        report.update(compile_exit=built.returncode,compiler_stderr=built.stderr)
        if built.returncode!=0:raise RuntimeError('native restart fixture compilation failed')
        report['binary_sha256']=hashlib.sha256(exe.read_bytes()).hexdigest()
        result=subprocess.run([str(exe.resolve())],cwd=folder,capture_output=True,text=True,timeout=timeout)
        report.update(exit=result.returncode,stdout=result.stdout,stderr=result.stderr)
        if result.returncode==0 and result.stdout.strip()=='NATIVE_HTTP_LISTENER_RESTART_PASS' and not result.stderr:report['status']='NATIVE_HTTP_LISTENER_RESTART_PASS'
    except Exception as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    atomic_json(folder/'report.json',report);return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--timeout',type=int,default=120);a=p.parse_args(argv)
    from .docker_toolchain import route_campaign
    routed=route_campaign('service_http_restart_gate',argv)
    if routed is not None:return routed
    folder=ROOT/'runtime/reports/service-http-restart'/uuid.uuid4().hex
    r=run_gate(folder,a.timeout);print(r['status'],folder/'report.json',flush=True)
    return 0 if r['status']=='NATIVE_HTTP_LISTENER_RESTART_PASS' else 1

if __name__=='__main__':raise SystemExit(main())
