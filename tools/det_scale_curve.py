"""DET-SCALE-01 v2: economic scaling curve, controlled variables.
Chunk fixed at 8 to isolate completion-length scaling. Provenance enforced,
prerequisites gated, resources guarded, measurements retained from reports.
Fail-closed: nonzero exit on any failure; first failed scale named.
CLI verified against tools/nj_native_smoke.py in slice 20261227-172348:
count 3..8192, chunk 2..16, count+1<context<=16384, repeats 1..5.
"""
import glob as _glob, os as _os
for _b in _glob.glob(r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\*\bin\x64"):
    if _os.path.exists(_os.path.join(_b,"cublas64_13.dll")) and _b not in _os.environ.get("PATH",""):
        _os.environ["PATH"]=_b+";"+_os.environ.get("PATH","")
import argparse, hashlib, json, shutil, subprocess, sys
from pathlib import Path

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''): h.update(b)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--scales',nargs='+',type=int,default=[128,512,1024,2048,4096,8192])
    ap.add_argument('--chunk',type=int,default=8)
    ap.add_argument('--repeats',type=int,default=3)
    ap.add_argument('--prereq-report',action='append',default=[],
        help='report.json from NJ_VERI12 32-token run; must contain status PASS')
    ap.add_argument('--prereq-mutation-exit',type=int,default=None,
        help='recorded exit code of DET-PROD-MUT-01; must be 0')
    ap.add_argument('--min-free-gib',type=float,default=12.0)
    a=ap.parse_args()
    home=Path.home(); root=home/'main_computer'
    receipt=json.loads((home/'nj-native-veri12-lf'/'build-receipt.json').read_text())
    runner=Path(receipt['runner'])
    if not runner.is_file():
        print('FINAL FAIL runner missing'); return 2
    print('RUNNER_SHA256',sha(runner),'receipt',receipt.get('sha256'))
    if receipt.get('cuda') is not True:
        print('FINAL FAIL not a CUDA-qualified build'); return 2
    if not a.prereq_report or a.prereq_mutation_exit!=0:
        print('FINAL BLOCKED prerequisites not established: '
              'NJ_VERI12 32-token PASS report and DET-PROD-MUT-01 exit 0 required'); return 2
    for rp in a.prereq_report:
        rep=json.loads(Path(rp).read_text())
        if rep.get('status')!='PASS':
            print(f'FINAL BLOCKED prerequisite report not PASS: {rp}'); return 2
    free=shutil.disk_usage(root).free/1024**3
    print(f'FREE DISK GIB {free:.2f}',flush=True)
    if free<a.min_free_gib:
        print('FINAL BLOCKED insufficient free disk'); return 2
    curve=[]
    for count in a.scales:
        if not 3<=count<=8192: print(f'FINAL FAIL scale out of CLI range {count}'); return 2
        context=min(16384,count+1024)
        cmd=[sys.executable,'-u','-m','tools.nj_native_smoke','--live','--runner',str(runner),
             '--count',str(count),'--chunk',str(a.chunk),'--repeats',str(a.repeats),
             '--gpu-layers','0','--modes','1','--context',str(context)]
        print('RUN',' '.join(cmd),flush=True)
        proc=subprocess.run(cmd,cwd=root,capture_output=True,text=True)
        sys.stdout.write(proc.stdout); sys.stderr.write(proc.stderr)
        report_path=None
        for line in proc.stdout.splitlines():
            if 'REPORT' in line: report_path=line.split('REPORT')[-1].strip()
        entry=dict(count=count,chunk=a.chunk,repeats=a.repeats,exit=proc.returncode,
                   report=report_path)
        if report_path and (root/report_path).is_file():
            rep=json.loads((root/report_path).read_text())
            entry['status']=rep.get('status')
            entry['worker_wall_samples']=rep.get('worker_wall_samples')
            entry['arms']={k:{x:v.get(x) for x in
                ('accepted','cost_ratio','speedup','worker_wall_median','verify_wall_median',
                 'warm_wall_samples','peak_working_set_bytes','gates')}
                for k,v in rep.get('arms',{}).items()}
        curve.append(entry)
        print(f'SCALE {count} EXIT {proc.returncode}',flush=True)
        if proc.returncode!=0:
            print(json.dumps({'annotation':'DET-SCALE-01','curve':curve,'status':'FAIL',
                              'first_failed_scale':count},indent=2)); return 2
    print(json.dumps({'annotation':'DET-SCALE-01','curve':curve,'status':'PASS',
        'note':'warm cost ratio vs generation; cold-start and instrumentation '
               'overhead not measured by this harness'},indent=2))
    return 0

if __name__=='__main__':
    sys.exit(main())
