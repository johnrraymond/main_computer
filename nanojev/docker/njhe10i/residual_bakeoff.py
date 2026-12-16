"""NJHE11B: bounded residual correction of the frozen NJHE10I affine scorer.
No candidate search over base architectures, no directional or service changes.
"""
from __future__ import annotations
import argparse
import json
import time
import uuid
from pathlib import Path

import host as base
import numpy as np
from rewrite import artifact, evaluate, packed, ridge
from survey import schedule

CANDIDATE = 'spectral-16-128-prefix-group-rollout-4-26'
FRESH = (62028810, 62028811, 62028812, 62028813)
ROOT = base.ROOT.parent / 'NJHE11B'


def score(y, t, rows):
    err = t - y
    q = dict(base.metrics(y, rows), **base.match(y, t, rows))
    q.update(residual_mean=float(err.mean()), residual_std=float(err.std()),
             residual_rmse=float(np.sqrt(np.mean(err**2))),
             residual_max_abs=float(np.max(abs(err))))
    ya, ta = base.h.antisym(y, rows), base.h.antisym(t, rows)
    wrong = np.sign(ya) != np.sign(ta)
    q['paired_disagreement_mae'] = float(np.mean(abs(ya[wrong]-ta[wrong]))) if wrong.any() else None
    q['paired_residual_std'] = float((ta-ya).std())
    q['domains'] = {}
    for domain in sorted({r['family'] for r in rows}):
        ix = np.array([r['family'] == domain for r in rows])
        q['domains'][domain] = dict(accuracy=float(np.mean(np.sign(ya[ix]) == np.array([r['gold'] for r in rows])[ix])),
                                    teacher_agreement=float(np.mean(np.sign(ya[ix]) == np.sign(ta[ix]))),
                                    mae=float(np.mean(abs(err[ix]))), residual_std=float(err[ix].std()))
    return q


def weighted_delta(z, r, weights, lam, intercept=None):
    """Weighted ridge, unpenalized intercept; pair rows have intercept=0."""
    z=np.asarray(z,float); r=np.asarray(r,float); weights=np.asarray(weights,float)
    h=np.ones(len(z)) if intercept is None else np.asarray(intercept,float)
    sw=np.sqrt(weights); a=z*sw[:,None]; t=r*sw; h=h*sw
    den=h@h
    if den:
        am=h@a/den; tm=h@t/den
        a=a-h[:,None]*am; t=t-h*tm
    else:
        am=np.zeros(z.shape[1]); tm=0.
    if len(a)<a.shape[1]: w=a.T@np.linalg.solve(a@a.T+lam*np.eye(len(a)),t)
    else: w=np.linalg.solve(a.T@a+lam*np.eye(a.shape[1]),a.T@t)
    return w,float(tm-am@w)


def fit_corrections(x, t, p, rows, hidden):
    """Fit only on FIT rows. All output functions use the original input basis."""
    x=np.asarray(x,float).reshape(len(x),-1); t=np.asarray(t,float)
    y=evaluate(x,p); r=t-y; mu=x.mean(0); scale=np.maximum(x.std(0),1e-6)
    z=(x-mu)/scale; n,d=z.shape
    ones=np.ones(n); gold=np.array([row['gold'] for row in rows],float)
    def fused(w,b,strength=1.):
        dw=w/scale; return artifact(p['w']+strength*dw,float(p['b'])+strength*(b-mu@dw))
    def emit(family, name, w, b, strength=1.):
        return family,name,fused(w,b,strength)
    yield 'R00','baseline',artifact(p['w'],p['b'])
    yield 'R01','bias',artifact(p['w'],float(p['b'])+r.mean())
    g,b=ridge(y[:,None],r,.01)
    yield 'R01','gain-bias',artifact((1+g[0])*p['w'],(1+g[0])*float(p['b'])+b)
    # Reproduce NJHE11A sparse/full ridge search.
    order=np.argsort(-abs(z.T@(r-r.mean())),kind='stable')
    for count in sorted(set(min(k,d) for k in (8,32,128,512,d))):
        ids=order[:count]
        for lam in (1.,10.,100.,1000.):
            a,b=ridge(z[:,ids],r,lam); w=np.zeros(d); w[ids]=a
            for strength in (.25,.5,1.):
                yield emit('R02',f'ridge-{count}-{lam:g}-{strength:g}',w,b,strength)
    # PCA truncation and covariance-aware penalties are fitted on FIT only.
    u,s,vt=np.linalg.svd(z,full_matrices=False)
    kmax=max(1,int(np.sum(s>max(s[0]*1e-10,1e-12))))
    v=vt[:kmax].T
    for k in sorted(set(min(j,kmax) for j in (8,16,32,64,128))):
        v0=v[:,:k]; a=z@v0
        for lam in (1.,10.,100.):
            w,b=ridge(a,r,lam); yield emit('R03',f'pca-{k}-{lam:g}',v0@w,b)
    # Activation-weighted eigenspace: relative regularization by covariance spectrum.
    eigen=s[:kmax]**2/max(n,1); norm=np.maximum(eigen/eigen.max(),1e-6)
    for power in (.5,1.):
        transform=v*norm**(power/2)
        for lam in (1.,10.,100.):
            w,b=ridge(z@transform,r,lam)
            yield emit('R04',f'covariance-{power:g}-{lam:g}',transform@w,b)
    # Robust output-error minimization by Huber IRLS, calibrated on FIT residuals.
    for lam in (10.,100.):
        for quantile in (.5,.8):
            cutoff=max(float(np.quantile(abs(r-np.median(r)),quantile)),1e-6)
            w,b=ridge(z,r,lam)
            for _ in range(4):
                err=abs(r-z@w-b); weights=np.minimum(1.,cutoff/np.maximum(err,1e-12))
                w,b=weighted_delta(z,r,weights,lam)
            yield emit('R05',f'huber-{lam:g}-{quantile:g}',w,b)
    # Domain balancing and importance of teacher's confident mistakes.
    families=np.array([row['family'] for row in rows]); counts={f:sum(families==f) for f in set(families)}
    balanced=np.array([n/(len(counts)*counts[f]) for f in families]); ta=base.h.antisym(t,rows); ya=base.h.antisym(y,rows)
    for factor in (1.,3.):
        weights=balanced*(1+factor*(np.sign(ta)!=np.sign(ya))*abs(ta)/max(np.mean(abs(ta)),1e-6))
        for lam in (10.,100.):
            w,b=weighted_delta(z,r,weights,lam); yield emit('R06',f'importance-{factor:g}-{lam:g}',w,b)
    # Paired contrasts are the actual benchmark decision rule. Pair rows have zero intercept.
    pairs={}
    for i,row in enumerate(rows): pairs.setdefault(row['pair'],[]).append(i)
    zp=np.empty_like(z)
    for a,b in pairs.values(): zp[a]=(z[a]-z[b])/2; zp[b]=-zp[a]
    rp=ta-ya
    for pair_weight in (1.,4.,16.):
        for lam in (10.,100.):
            zz=np.vstack((z,zp)); rr=np.r_[r,rp]; hh=np.r_[ones,np.zeros(n)]
            w,b=weighted_delta(zz,rr,np.r_[ones,ones*pair_weight],lam,hh)
            yield emit('R07',f'pair-{pair_weight:g}-{lam:g}',w,b)
    # Offline intermediate activation guidance: find directions in the original
    # input basis predictive of actual donor layer-26 activation. No live hidden
    # activation or re-execution of the grouped chain is required after fusion.
    h=np.array(hidden,dtype=float,copy=True); h-=h.mean(0); h/=np.maximum(h.std(0),1e-6)
    # Work in the FIT row-space to avoid a huge 2048 x 1024 SVD.
    cross=(u[:,:kmax].T@h)*s[:kmax,None]
    hu,_,_=np.linalg.svd(cross,full_matrices=False); hv=v@hu
    for k in sorted(set(min(j,hv.shape[1]) for j in (8,16,32,64))):
        sub=hv[:,:k]
        for lam in (1.,10.,100.):
            w,b=ridge(z@sub,r,lam); yield emit('R08',f'activation-{k}-{lam:g}',sub@w,b)
    # Direct domain-target correction, constrained by a teacher residual anchor.
    # Scale labels using FIT teacher margins, never confirmation data.
    amp=max(float(np.mean(abs(ta))),1e-6)
    for blend in (.1,.25,.5,1.):
        target=(1-blend)*rp+blend*(amp*gold-ya)
        for lam in (10.,100.):
            w,b=weighted_delta(np.vstack((z,zp)),np.r_[r,target],np.r_[ones,4*balanced],lam,np.r_[ones,np.zeros(n)])
            yield emit('R10',f'domain-pair-{blend:g}-{lam:g}',w,b)


def choose(x, teacher, rows, p, fit, screen, hidden):
    sr=[rows[i] for i in screen]; fr=[rows[i] for i in fit]
    records=[]; winners={}; baseline_schedule=schedule(p); last=None
    for family,name,candidate in fit_corrections(x[fit],teacher[fit],p,fr,hidden[fit]):
        if family!=last:
            print("NJHE11B SCREEN",family,flush=True); last=family
        q=score(evaluate(x[screen],candidate),teacher[screen],sr)
        sc=schedule(candidate); valid=all(sc[k]<=baseline_schedule[k] for k in ('coefficients','ct_pt','ct_ct','rotations','additions','secret_depth','slots'))
        records.append(dict(id=name,family=family,screen=q,schedule=sc,eligible=valid))
        if not valid: continue
        key=(-base.pair_acc(q),-q['paired_teacher_agreement'],q['teacher_mae'],name!='baseline',name)
        if family not in winners or key<winners[family][0]: winners[family]=(key,name,candidate)
    selected=min(winners.values(),key=lambda v:v[0])
    return selected[1],selected[2],records,{f:(v[1],v[2]) for f,v in winners.items()}


def capture(source, rows, basis):
    """Match NJHE10I capture arithmetic, retaining only embedding and layer 26."""
    t = source.t; m = source.model.model
    x = np.empty((len(rows), 16, 128), np.float32)
    pooled = np.empty((len(rows), source.h), np.float32)
    P = t.as_tensor(basis, dtype=t.float32, device=source.device)
    for i, lens, data, mask in source.batches(rows):
        with t.inference_mode():
            o = m(input_ids=data, attention_mask=mask, use_cache=False, return_dict=True, output_hidden_states=True)
            reducer = np.zeros((len(lens), 16, data.shape[1]), np.float32)
            for j, n in enumerate(lens):
                for k, part in enumerate(np.array_split(np.arange(n), 16)):
                    if len(part): reducer[j,k,part] = 1/len(part)
                v = o.hidden_states[26][j,:n].float()
                w = t.arange(1,n+1,device=source.device,dtype=t.float32)
                pooled[i+j] = ((v*w[:,None]).sum(0)/w.sum()).cpu().numpy()
            x[i:i+len(lens)] = t.bmm(t.as_tensor(reducer,device=source.device),o.hidden_states[0].float()@P).cpu().numpy()
            del o
        if i == 0 or (i+len(lens))%64 == 0 or i+len(lens) == len(rows):
            print('NJHE11B CAPTURE',i+len(lens),'/',len(rows),flush=True)
    return x, pooled


def load_source(report_path):
    report = json.loads(report_path.read_text(encoding='utf-8'))
    if report.get('schema') != 'nanojev.he10i.weight-rewrite.v1' or report.get('fixture'):
        raise ValueError('NOT_LIVE_NJHE10I_REPORT')
    for rel, expected in report['source_hashes'].items():
        source_file = base.NANO / rel.replace('\\','/')
        if base.digest(source_file) != expected: raise ValueError('ORIGINAL_SOURCE_HASH_MISMATCH:'+rel)
    rec = next(r for r in report['candidates'] if r['id'] == CANDIDATE)
    path = report_path.parent / (CANDIDATE+'.npz')
    if rec['file'] != path.name or base.digest(path) != rec['sha256']:
        raise ValueError('BASE_ARTIFACT_HASH_MISMATCH')
    with np.load(path, allow_pickle=False) as z: p = {k:z[k] for k in z.files}
    if p['w'].shape != (2048,) or p['basis'].shape != (1024,128) or int(p['bins']) != 16 or any(len(p[k]) for k in ('u','q','powers')):
        raise ValueError('NOT_SELECTED_AFFINE_SHAPE')
    if base.artifact_hash({k:p[k] for k in ('w','b','u','q','powers')}) != rec['artifact_hash']:
        raise ValueError('BASE_SCORER_HASH_MISMATCH')
    path_deck = report_path.parent/'deck.json'
    if base.digest(path_deck) != report['deck_sha256']: raise ValueError('DECK_HASH_MISMATCH')
    rows = json.loads(path_deck.read_text(encoding='utf-8'))
    if report['seeds'] != dict(probe=list(base.SEEDS[:2]),fit=list(base.SEEDS[2:4]),screen=list(base.SEEDS[4:5]),confirm=list(base.SEEDS[5:])):
        raise ValueError('BASE_SEED_CONTRACT_MISMATCH')
    cases = len(rows)//(len(base.SEEDS)*8)
    d = base.deck((*base.SEEDS,*FRESH),cases)
    if rows != sum([d[s] for s in base.SEEDS],[]): raise ValueError('DECK_REGENERATION_MISMATCH')
    rows += sum([d[s] for s in FRESH],[])
    return report, path, p, rows


def replay_check(actual, expected):
    for key in ('teacher_agreement','paired_teacher_agreement'):
        if abs(actual[key]-expected[key]) > 1e-10: raise ValueError('BASE_REPLAY_MISMATCH:'+key)
    if abs(base.pair_acc(actual)-base.pair_acc(expected)) > 1e-10 or not np.isclose(actual['teacher_mae'],expected['teacher_mae'],rtol=.005,atol=.001):
        raise ValueError('BASE_REPLAY_MISMATCH:accuracy_or_mae')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-report',type=Path,required=True)
    cli.add_argument('--device',choices=['cuda','cpu'],default='cuda')
    cli.add_argument('--batch',type=int,default=4); cli.add_argument('--threads',type=int,default=4)
    cli.add_argument('--cache',type=Path,help='Reuse the paired-data.npz from a prior NJHE11B run (includes donor activations)')
    cli.add_argument('--output-root',type=Path,default=ROOT)
    a = cli.parse_args()
    if min(a.batch,a.threads)<1: cli.error('positive batch and threads required')
    root = (a.output_root/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8])).resolve(); root.mkdir(parents=True)
    report = dict(schema='nanojev.he11b.residual-bakeoff.v1',status='RUNNING',production_admitted=False,candidate=CANDIDATE,fresh_seeds=list(FRESH))
    persist=lambda:base.save(root/'report.json',report)
    persist(); print('NJHE11B REPORT',root/'report.json',flush=True)
    try:
        prior,path,p,rows=load_source(a.source_report)
        idx=base.splits(rows); fresh=np.array([i for i,r in enumerate(rows) if r['seed'] in FRESH]); gold=np.array([r['gold'] for r in rows])
        base.save(root/'deck.json',rows)
        binding=dict(source_report=base.digest(a.source_report),artifact=base.digest(path),deck=base.digest(root/'deck.json'),capture_code=base.digest(Path(__file__)),host_code=base.digest(Path(base.__file__)),dependencies={str(f.relative_to(base.NANO)):base.digest(f) for f in [base.HERE/'rewrite.py',base.HERE.parent/'njhe10h'/'host.py',base.HERE.parent/'njhe10'/'host.py',base.HERE.parent/'njhe10'/'survey.py',base.HERE.parent/'njhe09e'/'host.py',base.HERE.parent/'njhe09e'/'experiment.py']},device=a.device,batch=a.batch,threads=a.threads,source=prior['source'])
        report['binding']=binding
        if a.cache:
            meta=json.loads(a.cache.with_suffix('.json').read_text(encoding='utf-8'))
            if meta['binding']!=binding or meta['sha256']!=base.digest(a.cache): raise ValueError('CACHE_BINDING_MISMATCH')
            with np.load(a.cache,allow_pickle=False) as z: x=z['x']; teacher=z['teacher']; pooled=z['hidden']
        else:
            source=base.Live(a)
            if source.identity!=prior['source']: raise ValueError('DONOR_IDENTITY_MISMATCH')
            x,pooled=capture(source,rows,p['basis'])
            teacher,rank=base.teacher_probe(pooled,idx['probe'],gold,128)
            report['teacher_effective_rank']=rank
            if rank!=prior['teachers']['26']['effective_rank']: raise ValueError('TEACHER_RANK_MISMATCH')
        if x.shape!=(len(rows),16,128) or teacher.shape!=(len(rows),) or pooled.shape!=(len(rows),1024) or not np.isfinite(x).all() or not np.isfinite(teacher).all() or not np.isfinite(pooled).all(): raise ValueError('INVALID_PAIRED_DATA')
        x=x.reshape(len(x),-1)
        # Persist actual observations once, for cheap subsequent offline correction experiments.
        cache=root/'paired-data.npz'; np.savez_compressed(cache,x=x.reshape(-1,16,128),teacher=teacher,hidden=pooled)
        base.save(cache.with_suffix('.json'),dict(binding=binding,sha256=base.digest(cache)))
        report['paired_data_sha256']=base.digest(cache)
        def measure(model,ix): return score(evaluate(x[ix],model),teacher[ix],[rows[i] for i in ix])
        rec=next(r for r in prior['candidates'] if r['id']==CANDIDATE)
        replay_check(measure(p,idx['screen']),rec['screen']); replay_check(measure(p,idx['confirm']),prior['confirmation'][CANDIDATE]); report['baseline_replay']='PASS'
        name,corrected,records,winners=choose(x,teacher,rows,p,idx['fit'],idx['screen'],pooled)
        report['screen_trials']=records;report['trial_count']=len(records);report['selected']=name;report['rows_per_split']={**{k:len(v) for k,v in idx.items()},'fresh':len(fresh)};report['deferred']={'R09':'Expanded spectral basis changes the frozen input representation; separate experiment.','R08':'Offline activation-guided residual subspace; not an exact replication of intermediate block repair.'}
        base.save(root/'frozen-selection.json',dict(id=name,scorer_hash=base.artifact_hash(corrected),family_winners={f:dict(id=n,scorer_hash=base.artifact_hash(m)) for f,(n,m) in winners.items()}))
        report['selection_sha256']=base.digest(root/'frozen-selection.json'); persist()
        report['evaluations']={k:dict(baseline=measure(p,ix),corrected=measure(corrected,ix)) for k,ix in [('historical_confirmation',idx['confirm']),('fresh_confirmation',fresh),*((str(s),np.array([i for i,r in enumerate(rows) if r['seed']==s])) for s in FRESH)]}
        report['family_comparison']={f:dict(id=n,screen=measure(m,idx['screen']),historical_confirmation=measure(m,idx['confirm']),fresh_confirmation=measure(m,fresh),per_seed={str(seed):measure(m,np.array([i for i,r in enumerate(rows) if r['seed']==seed])) for seed in FRESH},schedule=schedule(m)) for f,(n,m) in winners.items()}
        report['schedule']=dict(baseline=schedule(p),corrected=schedule(corrected))
        for key in ('coefficients','ct_pt','ct_ct','rotations','additions','secret_depth','slots'):
            if report['schedule']['corrected'][key]>report['schedule']['baseline'][key]: raise ValueError('INCREASED_HE_SCHEDULE:'+key)
        if not np.allclose(packed(x[fresh],corrected),evaluate(x[fresh],corrected),rtol=1e-7,atol=1e-7): raise ValueError('PACKED_DIFFERENTIAL')
        report['packed_clear_max_abs_error']=float(np.max(abs(packed(x[fresh],corrected)-evaluate(x[fresh],corrected))))
        f=report['evaluations']['fresh_confirmation']; old,new=f['baseline'],f['corrected']
        improved=base.pair_acc(new)>base.pair_acc(old) and new['paired_teacher_agreement']>=old['paired_teacher_agreement'] and new['teacher_mae']<=old['teacher_mae']
        report['status']='FRESH_DOMAIN_IMPROVEMENT' if improved else 'NO_QUALIFIED_RESIDUAL_IMPROVEMENT'
        # Experimental artifact only; even a successful screen is not production admission.
        out=root/'affine-residual-candidate.npz';np.savez(out,**corrected,basis=p['basis'],bins=p['bins']);report['candidate_sha256']=base.digest(out)
        np.savez_compressed(root/'predictions.npz',teacher=teacher,baseline=evaluate(x,p),corrected=evaluate(x,corrected),**{f:evaluate(x,m) for f,(n,m) in winners.items()})
        for f,(n,m) in winners.items():
            dest=root/(f+'-winner.npz'); np.savez(dest,**m,basis=p['basis'],bins=p['bins'])
            diff=float(np.max(abs(packed(x[fresh],m)-evaluate(x[fresh],m))))
            if not np.allclose(packed(x[fresh],m),evaluate(x[fresh],m),rtol=1e-7,atol=1e-7): raise ValueError('FAMILY_PACKED_DIFFERENTIAL:'+f)
            report['family_comparison'][f].update(artifact_sha256=base.digest(dest),packed_clear_max_abs_error=diff)
        return 0
    except BaseException as exc:
        report.update(status='BLOCKED_OR_INTERRUPTED',error=f'{type(exc).__name__}: {exc}');raise
    finally:
        persist();print('NJHE11B',report['status'],'REPORT',root/'report.json',flush=True)

if __name__=='__main__': raise SystemExit(main())
