"""SC23B: new contract-specific native Qwen numerical readouts, neutral only.
No legacy Wide/ridge, no generated-text parsing, no oracle or fallback at inference.
Default is plan-only. --run explicitly fits fresh readouts then executes live gates.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, random
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc23a_stable_base as V
from tools import nanojev_numeric_complex_contract as NC
C,S,T=V.C,V.S,V.T
HEADS=V.HEADS
NEUTRAL=(1,)*7
DECK=Path(__file__).with_name('sc23b_native_deck.json')
DECK_SHA='ac957b5ab19c9a2d63a1b19b58ab8cd7530e16ebdb1a0aad89e49dcdd6263f5b'
SCHEMA='sc23b.native-heads.v1'
MAE_LIMIT=.02
MAX_ERROR=.05

def require(ok,reason):
    if not ok:raise ValueError('SC23B_'+reason)

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def key(text):return hashlib.sha256(text.encode('utf-8')).hexdigest()
def save(path,v):C.B.S.write(path,v)

def prompt(head,op,weights=NEUTRAL):
    require(tuple(weights)==NEUTRAL,'NEUTRAL_ONLY')
    if head=='geometric_capability':
        require(set(op)=={'panels'} and V.contract(head,op['panels'])==op,'GEOMETRIC_OPERANDS')
        instruction=('For each of eight rows of seven capability values, compute the geometric mean of the seven values after adding 0.05 to each. '
                     'Subtract 0.05, round to the nearest thousandth, then average the eight rounded results.')
    elif head=='faculty_trajectory':
        require(set(op)=={'faculty_means'} and len(op['faculty_means'])==7 and all(type(x) in (int,float) and math.isfinite(x) and 0<=x<=1 for x in op['faculty_means']),'TRAJECTORY_OPERANDS')
        instruction='Compute the arithmetic mean of the seven capability means.'
    else:raise ValueError('SC23B_UNKNOWN_HEAD')
    return 'Numerical capability evaluation. '+instruction+' Input: '+canonical(op)+' Result is a scalar from zero to one.'

def case(head,op,scope):
    p=prompt(head,op);return dict(id=key(p),head=head,prompt=p,operands=op,expected=V.mock(head,op,NEUTRAL),scope=scope)

def deck():
    require(sha(DECK)==DECK_SHA,'DECK_IDENTITY');d=json.loads(DECK.read_text(encoding='utf-8'));require(d['schema']=='sc23b.native-deck.v1' and d['calibration']['seed']!=d['holdout']['seed'],'DECK_SPLIT')
    require(d['law']==C.B.S.law_hashes() and d['runtimeSources']==C.P.source_hashes(),'DECK_SOURCE_OR_LAW_DRIFT')
    return d

def synthetic(seed,count,scope):
    rng=random.Random(seed);out=[]
    for i in range(count):
        # Entire panels are new; include depleted and saturated capabilities as well as dense interiors.
        centers=[rng.choice((0.,1.,rng.random())) if i%2 else rng.random() for _ in range(7)]
        panels=[[round(max(0.,min(1.,x+rng.uniform(-.15,.15))),3) for x in centers] for _ in range(8)]
        for h in HEADS:out.append(case(h,V.contract(h,panels),scope))
    return out

def make_plan(d,n=128,m=32):
    require(16<=n<=2048 and 16<=m<=256,'DECK_BOUNDS')
    def native(split):
        return [case(h,r['operands'][h],'native-'+split) for p in d[split]['positions'] for r in p['rows'] for h in HEADS]
    def unique(rows):return list({c['id']:c for c in rows}.values())
    held=unique(native('holdout'));held_ids={c['id'] for c in held};synt=unique(synthetic(62323002,m,'synthetic-holdout'))
    require(not held_ids.intersection(c['id'] for c in synt),'SYNTHETIC_NATIVE_OVERLAP')
    held+=synt;held_ids={c['id'] for c in held};cal=unique(native('calibration')+synthetic(62323001,n,'synthetic-calibration'));excluded=sum(c['id'] in held_ids for c in cal);cal=[c for c in cal if c['id'] not in held_ids]
    require(not held_ids.intersection(c['id'] for c in cal),'TRAIN_TEST_OVERLAP')
    require(all(len({c['expected'] for c in cal if c['head']==h})>=8 and len({c['expected'] for c in held if c['head']==h and c['scope']=='native-holdout'})>=2 for h in HEADS),'UNINFORMATIVE_DECK')
    return dict(schema=SCHEMA,calibration=cal,holdout=held,excludedExactOverlaps=excluded,nativeDeckSHA256=DECK_SHA,calibrationSeed=d['calibration']['seed'],holdoutSeed=d['holdout']['seed'],sources={p.name:sha(p) for p in (Path(__file__),Path(V.__file__),Path(NC.__file__),Path(__file__).with_name('nanojev_thinking_campaign.py'),Path(__file__).with_name('nanojev_thinking_substrate_bakeoff.py'),Path(__file__).with_name('nanojev_thinking_block_smoke.py'))},law=d['law'],modelCandidate='AI14 pinned bare Qwen decoder, AI16-equivalent empty-thinking boundary + new NC direct/complex numerical heads',maeLimit=MAE_LIMIT,maxErrorLimit=MAX_ERROR,productionAdmitted=False)

def fit_head(features,targets,seed,epochs=240):
    import torch
    x=torch.as_tensor(features,dtype=torch.float32);y=torch.as_tensor(targets,dtype=torch.float64)
    require(x.ndim==2 and x.shape[0]==len(y) and x.shape[0]>=8 and bool(torch.isfinite(x).all()),'TRAIN_FEATURES')
    torch.manual_seed(seed);net=NC._numeric_head(x.shape[1],'cpu');opt=torch.optim.AdamW(net.parameters(),lr=.002,weight_decay=.0001)
    net.train()
    for _ in range(epochs):
        opt.zero_grad();loss,_=NC.loss(net(x,1.),y,scale=1.);loss.backward();opt.step()
    net.eval().requires_grad_(False);return net

def outputs(net,feature):
    import torch
    with torch.inference_mode():
        z=net(torch.as_tensor(feature,dtype=torch.float32).reshape(1,-1),1.)
    return {k:float(z[k][0]) for k in ('direct_number','complex_number')}

def valid(x):return type(x) in (float,int) and math.isfinite(x) and 0<=x<=1

def record(c,raw):
    # JSON cannot hold nonfinite outputs; mark explicitly, never clip or replace.
    return dict(id=c['id'],head=c['head'],scope=c['scope'],expected=c['expected'],raw={k:v if math.isfinite(v) else None for k,v in raw.items()},valid=valid(raw['direct_number']))

def numeric_gate(records):
    groups={};ok=True
    for h in HEADS:
        for scope in ('synthetic-holdout','native-holdout'):
            r=[x for x in records if x['head']==h and x['scope']==scope];good=[x for x in r if x['valid']];errors=[abs(x['raw']['direct_number']-x['expected']) for x in good];baseline=[abs(.5-x['expected']) for x in r]
            mae=sum(errors)/len(errors) if errors else None;maximum=max(errors) if errors else None
            passed=bool(r) and len(good)==len(r) and mae<=MAE_LIMIT and maximum<=MAX_ERROR
            groups[h+'/'+scope]=dict(n=len(r),valid=len(good),mae=mae,maxError=maximum,constantHalfMAE=sum(baseline)/len(baseline) if r else None,passGate=passed);ok &= passed
    return dict(passGate=ok,groups=groups)

def selection_gate(d,records):
    pred={r['id']:r for r in records};result={}
    for arm,active in [('geometric',(HEADS[0],)),('trajectory',(HEADS[1],)),('both',HEADS)]:
        count=Counter();details=[]
        for p in d['holdout']['positions']:
            vals=[];bad=False;inc=p['winner'];base=p['mathScores']
            for row in p['rows']:
                v=row['value']
                for h in active:
                    r=pred[key(prompt(h,row['operands'][h]))]
                    if not r['valid']:bad=True;continue
                    v+=.0625*(r['raw']['direct_number']-row['reference'][h])
                vals.append((v,row['index']))
            count['positions']+=1
            if any(len({row['reference'][h] for row in p['rows']})>1 for h in active):count['informative']+=1
            if bad:count['invalid']+=1;continue
            w=max(vals,key=lambda x:(x[0],x[1]==inc,base[x[1]],-x[1]))[1];count['exactWinner']+=w==inc;details.append(dict(source=p['source'],actor=p['actor'],reference=inc,selected=w))
        result[arm]=dict(count,passGate=count['positions']>0 and count['informative']>0 and count['invalid']==0 and count['positions']==count['exactWinner'],decisions=details)
    return dict(passGate=all(v['passGate'] for v in result.values()),arms=result)

class NativeCapture:
    def __init__(self,torch,model,tok,device,identity,base_tokens):
        self.torch,self.model,self.tok,self.device,self.identity,self.base_tokens=torch,model,tok,device,identity,base_tokens
        self.calls=0
    def feature(self,prompt_text):
        # Same empty-thinking final decoder token used by AI16.feature;
        # avoid importing unrelated survey/game catalogs at runtime.
        ids=self.base_tokens(self.tok,prompt_text)[1];torch=self.torch
        require(0<len(ids)<=int(self.model.config.max_position_embeddings),'CONTEXT_LIMIT')
        x=torch.tensor([ids],dtype=torch.long,device=self.device)
        decoder=self.model.get_decoder() if hasattr(self.model,'get_decoder') else self.model.model
        self.calls+=1
        with torch.inference_mode():
            h=decoder(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,return_dict=True).last_hidden_state[0,-1,:].float().cpu()
        require(h.ndim==1 and bool(torch.isfinite(h).all()),'INVALID_NATIVE_FEATURE');return h.tolist()

@contextmanager
def open_native(a):
    import torch,transformers
    from transformers import AutoTokenizer,AutoModelForCausalLM
    from tools import nanojev_thinking_campaign as H
    torch.set_num_threads(a.threads)
    if a.device=='cuda':
        require(torch.cuda.is_available(),'CUDA_UNAVAILABLE')
        require(torch.cuda.mem_get_info()[0]>=3*1024**3,'CUDA_FREE_MEMORY_BELOW_3_GIB')
    opts=dict(local_files_only=True,trust_remote_code=False,revision=H.s.REVISION)
    tok=AutoTokenizer.from_pretrained(H.s.MODEL,**opts)
    require(H.s.digest(tok.chat_template)==H.b.TEMPLATE_SHA and {k:H.s.ids(tok,'<think>' if k=='open' else '</think>') for k in H.MARKERS}==H.MARKERS,'TOKENIZER_DRIFT')
    model=AutoModelForCausalLM.from_pretrained(H.s.MODEL,dtype=torch.float32,**opts).to(a.device).eval().requires_grad_(False)
    require(getattr(model.config,'_commit_hash',None)==H.s.REVISION,'BACKBONE_REVISION_DRIFT')
    identity=dict(model=H.s.MODEL,revision=H.s.REVISION,template=H.b.TEMPLATE_SHA,tokenizer=key(canonical(dict(vocab=tok.get_vocab(),special=sorted(tok.all_special_ids),bos=tok.bos_token_id,eos=tok.eos_token_id))),dtype='float32',device=a.device,torch=torch.__version__,transformers=transformers.__version__,boundary='empty-thinking final decoder token')
    try:yield NativeCapture(torch,model,tok,a.device,identity,H.b.base_tokens)
    finally:
        del model

class NativeEngine:
    def __init__(self,capture,nets):self.capture=capture;self.nets=nets;self.calls=0
    def __call__(self,head,op,weights):
        p=prompt(head,op,weights);self.calls+=1
        raw=outputs(self.nets[head],self.capture.feature(p));v=raw['direct_number'];require(valid(v),'LIVE_HEAD_RANGE');return v

def play(root,seed,scenario,turns,engine=None):
    """All 18 institutions; real native apply and replay; no oracle correction."""
    root.mkdir(parents=True,exist_ok=False);g=C.Game();records=[];ticks=[];by=Counter();losses=Counter();spec=C.spec_for(seed,turns,4);planner=S.planner_for('math')
    try:
        state=g.call('start',seed=seed,scenario=scenario);initial=state;caps={p:[n['id'] for n in state['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(3)};save(root/'initial.json',initial)
        with (root/'records.jsonl').open('w',encoding='utf-8') as f:
            def rec(r):records.append(r);f.write(C.encoded(r)+'\n');f.flush()
            for turn in range(turns):
                for actor in [(i+turn)%18 for i in range(18)]:
                    civ=actor//6;view,d=planner(SimpleNamespace(variant='current',state=state,actor=actor,initial_capitals=caps,spec=spec),None)
                    scores,e=V.score(d,caps[civ],engine=V.mock if engine is None else engine,audit=engine is None);w=e['winner'];require(w==max(range(len(scores)),key=scores.__getitem__) and w in d['eligibleFinalists'],'ACTION_CONTRACT')
                    k=view['keys'][w];r=C.B.game('current','apply',state=state,actor=actor,key=k,keys=view['keys'],scores=scores,stateHash=view['stateHash']);state=r['state'];C.B.validate_state(state)
                    by['decisions']+=1;by['headCalls']+=e.pop('mockCalls');by['changes']+=w!=max(range(len(d['scores'])),key=d['scores'].__getitem__)
                    rec(dict(kind='action',actor=actor,key=k,keys=view['keys'],scores=scores,receipt=r['receipt'],detail=e));
                    for p in caps:losses[str(p)]+=not all(state['systems'][i]['owner']==p for i in caps[p])
                r=C.B.game('current','tick',state=state);state=r['state'];C.B.validate_state(state);ticks.append(r['summary']);rec(dict(kind='tick',summary=r['summary']))
                for p in caps:losses[str(p)]+=not all(state['systems'][i]['owner']==p for i in caps[p])
                print('SC23B NATIVE',root.name,turn+1,flush=True)
        require(C.replay(initial,records)==state and state['metrics']['invalid']==0,'NATIVE_REPLAY')
        result=dict(status='COMPLETE',seed=seed,scenario=scenario,turns=turns,modelCalls=by['headCalls'] if engine is not None else 0,counts=dict(by),capitalLossCheckpoints=dict(losses),replayTransitions=len(records),final=ticks[-1]['totals'],finalStateHash=C.digest(state),productionAdmitted=False);save(root/'report.json',result);return result
    finally:g.close()

def run(a,d,plan):
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    import torch
    torch.set_num_threads(a.threads);calls=0;nets={};records=[]
    with open_native(a) as vocab:
        save(a.root/'model-identity.json',vocab.identity)
        # Frozen model features, no expected answers given to native capture.
        for j,h in enumerate(HEADS):
            cal=[c for c in plan['calibration'] if c['head']==h];xs=[]
            for i,c in enumerate(cal):
                xs.append(vocab.feature(c['prompt']));calls+=1
                if (i+1)%32==0:print('SC23B CALIBRATION',h,i+1,len(cal),flush=True)
            net=fit_head(xs,[c['expected'] for c in cal],62323+j);nets[h]=net
            # Save and seal learned tensors before seeing any held-out output.
            path=a.root/(h+'.pt');torch.save(net.state_dict(),path)
        lock=dict(identity=vocab.identity,planSHA256=sha(a.root/'plan.json'),checkpoints={h:sha(a.root/(h+'.pt')) for h in HEADS},trainingCalls=calls,readout='direct_number; complex_number diagnostic only',productionAdmitted=False);save(a.root/'fit-lock.json',lock)
        for c in plan['holdout']:
            raw=outputs(nets[c['head']],vocab.feature(c['prompt']));calls+=1;records.append(record(c,raw))
        save(a.root/'predictions.json',records);ng=numeric_gate(records);sg=selection_gate(d,records);report=dict(status='GATE_FAILED',numeric=ng,selection=sg,modelCalls=calls,productionAdmitted=False);save(a.root/'summary.json',report)
        if not (ng['passGate'] and sg['passGate']):return report
        if a.qualification_only:
            report['status']='HELDOUT_GATE_PASS';save(a.root/'summary.json',report);return report
        control=play(a.root/'math',a.seed,a.scenario,a.turns);engine=NativeEngine(vocab,nets);live=play(a.root/'native',a.seed,a.scenario,a.turns,engine);require(engine.calls==live['modelCalls'] and engine.calls>0,'LIVE_CALL_ACCOUNTING');report.update(status='LIVE_EXPERIMENT_COMPLETE',modelCalls=calls+engine.calls,control=control,live=live,exactFinalParity=control['finalStateHash']==live['finalStateHash']);save(a.root/'summary.json',report);return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--run',action='store_true');p.add_argument('--qualification-only',action='store_true');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--calibration',type=int,default=128);p.add_argument('--holdout',type=int,default=32);p.add_argument('--seed',type=int,default=62027201);p.add_argument('--scenario',choices=C.SCENARIOS,default='peace');p.add_argument('--turns',type=int,default=1);a=p.parse_args(argv)
    require(1<=a.turns<=8 and 1<=a.threads<=16 and a.seed not in (62027166,62027183),'RUN_BOUNDS');d=deck();plan=make_plan(d,a.calibration,a.holdout);plan.update(seed=a.seed,scenario=a.scenario,turns=a.turns,device=a.device,qualificationOnly=a.qualification_only);a.root.mkdir(parents=True,exist_ok=False);save(a.root/'plan.json',plan)
    if not a.run:
        print('SC23B PLAN',len(plan['calibration']),len(plan['holdout']),flush=True);return 0
    try:r=run(a,d,plan)
    except Exception as exc:
        save(a.root/'failure.json',dict(status='BLOCKED_OR_FAILED',errorType=type(exc).__name__,error=str(exc),productionAdmitted=False));raise
    print('SC23B',canonical(r),flush=True);return 0 if r['status']!='GATE_FAILED' else 2
if __name__=='__main__':raise SystemExit(main())
