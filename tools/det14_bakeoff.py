"""Information-first synthetic population bakeoff. No inference or external services."""
import argparse
import itertools
import json
import math
import time
from pathlib import Path
from collections import defaultdict
import numpy as np


def entropy(p):
    p = np.asarray(p); p = p[p > 0]
    return float(-np.sum(p*np.log2(p)))


def mi(a,b):
    return entropy((a+b)/2)-(entropy(a)+entropy(b))/2


def mass(v,p):
    _,i=np.unique(v,return_inverse=True)
    return np.bincount(i,weights=p)


def normalize(p):
    return p/p.sum()


def exact_cases(d):
    x=np.arange(2**d); b=(x[:,None]>>np.arange(d))&1; k=b.sum(1)
    u=np.ones(len(x))/len(x)
    def bias(p): return p**k*(1-p)**(d-k)
    yield 'null',u,u
    yield 'duplicate',(x==0)*1.,(x==len(x)-1)*1.
    for e in (0,.01,.1,.25,.5):
        for order in sorted({1,min(3,d),d}):
            v=b[:,:order].sum(1)%2
            yield f'parity_{order}_{e}',normalize(np.where(v==0,1-e,e)),normalize(np.where(v==1,1-e,e))
    for p in (.45,.35,.2):
        yield f'bias_{p}',bias(p),bias(1-p)
    yield 'mixture',u,(bias(.15)+bias(.85))/2
    yield 'rare',u,.9*u+.1*(x==len(x)-1)
    r=(b[:,1:]!=b[:,:-1]).sum(1)
    yield 'markov',normalize(.2**r*.8**(d-1-r)),normalize(.8**r*.2**(d-1-r))
    yield 'contrast',normalize(2.**(b[:,:d//2].sum(1)-b[:,d//2:].sum(1))),normalize(2.**(b[:,d//2:].sum(1)-b[:,:d//2].sum(1)))


def structure(p,d):
    x=np.arange(len(p)); h={0:0.}
    for mask in range(1,2**d): h[mask]=entropy(mass(x&mask,p))
    full=2**d-1; tc=sum(h[1<<i] for i in range(d))-h[full]
    dtc=sum(h[full^(1<<i)] for i in range(d))-(d-1)*h[full]
    return dict(total_correlation=tc,dual_total_correlation=dtc,o_information=tc-dtc,s_information=tc+dtc,interaction_information=sum((-1)**(m.bit_count()+1)*v for m,v in h.items() if m))


def exact_features(d):
    x=np.arange(2**d); b=(x[:,None]>>np.arange(d))&1;k=b.sum(1);r=(b[:,1:]!=b[:,:-1]).sum(1)
    return {'constant':x*0,'full':x,'count':k,'parity':k%2,'runs':r,'imbalance':abs(k-d/2),'contrast':b[:,:d//2].sum(1)-b[:,d//2:].sum(1),'count_runs':k*d+r,**{f'prefix_{i}':x%2**i for i in range(1,d)}}


def exact_rows(d):
    for name,a,b in exact_cases(d):
        full=mi(a,b); x=np.arange(len(a))
        yield dict(stage='structure',case=name,d=d,bits=full,**structure((a+b)/2,d))
        for label,v in exact_features(d).items():
            p,q=mass(v,a),mass(v,b); value=mi(p,q)
            if not -1e-9<=value<=full+1e-9: raise ValueError('data processing')
            yield dict(stage='exact',case=name,d=d,method=label,bits=value,available=full,lost=full-value,bayes_accuracy=float(np.maximum(p,q).sum()/2),tv=float(abs(p-q).sum()/2),hellinger=float(np.sqrt(np.sum((np.sqrt(p)-np.sqrt(q))**2)/2)),bhattacharyya=float(np.sqrt(p*q).sum()))
        for order in range(1,d+1):
            vals=[mi(mass(x&m,a),mass(x&m,b)) for m in range(1,2**d) if m.bit_count()==order]
            yield dict(stage='accumulation',case=name,d=d,order=order,mean_bits=float(np.mean(vals)),min_bits=min(vals),max_bits=max(vals))
        # Binary symmetric channel, independent coordinate flips.
        for e in (0,.05,.2,.5):
            p,q=a.copy(),b.copy()
            for i in range(d): p,q=(1-e)*p+e*p[x^(1<<i)],(1-e)*q+e*q[x^(1<<i)]
            yield dict(stage='transformation',case=name,d=d,noise=e,bits=mi(p,q),available=full)


def sample(case,z,n,d,rng):
    z=np.asarray(z); x=rng.normal(size=(n,d)); s=2*z-1
    if case=='null': pass
    elif case=='gaussian_shift': x+=s[:,None]*.3
    elif case=='variance': x*=np.where(z,1.7,.7)[:,None]
    elif case=='covariance': x[:,1]=s*.8*x[:,0]+.6*x[:,1]
    elif case=='nonlinear': x[:,1]=s*(x[:,0]**2-1)+.4*x[:,1]
    elif case=='mixture': x[:,0]+=z*rng.choice([-2.,2.],n)
    elif case=='rare': x[:,0]+=5*(z*(rng.random(n)<.05))
    elif case=='low_rank': x+=s[:,None]*x[:,0,None]*np.linspace(0,1,d)
    elif case=='autoregressive':
        for i in range(1,d): x[:,i]=s*.7*x[:,i-1]+.7*x[:,i]
    elif case=='hidden_markov':
        h=rng.choice([-1.,1.],n)
        for i in range(d):
            h=h*np.where(rng.random(n)<np.where(z,.1,.45),-1,1);x[:,i]+=h
    elif case=='parity':
        x=(x>0)*2.-1; x[:,-1]=s*np.prod(x[:,:-1],axis=1)
    elif case=='hierarchical': x+=rng.normal(size=(n,1))*np.where(z,1.5,.2)[:,None]
    elif case=='symbolic': x=np.where(x>0,1.,-1.);x[:,1::2]=s[:,None]*x[:,::2][:,:d//2]
    else: raise ValueError(case)
    return x


CASES=('null','gaussian_shift','variance','covariance','nonlinear','mixture','rare','low_rank','autoregressive','hidden_markov','parity','hierarchical','symbolic')


def features(x):
    n,d=x.shape; a=x[:,:-1]; b=x[:,1:]; s=np.sign(x)
    f={'mean':x.mean(1),'variance':x.var(1),'energy':(x*x).mean(1),'absolute':abs(x).mean(1),'maximum':x.max(1),'minimum':x.min(1),'median':np.median(x,axis=1),'skew':((x-x.mean(1)[:,None])**3).mean(1),'fourth':(x**4).mean(1),'lag_product':(a*b).mean(1),'lag_difference':abs(a-b).mean(1),'sign_runs':(s[:,1:]!=s[:,:-1]).mean(1),'parity':s.prod(1),'contrast':x[:,:d//2].mean(1)-x[:,d//2:].mean(1),'nonlinear':(x[:,0]**2-1)*x[:,1],'pair_product':x[:,0]*x[:,1],'spectral_peak':abs(np.fft.rfft(x,axis=1))[:,1:].max(1),'first':x[:,0],'last':x[:,-1]}
    return f


def fit_hist(a,y,b,bins=8):
    edges=np.unique(np.quantile(a,np.linspace(0,1,bins+1)[1:-1])); i=np.searchsorted(edges,a); j=np.searchsorted(edges,b); k=len(edges)+1
    p=np.bincount(i[y==1],minlength=k)+.5;q=np.bincount(i[y==0],minlength=k)+.5
    return np.log2((p/p.sum())/(q/q.sum()))[j]


def log_gain(y,s): return float(1-np.mean(np.logaddexp2(0,(1-2*y)*s)))


def sample_rows(case,d,n,rep,seed):
    rng=np.random.default_rng(seed); y=np.tile([0,1],n); t=np.tile([0,1],1024)
    a=features(sample(case,y,len(y),d,rng)); b=features(sample(case,t,len(t),d,rng))
    scores={}; start=time.perf_counter()
    for method in a:
        ts=time.perf_counter(); s=fit_hist(a[method],y,b[method]); scores[method]=s
        yield dict(stage='sample',case=case,d=d,n=n,rep=rep,method=method,bits=log_gain(t,s),accuracy=float(np.mean((s>0)==t)),seconds=time.perf_counter()-ts)
    # Frozen equal-weight pooling, no test-set selection.
    s=np.mean(list(scores.values()),axis=0)
    yield dict(stage='sample',case=case,d=d,n=n,rep=rep,method='equal_pool',bits=log_gain(t,s),accuracy=float(np.mean((s>0)==t)),seconds=time.perf_counter()-start)


def controls():
    a=np.array([.5,.5,0,0]);b=np.array([0,0,.5,.5]); assert abs(mi(a,b)-1)<1e-10
    assert abs(mi(a,a))<1e-10
    p=np.array([.25,0,0,.25,0,.25,.25,0]);s=structure(p,3)
    assert abs(s['total_correlation']-1)<1e-10 and abs(s['o_information']+1)<1e-10
    assert abs(log_gain(np.array([0,1]),np.zeros(2)))<1e-10
    # Even/odd parity have identical proper marginals but disjoint supports.
    x=np.arange(8);q=np.roll(p,1) # use explicit complement instead
    q=.25-p
    for m in range(7): assert np.allclose(mass(x&m,p),mass(x&m,q))
    assert abs(mi(p,q)-1)<1e-10


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--profile',choices=['smoke','full'],default='full');ap.add_argument('--seed',type=int,default=14002);ap.add_argument('--output',type=Path);args=ap.parse_args()
    controls(); start=time.perf_counter(); out=args.output or Path('runtime/reports/det14')/(time.strftime('%Y%m%d-%H%M%S')+f'-{time.time_ns()%1000000000:09d}');out.mkdir(parents=True,exist_ok=False)
    counts=defaultdict(int); agg=defaultdict(list)
    def emit(r,f):
        f.write(json.dumps(r,allow_nan=False)+'\n');counts[r['stage']]+=1
        if r['stage']=='sample': agg[(r['case'],r['method'])].append(r['bits'])
    with (out/'rows.jsonl').open('w',encoding='utf8') as f:
        for d in ([3,4] if args.profile=='smoke' else [3,4,6,8]):
            for r in exact_rows(d): emit(r,f)
            f.flush();print('EXACT',d,dict(counts),flush=True)
        for ci,case in enumerate(CASES):
            for d,n,rep in itertools.product([4] if args.profile=='smoke' else [4,8,16,32,64],[32] if args.profile=='smoke' else [32,128,512,2048],range(1 if args.profile=='smoke' else 10)):
                for r in sample_rows(case,d,n,rep,np.random.SeedSequence([args.seed,ci,d,n,rep])): emit(r,f)
            f.flush();print('SAMPLED',case,counts['sample'],flush=True)
    summary=[dict(case=c,method=m,mean_bits=float(np.mean(v)),sd_bits=float(np.std(v)),evaluations=len(v)) for (c,m),v in sorted(agg.items())]
    report=dict(status='COMPLETE',profile=args.profile,seed=args.seed,counts=dict(counts),seconds=time.perf_counter()-start,summary=summary,limitations=['sampled scores are held-out log-score gains, not exact mutual information','no independent family holdout qualification','no computational hardness inference'])
    (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print('===== DET14 FINAL =====');print('STATUS COMPLETE');print('COUNTS',dict(counts));print('SECONDS',round(report['seconds'],3))
    for c in CASES:
        best=max((r for r in summary if r['case']==c),key=lambda r:r['mean_bits']);print(c,best['method'],round(best['mean_bits'],5))
    print('REPORT',out.resolve());print('===== END DET14 =====')

if __name__=='__main__': main()
