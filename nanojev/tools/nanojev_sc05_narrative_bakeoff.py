"""SC05 matched narrative campaign bakeoff; retained AI17 checkpoint, no retraining."""
from __future__ import annotations
import argparse, json, subprocess, time, traceback, sys, os
from pathlib import Path
import torch
from tools import nanojev_sc03_campaign_bakeoff as B
from tools import nanojev_ai17_strategic_bakeoff as A

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ai17-run',type=Path,default=B.ROOT/'runtime/reports/nanojev_ai17_strategic/9eac8a33c1dea377')
    p.add_argument('--seeds',nargs='+',type=int,default=[1,2,7,19,37,71,137,503])
    p.add_argument('--fixture-only',action='store_true',help='Explicit fixture smoke, not qualified model')
    a=p.parse_args();torch.set_num_threads(1)
    out=B.ROOT/'runtime/reports/space-captain-sc05'/f'{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{os.getpid()}'
    out.mkdir(parents=True);print('SC05 REPORT',out/'report.json',flush=True)
    try:
        net,m,cases,pred=B.fixture() if a.fixture_only else B.load(a.ai17_run)
        r=B.parity(net,m,cases,pred);A.write(out/'parity.json',r);A.write(out/'model.json',m);print('SC05 RETAINED_PARITY',r,flush=True)
        # SC05 feature projection goes through exactly the same AI17 raw encoder; test new cases against PyTorch too.
        v=subprocess.run(['node',str(B.CAMPAIGN/'dynamics_parity.js'),str(out/'model.json')],capture_output=True,text=True,encoding='utf-8')
        B.need(v.returncode==0,f'SC05_PARITY_EXIT {v.returncode}\n{v.stdout}\n{v.stderr}')
        data=json.loads(v.stdout);maxerr=0.;count=0
        import numpy as np
        for row in data:
            raw=A.raw(row['projection']);B.need(np.array_equal(raw,np.asarray(row['raw'],np.float32)),f'SC05_RAW_MISMATCH {row["actor"]}')
            expected=np.asarray(A.utilities(row['projection']));observed=np.asarray(row['utilities']);B.need(np.max(np.abs(expected-observed))<1e-9,f'SC05_UTILITY_MISMATCH {row["actor"]} expected={expected} observed={observed}')
            with torch.inference_mode(): scores=net(torch.tensor(raw)).squeeze(-1).numpy()
            err=float(np.max(np.abs(scores-np.asarray(row['scores']))));maxerr=max(maxerr,err);B.need(err<1e-4,f'SC05_LOGIT_MISMATCH {row["actor"]} max_error={err}')
            i=int(scores.argmax());j=int(np.argmax(row['scores']));B.need(i==j or abs(float(scores[i]-scores[j]))<1e-5,f'SC05_CHOICE_MISMATCH {row["actor"]} expected={i} observed={j}');count+=1
        B.need(count==108,f'SC05_PROJECTION_COVERAGE expected=108 observed={count}');A.write(out/'sc05-parity.json',{'cases':count,'max_logit_abs_error':maxerr});print('SC05 NEW_PROJECTION_PARITY',count,maxerr,flush=True)
        with (out/'console.log').open('w',encoding='utf-8') as log:
            proc=subprocess.Popen(['node',str(B.CAMPAIGN/'narrative_bakeoff.js'),str(out/'model.json'),str(out),*map(str,a.seeds)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
            for line in proc.stdout: print(line,end='',flush=True);log.write(line);log.flush()
            code=proc.wait()
        B.need(code==0,f'SC05_NODE_EXIT {code}; log={out/"console.log"}');print('SC05 DONE',out/'report.json',flush=True)
    except Exception as e:
        detail={'status':'FAIL','error':str(e),'traceback':traceback.format_exc(),'report':str(out)};A.write(out/'runner-failure.json',detail);print(detail['traceback'],file=sys.stderr,flush=True);print('SC05 FAIL REPORT',out/'runner-failure.json',file=sys.stderr,flush=True);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
