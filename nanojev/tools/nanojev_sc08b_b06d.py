"""B06D: bounded, paired commerce reconstruction; never dispatch approximate actions.
Actual online acquisition precedes exhaustive reference completion. Resume at sealed group boundaries.
"""
from __future__ import annotations
import argparse, math, os, random, time, collections
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_b06c as C
from tools import nanojev_sc08b_b06 as P
from tools import nanojev_sc08b_competitive as B
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import sc08b_exact_cache as E
from tools import sc08b_runtime as U

SCHEMA='sc08b.b06d.v1'
FRACTIONS=(.125,.25,.5)

def emit(*a):print('SC08B06D',*a,flush=True)

def distances(x):
    # Avoid O(N^2*d) intermediate storage.
    a=np.sum(x*x,axis=1);return np.sqrt(np.maximum(0,a[:,None]+a[None,:]-2*x@x.T))

def adaptive(x, oracle, seed, method='nearest', cap=.25, initial=.125, batch=4):
    """Online policy only receives labels it actually requests. LOO errors are
    acquisition heuristics, NOT certified confidence bounds. Cap never implies proof.
    """
    n=len(x);budget=min(n,max(2,math.ceil(n*cap)));k=min(budget,max(2,math.ceil(n*initial)))
    if n<3 or not 0<initial<=cap<=1 or batch<1:raise ValueError('ADAPTIVE_CONFIG')
    start=time.perf_counter();d=distances(x);rng=random.Random(seed);observed={};trace=[]
    def acquire(indices):
        for i in indices:
            if i in observed:raise ValueError('DUPLICATE_ACQUISITION')
            val=float(oracle(i))
            if not math.isfinite(val):raise ValueError('NONFINITE_ORACLE')
            observed[i]=val
    first=rng.sample(range(n),k);acquire(first)
    while True:
        train=list(observed);y=np.asarray(list(observed.values()));best=max(train,key=lambda i:(observed[i],-i));held=[i for i in range(n) if i not in observed]
        if not held:reason='EXHAUSTIVE';break
        # Held-out residuals on sampled points only; no reference access.
        sd=d[np.ix_(train,train)].copy();np.fill_diagonal(sd,np.inf)
        nearest=sd.argmin(axis=1);local=np.abs(y-y[nearest]);loo=float(local.max())
        if method=='ridge':
            z=x[train];gram=z@z.T;inv=np.linalg.inv(gram+.1*np.eye(len(train)))
            # Center fixed to sampled mean; this is a local residual proxy, not strict LOO.
            alpha=inv@(y-y.mean());loo=float(np.max(np.abs(alpha/np.diag(inv))))
        estimates=C.predict(x,train,y,method);dist=d[np.ix_(held,train)].min(axis=1)
        scale=max(float(np.median(sd.min(axis=1))),1e-9)
        upper=estimates[held]+max(loo,1e-12)*(1+np.minimum(dist/scale,4))
        ranked=sorted(range(len(held)),key=lambda j:(-upper[j],-dist[j],held[j]))
        trace.append({'calls':len(train),'best':best,'bestScore':observed[best],'residualProxy':loo,'maxHeuristicUpper':float(upper.max()),'maxNearestDistance':float(dist.max())})
        if float(upper.max())<observed[best]:reason='HEURISTIC_SEPARATION_NOT_PROOF';break
        if len(train)>=budget:reason='BUDGET_CAP_UNRESOLVED';break
        acquire([held[j] for j in ranked[:min(batch,budget-len(train))]])
    return {'order':list(observed),'observedScores':list(observed.values()),'choice':best,'stop':reason,'trace':trace,'seconds':time.perf_counter()-start,'budget':budget,'method':method}

def assess(policy,scores):
    n=len(scores);best=max(range(n),key=lambda i:(scores[i],-i));chosen=policy['choice']
    if any(scores[i]!=s for i,s in zip(policy['order'],policy['observedScores'])):raise H.Blocked('ACQUISITION_REFERENCE_DRIFT')
    return {**policy,'referenceChoice':best,'sameArgmax':chosen==best,'regret':float(scores[best]-scores[chosen]),'referenceMargin':U.decision_margin(scores),'exactCalls':len(policy['order']),'referenceCalls':n,'forwardReduction':n/len(policy['order'])}

def local_geometry(x,scores):
    # Descriptive score variation and slope changes on a nearest-neighbor graph.
    # Discrete candidate space; no claim of a differentiable Hessian.
    d=distances(x);np.fill_diagonal(d,np.inf);y=np.asarray(scores);i=np.arange(len(y));j=d.argmin(axis=1);dd=d[i,j];delta=np.abs(y-y[j]);valid=dd>1e-9
    slopes=np.zeros(len(y));slopes[valid]=(y[j[valid]]-y[valid])/dd[valid]
    k=np.argsort(d,axis=1)[:,1];dk=d[i,k];v=valid&(dk>1e-9)
    curvature=np.abs((y[k[v]]-y[v])/dk[v]-slopes[v])
    return {'medianNearestScoreDifference':float(np.median(delta)),'maxNearestScoreDifference':float(delta.max()),'zeroDistancePairs':int((~valid).sum()),'medianLocalSlopeChange':float(np.median(curvature)) if len(curvature) else None,'maxLocalSlopeChange':float(curvature.max()) if len(curvature) else None}

def offline_trials(features,scores,seed,repeats):
    rows=[];n=len(scores)
    for repeat in range(repeats):
        s=seed+repeat
        for fraction in FRACTIONS:
            k=max(2,min(n-2,math.ceil(n*fraction)))
            for space in ('tokens','game','joint'):
                for sampler in ('random','farthest'):
                    for method in ('random-recheck','nearest','ridge'):
                        r=C.trial(features[space],scores,k,2,s,sampler,method)
                        rows.append(dict(space=space,sampler=sampler,method=method,fraction=fraction,repeat=repeat,**r))
        for method in ('nearest','ridge'):
            for cap in (.25,.5):
                policy=adaptive(features['tokens'],lambda i:scores[i],s,method,cap)
                rows.append(dict(space='tokens',sampler='adaptive',fraction=cap,repeat=repeat,**assess(policy,scores)))
    return rows

def summarize(groups):
    buckets=collections.defaultdict(list)
    for g in groups:
        for r in g['trials']:buckets[(r['space'],r['sampler'],r['method'],r['fraction'])].append((g['id'],r))
    rows=[]
    for key,items in sorted(buckets.items()):
        per=collections.defaultdict(list)
        for gid,r in items:per[gid].append(r)
        rates={gid:sum(r['sameArgmax'] for r in v)/len(v) for gid,v in per.items()};rs=[r for _,r in items]
        rows.append(dict(space=key[0],sampler=key[1],method=key[2],fraction=key[3],contexts=len(per),trials=len(rs),contextRates=rates,exactChoiceRate=float(np.mean(list(rates.values()))),worstContextRate=min(rates.values()),maxRegret=max(r['regret'] for r in rs),meanRegret=float(np.mean([r['regret'] for r in rs])),forwardReduction=sum(r['referenceCalls'] for r in rs)/sum(r['exactCalls'] for r in rs)))
    return rows

def paired(groups):
    result=[];by={(g['seed'],g['actor'],g['variant']):g for g in groups}
    for (seed,actor,variant),g in by.items():
        if variant!='base' or (seed,actor,'mutant') not in by:continue
        m=by[seed,actor,'mutant'];b=g['referenceScores'];s=m['referenceScores']
        if g['candidateKeys']!=m['candidateKeys'] or g['stateHash']!=m['stateHash']:raise H.Blocked('UNMATCHED_MUTATION_PAIR')
        orig=g['online']['referenceChoice']!=m['online']['referenceChoice'];trial=g['online']['choice']!=m['online']['choice']
        result.append({'seed':seed,'actor':actor,'maxAffixScoreDelta':max(abs(x-y) for x,y in zip(b,s)),'referenceActionChanged':orig,'adaptiveActionChanged':trial,'changeIndicatorPreserved':orig==trial,'bothExact':g['online']['sameArgmax'] and m['online']['sameArgmax']})
    return result

def group_run(head,N,view,conditioning,seed,actor,variant,repeats,minimum):
    candidates=view['candidates'];n=len(candidates)
    if n<minimum:raise H.Blocked(f'INSUFFICIENT_LEGAL_CANDIDATES {n} < {minimum}')
    start=time.perf_counter();body=N.tok_ids(head.tok,conditioning);cases=[{'id':f'b06d-{seed}-{actor}-{variant}-{i}','population':'game','prompt':B.prompt(view,c)} for i,c in enumerate(candidates)]
    ids=[N.native_ids(head.tok,c['prompt'],body,0,special=True,max_length=head.max_length) for c in cases];features=C.feature_matrix(candidates,ids);prep=time.perf_counter()-start
    rows={};times={}
    def evaluate(i):
        if i in rows:raise ValueError('REPEATED_REFERENCE_CALL')
        r,seconds=C.timing(head,lambda:P.evaluate(head,[cases[i]],body));score,activation=r[0];E.validate_result(score,activation);rows[i]=(score,activation);times[i]=seconds
        if len(rows)%20==0 or len(rows)==n:emit('EVAL',seed,actor,variant,len(rows),n)
        return score
    # Actual online acquisition. Only this callable knows the model; remaining labels do not exist yet.
    online=adaptive(features['tokens'],evaluate,seed,'nearest',.25)
    online_elapsed=online['seconds'];online_calls=len(rows);emit('ONLINE',seed,actor,variant,online_calls,n,online['stop'])
    for i in range(n):
        if i not in rows:evaluate(i)
    scores=[rows[i][0] for i in range(n)]
    # Check restored sequential determinism at both ends of candidate set.
    for i in (0,n-1):
        check,_=C.timing(head,lambda:P.evaluate(head,[cases[i]],body))
        if not P.exact(check[0],rows[i]):raise H.Blocked('REFERENCE_REPEAT_DRIFT')
    online=assess(online,scores);online.update(onlineSeconds=online_elapsed,sharedPreparationSeconds=prep,referenceForwardSeconds=sum(times.values()),observedCostRatio=(prep+sum(times.values()))/(prep+online_elapsed),timingQualification='FULL_REFERENCE_MEASURED_AS_DISJOINT_FORWARD_SUM_NOT_SEPARATE_WALL_RUN')
    return {'id':f'{seed}-{actor}-{variant}','seed':seed,'actor':actor,'variant':variant,'role':view['observation']['actor']['role'],'legalCandidates':n,'stateHash':view['stateHash'],'conditioningHash':H.digest(conditioning),'inputHashes':[E.digest(x) for x in ids],'candidateKeys':[c['key'] for c in candidates],'referenceScores':scores,'activationHashes':[E.digest(rows[i][1]) for i in range(n)],'forwardSeconds':[times[i] for i in range(n)],'online':online,'geometry':{k:local_geometry(x,scores) for k,x in features.items()},'trials':offline_trials(features,scores,seed,repeats),'repeatExact':True}

def run(a):
    from tools import nanojev_ai15_native as N
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    d,_,_=H.read_fixture();fixture=B.read(a.fixture);source=B.source_check();source.update({Path(m.__file__).name:B.sha(m.__file__) for m in (C,P,E,U)});source['b06d']=B.sha(__file__)
    out=a.root;ctx,ref=B.native_head(a);reportpath=out/'report.json'
    with ctx as head:
        strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
        if strip(head.identity)!=strip(ref):raise H.Blocked('WIDE_LINEAGE_MISMATCH')
        execution=U.configure(head,a.context,1);ns=E.digest(E.namespace(head))
        manifest={'schema':SCHEMA,'sources':source,'fixture':fixture,'dictionaryHash':H.digest(d),'headIdentity':head.identity,'namespace':ns,'execution':execution,'seeds':a.seeds,'actors':a.actors,'repeats':a.repeats,'minimum':a.min_candidates,'variants':['base','mutant'],'onlinePolicy':{'method':'nearest','cap':.25,'initial':.125,'batch':4},'admission':'NONE'}
        mp=out/'manifest.json'
        if mp.exists():
            if B.read(mp)!=manifest:raise H.Blocked('RESUME_MANIFEST_DRIFT')
        else:H.write(mp,manifest)
        groups=[];total=len(a.seeds)*len(a.actors)*2
        def save(status):H.write(reportpath,{'schema':SCHEMA,'status':status,'manifestHash':H.digest(manifest),'qualification':'ISOLATED_RAW_COMMERCE_NOT_CAMPAIGN','reconstructionAdmission':'NONE','independentUniverseSeeds':len(a.seeds),'completedContexts':len(groups),'plannedContexts':total,'groups':groups,'aggregate':summarize(groups),'paired':paired(groups),'limitations':['Paired affixes and repeated draws within one universe are dependent.','Online timing compares measured acquired subset with sum of disjoint exhaustive forward timings, not independent full wall runs.','Residual proxy is not a guaranteed bound; no gameplay dispatch.','Raw initial-state commerce only; completion and evolved states unqualified.']})
        for seed in a.seeds:
            design=B.make_design(d,seed,10,True);state=B.game({'op':'start','seed':design['gameSeeds'][0],'fixture':fixture},out)['state']
            for actor in a.actors:
                view=B.game({'op':'inspect','state':state,'actor':actor},out)
                if view['observation']['actor']['role']!='commerce':raise H.Blocked('EXPECTED_COMMERCE_ACTOR')
                for variant in ('base','mutant'):
                    gid=f'{seed}-{actor}-{variant}';path=out/'groups'/f'{gid}.json';cond=B.raw(design[variant]);binding=H.digest({'manifest':manifest,'id':gid,'stateHash':view['stateHash'],'conditioning':cond})
                    if path.exists():
                        saved=B.read(path);g=saved['group']
                        if saved['binding']!=binding or saved['digest']!=H.digest(g) or g['id']!=gid:raise H.Blocked('GROUP_CHECKPOINT_DRIFT')
                        emit('RESUMED',gid)
                    else:
                        emit('REFERENCE',gid,len(view['candidates']));g=group_run(head,N,view,cond,seed,actor,variant,a.repeats,a.min_candidates)
                        H.write(path,{'binding':binding,'digest':H.digest(g),'group':g})
                    groups.append(g);save('RUNNING');emit('GROUP_COMPLETE',gid,len(groups),total,g['online']['sameArgmax'],g['online']['forwardReduction'],g['online']['observedCostRatio'])
        save('COMPLETE');emit('COMPLETE',reportpath)
    return 0

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--fixture',type=Path,required=True);p.add_argument('--seeds',nargs='+',type=int,default=[101,173]);p.add_argument('--actors',nargs='+',type=int,default=[5]);p.add_argument('--repeats',type=int,default=5);p.add_argument('--min-candidates',type=int,default=100);p.add_argument('--context',type=int,default=2048);p.add_argument('--threads',type=int,default=2);p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--ai16-plan',type=Path,default=B.PLAN)
    a=p.parse_args(argv)
    if len(set(a.seeds))!=len(a.seeds) or len(set(a.actors))!=len(a.actors) or not 1<=a.repeats<=30 or any(not 0<=i<36 for i in a.actors) or min(a.context,a.threads)<1 or a.min_candidates<4:p.error('invalid experiment configuration')
    with H.lock(a.root):
        try:return run(a)
        except KeyboardInterrupt:emit('INTERRUPTED',a.root,'completed group receipts retained');return 130
        except Exception as e:emit('FAILED',type(e).__name__,str(e));H.write(a.root/'failure.json',{'type':type(e).__name__,'error':str(e)});return 1

if __name__=='__main__':raise SystemExit(main())
