"""Solution-space reconstruction using the NJHE09C additive-HE language.
No teacher labels in feature capture. No ciphertext nonlinear evaluation.
"""
from __future__ import annotations
import hashlib, itertools, json, math, re
from collections import defaultdict
import numpy as np
from docker.njhe09c import synthesis as S


def enriched(case,ctx,phase,ch,w,scaled):
    # Retain C as a control. Add hypothesis identity, relative checkpoint,
    # endpoint and trajectory differences, action semantics and role conditioning.
    f=S.features(case,ctx,phase,ch,w,scaled)
    sides={}
    for side in ('x','y'):
        op=ctx[side]; sf={}; fields=ctx['forecastFields']
        for h in op['referenceForecast']:
            label=str(h['hypothesis']); path=h['checkpoints'][:1] if ch=='short' else h['checkpoints']
            if not path:continue
            for j,k in enumerate(fields,1):
                vals=[(i,float(r[j])) for i,r in enumerate(path) if type(r[j]) in (int,float,bool)]
                if not vals:continue
                v=[x[1] for x in vals];prefix=f'hyp.{label}.{k}'
                for name,x in [('first',v[0]),('last',v[-1]),('change',v[-1]-v[0]),('min',min(v)),('max',max(v))]:sf[prefix+'.'+name]=x
                for i,x in vals:sf[prefix+f'.checkpoint.{i}']=x
        for k in ('meaning','fixedLaw'):
            # These are actual prompt fields. Keep lexical semantics; drop
            # digits/IDs so a coordinate cannot memorize arbitrary entities.
            words=re.findall(r'[a-z]+',json.dumps(op.get(k),sort_keys=True).lower())
            for word in set(words):sf[f'{k}.word.{word}']=float(words.count(word))
        sides[side]=sf;f.update({f'{side}.{k}':v for k,v in sf.items()})
    for k in sides['x'].keys()|sides['y'].keys():
        x,y=(sides[side].get(k,0.) for side in ('x','y'))
        f['difference.'+k]=y-x
    # Pair differences of original pooled coordinates, preserving family.
    for k,v in list(f.items()):
        if k.startswith('x.') and 'y.'+k[2:] in f:f['difference.'+k[2:]]=f['y.'+k[2:]]-v
    role=str(case['role']);kind=str(ctx['x']['order'].get('k'))+'>'+str(ctx['y']['order'].get('k'))
    f['action_pair='+kind]=1.
    for k,v in list(f.items()):
        if k.startswith(('difference.hyp.','forecast.delta.')):
            f[f'role.{role}.{k}']=v
            f[f'action.{kind}.{k}']=v
    S.need(all(math.isfinite(v) for v in f.values()),'NONFINITE_SEMANTIC_FEATURE')
    return f


def split(rows,blocks,prior_seeds,min_train_pairs=100,min_holdout_pairs=20):
    seeds=sorted({b['seed'] for b in blocks}); fresh=[s for s in seeds if s not in prior_seeds]
    S.need(len(seeds)>=5 and len(fresh)>=2,'NEED_FIVE_SEEDS_TWO_UNUSED_BY_C')
    train=[b for b in blocks if b['seed'] not in fresh[-2:]]
    val=[b for b in blocks if b['seed']==fresh[-2]];test=[b for b in blocks if b['seed']==fresh[-1]]
    groups=(train,val,test);idx=tuple(np.array([i for b in group for i in b['indices']],dtype=int) for group in groups)
    S.need(len(set(np.concatenate(idx)))==len(rows) and sum(map(len,idx))==len(rows),'SPLIT_OVERLAP')
    for group,minimum in zip(groups,(min_train_pairs,min_holdout_pairs,min_holdout_pairs)):
        S.need(sum(len(b['pairs']) for b in group)>=minimum,'INSUFFICIENT_DISTINCT_PAIRS')
        S.need({b['stage']['decision']['stage'] for b in group}=={'strategic','execution'},'SPLIT_MISSING_STAGE')
    return groups,idx


def weights(rows,train):
    # Each independent campaign contributes equally; within each campaign
    # each pair contributes equally regardless of channel/scale sample count.
    groups=defaultdict(lambda:defaultdict(list))
    for i in train:groups[rows[i]['seed']][rows[i]['pair']].append(i)
    out=np.zeros(len(rows))
    for pairs in groups.values():
        for ids in pairs.values():out[ids]=1/(len(groups)*len(pairs)*len(ids))
    return out


def vocabulary(rows,train,weight,cap=96):
    # Fit scaling, variance and correlation using train rows only. Avoid a
    # giant dense matrix across all campaigns and thousands of lexical keys.
    y=np.array([r['target'] for r in rows]);direct=np.array([r['directed'] for r in rows]);tr=weight[train]
    obs=defaultdict(list)
    for pos,i in enumerate(train):
        for k,v in rows[i]['features'].items():
            if v:obs[k].append((pos,v))
    ranked=[];seen=set()
    def corr(x,yy,ww):
        ww=ww/ww.sum();x=x-ww@x;yy=yy-ww@yy
        return abs((ww*x)@yy)/(math.sqrt((ww*x)@x*((ww*yy)@yy))+1e-12)
    for k,entries in obs.items():
        x=np.zeros(len(train));pos,values=zip(*entries);x[list(pos)]=values
        bound=max(abs(x));
        if not bound:continue
        x=x/bound
        if np.ptp(x)<1e-12:continue
        # Penalize evidence present in very few independent pairs.
        support=len({(rows[train[i]]['seed'],rows[train[i]]['pair']) for i in pos})
        if support<3:continue
        score=corr(x,y[train,0],tr)
        if y.shape[1]>1:
            mask=direct[train];score=max(score,corr(x[mask],y[train,1][mask],tr[mask]))
        ranked.append((score,k,bound,hashlib.sha256(np.round(x,10).tobytes()).hexdigest()))
    chosen=[]
    for score,k,bound,sig in sorted(ranked,key=lambda r:(-r[0],r[1])):
        if sig in seen:continue
        seen.add(sig);chosen.append((k,bound))
        if len(chosen)>=cap:break
    S.need(bool(chosen),'NO_VARIABLE_FEATURES')
    keys,bounds=map(list,zip(*chosen));raw=np.array([[r['features'].get(k,0.) for k in keys] for r in rows]);z=np.clip(raw/np.array(bounds),-1,1)
    return dict(keys=keys,bounds=bounds,z=z,target=y,directed=direct,clipped=np.abs(raw)>bounds)


def select_terms(v,train,weight,family,dim):
    n=len(v['keys']);pool=[(i,) for i in range(n)]
    if family!='linear':pool.extend((i,i) for i in range(n))
    if family in ('interaction','cubic'):pool.extend(itertools.combinations(range(min(n,24)),2))
    if family=='cubic':pool.extend((i,i,i) for i in range(n))
    # Greedy residual selection: don't spend 64 terms on copies of the same
    # strongest correlated feature. Jointly price neutral and contrast.
    x=S.design(v['z'][train],pool);y=v['target'][train];w=weight[train];x=x-w@x;norm=np.sqrt(w@(x*x));valid=norm>1e-10
    xx=x/np.maximum(norm,1e-10);res=y-w@y;ynorm=np.sqrt(w@(res*res));res=res/np.maximum(ynorm,1e-8);chosen=[]
    for _ in range(min(dim,int(valid.sum()))):
        score=np.max(np.abs(xx.T@(w[:,None]*res)),axis=1);score[~valid]=-1
        j=int(np.argmax(score))
        if score[j]<1e-8:break
        chosen.append(j);valid[j]=False
        a=xx[:,chosen];coef=np.linalg.lstsq(a*np.sqrt(w[:,None]),(y-w@y)/np.maximum(ynorm,1e-8)*np.sqrt(w[:,None]),rcond=1e-6)[0]
        res=(y-w@y)/np.maximum(ynorm,1e-8)-a@coef
    S.need(bool(chosen),'NO_RESIDUAL_TERMS');return [pool[j] for j in chosen]


def fit(v,train,weight,terms,ridge,bits):
    # C's exact fixed point worker ABI. Fit weighted ridge then coordinate
    # refine the integer coefficients against the training target only.
    qx=np.rint(S.design(v['z'],terms)*S.SCALE).astype(np.int64);x=qx.astype(float)/S.SCALE;y=v['target'];ws=[];bs=[];cap=(1<<(bits-1))-1
    for j in range(y.shape[1]):
        tr=train if j==0 else train[v['directed'][train]];w=weight[tr];w=w/w.sum();a=x[tr];b=y[tr,j];m=w@a;ym=w@b;c=a-m
        gram=c.T@(w[:,None]*c)+ridge*np.eye(len(terms));rhs=c.T@(w*(b-ym));q=np.clip(np.rint(np.linalg.solve(gram,rhs)*S.SCALE),-cap,cap)
        for _ in range(8):
            old=q.copy()
            for k in range(len(q)):
                q[k]=np.clip(np.rint((rhs[k]*S.SCALE-gram[k]@q+gram[k,k]*q[k])/gram[k,k]),-cap,cap)
            if np.array_equal(q,old):break
        ws.append(q.astype(np.int64));bs.append(int(round((ym-m@(q/S.SCALE))*S.SCALE**2)))
    ws=np.array(ws);keep=np.any(ws!=0,axis=0);S.need(keep.any(),'EMPTY_QUANTIZED_MODEL');terms=[t for t,k in zip(terms,keep) if k];used=sorted({j for t in terms for j in t});mapping={old:i for i,old in enumerate(used)}
    plan=dict(schema='nanojev.he09c.composition.v1',feature_version=S.VERSION,scale=S.SCALE,features=[v['keys'][i] for i in used],bounds=[v['bounds'][i] for i in used],terms=[[mapping[i] for i in t] for t in terms],weights=ws[:,keep].tolist(),bias=bs,ridge=ridge,requester_nonlinear=any(len(t)>1 for t in terms))
    return plan,qx[:,keep]


def collisions(rows,indices):
    by=defaultdict(list)
    for i in indices:
        r=rows[i];key=json.dumps(r['features'],sort_keys=True,separators=(',',':'));by[hashlib.sha256(key.encode()).hexdigest()].append(r)
    cross=[rr for rr in by.values() if len({(r['seed'],r['pair']) for r in rr})>1]
    diffs=[float(np.max(np.ptp(np.array([r['target'] for r in rr]),axis=0))) for rr in cross]
    return dict(unique_feature_vectors=len(by),cross_pair_collision_groups=len(cross),max_target_span=max(diffs,default=0.),scope='exact feature-vector collision witness, not a general lower bound for unseen states')
