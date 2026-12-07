"""B06A/B: isolated numerical profiling and opt-in exact sequential memoization.
Never admits approximate batching or prefix reuse to gameplay.
"""
from __future__ import annotations
import argparse, contextlib, os, time, uuid
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc08b_competitive as B
from tools import nanojev_sc08b_research as S
from tools import nanojev_sc08b_acceleration as A
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import sc08b_runtime as U
from tools import sc08b_exact_cache as E

CACHE=B.DEFAULT/'exact-sequential-cache-v1'

def emit(*a):print('SC08B06',*a,flush=True)
def synchronize(head):
    if head.a.device.startswith('cuda'):head.torch.cuda.synchronize()

def timed(head,fn):
    synchronize(head);start=time.monotonic();result=fn();synchronize(head);return result,time.monotonic()-start

def evaluate(head,cases,body):
    result=[]
    for case in cases:
        score=head.predict(case,body,0)['wide'];result.append((float(score),list(head.last_activation)))
    return result

def exact(a,b):return E.canonical(a)==E.canonical(b)

def measurements(reference,trial,elapsed,baseline_seconds):
    return {**A.differences(reference,trial),'exactScoresAndActivations':exact(reference,trial),'seconds':elapsed,'speedup':baseline_seconds/elapsed if elapsed>0 else None}

@contextlib.contextmanager
def precision(head,mode):
    # Settings restored even if a diagnostic fails; never used in a campaign.
    t=head.torch
    if mode=='default':yield;return
    if mode=='math-sdpa':
        from torch.nn.attention import sdpa_kernel, SDPBackend
        with sdpa_kernel(SDPBackend.MATH):yield
        return
    if mode=='highest-matmul':
        old=t.get_float32_matmul_precision()
        tf32=t.backends.cuda.matmul.allow_tf32 if head.a.device.startswith('cuda') else None
        try:
            t.set_float32_matmul_precision('highest')
            if tf32 is not None:t.backends.cuda.matmul.allow_tf32=False
            yield
        finally:
            t.set_float32_matmul_precision(old)
            if tf32 is not None:t.backends.cuda.matmul.allow_tf32=tf32
        return
    raise ValueError('UNKNOWN_DIAGNOSTIC_MODE')

def stage_profile(head,case,body):
    # Time whole original predict and model/head forward boundaries separately.
    # Synchronization perturbs timings, so this is separate from throughput trials.
    timings={};handles=[]
    def attach(module,key):
        start=[]
        def before(*_):synchronize(head);start.append(time.monotonic())
        def after(*_):synchronize(head);timings[key]=timings.get(key,0.)+time.monotonic()-start.pop()
        handles.extend([module.register_forward_pre_hook(before),module.register_forward_hook(after)])
    try:
        attach(head.model,'backboneSeconds');attach(head.net,'headForwardSeconds')
        rows,total=timed(head,lambda:evaluate(head,[case],body));timings['totalSeconds']=total
        timings['otherSeconds']=max(0.,total-sum(timings.get(k,0.) for k in ('backboneSeconds','headForwardSeconds')))
        return timings,rows[0]
    finally:
        for h in handles:h.remove()

def run_profile(a):
    from tools import nanojev_ai15_native as N
    out=a.root;d,_,_=H.read_fixture();design=B.make_design(d,a.seed,10,True)
    state=B.game({'op':'start','seed':design['gameSeeds'][0],'fixture':B.read(a.fixture) if a.fixture else {}},out)['state']
    view=B.game({'op':'inspect','state':state,'actor':a.actor},out)
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,ref=B.native_head(a)
    report={'schema':'sc08b.b06.profile.v1','qualification':'ISOLATED_NO_GAMEPLAY','source':B.source_check(),'profileSource':B.sha(__file__),'seed':a.seed,'actor':a.actor,'methods':{},'cache':{}}
    def save():H.write(out/'profile.json',report)
    with ctx as head:
        strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
        if strip(head.identity)!=strip(ref):raise H.Blocked('WIDE_LINEAGE_MISMATCH')
        report['execution']=U.configure(head,a.context,1);report['headIdentity']=head.identity;report['runtime']=E.runtime(head)
        body=N.tok_ids(head.tok,B.raw(design['base']));cases=[{'id':f'b06-{i}','population':'game','prompt':B.prompt(view,c)} for i,c in enumerate(view['candidates'][:a.candidates])]
        if len(cases)<2:raise H.Blocked('NEED_TWO_CANDIDATES')
        ids=[N.native_ids(head.tok,c['prompt'],body,0,special=True,max_length=head.max_length) for c in cases]
        report.update(candidateCount=len(ids),legalCandidateCount=len(view['candidates']),inputHashes=[E.digest(i) for i in ids],tokenLengths=list(map(len,ids)),uniqueInputs=len({E.digest(i) for i in ids}),commonPrefixTokens=A.prefix_length(ids));save()
        emit('REFERENCE',len(cases),'candidates');baseline,t=timed(head,lambda:evaluate(head,cases,body));report['referenceSeconds']=t;report['referenceScores']=[r[0] for r in baseline];save()
        repeat,elapsed=timed(head,lambda:evaluate(head,cases,body));report['repeat']=measurements(baseline,repeat,elapsed,t);save();emit('REPEAT',report['repeat']['exactScoresAndActivations'])
        try:
            profile,row=stage_profile(head,cases[0],body);report['stages']={**profile,'exactReference':exact(row,baseline[0])}
        except Exception as e:report['stages']={'status':'BLOCKED','error':str(e)}
        save()
        # Establish cache identity and exactness before any nonreference kernel changes.
        emit('CACHE_IDENTITY','hashing loaded tensors');ns,hash_time=timed(head,lambda:E.namespace(head));report['cache']['identitySeconds']=hash_time;report['cache']['namespace']=E.digest(ns);save()
        if not exact(baseline,repeat):raise H.Blocked('SEQUENTIAL_REFERENCE_NOT_EXACT; cache qualification refused')
        with E.ExactCache(a.cache,ns) as cache:
            with E.bind(head,cache,require_qualified=False) as stats:
                first,first_time=timed(head,lambda:evaluate(head,cases,body))
                if not exact(baseline,first):raise H.Blocked('CACHE_FIRST_PASS_MISMATCH')
                warm,warm_time=timed(head,lambda:evaluate(head,cases,body))
                if not exact(baseline,warm):raise H.Blocked('CACHE_WARM_PASS_MISMATCH')
                report['cache'].update(firstSeconds=first_time,warmSeconds=warm_time,warmSpeedup=t/warm_time if warm_time else None,stats=dict(stats))
        # Reopen from disk and verify a fresh canary before admitting sampled reuse.
        with E.ExactCache(a.cache,ns) as cache:
            with E.bind(head,cache,require_qualified=False) as stats:
                reopened,reopen_time=timed(head,lambda:evaluate(head,cases,body))
                if not exact(baseline,reopened):raise H.Blocked('CACHE_REOPEN_MISMATCH')
                report['cache'].update(reopenSeconds=reopen_time,reopenStats=dict(stats),status='PASS_SAMPLED_PENDING_RESTORE')
        save();emit('CACHE',report['cache']['status'],'warmSpeedup',report['cache']['warmSpeedup'])
        for mode in ('default','highest-matmul','math-sdpa'):
            group={};report['methods'][mode]=group
            try:
                with precision(head,mode):
                    group['runtime']=E.runtime(head)
                    reference,rt=timed(head,lambda:evaluate(head,cases,body));group['sequentialVsOriginal']=measurements(baseline,reference,rt,t)
                    methods={'padded-batch':lambda:[r for i in range(0,len(ids),a.batch_size) for r in U.batch_predict(head,ids[i:i+a.batch_size])],
                             'equal-length-batch':lambda:A.equal_length(head,ids,a.batch_size),
                             'shared-prefix-cache':lambda:A.cached_prefix(head,ids)}
                    for name,fn in methods.items():
                        try:
                            trial,et=timed(head,fn);group[name]={'vsSameConfiguration':measurements(reference,trial,et,rt),'vsOriginal':measurements(baseline,trial,et,t)}
                            emit('PROFILE',mode,name,group[name]['vsOriginal']['status'],group[name]['vsOriginal']['maxScoreDelta'])
                        except Exception as e:group[name]={'status':'BLOCKED','error':f'{type(e).__name__}: {e}'}
                        save()
            except Exception as e:group['status']='BLOCKED';group['error']=f'{type(e).__name__}: {e}'
            save()
        final,ft=timed(head,lambda:evaluate(head,cases,body));report['postDiagnosticRepeat']=measurements(baseline,final,ft,t)
        if not exact(baseline,final):raise H.Blocked('REFERENCE_DRIFT_AFTER_DIAGNOSTICS')
        # Only publish admission after all diagnostics have restored the reference.
        if E.runtime(head)!=report['runtime']:raise H.Blocked('EXECUTION_SETTINGS_NOT_RESTORED')
        with E.ExactCache(a.cache,ns) as cache:cache.qualify(ids,baseline)
        report['cache']['status']='PASS_SAMPLED_EXACT';report['status']='COMPLETE';save();emit('CACHE_QUALIFIED',report['cache']['namespace']);emit('PROFILE_COMPLETE',out/'profile.json')
    return 0

@contextlib.contextmanager
def cached_campaigns(cache_root):
    """Opt-in adapter; leave B05 source, manifests, and campaign bindings intact.
    Sidecar records the memoization configuration and counters for each invocation.
    Only used from this CLI, not concurrently in threads.
    """
    original=B.campaign
    def campaign(head,design,modes,out,report,turns):
        emit('CACHE_IDENTITY','hashing loaded tensors');ns=E.namespace(head)
        folder=out/'b06-cache-sessions';folder.mkdir(parents=True,exist_ok=True)
        path=folder/(time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]+'.json')
        record={'schema':'sc08b.cache-session.v1','namespace':E.digest(ns),'identity':ns,'status':'RUNNING','adapterSource':B.sha(__file__)}
        H.write(path,record)
        try:
            with E.ExactCache(cache_root,ns) as cache:
                try:
                    with E.bind(head,cache):original(head,design,modes,out,report,turns)
                    record['status']='COMPLETE'
                finally:record['stats']=dict(cache.stats)
        except BaseException:
            record['status']='INTERRUPTED_OR_BLOCKED';raise
        finally:H.write(path,record);emit('CACHE_SESSION',path,record.get('stats'))
    B.campaign=campaign
    try:yield
    finally:B.campaign=original

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('profile');q.add_argument('--root',type=Path,required=True);q.add_argument('--cache',type=Path,default=CACHE);q.add_argument('--seed',type=int,default=77);q.add_argument('--actor',type=int,default=2);q.add_argument('--candidates',type=int,default=8);q.add_argument('--batch-size',type=int,default=2);q.add_argument('--context',type=int,default=2048);q.add_argument('--fixture',type=Path);q.add_argument('--device',choices=['cuda','cpu'],default='cuda');q.add_argument('--threads',type=int,default=2);q.add_argument('--ai16-plan',type=Path,default=B.PLAN)
    q=sub.add_parser('run');q.add_argument('--root',type=Path,required=True);q.add_argument('--cache',type=Path,default=CACHE);q.add_argument('--max-transitions',type=int,default=1)
    a=p.parse_args(argv)
    if a.command=='run':
        if a.max_transitions<1:p.error('positive max-transitions required')
        with cached_campaigns(a.cache):return S.main(['run','--root',str(a.root),'--max-transitions',str(a.max_transitions)])
    if not 0<=a.actor<36 or min(a.context,a.threads)<1 or a.candidates<2 or not 2<=a.batch_size<=16:p.error('invalid profile parameters')
    with H.lock(a.root):
        if (a.root/'profile.json').exists():p.error('profile already exists; use new root')
        try:return run_profile(a)
        except KeyboardInterrupt:emit('INTERRUPTED',a.root);return 130
        except Exception as e:
            path=a.root/'profile.json';r=B.read(path) if path.exists() else {};r.update(status='FAILED',error=f'{type(e).__name__}: {e}');H.write(path,r);emit('FAILED',e,path);return 1

if __name__=='__main__':raise SystemExit(main())
