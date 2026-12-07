"""SC08B05 isolated acceleration qualification. Never executes a game action.
Tests the same immutable token sequences and frozen readout; no tolerance relaxation.
"""
from __future__ import annotations
import argparse, collections, copy, math, os, time
from pathlib import Path
from tools import nanojev_sc08b_competitive as B
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import sc08b_runtime as U

TOL=1e-5

def prefix_length(ids):
    # Every candidate retains at least one suffix token for last-token readout.
    n=min(map(len,ids))-1
    for i in range(n):
        if any(x[i]!=ids[0][i] for x in ids[1:]):return i
    return n

def differences(reference,trial):
    if len(reference)!=len(trial) or not reference:raise ValueError('RESULT_COUNT_MISMATCH')
    a=[x[0] for x in reference];b=[x[0] for x in trial]
    if not all(math.isfinite(x) for x in a+b):raise ValueError('NONFINITE_SCORE')
    delta=max(abs(x-y) for x,y in zip(a,b));same=max(range(len(a)),key=a.__getitem__)==max(range(len(b)),key=b.__getitem__)
    if any(len(x[1])!=len(y[1]) or not x[1] for x,y in zip(reference,trial)):raise ValueError('ACTIVATION_SHAPE_MISMATCH')
    diffs=[abs(v-w) for x,y in zip(reference,trial) for v,w in zip(x[1],y[1])]
    if not all(math.isfinite(v) for v in diffs):raise ValueError('NONFINITE_ACTIVATION')
    return {'maxScoreDelta':delta,'maxActivationDelta':max(diffs),'sameArgmax':same,'referenceMargin':U.decision_margin(a),'trialMargin':U.decision_margin(b),'tolerance':TOL,'status':'PASS_SAMPLED' if same and delta<=TOL else 'FAIL_EQUIVALENCE'}

def equal_length(head,ids,batch):
    groups=collections.defaultdict(list);results=[None]*len(ids)
    for i,row in enumerate(ids):groups[len(row)].append(i)
    for indexes in groups.values():
        for j in range(0,len(indexes),batch):
            part=indexes[j:j+batch];rows=U.batch_predict(head,[ids[i] for i in part])
            for i,row in zip(part,rows):results[i]=row
    return results

def cached_prefix(head,ids):
    from tools import nanojev_qwen_c0_compressive_train as C
    n=prefix_length(ids)
    if n<1:raise ValueError('NO_COMMON_PREFIX')
    t=head.torch;device=head.a.device;results=[]
    with t.inference_mode():
        x=t.tensor([ids[0][:n]],device=device);pre=head.model(input_ids=x,attention_mask=t.ones_like(x),use_cache=True,return_dict=True)
        if pre.past_key_values is None:raise ValueError('CACHE_NOT_RETURNED')
        # Dynamic caches are mutated by model forward; clone pristine prefix per candidate.
        for seq in ids:
            cache=copy.deepcopy(pre.past_key_values);suffix=t.tensor([seq[n:]],device=device)
            y=head.model(input_ids=suffix,attention_mask=t.ones((1,len(seq)),dtype=t.long,device=device),past_key_values=cache,position_ids=t.arange(n,len(seq),device=device).unsqueeze(0),output_hidden_states=True,return_dict=True,use_cache=True)
            h=y.hidden_states[-1][:,-1,:].float().cpu().numpy();v,_=C.eval_heads(t,head.net,h,None,0.,1.,device,1);results.append((float(v[0]),h[0].tolist()))
    return results

def run(a,out):
    from tools import nanojev_ai15_native as N
    d,_,_=H.read_fixture();design=B.make_design(d,a.seed,10,True);s=B.game({'op':'start','seed':design['gameSeeds'][0],'fixture':B.read(a.fixture) if a.fixture else {}},out)['state'];view=B.game({'op':'inspect','state':s,'actor':a.actor},out)
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,ref=B.native_head(a)
    report={'schema':'sc08b.acceleration.v1','qualification':'ISOLATED_SAMPLE_NO_GAME_ACTION_NO_PRODUCTION_ADMISSION','seed':a.seed,'actor':a.actor,'source':B.source_check(),'qualificationSource':B.sha(__file__),'methods':{}}
    with ctx as head:
        strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
        if strip(head.identity)!=strip(ref):raise H.Blocked('WIDE_LINEAGE_MISMATCH')
        report['headIdentity']=head.identity;report['execution']=U.configure(head,a.context,1);body=N.tok_ids(head.tok,B.raw(design['base']));cases=[{'id':f'accel-{i}','population':'game','prompt':B.prompt(view,c)} for i,c in enumerate(view['candidates'][:a.candidates])];ids=[N.native_ids(head.tok,c['prompt'],body,0,special=True,max_length=head.max_length) for c in cases]
        report.update(candidateCount=len(ids),legalCandidateCount=len(view['candidates']),commonPrefixTokens=prefix_length(ids),tokenLengths=list(map(len,ids)),inputHashes=[H.digest(x) for x in ids],conditioningHash=H.digest(B.raw(design['base'])))
        def seq():
            result=[]
            for c in cases:result.append((float(head.predict(c,body,0)['wide']),list(head.last_activation)))
            return result
        def timed(fn):
            if a.device=='cuda':head.torch.cuda.synchronize()
            t=time.monotonic();v=fn()
            if a.device=='cuda':head.torch.cuda.synchronize()
            return v,time.monotonic()-t
        baseline,t=timed(seq);report['referenceSeconds']=t;report['referenceScores']=[x[0] for x in baseline];H.write(out/'qualification.json',report)
        for name,fn in [('sequential-repeat',seq),('padded-batch',lambda:[row for i in range(0,len(ids),a.batch_size) for row in U.batch_predict(head,ids[i:i+a.batch_size])]),('equal-length-batch',lambda:equal_length(head,ids,a.batch_size)),('shared-prefix-cache',lambda:cached_prefix(head,ids))]:
            try:
                trial,elapsed=timed(fn);r=differences(baseline,trial);r.update(seconds=elapsed,speedup=t/elapsed,scores=[x[0] for x in trial]);report['methods'][name]=r
            except Exception as e:report['methods'][name]={'status':'BLOCKED','error':f'{type(e).__name__}: {e}'}
            H.write(out/'qualification.json',report);print('SC08B05 ACCEL',name,report['methods'][name]['status'],report['methods'][name].get('maxScoreDelta'),flush=True)
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--seed',type=int,default=77);p.add_argument('--actor',type=int,default=2);p.add_argument('--candidates',type=int,default=16);p.add_argument('--batch-size',type=int,default=2);p.add_argument('--context',type=int,default=2048);p.add_argument('--fixture',type=Path);p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--ai16-plan',type=Path,default=B.PLAN);a=p.parse_args(argv)
    if not 0<=a.actor<36 or min(a.candidates,a.batch_size,a.threads,a.context)<1:p.error('invalid qualification configuration')
    with H.lock(a.root):
        if (a.root/'qualification.json').exists():p.error('qualification already exists; choose a new root')
        report=run(a,a.root);print('SC08B05 QUALIFICATION',a.root/'qualification.json',flush=True)
    # A sampled pass is evidence, not admission. Failed methods are retained.
    return 0

if __name__=='__main__':raise SystemExit(main())
