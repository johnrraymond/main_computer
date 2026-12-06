"""SC06 shared-law strategic tournament. Uses retained AI17 head without retraining."""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time, traceback
from pathlib import Path
import numpy as np
import torch
from tools import nanojev_sc03_campaign_bakeoff as B
from tools import nanojev_ai17_strategic_bakeoff as A


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ai17-run',type=Path,default=B.ROOT/'runtime/reports/nanojev_ai17_strategic/9eac8a33c1dea377')
    p.add_argument('--pilot',action='store_true',help='220 short campaigns rather than 10,880 matches')
    p.add_argument('--fixture-only',action='store_true',help='Unqualified wiring only; no real model claims')
    p.add_argument('--resume',type=Path,help='Resume an existing report directory, using identical flags')
    p.add_argument('--scale-turns',type=int,default=24)
    a=p.parse_args(); torch.set_num_threads(1)
    if not 1<=a.scale_turns<=120: p.error('--scale-turns must be 1..120')
    out=a.resume.resolve() if a.resume else B.ROOT/'runtime/reports/space-captain-sc06'/f'{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{os.getpid()}'
    if a.resume and not out.is_dir(): p.error('resume directory not found')
    out.mkdir(parents=True,exist_ok=bool(a.resume));print('SC06 REPORT',out/'report.json',flush=True)
    g=B.CAMPAIGN/'galaxy'
    try:
        net,m,cases,pred=B.fixture() if a.fixture_only else B.load(a.ai17_run)
        old=B.parity(net,m,cases,pred);A.write(out/'retained-parity.json',old);print('SC06 RETAINED_PARITY',old,flush=True)
        manifest=out/'model.json'
        if manifest.exists(): B.need(A.digest(A.read(manifest))==A.digest(m),'SC06 MODEL_RESUME_DRIFT')
        else: A.write(manifest,m)
        proc=subprocess.run(['node',str(g/'parity.js'),str(manifest)],capture_output=True,text=True,encoding='utf-8')
        B.need(proc.returncode==0,f'SC06 NEW_PARITY_EXIT {proc.returncode}\n{proc.stdout}\n{proc.stderr}')
        rows=json.loads(proc.stdout);maxerr=0.;agreement=0;choices=0;regret=0.
        for r in rows:
            c=r['projection'];raw=A.raw(c);u=np.asarray(A.utilities(c));js=np.asarray(r['utilities']);where=f'{r["exam"]}/{r["profile"]}/{r["p"]}'
            B.need(np.array_equal(raw,np.asarray(r['raw'],np.float32)),f'SC06 RAW_MISMATCH {where}')
            B.need(np.max(np.abs(u-js))<1e-9,f'SC06 UTILITY_MISMATCH {where}: expected {u} observed {js}')
            with torch.inference_mode(): scores=net(torch.tensor(raw)).squeeze(-1).numpy()
            err=float(np.max(np.abs(scores-np.asarray(r['scores']))));maxerr=max(maxerr,err)
            i=int(scores.argmax());j=int(np.argmax(r['scores']));B.need(err<1e-4 and (i==j or abs(float(scores[i]-scores[j]))<1e-5),f'SC06 LOGIT/CHOICE_MISMATCH {where} expected={i} observed={j} err={err}')
            agreement+=int(j==int(u.argmax()));regret+=float(u.max()-u[j]);choices+=len(u)
        B.need(len(rows)==32,f'SC06 PROJECTION_COUNT expected=32 observed={len(rows)}')
        parity={'cases':len(rows),'alternatives':choices,'max_logit_abs_error':maxerr,'learned_exact_agreement':agreement/len(rows),'mean_regret':regret/len(rows),'kind':m['kind']};A.write(out/'galaxy-parity.json',parity);print('SC06 NEW_PARITY',parity,flush=True)
        with (out/'console.log').open('a',encoding='utf-8') as log:
            def run(script,*args):
                proc=subprocess.Popen(['node',str(g/script),str(manifest),str(out),*args],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
                for line in proc.stdout: print(line,end='',flush=True);log.write(line);log.flush()
                code=proc.wait();B.need(code==0,f'SC06 {script} EXIT {code}; report={out} console={out/"console.log"}')
            run('scale.js',str(a.scale_turns))
            run('tournament.js','pilot' if a.pilot else 'full')
        print('SC06 DONE',out/'report.json',flush=True)
        return 0
    except Exception as e:
        detail={'status':'FAIL','error':str(e),'traceback':traceback.format_exc(),'report':str(out)};A.write(out/'runner-failure.json',detail);print(detail['traceback'],file=sys.stderr,flush=True);print('SC06 FAIL REPORT',out/'runner-failure.json',file=sys.stderr,flush=True);return 1
if __name__=='__main__':raise SystemExit(main())
