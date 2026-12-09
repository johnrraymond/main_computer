"""B06C: exact-cache workload witness, synchronized profiling and held-out score reconstruction.
No approximate decision enters research campaigns. Raw conditioning, frozen Wide, real fixture.
"""
from __future__ import annotations
import argparse, collections, contextlib, math, os, random, time
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_b06 as P
from tools import nanojev_sc08b_competitive as B
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import sc08b_runtime as U
from tools import sc08b_exact_cache as E


def emit(*args): print('SC08B06C', *args, flush=True)


def timing(head, fn):
    P.synchronize(head); start=time.perf_counter(); value=fn(); P.synchronize(head)
    return value,time.perf_counter()-start


def feature_matrix(candidates, ids):
    """Only pre-decision game projections and actual token IDs; no oracle or prose parsing.
    Two views: numeric game geometry, and sparse token-count geometry. Normalize each
    block using unlabeled candidate features only. All candidates retained.
    """
    if len(candidates)!=len(ids) or not ids: raise ValueError('FEATURE_COUNT')
    numeric=np.asarray([np.asarray(c['outcomes'],dtype=float).reshape(-1) for c in candidates])
    if not np.isfinite(numeric).all(): raise ValueError('NONFINITE_FEATURE')
    # Remove common prefix for geometry only, never for model inference.
    prefix=P.A.prefix_length(ids)
    counts=[collections.Counter(x[prefix:]) for x in ids]
    vocab=sorted(set().union(*(x.keys() for x in counts)))
    tokens=np.asarray([[c.get(k,0) for k in vocab] for c in counts],dtype=float)
    def scale(x):
        x=x-x.mean(axis=0); sd=x.std(axis=0); x=x/np.where(sd>1e-12,sd,1.)
        return x/max(1,math.sqrt(x.shape[1]))
    g,t=scale(numeric),scale(tokens)
    return {'game':g,'tokens':t,'joint':np.concatenate((g,t),axis=1)}


def sample_indices(x,k,seed,method):
    n=len(x)
    if not 1<=k<n: raise ValueError('SAMPLE_BUDGET')
    rng=random.Random(seed)
    if method=='random': return rng.sample(range(n),k)
    if method!='farthest': raise ValueError('UNKNOWN_SAMPLER')
    chosen=[rng.randrange(n)]; d=np.sum((x-x[chosen[0]])**2,axis=1)
    while len(chosen)<k:
        d[chosen]=-1; j=int(np.argmax(d)); chosen.append(j)
        d=np.minimum(d,np.sum((x-x[j])**2,axis=1))
    return chosen


def predict(x,train,labels,method):
    """Only sampled labels are passed into the predictor; held-out labels inaccessible."""
    z=x[train]; y=np.asarray(labels,dtype=float)
    if len(y)!=len(train) or not np.isfinite(y).all(): raise ValueError('TRAIN_LABELS')
    if method in ('mean','random-recheck'): result=np.full(len(x),y.mean())
    elif method=='nearest':
        d=((x[:,None,:]-z[None,:,:])**2).sum(axis=2); result=y[d.argmin(axis=1)]
    elif method=='ridge':
        # Dual ridge, fixed regularization; no held-out-label hyperparameter tuning.
        center=y.mean(); gram=z@z.T; result=center+x@z.T@np.linalg.solve(gram+.1*np.eye(len(train)),y-center)
    else: raise ValueError('UNKNOWN_PREDICTOR')
    result[train]=y
    return result


def trial(x, scores, k, rerank, seed, sampler, method):
    """Simulated budgeted inference with fixed sampled training and exact top-k recheck.
    Full reference labels used only by evaluator, never for acquisition/model fitting.
    """
    start=time.perf_counter(); train=sample_indices(x,k,seed,sampler); trainset=set(train)
    estimates=predict(x,train,[scores[i] for i in train],method)
    held=[i for i in range(len(scores)) if i not in trainset]
    selected=(random.Random(seed+104729).sample(held,rerank) if method=='random-recheck' else sorted(held,key=lambda i:(-estimates[i],i))[:rerank])
    observed=sorted(train+selected); compute=time.perf_counter()-start
    # Oracle labels enter here only for validation and simulated exact rechecks.
    best=max(range(len(scores)),key=lambda i:scores[i]); chosen=max(observed,key=lambda i:scores[i])
    pred=max(range(len(scores)),key=lambda i:estimates[i]); error=np.abs(estimates[held]-np.asarray(scores)[held])
    return {'sample':train,'exactRechecks':selected,'exactCalls':len(observed),'referenceCalls':len(scores),
            'heldOutCount':len(held),'heldOutMAE':float(error.mean()),'heldOutMaxError':float(error.max()),
            'predictedArgmax':int(pred),'referenceArgmax':best,'verifiedChoice':chosen,'sameArgmax':chosen==best,
            'oracleInVerifiedSet':best in observed,'regret':float(scores[best]-scores[chosen]),
            'referenceMargin':U.decision_margin(scores),'selectionSeconds':compute,
            'forwardReduction':len(scores)/len(observed)}


def bakeoff(x, scores, seed, repeats):
    n=len(scores); rows=[]
    if n<4:return rows
    for fraction in (.125,.25,.5):
        k=max(2,min(n-2,math.ceil(n*fraction))); rerank=min(2,n-k-1)
        for s in range(repeats):
            for space,features in x.items():
                for sampler in ('random','farthest'):
                    for method in ('random-recheck','mean','nearest','ridge'):
                        r=trial(features,scores,k,rerank,seed+s,sampler,method)
                        rows.append(dict(space=space,sampler=sampler,method=method,fraction=fraction,repeat=s,**r))
    return rows


def aggregate(rows):
    groups=collections.defaultdict(list)
    for r in rows: groups[(r['space'],r['sampler'],r['method'],r['fraction'])].append(r)
    return [dict(space=k[0],sampler=k[1],method=k[2],fraction=k[3],trials=len(v),
                 exactChoiceRate=sum(r['sameArgmax'] for r in v)/len(v),
                 meanRegret=float(np.mean([r['regret'] for r in v])),maxRegret=max(r['regret'] for r in v),
                 meanHeldOutMAE=float(np.mean([r['heldOutMAE'] for r in v])),
                 meanForwardReduction=float(np.mean([r['forwardReduction'] for r in v]))) for k,v in sorted(groups.items())]


def profile_stages(head,case,body):
    from tools import nanojev_ai15_native as N
    from tools import nanojev_qwen_c0_compressive_train as C
    # Whole predict with instrumented, synchronized non-overlapping stages.
    stages=collections.defaultdict(float); orig_ids=N.native_ids; orig_eval=C.eval_heads; handles=[]
    def wrap(fn,key):
        def wrapped(*args,**kwargs):
            value,seconds=timing(head,lambda:fn(*args,**kwargs));stages[key]+=seconds;return value
        return wrapped
    starts=[]
    def before(*_): P.synchronize(head); starts.append(time.perf_counter())
    def after(*_): P.synchronize(head); stages['modelForward']+=time.perf_counter()-starts.pop()
    try:
        N.native_ids=wrap(orig_ids,'tokenConstruction'); C.eval_heads=wrap(orig_eval,'numericalReadoutIncludingTransfer')
        handles.append(head.model.register_forward_pre_hook(before)); handles.append(head.model.register_forward_hook(after))
        row,total=timing(head,lambda:P.evaluate(head,[case],body))
        return dict(stages,total=total,unattributed=max(0.,total-sum(stages.values()))),row[0]
    finally:
        N.native_ids=orig_ids; C.eval_heads=orig_eval
        for h in handles:h.remove()


@contextlib.contextmanager
def last_logits_only(head):
    # Keep the native Wide.predict path; request only the unused final-token vocabulary
    # logits rather than all logits. Actual PEFT/Qwen support verified at runtime.
    def pre(module,args,kwargs):return args,{**kwargs,'logits_to_keep':1}
    handle=head.model.register_forward_pre_hook(pre,with_kwargs=True)
    try:yield
    finally:handle.remove()


@contextlib.contextmanager
def game_overhead():
    # Nested phases are explicitly reported, never added together as disjoint costs.
    stats=collections.defaultdict(float); originals={k:getattr(B,k) for k in ('game','append')}
    def wrap(fn,name):
        def measured(*args,**kwargs):
            start=time.perf_counter()
            try:return fn(*args,**kwargs)
            finally:
                stats[name+'Seconds']+=time.perf_counter()-start
                stats[name+'Calls']+=1
        return measured
    try:
        for name,fn in originals.items():setattr(B,name,wrap(fn,name))
        yield stats
    finally:
        for name,fn in originals.items():setattr(B,name,fn)


def reuse_prefix(head,design,fixture,out,cache_root,steps):
    """Actual first N actor actions in each matched branch; no full game fitness claim."""
    ns,identity_seconds=timing(head,lambda:E.namespace(head)); result=[]; all_inputs=[]
    with E.ExactCache(cache_root,ns) as cache:
        cache.require_qualification()
        with E.bind(head,cache),game_overhead() as overhead:
            for cohort,seed in enumerate(design['gameSeeds'][:2]):
                initial=B.game({'op':'start','seed':seed,'fixture':fixture},out)['state'];seat=cohort%6
                enemy={p:B.raw(design['enemies'][cohort*5+i]) for i,p in enumerate(p for p in range(6) if p!=seat)}
                for variant in ('base','mutant'):
                    state=initial; before=dict(cache.stats); prior_overhead=dict(overhead); branch=[]; start=time.perf_counter(); decision_seconds=0.
                    for actor in range(steps):
                        p=state['actors'][actor]['p'];cond=B.raw(design[variant]) if p==seat else enemy[p]
                        state,rec=B.execute_decision(head,state,actor,cond,out,f'reuse-c{cohort}-{variant}-a{actor}')
                        branch.extend(rec['decision']['inputs']);all_inputs.extend(rec['decision']['inputs']);decision_seconds+=rec['decision']['evaluationSeconds']
                    row={'cohort':cohort,'variant':variant,'seat':seat,'actions':steps,'inputHashes':branch,
                         'seconds':time.perf_counter()-start,'decisionEvaluationSeconds':decision_seconds,'overhead':{k:v-prior_overhead.get(k,0.) for k,v in overhead.items()},'cacheStats':{k:cache.stats[k]-before[k] for k in before},'finalDigest':H.digest(state)}
                    result.append(row);H.write(out/'reuse-progress.json',{'branches':result});emit('REUSE',cohort,variant,row['cacheStats'])
        stats=dict(cache.stats)
    return {'qualification':'MATCHED_ACTUAL_GAME_PREFIX_NOT_COMPLETE_ROUND_OR_FITNESS','branches':result,'cacheStats':stats,
            'namespace':E.digest(ns),'identitySeconds':identity_seconds,'inputCalls':len(all_inputs),'uniqueInputs':len(set(all_inputs)),
            'withinExperimentRepeatedInputs':len(all_inputs)-len(set(all_inputs)),
            'withinExperimentRepeatFraction':1-len(set(all_inputs))/len(all_inputs) if all_inputs else None}


def audit_study(study):
    """Read committed checkpoint records, never retry logs. Input digests are only a
    reuse opportunity estimate, not a historical cache namespace qualification.
    The stopped study is not modified; first checkpoint's initial link is not replayed.
    """
    study=Path(study); plan=B.read(study/'plan.json');manifest=B.read(study/'manifest.json')
    if manifest['planHash']!=H.digest(plan):raise H.Blocked('AUDIT_PLAN_DRIFT')
    identity=B.read(study/'head-identity.json') if (study/'head-identity.json').exists() else None
    groups=collections.defaultdict(list);campaigns=[]
    for task in plan['tasks']:
        folder=study/'transitions'/task['id']; camps=folder/'campaigns'
        if not camps.exists():continue
        report=B.read(folder/'research-report.json')
        if identity is None or report['headIdentity']!=identity:raise H.Blocked('AUDIT_HEAD_DRIFT')
        group=H.digest({'head':identity,'execution':report['execution'],'sources':manifest['sources']})
        for camp in sorted(camps.iterdir()):
            if not camp.is_dir():continue
            previous=None;binding=None;inputs=[];actions=0
            for i,path in enumerate(sorted(camp.glob('step-*.json')),1):
                ck=B.read(path)
                if path.name!=f'step-{i:08d}.json' or ck['step']!=i or H.digest(ck['state'])!=ck['stateDigest'] or (previous is not None and (ck['previousHash']!=previous or ck['binding']!=binding)):
                    raise H.Blocked('AUDIT_CHECKPOINT_CHAIN_DRIFT '+str(path))
                previous=ck['stateDigest'];binding=ck['binding']
                if ck['kind']=='tick':continue
                if ck['kind']!='action':raise H.Blocked('AUDIT_UNKNOWN_STEP_KIND')
                decision=ck['receipt']['decision'];h=decision['inputs']
                if not h or len(h)!=len(decision['keys']) or len(h)!=len(decision['scores']) or any(not isinstance(v,str) or len(v)!=64 or any(c not in '0123456789abcdef' for c in v) for v in h):raise H.Blocked('AUDIT_INPUT_DIGEST_DRIFT')
                inputs.extend(h);actions+=1
            groups[group].extend(inputs)
            campaigns.append({'task':task['id'],'campaign':camp.name,'identityGroup':group,'actions':actions,'candidateCalls':len(inputs),'uniqueInputs':len(set(inputs)),'completeFilePresent':(camp/'complete.json').exists()})
    return {'qualification':'READ_ONLY_COMMITTED_INPUT_DIGEST_CENSUS_NOT_CACHE_ADMISSION','study':str(study.resolve()),'planHash':manifest['planHash'],'campaigns':campaigns,
            'groups':[{'identityGroup':k,'candidateCalls':len(v),'uniqueInputs':len(set(v)),'repeatedInputs':len(v)-len(set(v)),
                       'repeatFraction':1-len(set(v))/len(v) if v else None} for k,v in sorted(groups.items())],
            'limitations':['Only committed actions, not interrupted or duplicate JSONL attempts.','Initial checkpoint link and game outcomes are not independently replayed.','Stored input digests and declared identities estimate exact reuse; not proof of a common B06 cache namespace.']}


def run(a):
    from tools import nanojev_ai15_native as N
    out=a.root;fixture=B.read(a.fixture) if a.fixture else {};d,_,_=H.read_fixture()
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    ctx,ref=B.native_head(a); report={'schema':'sc08b.b06c.v1','status':'RUNNING','source':B.source_check(),'implementation':B.sha(__file__),'fixture':fixture,'mode':'raw','reconstructionAdmission':'NONE','groups':[]}
    def save():H.write(out/'report.json',report)
    save()
    with ctx as head:
        strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
        if strip(head.identity)!=strip(ref):raise H.Blocked('WIDE_LINEAGE_MISMATCH')
        report['headIdentity']=head.identity;report['execution']=U.configure(head,a.context,1);report['runtime']=E.runtime(head);save()
        if a.command=='reuse':
            report['reuse']=reuse_prefix(head,B.make_design(d,a.seed,10,True),fixture,out,a.cache,a.actions)
        else:
            all_rows=[]
            for seed in a.seeds:
                design=B.make_design(d,seed,10,True);state=B.game({'op':'start','seed':design['gameSeeds'][0],'fixture':fixture},out)['state']
                for actor in a.actors:
                    view=B.game({'op':'inspect','state':state,'actor':actor},out);candidates=view['candidates']
                    body=N.tok_ids(head.tok,B.raw(design['base']));cases=[{'id':f'b06c-{seed}-{actor}-{i}','population':'game','prompt':B.prompt(view,c)} for i,c in enumerate(candidates)]
                    ids=[N.native_ids(head.tok,c['prompt'],body,0,special=True,max_length=head.max_length) for c in cases]
                    emit('REFERENCE',seed,actor,len(cases));reference=[];seconds=0.
                    # Exact full legal set; record progress, no score-based sampling of reference.
                    for i,case in enumerate(cases):
                        row,elapsed=timing(head,lambda:P.evaluate(head,[case],body));reference.extend(row);seconds+=elapsed
                        if (i+1)%10==0 or i+1==len(cases):emit('EVAL',seed,actor,i+1,len(cases))
                    scores=[r[0] for r in reference];features=feature_matrix(candidates,ids)
                    group={'seed':seed,'actor':actor,'legalCandidates':len(cases),'inputHashes':[E.digest(x) for x in ids],
                           'candidateKeys':[c['key'] for c in candidates],'referenceScores':scores,'referenceSeconds':seconds,'trials':bakeoff(features,scores,seed,a.repeats)}
                    all_rows.extend(group['trials']);report['groups'].append(group);save()
                    # Fixed first few cases for diagnostics. Reference then trial then restoration.
                    subset=cases[:min(4,len(cases))];baseline,bt=timing(head,lambda:P.evaluate(head,subset,body))
                    group['referenceRepeatExact']=P.exact(baseline,reference[:len(subset)])
                    if not group['referenceRepeatExact']:raise H.Blocked('REFERENCE_REPEAT_DRIFT')
                    try:
                        stages,row=profile_stages(head,subset[0],body);group['stages']={**stages,'exactReference':P.exact(row,baseline[0])}
                    except Exception as e:group['stages']={'status':'BLOCKED','error':str(e)}
                    try:
                        with last_logits_only(head):trial_rows,et=timing(head,lambda:P.evaluate(head,subset,body))
                        group['lastLogitsOnly']=P.measurements(baseline,trial_rows,et,bt)
                        group['lastLogitsOnly']['admission']='ISOLATED_SAMPLE_ONLY'
                    except Exception as e:group['lastLogitsOnly']={'status':'BLOCKED','error':str(e)}
                    restored,_=timing(head,lambda:P.evaluate(head,subset,body))
                    if not P.exact(baseline,restored):raise H.Blocked('REFERENCE_DRIFT_AFTER_DIAGNOSTICS')
                    group['referenceRestored']=True;save()
            report['aggregate']=aggregate(all_rows)
            report['interpretation']='Within-decision held-out scores; repeated draws share states and are not independent campaigns. Forward reduction is theoretical; no production admission or guaranteed error bound.'
        report['status']='COMPLETE';save();emit('COMPLETE',out/'report.json')
    return 0


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    for name in ('reconstruct','reuse'):
        q=sub.add_parser(name);q.add_argument('--root',type=Path,required=True);q.add_argument('--fixture',type=Path);q.add_argument('--context',type=int,default=2048);q.add_argument('--device',choices=['cuda','cpu'],default='cuda');q.add_argument('--threads',type=int,default=2);q.add_argument('--ai16-plan',type=Path,default=B.PLAN)
        if name=='reconstruct':q.add_argument('--actors',type=int,nargs='+',default=[2,4]);q.add_argument('--seeds',type=int,nargs='+',default=[77]);q.add_argument('--repeats',type=int,default=5)
        else:q.add_argument('--seed',type=int,default=77);q.add_argument('--actions',type=int,default=2);q.add_argument('--cache',type=Path,default=P.CACHE)
    q=sub.add_parser('audit');q.add_argument('--root',type=Path,required=True);q.add_argument('--study',type=Path,required=True)
    a=parser.parse_args(argv)
    if a.command=='audit':
        if a.root.resolve()==a.study.resolve() or a.study.resolve() in a.root.resolve().parents:parser.error('audit output must be outside the source study')
        with H.lock(a.root):
            if (a.root/'report.json').exists():parser.error('report exists; use new root')
            try:r=audit_study(a.study);H.write(a.root/'report.json',r);emit('AUDIT_COMPLETE',a.root/'report.json',r['groups']);return 0
            except Exception as e:emit('AUDIT_FAILED',e);return 1
    if a.command=='reconstruct' and (not 1<=a.repeats<=100 or any(not 0<=x<36 for x in a.actors)):parser.error('invalid reconstruction config')
    if a.command=='reuse' and not 1<=a.actions<=36:parser.error('actions must be 1..36')
    if min(a.context,a.threads)<1:parser.error('invalid execution config')
    with H.lock(a.root):
        if (a.root/'report.json').exists():parser.error('report exists; use new root')
        try:return run(a)
        except KeyboardInterrupt:emit('INTERRUPTED',a.root);return 130
        except Exception as e:
            path=a.root/'report.json';r=B.read(path) if path.exists() else {};r.update(status='FAILED',error=f'{type(e).__name__}: {e}');H.write(path,r);emit('FAILED',e,path);return 1

if __name__=='__main__':raise SystemExit(main())
