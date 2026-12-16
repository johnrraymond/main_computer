"""SC27M structured-input compositional preference model, offline research only.
The worker language is additive HE: public bias, signed public coefficient,
and encrypted sum. Nonlinear basis lifting, when enabled, is REQUESTER work.
No teacher predictions or game-choice labels enter feature extraction.
"""
from __future__ import annotations
import itertools, math, re, time
from collections import defaultdict
import numpy as np

SCALE=4096
FAMILIES=('linear','quadratic','interaction','cubic')
DIMENSIONS=(8,16,32,64)
RIDGES=(.01,.1,1.,10.)
VERSION='sc27m-structured-basis-v1'

def need(ok,msg):
    if not ok: raise ValueError(msg)

def _path(key):
    return '.'.join('*' if p.isdigit() else p for p in str(key).split('.'))

def features(case,context,phase,channel,w,scaled):
    """Only the information presented by SC27K.requests to Fast-3.
    No case ID, candidate indices, scores, outcome, mathProbabilityX or logits.
    Pool dynamic entity IDs, preserve side and semantic field identity.
    """
    need(w in (120,100,80) and channel in ('phase','short','long'),'FEATURE_SAMPLE_ABI')
    vals=defaultdict(list)
    def put(k,v):
        if isinstance(v,bool): vals[k].append(float(v))
        elif type(v) in (int,float):
            need(math.isfinite(v),'NONFINITE_FEATURE');vals[k].append(float(v))
        elif v is None: vals[k+'.missing'].append(1.)
        elif isinstance(v,str): vals[k+'='+v[:160]].append(1.)
    def walk(prefix,v):
        if isinstance(v,dict):
            for k,z in sorted(v.items()):
                # Do not learn arbitrary map/entity IDs, absolute owner IDs,
                # raw prose or the output of the mathematical chooser.
                if k in ('id','i','j','a','b','owner','meaning','fixedLaw','observedAt'):continue
                walk(prefix+'.'+_path(k),z)
        elif isinstance(v,(list,tuple)):
            put(prefix+'.count',len(v))
            for z in v:walk(prefix+'.item',z)
        else:put(prefix,v)
    put('role',case['role']);put('objective',case['objective'])
    # SC27K's phase-channel prompt is the only one with explicit phase prose.
    put('channel',channel)
    if channel=='phase':put('phase',phase)
    put('sample.W',w/100.)
    now=scaled(context,w)
    walk('observed.fixed',now['fixed']);walk('observed.quantities',now['currentQuantities'])
    fields=list(context['forecastFields'])
    sides={}
    for side in ('x','y'):
        opt=context[side];walk(side+'.order',opt['order'])
        stats=defaultdict(list)
        for hyp in opt['referenceForecast']:
            checkpoints=hyp['checkpoints'][:1] if channel=='short' else hyp['checkpoints']
            for row in checkpoints:
                need(len(row)==len(fields)+1,'FORECAST_FIELD_SHAPE')
                for k,v in zip(fields,row[1:]):
                    if type(v) in (float,int,bool):
                        need(math.isfinite(v),'NONFINITE_FORECAST');stats[k].append(float(v))
            if checkpoints:
                for k,v in zip(fields,checkpoints[-1][1:]):
                    if type(v) in (float,int,bool):put(side+'.forecast.last.'+k,v)
        sides[side]={k:float(np.mean(v)) for k,v in stats.items() if v}
        for k,v in stats.items():
            for lab,fn in [('mean',np.mean),('min',min),('max',max)]:put(side+'.forecast.'+lab+'.'+k,float(fn(v)))
    for k in sides['x'].keys() & sides['y'].keys():put('forecast.delta.'+k,sides['y'][k]-sides['x'][k])
    result={k:float(np.mean(v)) for k,v in vals.items()}
    # Pooled counts retain missing/multiple observations without arbitrary IDs.
    result.update({k+'.count':float(len(v)) for k,v in vals.items() if len(v)>1})
    return result

def samples(stages,row,A,seed):
    """Use exact paired-orientation mean consumed by selected_plus, not both
    individual logits. Fit neutral and directed contrast independently.
    Validate original decisions against exact receipts before compression.
    """
    result=[]; blocks=[]
    for st in stages:
        d=st['decision'];orig=[dict(logits=i['expected']['logits'],inputSHA256=i['expected']['inputSHA256'],labelTokenIDs=i['expected']['labelTokenIDs']) for i in st['items']]
        check=A.parity(st,orig,row);need(check['stage_agreement'] and check['pair_agreements']==check['pairs'] and check['max_probability_error_pp']<1e-6,'ARCHIVED_DECISION_DRIFT')
        block=dict(seed=seed,stage=st,indices=[],pairs={})
        by={}
        for i in st['items']:
            z=i['expected'];k=(z['id'],z['channel'],z['W']);by.setdefault(k,{})[z['arm'],z['reverse']]=i
        for (ident,ch,w),items in sorted(by.items()):
            ctx=st['contexts'][ident];case=ctx['case'];need(set(items) in ({('neutral',False),('neutral',True)},{('neutral',False),('neutral',True),('plus',False),('plus',True)}),'PAIRED_ARM_COVERAGE')
            def margin(arm):
                a,b=items[arm,False]['expected']['logits'];c,e=items[arm,True]['expected']['logits'];return ((a-b)+(e-c))/2
            base=margin('neutral');active=('plus',False) in items;delta=margin('plus')-base if active else 0.
            t=time.perf_counter();f=features(case,ctx['context'],d['phase'],ch,w,A.S.D.scaled);feature_seconds=time.perf_counter()-t
            n=len(result);result.append(dict(features=f,feature_seconds=feature_seconds,target=[base,delta],directed=active,seed=seed,turn=d['turn'],phase=d['phase'],stage=d['stage'],pair=ident,channel=ch,W=w,plain_bytes=sum(len(items['neutral',rev]['request'][0].encode('utf-8')) for rev in (False,True))))
            block['indices'].append(n);block['pairs'].setdefault(ident,[]).append(n)
        blocks.append(block)
    return result,blocks

def signal_samples(rows,blocks):
    """Alternate output boundary: approximate the selected arm's final bounded
    signal, using the same three-scale/channel observations. No claim to
    reproduce individual margins or separately steer other intervention arms.
    """
    out=[];new=[]
    for b in blocks:
        bn=dict(seed=b['seed'],stage=b['stage'],indices=[],pairs={})
        for old in b['stage']['decision']['pairs']:
            t=time.perf_counter();ident=old['id'];rr=[rows[i] for i in b['pairs'][ident]];f={}
            for r in rr:
                for k,v in r['features'].items():f[f"{r['channel']}.{r['W']}.{k}"]=v
            # Preserve pooled observations across scales, but do not introduce
            # teacher logits, calibrated probabilities or action-selection labels.
            # The original math probability stays outside the learned head.
            pooled=defaultdict(list)
            for r in rr:
                for k,v in r['features'].items():pooled[k].append(v)
            f.update({k:float(np.mean(v)) for k,v in pooled.items()})
            n=len(out);first=rr[0];out.append(dict(features=f,feature_seconds=sum(r.get('feature_seconds',0.) for r in rr)+time.perf_counter()-t,target=[old['aggregate']['arms']['plus']['signal']],directed=True,seed=first['seed'],turn=first['turn'],phase=first['phase'],stage=first['stage'],pair=ident,plain_bytes=sum(r['plain_bytes'] for r in rr)))
            bn['indices'].append(n);bn['pairs'][ident]=[n]
        new.append(bn)
    return out,new


def split(rows,blocks):
    """Hold out complete games where possible, otherwise whole later turns.
    Never random-split orientations, scales, pairs or stages.
    """
    seeds=sorted({b['seed'] for b in blocks})
    if len(seeds)>=3:
        train=[b for b in blocks if b['seed'] in seeds[:-2]];val=[b for b in blocks if b['seed']==seeds[-2]];test=[b for b in blocks if b['seed']==seeds[-1]];scope='HELD_OUT_CAMPAIGN_SEED'
    elif len(seeds)==2:
        earlier=[b for b in blocks if b['seed']==seeds[0]];turns=sorted({b['stage']['decision']['turn'] for b in earlier});need(len(turns)>=2,'NEED_TRAIN_VALIDATION_TURNS')
        train=[b for b in earlier if b['stage']['decision']['turn']!=turns[-1]];val=[b for b in earlier if b['stage']['decision']['turn']==turns[-1]];test=[b for b in blocks if b['seed']==seeds[1]];scope='HELD_OUT_CAMPAIGN_SEED'
    else:
        turns=sorted({b['stage']['decision']['turn'] for b in blocks});need(len(turns)>=3,'NEED_THREE_DISTINCT_TURNS')
        train=[b for b in blocks if b['stage']['decision']['turn'] in turns[:-2]];val=[b for b in blocks if b['stage']['decision']['turn']==turns[-2]];test=[b for b in blocks if b['stage']['decision']['turn']==turns[-1]];scope='HELD_OUT_LATER_TURN_SAME_CAMPAIGN'
    for v in (train,val,test):need({b['stage']['decision']['stage'] for b in v}=={'strategic','execution'},'SPLIT_MISSING_STRATEGIC_OR_EXECUTION')
    idx=lambda bs:np.array([i for b in bs for i in b['indices']],dtype=int)
    ti,vi,si=map(idx,(train,val,test));need(len(set(ti)&set(vi))==len(set(ti)&set(si))==len(set(vi)&set(si))==0 and len(ti)+len(vi)+len(si)==len(rows),'SPLIT_OVERLAP')
    return (train,val,test),(ti,vi,si),scope

def _corr(x,y,mask):
    x=x[mask];y=y[mask];x=x-x.mean(axis=0);y=y-y.mean(axis=0)
    return np.abs(x.T@y)/(np.sqrt((x*x).sum(axis=0)*(y*y).sum())+1e-12)

def vocabulary(rows,train):
    # Fit all scaling/selection on training only. Clip is requester work, never
    # a secret-dependent encrypted operation. Missing features are zero.
    keys=sorted({k for i in train for k in rows[i]['features']})
    raw=np.array([[r['features'].get(k,0.) for k in keys] for r in rows]);bound=np.maximum(np.max(np.abs(raw[train]),axis=0),1e-9)
    z=np.clip(raw/bound,-1,1);y=np.array([r['target'] for r in rows]);direct=np.array([r['directed'] for r in rows]);tr=z[train];tt=y[train];mask=direct[train];need(mask.any(),'NO_TRAIN_DIRECTED')
    score=_corr(tr,tt[:,0],np.ones(len(train),bool))
    if tt.shape[1]>1:score=np.maximum(score,_corr(tr,tt[:,1],mask))
    valid=np.where(np.ptp(tr,axis=0)>1e-12)[0];need(len(valid)>0,'NO_VARIABLE_FEATURES')
    ranked=sorted(valid,key=lambda i:(-score[i],keys[i]))[:64]
    return dict(keys=[keys[i] for i in ranked],bounds=bound[ranked].tolist(),z=z[:,ranked],target=y,directed=direct,clipped=np.abs(raw[:,ranked])>bound[ranked])

def design(z,terms):
    return np.column_stack([np.prod(z[:,t],axis=1) for t in terms])

def build_terms(v,train,family,dim):
    n=len(v['keys']);need(family in FAMILIES and n>0,'BASIS_FAMILY')
    pool=[(i,) for i in range(n)]
    if family in ('quadratic','interaction','cubic'):pool += [(i,i) for i in range(n)]
    if family in ('interaction','cubic'):pool += list(itertools.combinations(range(min(n,24)),2))
    if family=='cubic':pool += [(i,i,i) for i in range(n)]
    z=design(v['z'][train],pool);y=v['target'][train];mask=v['directed'][train]
    scores=_corr(z,y[:,0],np.ones(len(train),bool))
    if y.shape[1]>1:scores=np.maximum(scores,_corr(z,y[:,1],mask))
    valid=np.where(np.ptp(z,axis=0)>1e-12)[0]
    ranked=sorted(valid,key=lambda i:(-scores[i],pool[i]))[:dim]
    return [pool[i] for i in ranked]

def fit(v,train,terms,ridge):
    need(terms and ridge>0,'FIT_PLAN');z=design(v['z'],terms);qx=np.rint(z*SCALE).astype(np.int64);x=qx.astype(float)/SCALE
    y=v['target'];weights=[];bias=[]
    for j in range(y.shape[1]):
        tr=train if j==0 else train[v['directed'][train]];a=x[tr];b=y[tr,j];mean=a.mean(axis=0);ym=b.mean();center=a-mean
        w=np.linalg.solve(center.T@center+ridge*len(tr)*np.eye(len(terms)),center.T@(b-ym));bias.append(float(ym-mean@w));weights.append(w)
    qw=np.rint(np.asarray(weights)*SCALE);qb=np.rint(np.asarray(bias)*SCALE*SCALE);need(np.isfinite(qw).all() and np.isfinite(qb).all() and np.max(np.abs(qw))<2**31 and np.max(np.abs(qb))<2**50,'COEFFICIENT_RANGE')
    # Remove features with zero coefficients for both outputs.
    keep=np.any(qw!=0,axis=0);need(keep.any(),'EMPTY_QUANTIZED_MODEL')
    terms=[list(t) for t,k in zip(terms,keep) if k];qw=qw[:,keep].astype(np.int64);qx=qx[:,keep]
    used=sorted({j for t in terms for j in t});mapping={old:i for i,old in enumerate(used)}
    plan=dict(schema='nanojev.he09c.composition.v1',feature_version=VERSION,scale=SCALE,features=[v['keys'][i] for i in used],bounds=[v['bounds'][i] for i in used],terms=[[mapping[i] for i in t] for t in terms],weights=qw.tolist(),bias=qb.astype(np.int64).tolist(),ridge=ridge,requester_nonlinear=any(len(t)>1 for t in terms))
    return plan,qx

def encode(plan,rows):
    raw=np.array([[r['features'].get(k,0.) for k in plan['features']] for r in rows]);z=np.clip(raw/np.asarray(plan['bounds']),-1,1)
    return np.rint(design(z,plan['terms'])*plan['scale']).astype(np.int64)

def clear_integer(plan,qx):
    return np.asarray(qx,dtype=np.int64)@np.asarray(plan['weights'],dtype=np.int64).T+np.asarray(plan['bias'],dtype=np.int64)

def clear(plan,qx):return clear_integer(plan,qx).astype(float)/plan['scale']**2

def evaluate(rows,blocks,pred,row,A,mode='margin'):
    """Exact existing SC27 reducer and chooser. Orientation symmetrization
    is exact at its boundary, not a claim of per-orientation logit parity.
    """
    out=[];pair_rows=[];raw_errors=[];contrast_errors=[];signs=[];signal_errors=[]
    for block in blocks:
        st=block['stage'];d=st['decision'];new=[];pair_ok=0;err=0.
        for old in d['pairs']:
            ident=old['id'];rs={}
            for i in block['pairs'][ident] if mode=='margin' else []:
                s=rows[i];base,delta=map(float,pred[i]);need(math.isfinite(base) and math.isfinite(delta),'NONFINITE_COMPOSITION')
                raw_errors.append(abs(base-s['target'][0]));
                if s['directed']:
                    contrast_errors.append(abs(delta-s['target'][1]));signs.append((delta>0)==(s['target'][1]>0))
                for arm,m in [('neutral',base),('plus',base+delta)]:
                    if arm=='plus' and not s['directed']:continue
                    for rev in (False,True):rs[s['channel'],s['W'],arm,rev]={'logits':[(-1 if rev else 1)*m/2,(1 if rev else -1)*m/2]}
            c=st['contexts'][ident]['case']
            if mode=='signal':
                sig=float(pred[block['pairs'][ident][0],0]);need(math.isfinite(sig),'NONFINITE_SIGNAL');v=A.S.D.bounded_signal(c['mathProbabilityX'],max(-1.,min(1.,sig)))
            else:v=A.selected_plus(c,row,d['phase'],rs)
            signal_errors.append(abs(v['signal']-old['aggregate']['arms']['plus']['signal']))
            target=old['aggregate']['arms']['plus']['probabilityY'];p=v['probabilityY'];error=abs(p-target)*100;ok=(p>.5)==(target>.5);err=max(err,error);pair_ok+=ok;new.append(dict(c,aggregate={'arms':{'plus':v}}));pair_rows.append(dict(seed=block['seed'],turn=d['turn'],stage=d['stage'],pair=ident,probability_y=p,reference_probability_y=target,error_pp=error,agreement=ok))
        choice=A.A.choose({p['yIndex']:p['yScore'] for p in new},d['anchor'],new,'plus');out.append(dict(seed=block['seed'],turn=d['turn'],actor=d['actor'],stage=d['stage'],selected=choice,reference=d['selected'],agreement=choice==d['selected'],pairs=len(new),pair_agreements=pair_ok,max_probability_error_pp=err))
    need(bool(out),'NO_EVALUATION_STAGES')
    return dict(stages=out,stage_agreement=sum(x['agreement'] for x in out),stage_count=len(out),pair_agreement=sum(x['pair_agreements'] for x in out),pairs=sum(x['pairs'] for x in out),max_probability_error_pp=max(x['error_pp'] for x in pair_rows),mean_probability_error_pp=float(np.mean([x['error_pp'] for x in pair_rows])),neutral_margin_mae=float(np.mean(raw_errors)) if raw_errors else None,max_signal_error=max(signal_errors),max_requested_shift_error_pp=50*max(signal_errors),mean_signal_error=float(np.mean(signal_errors)),directed_contrast_mae=float(np.mean(contrast_errors)) if contrast_errors else None,directed_contrast_sign_agreements=sum(signs),directed_contrast_count=len(signs),pair_rows=pair_rows)

def accepted(m,limit):
    # Saturated probabilities can agree while neural influence is wrong.
    # Apply the same pp tolerance to the unclipped requested shift.
    return m['stage_agreement']==m['stage_count'] and m['pair_agreement']==m['pairs'] and m['max_probability_error_pp']<=limit and m['max_requested_shift_error_pp']<=limit
