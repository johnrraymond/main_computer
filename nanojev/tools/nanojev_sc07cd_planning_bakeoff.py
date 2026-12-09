"""SC07CD staged strategic planning bakeoff on the accepted SC07AB laboratory."""
from __future__ import annotations
import argparse, hashlib, json, os, subprocess, sys, time, traceback
from pathlib import Path
import numpy as np
import torch
from tools import nanojev_sc03_campaign_bakeoff as B
from tools import nanojev_ai17_strategic_bakeoff as A

LAB = B.CAMPAIGN / 'galaxy/laboratory'

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ai17-run', type=Path, default=B.ROOT/'runtime/reports/nanojev_ai17_strategic/9eac8a33c1dea377')
    p.add_argument('--pilot', action='store_true', help='Reduced seeds and campaign length; not confirmatory')
    p.add_argument('--fixture-only', action='store_true', help='Explicit unqualified model wiring check only')
    p.add_argument('--resume', type=Path, help='Resume the same report directory using identical flags')
    args = p.parse_args()
    torch.set_num_threads(1)
    out = args.resume.resolve() if args.resume else B.ROOT/'runtime/reports/space-captain-sc07cd'/f'{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{os.getpid()}'
    if args.resume and not out.is_dir(): p.error('resume directory not found')
    out.mkdir(parents=True, exist_ok=bool(args.resume))
    print('SC07CD REPORT', out/'report.json', flush=True)
    def write(name, value):
        dest=out/name; tmp=dest.with_suffix('.tmp'); tmp.write_text(json.dumps(value,indent=2),encoding='utf-8'); tmp.replace(dest)
    verification=[]
    def run(name,cmd):
        log=out/(name+'.log'); started=time.monotonic()
        print('SC07CD CHECK',name,'LOG',log,flush=True)
        with log.open('a',encoding='utf-8') as f:
            proc=subprocess.Popen(cmd,cwd=B.ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
            for line in proc.stdout:
                print(line,end='',flush=True); f.write(line); f.flush()
            code=proc.wait()
        verification.append({'check':name,'exit':code,'seconds':time.monotonic()-started,'log':str(log),'command':cmd})
        write('verification.json',verification)
        B.need(code==0,f'{name} expected exit=0 observed={code}; log={log}; command={cmd}')
    try:
        run('retained-sc07ab-smoke',['node',str(LAB/'smoke.js')])
        run('sc07cd-smoke',['node',str(LAB/'planning_smoke.js')])
        net,m,cases,pred=B.fixture() if args.fixture_only else B.load(args.ai17_run)
        old=B.parity(net,m,cases,pred);write('retained-parity.json',old);print('SC07CD RETAINED_PARITY',old,flush=True)
        mf=out/'model.json'
        if mf.exists(): B.need(A.digest(json.loads(mf.read_text(encoding='utf-8')))==A.digest(m),'MODEL_RESUME_DRIFT')
        else: write('model.json',m)
        proc=subprocess.run(['node',str(LAB/'planning_parity.js'),str(mf)],cwd=B.ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
        (out/'new-parity.stdout.json').write_text(proc.stdout,encoding='utf-8');(out/'new-parity.stderr.log').write_text(proc.stderr,encoding='utf-8')
        B.need(proc.returncode==0,f'PLANNING_PARITY_EXIT expected=0 observed={proc.returncode}\n{proc.stdout}\n{proc.stderr}')
        rows=json.loads(proc.stdout);maxerr=0.;agreement=0;regret=0.;alternatives=0
        for r in rows:
            c=r['projection'];raw=A.raw(c);u=np.asarray(A.utilities(c));js=np.asarray(r['utilities']);where=f'{r["exam"]}/{r["role"]}'
            B.need(np.array_equal(raw,np.asarray(r['raw'],np.float32)),f'RAW_MISMATCH {where}')
            B.need(np.max(np.abs(u-js))<1e-9,f'UTILITY_MISMATCH {where}: expected {u} observed {js}')
            with torch.inference_mode(): scores=net(torch.tensor(raw)).squeeze(-1).numpy()
            err=float(np.max(np.abs(scores-np.asarray(r['scores']))));maxerr=max(maxerr,err);i=int(scores.argmax());j=int(np.argmax(r['scores']))
            B.need(err<1e-4 and (i==j or abs(float(scores[i]-scores[j]))<1e-5),f'LOGIT_MISMATCH {where} expected={i} observed={j} err={err}')
            agreement+=int(j==int(u.argmax()));regret+=float(u.max()-u[j]);alternatives+=len(u)
        B.need(len(rows)==30,f'PARITY_CASE_COUNT expected=30 observed={len(rows)}')
        parity={'cases':len(rows),'alternatives':alternatives,'maxLogitAbsError':maxerr,'learnedExactAgreement':agreement/len(rows),'meanRegret':regret/len(rows),'kind':m['kind']}
        write('planning-parity.json',parity);print('SC07CD NEW_PARITY',parity,flush=True)
        run('sc07cd-bakeoff',['node',str(LAB/'planning_bakeoff.js'),str(mf),str(out),'pilot' if args.pilot else 'full'])
        dest=out/'report.json';report=json.loads(dest.read_text(encoding='utf-8'));B.need(report['status']=='COMPLETE' and report['summary']['invalid']==0,f'BAKEOFF_RESULT {report.get("status")} {report.get("summary")}')
        report['verification']=verification;report['retainedParity']=old;report['planningParity']=parity
        for stage, block in report['stages'].items():
            if 'ranking' not in block: continue
            aggregate={}
            for row in block['rows']:
                key=row['label']; g=aggregate.setdefault(key,{'trials':0,'failed':0,'actions':{},'metrics':{},'plans':{},'examples':{}});g['trials']+=1
                if not row['success']:
                    g['failed']+=1
                    g['examples'].setdefault(row['exam'],{'seed':row['seed'],'observed':row['result'],'originalDeadline':row['originalDeadline']})
                for k,v in row['metrics'].items():g['metrics'][k]=g['metrics'].get(k,0)+v
                for k,v in row['stats']['byAction'].items():g['actions'][k]=g['actions'].get(k,0)+v
                for k in ('created','continued','revised','invalidated','completed','hypothesisRejected'):g['plans'][k]=g['plans'].get(k,0)+row['stats'][k]
            block['behaviorByPlanner']=aggregate
            if stage in ('confirmation','contested','stress'):
                print('SC07CD BEHAVIOR',stage,json.dumps({k:{'trials':v['trials'],'failed':v['failed'],'trade':v['metrics'].get('trade',0),'raids':v['metrics'].get('raids',0),'deceptions':v['metrics'].get('deceptions',0),'overthrows':v['metrics'].get('overthrows',0),'plans':v['plans'],'failedExams':v['examples']} for k,v in aggregate.items()},separators=(',',':')),flush=True)
        report['traceJournal']=str(out/'jobs.jsonl');write('report.json',report)
        print('SC07CD DONE',dest,flush=True);return 0
    except Exception:
        detail=traceback.format_exc();write('runner-failure.json',{'status':'FAIL','traceback':detail,'verification':verification,'report':str(out/'report.json')});print(detail,file=sys.stderr,flush=True);print('SC07CD FAIL REPORT',out/'runner-failure.json',flush=True);return 1
if __name__=='__main__':raise SystemExit(main())
