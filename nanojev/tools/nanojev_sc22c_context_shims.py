"""SC22C: context-dependent, label-free representation interventions. Research only."""
from __future__ import annotations
import argparse
import itertools
import json
import math
from collections import defaultdict
from pathlib import Path
import numpy as np
from tools import nanojev_sc22b_shim_bakeoff as B
from tools import nanojev_sc22a_shim_smoke as Q
from tools import nanojev_sc22_probability as S

# Fresh controlled namespaces, disjoint from SC22B's search windows.
SEED_OFFSET=400000
CONTEXT_METHODS=tuple(f'{m}-{kind}' for m in B.METHODS for kind in ('multiplicative','context-rbf'))
LAYER_METHOD='layer-additive-single'
COUNTS=('informative','correct','wrong','abstain','invalid','neutral','neutralCorrect','positive','positiveCorrect','negative','negativeCorrect')
need=Q.need


def contrast(rows,method,field='activation'):
    """Estimate each context's five directions, using no target values."""
    need(not any(r.get('trainingPromptOverlap') for r in rows),'SC22C_TRAIN_OVERLAP')
    by={r['id']:r for r in rows};need(len(by)==len(rows),'SC22C_DUPLICATE_ROW')
    x=np.asarray(by['neutral'][field],dtype=np.float64)
    if method=='single':
        d=np.stack([(np.asarray(by[f'single-{j}-+1'][field],float)-np.asarray(by[f'single-{j}--1'][field],float))/2 for j in range(5)])
    elif method=='orthogonal':
        rr=[r for r in rows if r['group']=='oa'];a=np.array([r['levels'] for r in rr]);h=np.asarray([r[field] for r in rr],float)
        need(a.shape==(16,5) and np.array_equal(a.T@a,16*np.eye(5)),'SC22C_ORTHOGONALITY');d=a.T@h/16
    else:raise ValueError(method)
    need(x.ndim==1 and d.shape==(5,len(x)) and np.isfinite(x).all() and np.isfinite(d).all(),'SC22C_FEATURE_SHAPE')
    return x,d


def fit(calibration,method):
    """Frozen, target-free estimators. Fixed regularizers; no heldout tuning."""
    need(len(calibration)>=3,'SC22C_CALIBRATION_COVERAGE')
    pairs=[contrast(rr,method) for rr in calibration];x=np.stack([v[0] for v in pairs]);d=np.stack([v[1] for v in pairs]);mean=d.mean(0)
    # Through-origin diagonal regression, ridge penalty in feature units.
    energy=np.mean(x*x,axis=0);penalty=max(1e-12,.01*float(np.median(energy)))
    gain=np.mean(x[:,None,:]*d,axis=0)/(energy+penalty)
    # Fit a contextual response atlas: normalized neutral features -> five local contrasts.
    mu=x.mean(0);scale=np.maximum(x.std(0),max(1e-8,.1*float(np.sqrt(np.mean(x*x)))))
    v=(x-mu)/scale
    distances=np.mean((v[:,None,:]-v[None,:,:])**2,axis=-1)
    nonzero=distances[distances>1e-12];bandwidth=float(np.median(nonzero)) if len(nonzero) else 1.
    k=np.exp(-distances/(2*bandwidth));alpha=np.linalg.solve(k+.1*np.eye(len(x)),(d-mean).reshape(len(x),-1)).reshape(d.shape)
    out=dict(mean=mean,gain=gain,mu=mu,scale=scale,anchors=v,bandwidth=bandwidth,alpha=alpha,penalty=penalty)
    need(all(np.isfinite(z).all() for z in out.values()),'SC22C_NONFINITE_FIT')
    return out


def apply(x,levels,p,kind):
    x=np.asarray(x,float);s=np.asarray(levels,float);need(s.shape==(5,) and x.shape==p['mu'].shape and np.isfinite(s).all(),'SC22C_SHIM_SHAPE')
    if not np.any(s):return x.copy()
    if kind=='multiplicative':out=x*(1+s@p['gain'])
    elif kind=='context-rbf':
        v=(x-p['mu'])/p['scale'];k=np.exp(-np.mean((p['anchors']-v)**2,axis=1)/(2*p['bandwidth']))
        directions=p['mean']+np.einsum('k,kjd->jd',k,p['alpha']);out=x+s@directions
    else:raise ValueError(kind)
    need(np.isfinite(out).all(),'SC22C_NONFINITE_SHIM');return out


def layer_output(out):
    return out[0] if isinstance(out,tuple) else out


class LayerHistorical(B.Historical):
    """Same historical feature extraction, with one scoped earlier-layer hook.

    Calibration captures mean residual output over real prompt tokens. Injection
    broadcasts a fixed learned vector across the neutral prompt's tokens. No
    target, forecast field, or shim text enters the hooked forward pass.
    """
    def __init__(self,head,lineage,arms,layer=None):
        super().__init__(head,lineage,arms);self.layer=None;self.layer_index=layer
        if layer is not None:
            base=head.model.get_base_model() if hasattr(head.model,'get_base_model') else head.model
            layers=base.model.layers;need(0<=layer<min(8,len(layers)),'SC22C_LAYER_MUST_PRECEDE_LAYER9')
            self.layer=layers[layer];self.identity=dict(self.identity,interventionLayer=layer,interventionBoundary='decoder-layer-output-all-token-residual')
    def capture_scoped(self,model,mode,prompt,delta=None):
        if self.layer is None:
            need(delta is None,'SC22C_LAYER_UNAVAILABLE');return super().capture(model,mode,prompt)
        seen=[]
        def hook(module,args,out):
            t=layer_output(out);need(t.ndim==3 and t.shape[0]==1,'SC22C_LAYER_OUTPUT')
            if delta is not None:
                d=self.head.torch.as_tensor(delta,device=t.device,dtype=t.dtype);need(d.shape==t.shape[-1:] and bool(self.head.torch.isfinite(d).all()),'SC22C_LAYER_DELTA')
                # Preserve native output container and dtype; no in-place mutation.
                t=t+d.reshape(1,1,-1)
                need(bool(self.head.torch.isfinite(t).all()),'SC22C_LAYER_NONFINITE')
            seen.append(t[0].detach().float().mean(0).cpu().numpy().tolist())
            if delta is not None:return (t,*out[1:]) if isinstance(out,tuple) else t
        handle=self.layer.register_forward_hook(hook)
        try:r=super().capture(model,mode,prompt)
        finally:handle.remove()
        need(len(seen)==1,'SC22C_LAYER_HOOK_COUNT');r.update(layerActivation=seen[0],layerActivationHash=Q.digest(seen[0]));return r
    def capture(self,model,mode,prompt):return self.capture_scoped(model,mode,prompt)
    def intervene(self,model,mode,prompt,delta):return self.capture_scoped(model,mode,prompt,delta)
    def restore(self,model,mode,prompt):return super().capture(model,mode,prompt)


def groups_from_capture(folder):
    groups=defaultdict(list);plan=json.loads((folder/'plan.json').read_text(encoding='utf-8'));design=plan['design'];rows={r['id']:r for r in design};blocks={m:{b['id']:b for b in bb} for m,bb in plan['blocks'].items()}
    for line in (folder/'evaluated-records.jsonl').open(encoding='utf-8'):
        r=json.loads(line);mode=r['arm'].split('/')[1];b=blocks[mode][r['block']];row=rows[r['id']];p,y,w=B.reference(b['data'],b['index'],mode,row)
        need(p==r['prompt'] and abs(y-r['exact'])<1e-10 and w==r['weights'] and r['levels']==row['levels'],'SC22C_CAPTURE_REFERENCE_DRIFT')
        if 'activation' in r:need(Q.digest(r['activation'])==r['activationHash'],'SC22C_CAPTURE_HASH')
        if 'layerActivation' in r:need(Q.digest(r['layerActivation'])==r['layerActivationHash'],'SC22C_LAYER_HASH')
        groups[r['arm'],r['block']].append(r)
    for model,mode in plan['arms']:
        for b in plan['blocks'][mode]:
            rr=groups[model+'/'+mode,b['id']];need([r['id'] for r in rr]==[r['id'] for r in design],'SC22C_CAPTURE_COMPLETENESS')
    return plan,groups


def context_contrast(blocks,field,tol,opposite=False):
    """Difference-in-differences between positions for the identical shim.

    A constant-output-bias intervention cannot pass a nonzero exact contrast.
    Counts are descriptive, not independent Bernoulli samples.
    """
    pairs=[]
    for a,b in itertools.combinations(blocks,2):
        aa={r['id']:r for r in a};bb={r['id']:r for r in b}
        for i,r in aa.items():
            if r['group'] not in ('single','half','oa','holdout'):continue
            q=bb[i];z=aa['neutral'];w=bb['neutral'];v=[u.get(field) for u in (r,q,z,w)];valid=all(t is not None and math.isfinite(t) and 0<=t<=1 for t in v)
            ta,tb=r['exact']-z['exact'],q['exact']-w['exact']
            pa,pb=(v[0]-v[2],v[1]-v[3]) if valid else (0.,0.)
            if opposite:
                if Q.sgn(ta)*Q.sgn(tb)!=-1:continue
                # Require BOTH individual changes to have their correct signs.
                outcome=1. if Q.sgn(pa,tol)==Q.sgn(ta) and Q.sgn(pb,tol)==Q.sgn(tb) else 0. if not Q.sgn(pa,tol) or not Q.sgn(pb,tol) else -1.
                pairs.append((1.,outcome,valid))
            else:pairs.append((ta-tb,pa-pb,valid))
    return Q.evaluate_pairs(pairs,tol)


def aggregate(reports,cohorts,tol):
    totals={}
    for arm,cohort,field,rr in cohorts:
        dest=totals.setdefault(arm,{}).setdefault(cohort,{})
        if field not in dest:dest[field]={}
        threshold=tol if field!='exact' else Q.EPS
        dest[field]['contextContrast']=context_contrast(rr,field,threshold)
        dest[field]['oppositeContext']=context_contrast(rr,field,threshold,opposite=True)
    for rep in reports:
        dest=totals.setdefault(rep['arm'],{}).setdefault(rep['cohort'],{})
        for m,s in rep['methods'].items():
            d=dest.setdefault(m,{})
            for g,v in s.items():
                if not isinstance(v,dict) or 'informative' not in v:continue
                a=d.setdefault(g,{k:0 for k in COUNTS})
                for k in COUNTS:a[k]+=v[k]
    for a in totals.values():
        for c in a.values():
            for d in c.values():
                for v in d.values():
                    v['directionAccuracy']=v['correct']/v['informative'] if v['informative'] else None
                    v['balancedDirectionAccuracy']=(v['positiveCorrect']/v['positive']+v['negativeCorrect']/v['negative'])/2 if v['positive'] and v['negative'] else None
    return totals


def run(root,source=None,blocks=8,native=2,modes=B.MODES,both=True,half=True,tol=.002,reader=None,layer=None):
    root.mkdir(parents=True,exist_ok=False);before=reader.calls if reader else 0
    capture=B.run(root/'capture',source,blocks,native,modes,both,half,tol,reader,seed_offset=SEED_OFFSET)
    plan,groups=groups_from_capture(root/'capture');reports=[];cohorts=[];shards={};layer_calls=0
    for model,mode in plan['arms']:
        key=model+'/'+mode;bb=plan['blocks'][mode];cal=[groups[key,b['id']] for b in bb if b['partition']=='calibration'];held=[b for b in bb if b['partition']=='heldout']
        params={m:fit(cal,m) for m in B.METHODS} if reader else {};layer_z=None
        if layer is not None and reader:layer_z=np.mean([contrast(rr,'single','layerActivation')[1] for rr in cal],axis=0)
        shard={m:{k:v.tolist() if isinstance(v,np.ndarray) else v for k,v in p.items()} for m,p in params.items()}
        if layer_z is not None:shard[LAYER_METHOD]=layer_z.tolist()
        shards[key]=dict(calibrationBlocks=[b['id'] for b in bb if b['partition']=='calibration'],parameters=shard,hash=Q.digest(shard));collected=defaultdict(list)
        for b in held:
            rr=groups[key,b['id']];overlap=sum(r.get('trainingPromptOverlap',False) for r in rr);rep=dict(arm=key,block=b['id'],cohort=b['cohort'],trainingPromptOverlap=overlap,methods={})
            if overlap:reports.append(rep);continue
            fields=['exact'];neutral=rr[0];need(neutral['id']=='neutral','SC22C_NEUTRAL_FIRST')
            if reader:
                fields+=['raw',*B.METHODS,*CONTEXT_METHODS];x=np.asarray(neutral['activation'],float)
                for r in rr:
                    for method,p in params.items():
                        for kind in ('multiplicative','context-rbf'):
                            f=method+'-'+kind;r[f]=reader.predict(key,apply(x,r['levels'],p,kind));need(math.isfinite(r[f]),'SC22C_PREDICT_NONFINITE')
                if layer_z is not None:
                    fields.append(LAYER_METHOD)
                    for r in rr:
                        delta=np.asarray(r['levels'])@layer_z
                        result=reader.intervene(model,mode,neutral['prompt'],delta);layer_calls+=1
                        need(result['inputHash']==neutral['inputHash'] and not result['trainingPromptOverlap'],'SC22C_LAYER_PROMPT_DRIFT')
                        r[LAYER_METHOD]=result['raw'];r['layerInterventionReceipt']=dict(inputHash=result['inputHash'],activationHash=result['activationHash'],layerActivationHash=result['layerActivationHash'],deltaHash=Q.digest(delta.tolist()),deltaRMS=float(np.sqrt(np.mean(delta*delta))))
                        need(math.isfinite(r[LAYER_METHOD]),'SC22C_LAYER_PREDICT')
                    # Independent unhooked forward after all interventions proves restoration.
                    restored=reader.restore(model,mode,neutral['prompt']);layer_calls+=1
                    need(restored['inputHash']==neutral['inputHash'] and abs(restored['raw']-neutral['raw'])<=1e-5,'SC22C_LAYER_RESTORE_PARITY');rep['layerRestore']=dict(raw=restored['raw'],inputHash=restored['inputHash'],activationHash=restored['activationHash'])
                for f in fields[2:]:need(abs(neutral[f]-neutral['raw'])<=1e-5,'SC22C_NEUTRAL_PARITY '+f)
            for f in fields:
                rep['methods'][f]=Q.summarize(rr,Q.EPS if f=='exact' else tol,f);collected[b['cohort'],f].append(rr)
            reports.append(rep)
            with (root/'evaluated-records.jsonl').open('a',encoding='utf-8') as f:
                # Only scalar evidence and receipts; full activation vectors remain in capture.
                for r in rr:f.write(json.dumps({k:v for k,v in r.items() if k not in ('activation','layerActivation')},allow_nan=False)+'\n')
            print('SC22C',key,b['cohort'],b['id'][:8],'layerCalls',layer_calls,flush=True)
        cohorts.extend((key,c,f,rr) for (c,f),rr in collected.items())
    calls=reader.calls-before if reader else 0;need(calls==capture['modelCalls']+layer_calls,'SC22C_CALL_ACCOUNTING')
    Q.write(root/'context-shards.json',shards);out=dict(status='COMPLETE',backend='historical-GS03P2' if reader else 'math-only',modelCalls=calls,captureCalls=capture['modelCalls'],layerCalls=layer_calls,seedOffset=SEED_OFFSET,layer=layer,layerMethod=LAYER_METHOD if layer is not None else None,heldout=aggregate(reports,cohorts,tol),reports=reports,nativeCoverage=capture['nativeCoverage'],nativeRequested=native,productionAdmitted=False,sourceHashes={Path(__file__).name:Q.sha(__file__),Path(B.__file__).name:Q.sha(B.__file__),Path(Q.__file__).name:Q.sha(Q.__file__)},capturePlanSHA256=Q.sha(root/'capture'/'plan.json'))
    Q.write(root/'summary.json',out);print('SC22C COMPLETE',root/'summary.json',flush=True);return out


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--campaign-root',type=Path);p.add_argument('--blocks',type=int,default=8);p.add_argument('--native-blocks',type=int,default=2);p.add_argument('--modes',nargs='+',choices=B.MODES,default=list(B.MODES));p.add_argument('--both-models',action='store_true');p.add_argument('--half-strength',action='store_true');p.add_argument('--tolerance',type=float,default=.002);p.add_argument('--layer-shim',action='store_true');p.add_argument('--layer-index',type=int,default=4);p.add_argument('--math-only',action='store_true');p.add_argument('--ai16-plan',type=Path);p.add_argument('--gs03-lineage',nargs=5,type=Path);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);a=p.parse_args(argv)
    if a.blocks not in (6,8,10,12) or not 0<=a.native_blocks<=12 or len(set(a.modes))!=len(a.modes) or not 0<=a.tolerance<.5 or not 0<=a.layer_index<8 or a.root.exists() or (a.native_blocks and (not a.campaign_root or not a.campaign_root.is_dir())) or (a.math_only and a.layer_shim):p.error('Invalid SC22C configuration; use native campaign source or --native-blocks 0; layer requires live model')
    args=(a.root,a.campaign_root,a.blocks,a.native_blocks,a.modes,a.both_models,a.half_strength,a.tolerance);layer=a.layer_index if a.layer_shim else None
    if a.math_only:run(*args)
    else:
        if not a.ai16_plan or not a.ai16_plan.is_file() or not a.gs03_lineage or not all(x.is_dir() for x in a.gs03_lineage):p.error('Historical lineage required')
        from tools.nanojev_sc08b_competitive import native_head
        arms=[(model,m) for m in a.modes for model in (('base','lora') if a.both_models else (B.DEFAULT[m],))];S.P3.validate(*a.gs03_lineage);ctx,_=native_head(a)
        with ctx as h:run(*args,reader=LayerHistorical(h,a.gs03_lineage,arms,layer),layer=layer)
    return 0
if __name__=='__main__':raise SystemExit(main())
