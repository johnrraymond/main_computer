"""Run matched SC02 mock campaigns using the retained, qualified AI17 head. No retraining."""
from __future__ import annotations
import argparse, json, subprocess, time, traceback, sys
from pathlib import Path
import numpy as np
import torch
from tools import nanojev_ai17_strategic_bakeoff as A
ROOT=Path(__file__).resolve().parents[2]
CAMPAIGN=ROOT/'game_projects/webgl-demo/tools/gameplay-prototype/campaign'
def need(ok,detail):
    if not ok: raise ValueError(detail)
def checked(p):
    x=A.read(p);need(x['sha']==A.digest(x['data']),f'EVIDENCE_HASH_MISMATCH {p}');return x['data']
def load(run):
    report=A.read(run/'report.json');name='structured_expanded';p=run/'heads'/f'{name}.pt';meta=A.read(run/'heads'/f'{name}.json');sha=A.file_sha(p)
    need(report['status']=='COMPLETE' and report['qualification']=='PASS_SYNTHETIC_DECISION_GATE' and report['selected_on_dev']==name,'AI17_NOT_QUALIFIED')
    need(sha==meta['sha']==report['training'][name]['sha'],f'CHECKPOINT_DRIFT {p} actual={sha} expected={meta["sha"]}')
    need(checked(run/'selection-lock.json')['selected']==name,'SELECTION_DRIFT')
    cases=checked(run/'deck.json')['test'];pred=checked(run/'test-predictions.json')[name];need(len(cases)==len(pred)==report['test'][name]['ALL']['n']==400,'CONFIRMATION_COUNT_DRIFT')
    need(A.file_sha(A.__file__)==report['source']['runner_sha256'],'AI17_RUNNER_DRIFT')
    net=torch.nn.Sequential(torch.nn.Linear(19,96),torch.nn.Tanh(),torch.nn.Linear(96,48),torch.nn.Tanh(),torch.nn.Linear(48,1));net.load_state_dict(torch.load(p,map_location='cpu',weights_only=True),strict=True);net.eval()
    manifest={'schema':'sc03.ai17.head.v1','kind':'qualified','checkpoint_sha256':sha,'source_report_sha256':A.file_sha(run/'report.json'),'source_run':run.name,'layers':[{'w':net[i].weight.detach().tolist(),'b':net[i].bias.detach().tolist()} for i in (0,2,4)]}
    return net,manifest,cases,pred

def fixture():
    torch.manual_seed(3);net=torch.nn.Sequential(torch.nn.Linear(19,96),torch.nn.Tanh(),torch.nn.Linear(96,48),torch.nn.Tanh(),torch.nn.Linear(48,1)).eval();cases=A.deck(12345,[0,0,2])['test']
    layers=[{'w':net[i].weight.detach().tolist(),'b':net[i].bias.detach().tolist()} for i in (0,2,4)];manifest={'schema':'sc03.ai17.head.v1','kind':'fixture','checkpoint_sha256':A.digest(layers),'layers':layers}
    return net,manifest,cases,None

def parity(net,manifest,cases,pred):
    p=subprocess.run(['node',str(CAMPAIGN/'decision_parity.js')],input=json.dumps({'manifest':manifest,'cases':cases}),text=True,capture_output=True,encoding='utf-8');need(p.returncode==0,f'PARITY_NODE_EXIT {p.returncode}\n{p.stderr}\n{p.stdout}')
    out=json.loads(p.stdout);need(len(out['synthetic'])==len(cases) and len(out['game'])==120,'PARITY_COVERAGE');max_score=0.;max_utility=0.;ties=0;matches=0
    for i,(c,row) in enumerate(list(zip(cases,out['synthetic']))+[(r['case'],r) for r in out['game']]):
        raw=A.raw(c);need(np.array_equal(raw,np.asarray(row['raw'],np.float32)),f'RAW_MISMATCH case={i}')
        u=np.array(A.utilities(c));js=np.asarray(row['utilities']);err=float(np.max(np.abs(u-js)));max_utility=max(max_utility,err);need(err<1e-9,f'UTILITY_MISMATCH case={i} python={u} node={js}')
        with torch.inference_mode(): score=net(torch.tensor(raw)).squeeze(-1).numpy()
        j=np.asarray(row['scores']);err=float(np.max(np.abs(score-j)));max_score=max(max_score,err);need(err<1e-4,f'LOGIT_MISMATCH case={i} python={score} node={j}')
        k=int(score.argmax());l=int(j.argmax());need(k==l or abs(float(score[k]-score[l]))<1e-5,f'CHOICE_MISMATCH case={i} python={k} node={l} scores={score}');ties+=k!=l
        if pred is not None and i<len(cases):need(k==pred[i]['choice'] and l==k,f'RETAINED_PREDICTION_MISMATCH case={i} torch={k} node={l} retained={pred[i]["choice"]}');matches+=1
    return {'synthetic_cases':len(cases),'game_cases':len(out['game']),'retained_choices_matched':matches,'near_tie_differences':ties,'max_logit_abs_error':max_score,'max_utility_abs_error':max_utility}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--ai17-run',type=Path,default=ROOT/'runtime/reports/nanojev_ai17_strategic/9eac8a33c1dea377');p.add_argument('--seeds',nargs='+',type=int,default=[1,2,7,19,37,71,137,503]);p.add_argument('--fixture-only',action='store_true',help='Explicit wiring test only; never substitute for qualified checkpoint');a=p.parse_args();torch.set_num_threads(1)
    out=ROOT/'runtime/reports/space-captain-sc03'/f'{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{__import__("os").getpid()}';out.mkdir(parents=True);print('SC03 REPORT',out/'report.json',flush=True)
    try:
        net,m,cases,pred=fixture() if a.fixture_only else load(a.ai17_run);r=parity(net,m,cases,pred);A.write(out/'parity.json',r);A.write(out/'model.json',m);print('SC03 PARITY',r,flush=True)
        with (out/'console.log').open('w',encoding='utf-8') as log:
            proc=subprocess.Popen(['node',str(CAMPAIGN/'decision_bakeoff.js'),str(out/'model.json'),str(out),*map(str,a.seeds)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace');
            for line in proc.stdout: print(line,end='',flush=True);log.write(line);log.flush()
            code=proc.wait()
        need(code==0,f'NODE_EXIT {code}; log={out/"console.log"}');print('SC03 DONE',out/'report.json',flush=True)
    except Exception as e:
        detail={'status':'FAIL','error':str(e),'traceback':traceback.format_exc(),'report':str(out)};A.write(out/'runner-failure.json',detail);print(detail['traceback'],file=sys.stderr,flush=True);print('SC03 FAIL REPORT',out/'runner-failure.json',file=sys.stderr,flush=True);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
