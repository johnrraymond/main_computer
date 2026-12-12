"""SC22B: frozen specialist, label-free shim composition bakeoff; research only."""
from __future__ import annotations
import argparse, json, math, random
from collections import defaultdict
from contextlib import nullcontext
from fractions import Fraction as F
from pathlib import Path
import numpy as np
from tools import nanojev_sc22a_shim_smoke as Q
from tools import nanojev_sc22_probability as S

MODES=('component_probability','win_probability','pairwise','trajectory')
DEFAULT={'component_probability':'base','win_probability':'base','pairwise':'base','trajectory':'lora'}
METHODS=('single','orthogonal')
need=Q.need


def reference(data,i,mode,row):
    d=Q.changed(data,row)
    if mode in Q.HEADS:return Q.formulate(data,i,mode,row)
    v=d['view'];c=d['candidates'][str(i)];b=d['candidates']['0']
    w=[F(str(x)) for x in v['weights']];w=[x/sum(w) for x in w]
    pr=(F(13,20),F(7,20));eps=F(1,100_000_000)
    dd=[sum(q*(F(str(x))-F(str(y))) for q,x,y in zip(w,a['vector'],z['vector'])) for a,z in zip(c['forecasts']['responsive'],b['forecasts']['responsive'])]
    def win(x):return F(1) if x>eps else F(0) if x< -eps else F(1,2)
    if mode=='win_probability':
        p,y=S.P1.formulation(v,c,b,mode);truth=sum(q*win(x) for q,x in zip(pr,dd))
    elif mode=='pairwise':
        p,y=S.P2.pair_prompt(v,c,b);truth=win(sum(q*x for q,x in zip(pr,dd)))
    else:raise ValueError('SC22B_MODE')
    need(abs(float(truth)-y)<1e-10,'SC22B_ORACLE_PARITY')
    return p,float(truth),v['weights']


def coverage(data,i,mode,rows):
    y=[reference(data,i,mode,r)[1] for r in rows];base=y[0]
    groups={g:[Q.sgn(v-base) for r,v in zip(rows,y) if r['group']==g] for g in ('single','oa','holdout')}
    return {g:{'informative':sum(v!=0 for v in z),'positive':z.count(1),'negative':z.count(-1)} for g,z in groups.items()}


def eligible(c):
    # Require informative combined and individual cases. Pairwise endpoints permit only one polarity per block; alternate across controlled blocks.
    return all(c[g]['informative']>0 for g in ('single','oa','holdout'))


def controlled(seed):
    r=random.Random(seed)
    def candidate(base):
        out={}
        for k in ('one','responsive'):
            out[k]=[{'vector':[r.randint(32,68) if base else r.randint(20,80) for _ in range(5)],'metrics':{'minCapitals':1,'minTerritory':6}} for _ in range(2)]
        return {'forecasts':out}
    return {'view':{'weights':[r.randint(1,4) for _ in range(5)],'initial':{'capitals':1,'territory':6},'horizon':4},'candidates':{'0':candidate(True),'1':candidate(False)}}


def build_blocks(mode,rows,n,source,native,*,seed_offset=0):
    # Disjoint seed namespaces; no neural or game-outcome information used for selection.
    blocks=[]
    for partition,offset in [('calibration',62200000),('heldout',62300000)]:
        found=0
        for seed in range(offset+seed_offset,offset+seed_offset+2000):
            d=controlled(seed);c=coverage(d,1,mode,rows)
            if not eligible(c) or not sum(c[g]['positive' if found%2==0 else 'negative'] for g in c):continue
            blocks.append(dict(id=Q.digest(d),data=d,index=1,cohort='controlled',partition=partition,seed=seed,coverage=c));found+=1
            if found==n//2:break
        need(found==n//2,'SC22B_INSUFFICIENT_CONTROLLED')
    if source and native:
        candidates=[];seen=set()
        for folder in sorted(source.glob('*-probability-math')):
            path=folder/'records.jsonl'
            if not path.is_file():continue
            S.verify(folder);source_hash=Q.sha(path)
            for line_no,line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1):
                r=json.loads(line);e=(r.get('detail') or {}).get('experimental') or {}
                if e.get('arm')!='probability-math' or not e.get('rows'):continue
                for row in e['rows']:
                    i=row['index'];d=e['data']
                    if i==0:continue
                    ident=Q.digest([d['view'],d['candidates'][str(i)],d['candidates']['0']]);c=coverage(d,i,mode,rows)
                    if ident in seen or not eligible(c):continue
                    seen.add(ident);candidates.append(dict(id=ident,data=d,index=i,cohort='native',partition='heldout',source=str(path),sourceHash=source_hash,line=line_no,actor=r['actor'],key=r['keys'][i],coverage=c))
        positions=set()
        for b in sorted(candidates,key=lambda b:(-sum(x['informative'] for x in b['coverage'].values()),b['id'])):
            pos=(b['source'],b['line'])
            if pos in positions:continue
            positions.add(pos);blocks.append(b)
            if len(positions)==native:break
    return blocks


class Historical(S.HistoricalProbability):
    """Reconstruct each original GS03P2 matched ridge; same identity and capture checks as SC22."""
    def __init__(self,head,lineage,arms):
        super().__init__(head,lineage)
        p2=Path(lineage[0]);plan,deck,sr,gp,_=S.P3.validate(*lineage)
        lookup={p:i for i,p in enumerate(dict.fromkeys(r['prompt'] for r in deck))}
        self.arm_params={};self.arm_prompts={};self.arm_identity={}
        for model,mode in arms:
            key=model+'/'+mode
            groups,removed=S.P2.fit_groups(deck,mode);need(len(groups)==3,'SC22B_HISTORICAL_GROUPS')
            if mode=='pairwise':
                rev,_=S.P2.fit_groups(deck,'reverse');by={deck[g[0]]['group']:g for g in rev};groups=[g+by.get(deck[g[0]]['group'],[]) for g in groups]
            train=[int(i) for g in groups for i in g];held=[i for i,r in enumerate(deck) if r['split']!='train' and r['mode']==mode][:16];indices=list(dict.fromkeys(train+held));needed={lookup[deck[i]['prompt']] for i in indices};features={}
            for start in sorted({i//32*32 for i in needed}):
                with np.load(p2/'features'/model/f'{start:06d}.npz',allow_pickle=False) as z:
                    x=z['x'];need(x.ndim==3 and x.shape[1]==4 and np.isfinite(x).all(),'SC22B_CACHE_SHAPE')
                    for i in needed:
                        if start<=i<start+len(x):features[i]=x[i-start].copy()
            x=S.A.feature(np.stack([features[lookup[deck[i]['prompt']]] for i in indices]),self.names[model]);y=np.array([deck[i]['target'] for i in indices]);ix={i:j for j,i in enumerate(indices)};fit=[[ix[i] for i in g] for g in groups]
            params=S.fit_parameters(x,y,fit);need(np.allclose(S.predict(x,params),S.P1.fit_scalar(x,y,fit),atol=1e-8,rtol=1e-7),'SC22B_RIDGE_PARITY')
            self.arm_params[key]=params;self.arm_prompts[key]={deck[i]['prompt'] for i in train};self.arm_identity[key]=dict(fitRows=len(train),groups=[deck[g[0]]['group'] for g in groups],removed=removed,parameterHash=Q.digest([v.tolist() if hasattr(v,'tolist') else v for v in params]))
        self.identity=dict(self.identity,expandedReadouts=self.arm_identity)
    def capture(self,model,mode,prompt):
        from tools import nanojev_ai15_native as N
        h=self.head;key=model+'/'+mode
        with (h.model.disable_adapter() if model=='base' else nullcontext()):raw,tokenhash=S.A.capture_features(h.torch,h.model,h.tok,prompt,h.a.device,self.context,N.native_ids)
        x=S.A.feature(raw[None,:,:],self.names[model]);value=float(S.predict(x,self.arm_params[key])[0]);need(math.isfinite(value) and np.isfinite(x).all(),'SC22B_NONFINITE');self.calls+=1
        a=x[0].tolist();return dict(raw=value,activation=a,activationHash=Q.digest(a),inputHash=tokenhash,trainingPromptOverlap=prompt in self.arm_prompts[key])
    def predict(self,key,x):return float(S.predict(np.asarray(x)[None,:],self.arm_params[key])[0])


def learn(groups,method):
    estimates=[]
    for rr in groups:
        ix={r['id']:r for r in rr};need(not any(r.get('trainingPromptOverlap') for r in rr),'SC22B_CALIBRATION_OVERLAP')
        if method=='single':v=np.stack([(np.asarray(ix[f'single-{j}-+1']['activation'])-np.asarray(ix[f'single-{j}--1']['activation']))/2 for j in range(5)])
        elif method=='orthogonal':
            oa=[r for r in rr if r['group']=='oa'];x=np.asarray([r['levels'] for r in oa]);h=np.asarray([r['activation'] for r in oa]);need(np.array_equal(x.T@x,16*np.eye(5)),'SC22B_OA');v=x.T@h/len(oa)
        else:raise ValueError(method)
        estimates.append(v)
    z=np.mean(estimates,axis=0);need(np.isfinite(z).all(),'SC22B_SHARDS');return z


def run(root,source=None,blocks=6,native=2,modes=MODES,both=False,half=False,tol=.002,reader=None,*,seed_offset=0):
    rows=Q.design(half);arms=[(model,m) for m in modes for model in (('base','lora') if both else (DEFAULT[m],))];decks={m:build_blocks(m,rows,blocks,source,native,seed_offset=seed_offset) for m in modes}
    root.mkdir(parents=True,exist_ok=False);Q.write(root/'plan.json',dict(schema='sc22b.shim-bakeoff.v1',seedOffset=seed_offset,design=rows,blocks=decks,arms=arms,identity=reader.identity if reader else None,tolerance=tol,productionAdmitted=False,sourceHashes={Path(__file__).name:Q.sha(__file__),Path(Q.__file__).name:Q.sha(Q.__file__),Path(S.__file__).name:Q.sha(S.__file__)}))
    reports=[];shards={};before=reader.calls if reader else 0;expected=0
    for model,mode in arms:
        key=model+'/'+mode;records={}
        for b in decks[mode]:
            rr=[]
            for row in rows:
                p,y,w=reference(b['data'],b['index'],mode,row);r=dict(row,block=b['id'],arm=key,weights=w,exact=y,prompt=p)
                if reader:r.update(reader.capture(model,mode,p));need(r['activationHash']==Q.digest(r['activation']),'SC22B_CAPTURE_HASH')
                rr.append(r)
                with (root/'prompt-records.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(r,allow_nan=False)+'\n')
            records[b['id']]=rr;expected+=len(rr) if reader else 0
            print('SC22B',key,b['cohort'],b['partition'],b['id'][:8],'calls',reader.calls-before if reader else 0,flush=True)
        calibration=[records[b['id']] for b in decks[mode] if b['partition']=='calibration'];z={method:learn(calibration,method) for method in METHODS} if reader else {}
        shards[key]={method:dict(vectors=v.tolist(),hash=Q.digest(v.tolist())) for method,v in z.items()}
        for b in decks[mode]:
            rr=records[b['id']];overlap=sum(r.get('trainingPromptOverlap',False) for r in rr);rep=dict(arm=key,block=b['id'],partition=b['partition'],cohort=b['cohort'],trainingPromptOverlap=overlap,coverage=b['coverage'],reference=Q.summarize([dict(r,raw=r['exact']) for r in rr],Q.EPS))
            if reader:
                rep['prompt']=Q.summarize(rr,tol)
                if b['partition']=='heldout' and not overlap:
                    neutral=next(r for r in rr if r['id']=='neutral');x=np.asarray(neutral['activation'])
                    for method,v in z.items():
                        for r in rr:r[method]=reader.predict(key,x+np.asarray(r['levels'])@v);need(math.isfinite(r[method]),'SC22B_PREDICT')
                        need(abs(neutral[method]-neutral['raw'])<=1e-6,'SC22B_NEUTRAL_PARITY');rep[method]=Q.summarize(rr,tol,method)
            reports.append(rep)
            with (root/'evaluated-records.jsonl').open('a',encoding='utf-8') as f:
                for r in rr:f.write(json.dumps(r,allow_nan=False)+'\n')
    totals={}
    for r in reports:
        if r['partition']!='heldout' or r['trainingPromptOverlap']:continue
        for method in ('reference','prompt',*METHODS):
            if method not in r:continue
            dest=totals.setdefault(r['arm'],{}).setdefault(r['cohort'],{}).setdefault(method,{})
            for group,value in r[method].items():
                if not isinstance(value,dict) or 'informative' not in value:continue
                t=dest.setdefault(group,defaultdict(int))
                for k in ('informative','correct','wrong','abstain','invalid','neutral','neutralCorrect','positive','positiveCorrect','negative','negativeCorrect'):t[k]+=value[k]
    for aa in totals.values():
        for cc in aa.values():
            for mm in cc.values():
                for t in mm.values():
                    t['directionAccuracy']=t['correct']/t['informative'] if t['informative'] else None
                    t['balancedDirectionAccuracy']=(t['positiveCorrect']/t['positive']+t['negativeCorrect']/t['negative'])/2 if t['positive'] and t['negative'] else None
    calls=reader.calls-before if reader else 0;need(calls==expected,'SC22B_CALL_ACCOUNTING')
    Q.write(root/'representation-shards.json',shards);out=dict(status='COMPLETE',modelCalls=calls,backend='historical-GS03P2' if reader else 'math-only',reports=reports,heldout=totals,nativeCoverage={m:sum(b['cohort']=='native' for b in d) for m,d in decks.items()},nativeRequested=native,productionAdmitted=False);Q.write(root/'summary.json',out);print('SC22B COMPLETE',root/'summary.json',flush=True);return out


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--campaign-root',type=Path);p.add_argument('--blocks',type=int,default=6);p.add_argument('--native-blocks',type=int,default=2);p.add_argument('--modes',nargs='+',choices=MODES,default=list(MODES));p.add_argument('--both-models',action='store_true');p.add_argument('--half-strength',action='store_true');p.add_argument('--tolerance',type=float,default=.002);p.add_argument('--math-only',action='store_true');p.add_argument('--ai16-plan',type=Path);p.add_argument('--gs03-lineage',nargs=5,type=Path);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);a=p.parse_args(argv)
    if a.blocks not in (6,8,10,12) or not 0<=a.native_blocks<=12 or len(set(a.modes))!=len(a.modes) or not 0<=a.tolerance<.5 or a.root.exists() or (a.native_blocks and (not a.campaign_root or not a.campaign_root.is_dir())):p.error('Invalid design or paths; specify native campaign source or --native-blocks 0')
    args=(a.root,a.campaign_root,a.blocks,a.native_blocks,a.modes,a.both_models,a.half_strength,a.tolerance)
    if a.math_only:run(*args)
    else:
        if not a.ai16_plan or not a.ai16_plan.is_file() or not a.gs03_lineage or not all(x.is_dir() for x in a.gs03_lineage):p.error('Historical lineage required')
        from tools.nanojev_sc08b_competitive import native_head
        arms=[(model,m) for m in a.modes for model in (('base','lora') if a.both_models else (DEFAULT[m],))];S.P3.validate(*a.gs03_lineage);ctx,_=native_head(a)
        with ctx as h:run(*args,reader=Historical(h,a.gs03_lineage,arms))
    return 0
if __name__=='__main__':raise SystemExit(main())
