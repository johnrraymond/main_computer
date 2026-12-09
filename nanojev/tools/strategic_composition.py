"""Domain-neutral numerical composition. No environment, action names or model loading.

Inputs are complete candidate arrays (candidate, scenario, checkpoint, faculty).
All faculties are already normalized to [0,1], high is desirable. The adapter
owns semantics, units, scenario validity and external outcome labels.
"""
from __future__ import annotations
import numpy as np

EPS=1e-10
SHIFT=.05
PRECISION=1000
RIDGE=.1
MATH=('utility','geometric','bottleneck','trajectory','minimax')
GEOMETRY=('geometric','bottleneck','trajectory','minimax')
MODES={'math':MATH,'geometry':GEOMETRY,'AB+math':('AB',*MATH),
       'math+Wide':(*MATH,'Wide'),'math+complementary':(*MATH,'Wide','LoRA'),
       'AB+math+Wide':('AB',*MATH,'Wide'),'full':('AB',*MATH,'Wide','LoRA')}
TARGETS=('utility','joint')

def need(ok,msg):
    if not ok:raise ValueError(msg)

def vector(x):
    v=np.asarray(x,float);need(v.ndim==1 and v.size>0 and np.isfinite(v).all(),'INVALID_SCORE_VECTOR');return v

def ranks(x):
    v=vector(x);d=v[:,None]-v[None,:];return ((d>EPS)+.5*(abs(d)<=EPS)).mean(1)

def center(x):return ranks(x)-.5

def coverage(available,required):
    """Scale-free positive requirements. No requirement means full coverage."""
    a,b=np.broadcast_arrays(np.asarray(available,float),np.asarray(required,float))
    need(np.isfinite(a).all() and np.isfinite(b).all() and np.all(a>=0) and np.all(b>=0),'INVALID_REQUIREMENTS')
    return np.minimum(1.,np.divide(a,b,out=np.ones_like(a),where=b>0))

def faculty_tensor(x):
    v=np.asarray(x,float);need(v.ndim==4 and all(v.shape) and np.isfinite(v).all() and np.min(v)>=0 and np.max(v)<=1,'INVALID_FACULTY_TENSOR');return v

def panels(x):
    v=np.sort(faculty_tensor(x),axis=-1);n=v.shape[-1]
    # Sorting makes reduction order canonical; weakest-first weights sum to one.
    w=2.**(-np.arange(n,dtype=float));w/=w.sum()
    g=np.exp(np.log(v+SHIFT).mean(-1))-SHIFT
    b=np.sum(v*w,axis=-1)
    return dict(geometric=np.rint(np.clip(g,0,1)*PRECISION).astype(int),bottleneck=np.rint(np.clip(b,0,1)*PRECISION).astype(int),additive=v.mean(-1))

def features(x,utility):
    v=faculty_tensor(x);u=np.asarray(utility,float);need(u.shape==(v.shape[0],v.shape[1]) and np.isfinite(u).all(),'INVALID_UTILITY_SHAPE');p=panels(v);a=p['additive']
    return dict(utility=u.mean(1),geometric=p['geometric'].mean((1,2))/PRECISION,bottleneck=p['bottleneck'].mean((1,2))/PRECISION,trajectory=a.mean((1,2)),minimax=.5*a[:,:,-1].mean(1)+.5*a.min((1,2)))

def fixed(s):
    """No coefficients learned from labels. Pairwise rank blends use a common scale."""
    r={k:ranks(v) for k,v in s.items()};u,g,b,t,m=(r[k] for k in MATH)
    f={**{'math-'+k:s[k] for k in MATH},'math-geometry':(g+b)/2,'math-all':(g+b+t+m+u)/5}
    for k,w in [('geometric',g),('bottleneck',b),('geometry',(g+b)/2),('trajectory',t),('minimax',m)]:
        for share in (.25,.5,.75):f[f'utility+{k}-{int(share*100)}']=(1-share)*u+share*w
    base=f['utility+geometry-50']
    if 'AB' in r:f.update({'AB':s['AB'],'AB+utility':(r['AB']+u)/2,'AB+geometry':(r['AB']+base)/2})
    if 'Wide' in r:
        f['Wide-geometric']=s['Wide'];f['math+Wide-geometric']=.75*base+.25*r['Wide'];f['math+complementary']=.75*base+.125*(r['Wide']+r['LoRA'])
        if 'AB' in r:f['AB+math+Wide-geometric']=.5*r['AB']+.375*base+.125*r['Wide'];f['AB+math+complementary']=.5*r['AB']+.375*base+.0625*(r['Wide']+r['LoRA'])
    return f

def matrix(scores,mode,permutation=None):
    names=MODES[mode];columns=[]
    for k in names:
        v=center(scores[k]);columns.append(v[permutation] if permutation is not None and k in ('Wide','LoRA') else v)
    return np.column_stack(columns)

def target(exact,kind):
    u=center(exact['utility']);need(kind in TARGETS,'UNKNOWN_TARGET')
    return u if kind=='utility' else .5*u+.5*center(exact['sustainability'])

def fit(groups):
    """Equal total weight per decision, ridge .1; no candidate-count weighting."""
    need(len(groups)>0,'NO_FIT_POSITIONS');n=groups[0][0].shape[1];a=np.eye(n)*RIDGE;b=np.zeros(n)
    for x,y in groups:
        y=vector(y);need(x.shape==(len(y),n) and np.isfinite(x).all(),'INVALID_FIT');w=1/(len(groups)*len(y));a+=w*x.T@x;b+=w*x.T@y
    return np.linalg.solve(a,b)

def train(cases,modes):
    return {f'{m}-{t}':fit([(matrix(c['scores'],m),target(c['labels'],t)) for c in cases]) for m in modes for t in TARGETS}

def predict(scores,coefficients):
    return {'learned-'+k:matrix(scores,k.rsplit('-',1)[0])@v for k,v in coefficients.items()}

def top_set(scores):
    v=vector(scores);return np.flatnonzero(v>=v.max()-EPS)

def invariance(x,utility):
    """Checks mathematical scores, not neural prompt invariance or tie-break identity."""
    v=faculty_tensor(x);u=np.asarray(utility,float);f=features(v,u);rng=np.random.default_rng(82026);p=rng.permutation(v.shape[0]);q=rng.permutation(v.shape[-1]);h=rng.permutation(v.shape[1]);scale=np.exp(rng.uniform(-4,4,size=v.shape[-1]));d=np.broadcast_to(np.arange(1,v.shape[-1]+1),v.shape)
    def eq(a,b):return all(np.allclose(a[k],b[k],rtol=0,atol=EPS) for k in a)
    return {'facultyPermutation':eq(f,features(v[...,q],u)), 'scenarioPermutation':eq(f,features(v[:,h],u[:,h])), 'candidatePermutation':eq({k:z[p] for k,z in f.items()},features(v[p],u[p])), 'unitRescaling':eq(f,features(coverage(v*d*scale,d*scale),u)), 'utilityPositiveAffineRanks':np.array_equal(ranks(f['utility']),ranks(f['utility']*3+7))}
