"""Reuse the historical GS03P5 LoRA trajectory ridge, not a substitute Wide score.
The archived training groups and feature representation are frozen. New game
forecasts are a transfer examination; no fit on SC21 or outcome labels.
"""
from __future__ import annotations
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_gs03a as A
from tools import nanojev_sc08b_gs03p as P
from tools import nanojev_sc08b_gs03p2 as Q
from tools import nanojev_sc08b_gs03p6 as V


def fit_parameters(x,y,groups,lam=1.):
    # Exact GS03P scalar ridge, factored into fit and predict operations.
    train=np.concatenate(groups);w=np.concatenate([np.full(len(j),1/len(j)) for j in groups]);w/=w.sum()
    mu=w@x[train];sd=np.maximum(np.sqrt(w@((x[train]-mu)**2)),1e-5)
    z=np.clip((x[train]-mu)/sd,-20,20);scale=max(np.sqrt(z.shape[1]),1)
    sw=np.sqrt(w*len(groups));u=z.astype(np.float64)/scale*sw[:,None];b=w@y[train]
    c=u.T@np.linalg.solve(u@u.T+lam*np.eye(len(u)),(y[train]-b)*sw)
    return mu,sd,c,float(b),float(scale)


def predict(x,params):
    mu,sd,c,b,scale=params
    return np.clip((x-mu)/sd,-20,20)@c/scale+b


class HistoricalTrajectory:
    def __init__(self,head,lineage):
        p5,p4,p3,p2,p1,screen,parent,gs03=map(Path,lineage)
        plan,deck,sr,gp,_,report=V.validate(p5,p4,p3,p2,p1,screen,parent,gs03)
        A.need(head.identity==plan['headIdentity'],'SC21_HISTORICAL_HEAD_IDENTITY_DRIFT')
        A.need(plan['conditioning']=='NONE_EMPTY_TOKEN_SEQUENCE','SC21_HISTORICAL_CONDITIONING_DRIFT')
        self.head=head;self.context=int(plan['context']);self.name=sr['representations']['lora']['selectedByDev']
        A.need(head.max_length<=self.context<=int(head.model.config.max_position_embeddings),'SC21_HISTORICAL_CONTEXT_DRIFT')
        # Existing validator checked the cache files and their prompt bindings.
        prompts=list(dict.fromkeys(r['prompt'] for r in deck));lookup={p:i for i,p in enumerate(prompts)}
        groups,removed=Q.fit_groups(deck,'trajectory');A.need(len(groups)==3,'EXPECTED_ORIGINAL_THREE_COMPONENT_GROUPS')
        train=np.concatenate(groups);held=[i for i,r in enumerate(deck) if r['split']!='train' and r['mode']=='trajectory'][:16]
        indices=list(dict.fromkeys(list(train)+held));needed={lookup[deck[i]['prompt']] for i in indices};features={}
        for start in sorted({(i//32)*32 for i in needed}):
            with np.load(p5/'features'/'lora'/f'{start:06d}.npz',allow_pickle=False) as z:
                xx=z['x'];A.need(xx.ndim==3 and xx.shape[1]==4,'SC21_HISTORICAL_CACHE_SHAPE')
                for i in needed:
                    if start<=i<start+len(xx):features[i]=xx[i-start].copy()
        x=A.feature(np.stack([features[lookup[deck[i]['prompt']]] for i in indices]),self.name)
        y=np.array([deck[i]['target'] for i in indices],float);ix={i:j for j,i in enumerate(indices)};fit=[[ix[i] for i in g] for g in groups]
        self.params=fit_parameters(x,y,fit)
        actual=predict(x,self.params);expected=P.fit_scalar(x,y,fit)
        A.need(np.isfinite(actual).all() and np.allclose(actual,expected,atol=1e-8,rtol=1e-7),'SC21_HISTORICAL_RIDGE_PARITY')
        self.identity=dict(kind='GS03P5/lora-trajectory',sourcePlan=A.digest(plan),reportSHA=A.sha(p5/'full-report.json'),representation=self.name,fitGroups=[deck[g[0]]['group'] for g in groups],fitRows=len(train),overlapRemoved=removed,parityRows=len(indices),context=self.context,conditioning='none',parametersSHA=A.digest([v.tolist() if hasattr(v,'tolist') else v for v in self.params]))

    def __call__(self,prompt):
        from tools import nanojev_ai15_native as N
        h=self.head;raw,tokenhash=A.capture_features(h.torch,h.model,h.tok,prompt,h.a.device,self.context,N.native_ids)
        vec=A.feature(raw[None,:,:],self.name);score=float(predict(vec,self.params)[0]);activation=vec[0].tolist()
        A.need(np.isfinite(score) and np.isfinite(vec).all(),'SC21_HISTORICAL_NONFINITE')
        return dict(raw=score,activation=activation,activationHash=A.digest(activation),inputHash=tokenhash,prompt=prompt)
