"""Unfitted synthetic transfer environments, independent of Space Captain laws.

Two distinct dynamics, observed scenarios vs an independently drawn realized
scenario. These are numerical transfer screens, not production environments.
"""
from __future__ import annotations
import numpy as np
from tools import strategic_composition as S

SEEDS=(83101,83102,83103,83104,83105,83106)
DIMS=(3,5,9)
DOMAINS=('inventory','service')

def fixture(domain,seed,n):
    rng=np.random.default_rng(seed+1000*n+(0 if domain=='inventory' else 100000));h=3 if n!=5 else 2;t=3 if n==3 else 5;actions=12
    demand=rng.uniform(1.0,5.0,(h+1,t,n));base=rng.uniform(.3,1.4,n);initial=rng.uniform(.1,1.5,n)*demand[0,0];priority=rng.uniform(.5,2,n)
    # Candidate allocation vectors are generated before any realized outcome.
    weights=rng.dirichlet(np.full(n,.8),actions);strength=np.linspace(.35,1.5,actions);rng.shuffle(strength)
    # Hidden realized conditions are independently perturbed, not an exact copy of the forecast.
    supply_noise=rng.uniform(.65,1.35,(h+1,t,n));allocation=weights*strength[:,None]*n
    panels=np.empty((actions,h+1,t,n));utility=np.empty((actions,h+1));served=np.empty_like(panels);unmet=np.empty_like(panels)
    for i in range(actions):
        for j in range(h+1):
            state=initial.copy();total=0.
            for k in range(t):
                need=demand[j,k];capacity=(base+allocation[i])*supply_noise[j,k]*2
                if domain=='inventory':
                    # Inventory carries forward, then depreciates; unmet demand is lost.
                    available=state+capacity;done=np.minimum(available,need);state=.92*(available-done)
                elif domain=='service':
                    # Unserved work accumulates as backlog; capacity is per-tick, not stored.
                    backlog=state;required=need+backlog;done=np.minimum(capacity,required);state=required-done;need=required
                else:raise ValueError('UNKNOWN_TRANSFER_DOMAIN')
                panels[i,j,k]=S.coverage(done,need);served[i,j,k]=done;unmet[i,j,k]=need-done;total+=float(done@priority)
            utility[i,j]=total-2.5*strength[i]*n*t
    f=panels[:,:h];u=utility[:,:h];x=panels[:,h:];y=utility[:,h]
    return dict(id=f'{domain}-{seed}-{n}',domain=domain,seed=seed,dimensions=n,scenarios=h,ticks=t,faculties=f,utility=u,scores=S.features(f,u),labels=dict(utility=y,sustainability=x.mean((1,2,3))),realized=dict(utility=y,serviceCoverage=x.mean((1,2,3)),worstCoverage=x.min((1,2,3)),unmetDemand=unmet[:,h].sum((1,2))))

def run(coefs):
    rows=[];checks=[]
    for domain in DOMAINS:
        for seed in SEEDS:
            for n in DIMS:
                c=fixture(domain,seed,n);s=c['scores'];checks.append({'id':c['id'],**S.invariance(c['faculties'],c['utility'])});arms=S.fixed(s)|S.predict(s,coefs);r=c['realized'];out={}
                for k,v in arms.items():
                    # Ties evaluated as a set, never by arbitrary action identity.
                    ids=S.top_set(v);out[k]={'ties':len(ids), 'utilityRegret':float(r['utility'].max()-r['utility'][ids].mean()),'coverageRegret':float(r['serviceCoverage'].max()-r['serviceCoverage'][ids].mean()),'meanCoverage':float(r['serviceCoverage'][ids].mean()),'worstCoverage':float(r['worstCoverage'][ids].mean()),'unmetDemand':float(r['unmetDemand'][ids].mean())}
                rows.append({k:c[k] for k in ('id','domain','seed','dimensions','scenarios','ticks')}|{'arms':out})
    def summarize(rs):return {k:{m:float(np.mean([a['arms'][k][m] for a in rs])) for m in rs[0]['arms'][k]} for k in rs[0]['arms']}
    return {'positions':len(rows),'legalCandidates':len(rows)*12,'domains':{d:summarize([r for r in rows if r['domain']==d]) for d in DOMAINS},'byDimension':{str(n):summarize([r for r in rows if r['dimensions']==n]) for n in DIMS},'invariance':checks,'allInvariancePass':all(all(v for k,v in c.items() if k!='id') for c in checks),'decisions':rows,'neuralTransferTested':False,'fitOnTransfer':False}
