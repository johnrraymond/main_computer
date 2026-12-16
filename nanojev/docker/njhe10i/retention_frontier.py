"""NJHE11D: cached, exploratory affine information-retention curves. No donor execution."""
from __future__ import annotations
import argparse, csv, hashlib, json, os, time, uuid
from pathlib import Path
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(key,'2')
import numpy as np


def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()


def pairs(rows):
    groups={}
    for i,r in enumerate(rows): groups.setdefault((r['seed'],r['pair']),[]).append(i)
    result=[]
    for g in groups.values():
        if len(g)!=2: raise ValueError('PAIR_COUNT')
        a,b=g
        if rows[a]['gold']!=-rows[b]['gold'] or rows[a]['reverse']==rows[b]['reverse'] or rows[a]['family']!=rows[b]['family']: raise ValueError('PAIR_BINDING')
        result.append((a,b))
    return np.asarray(result,dtype=int)


def score(y,t,rows):
    ab=pairs(rows); a,b=ab.T
    gold=np.array([r['gold'] for r in rows]); py=np.sign(y[a]-y[b]); pt=np.sign(t[a]-t[b]); err=t-y
    domains={}
    for d in sorted({r['family'] for r in rows}):
        ix=np.array([rows[i]['family']==d for i in a]); domains[d]=float(np.mean(py[ix]==gold[a][ix]))
    return dict(domain_accuracy=float(np.mean(py==gold[a])),teacher_agreement=float(np.mean(py==pt)),raw_accuracy=float(np.mean(np.sign(y)==gold)),paired_ties=int(np.sum(py==0)),teacher_mae=float(np.mean(abs(err))),residual_std=float(err.std()),pairs=len(a),domains=domains)


def fit_residual(x,y,r,lam=100.):
    if x.shape[1]==0: return np.empty(0),float(np.mean(r-y))
    mu=x.mean(0); sd=np.maximum(x.std(0),1e-6); z=(x-mu)/sd; target=r-y; m=target.mean(); target=target-m
    if z.shape[1]>len(z): w=z.T@np.linalg.solve(z@z.T+lam*np.eye(len(z)),target)
    else: w=np.linalg.solve(z.T@z+lam*np.eye(z.shape[1]),z.T@target)
    w=w/sd; return w,float(m-mu@w)


def sweep(blocks,w,b,t,rows,fit,screen,fresh,random_repeats=3):
    """Each group is one component across all 16 bins. Orders use FIT only."""
    n=len(rows); widths=[v.shape[2] for v in blocks]; bins=blocks[0].shape[1]
    if any(v.shape[:2]!=(n,bins) for v in blocks): raise ValueError('FEATURE_SHAPE')
    x=np.concatenate([v.reshape(n,-1) for v in blocks],axis=1).astype(float); w=np.asarray(w,float).reshape(-1)
    if len(w)!=x.shape[1]: raise ValueError('SCORER_SHAPE')
    groups=[]; group_block=[]; offset=0
    for j,k in enumerate(widths):
        groups.extend([offset+np.arange(bins)*k+i for i in range(k)]); group_block.extend([j]*k); offset+=bins*k
    groups=np.asarray(groups); gb=np.asarray(group_block); total=len(groups)
    energy=np.sum(x[fit].var(0)[groups],axis=1); mu=x[fit].mean(0); count=np.arange(total)
    af,bf=pairs([rows[i] for i in fit]).T; dx=x[fit][af]-x[fit][bf]; dt=t[fit][af]-t[fit][bf]
    dx-=dx.mean(0); dt=dt-dt.mean(); corr=(dx.T@dt)/(np.maximum(np.linalg.norm(dx,axis=0),1e-12)*max(np.linalg.norm(dt),1e-12))
    task=np.sum(corr[groups]**2,axis=1)
    contribution=np.var((x[fit][:,groups]*w[groups]).sum(axis=2),axis=0)
    orders={'native_prefix':count,'variance':np.argsort(-energy,kind='stable'),'teacher_contrast':np.argsort(-task,kind='stable'),'frozen_contribution':np.argsort(-contribution,kind='stable')}
    for i in range(random_repeats):orders[f'random_{i}']=np.random.default_rng(62028830+i).permutation(total)
    sizes=sorted({0,total,*[k for k in (1,2,4,8,16,32,64,96,128,192,256,384) if k<total]})
    metrics=[]; subsets={'screen':screen,'fresh_exploratory':fresh}; fitted={}
    for name,order in orders.items():
        for k in sizes:
            ids=np.sort(order[:k]); ix=np.sort(groups[ids].reshape(-1)); xx=x[:,ix]; ww=w[ix]; yy=xx@ww+b
            # Omitted features are zeroed, not used for inference. Mean-imputation
            # is a constant absorbed in bias; frozen full reference stays exact.
            bias=float(b+mu@w-mu[ix]@ww); yy=xx@ww+bias
            key=tuple(ix.tolist())
            if key not in fitted:
                dw,db=fit_residual(xx[fit],yy[fit],t[fit]); fitted[key]=(ww+dw,bias+db)
            rw,rb=fitted[key]; ry=xx@rw+rb
            rec=dict(order=name,components=int(k),component_fraction=k/total,active_features=len(ix),scoring_coefficients=len(ix)+1,retained_centered_variance=float(energy[ids].sum()/max(energy.sum(),1e-30)),retained_variance_by_block=[float(energy[ids[gb[ids]==j]].sum()/max(energy[gb==j].sum(),1e-30)) for j in range(len(widths))],retained_components_by_block=[int(np.sum(gb[ids]==j)) for j in range(len(widths))],secret_depth=0,ct_ct=0)
            for method,pred in [('frozen_ablation',yy),('affine_residual_refit',ry)]:
                metrics.append(dict(rec,method=method,evaluations={s:score(pred[v],t[v],[rows[i] for i in v]) for s,v in subsets.items()}))
    return metrics


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--recovery-report',type=Path,required=True); ap.add_argument('--random-repeats',type=int,default=3); ap.add_argument('--output-root',type=Path); a=ap.parse_args()
    if not 1<=a.random_repeats<=10: ap.error('random repeats must be 1..10')
    src=a.recovery_report.resolve(); root=src.parent; report=json.loads(src.read_text(encoding='utf-8'))
    if report['schema']!='nanojev.he11c.residual-information.v1' or report['baseline_replay']!='PASS': raise ValueError('REPORT_CONTRACT')
    cache=root/'information-data.npz'; deck=root/'deck.json'; pred=root/'predictions.npz'; meta=json.loads(cache.with_suffix('.json').read_text(encoding='utf-8'))
    if meta['binding']!=report['binding'] or meta['sha256']!=report['cache_sha256'] or digest(cache)!=meta['sha256'] or digest(deck)!=report['binding']['deck']: raise ValueError('CACHE_BINDING')
    rows=json.loads(deck.read_text(encoding='utf-8')); seeds=np.array([r['seed'] for r in rows]); fit=np.flatnonzero(np.isin(seeds,[62028702,62028703,*report['prior_fresh_reused_for_fit']])); screen=np.flatnonzero(seeds==report['screen_seed']); fresh=np.flatnonzero(np.isin(seeds,report['fresh_seeds']))
    if any(len(ix)!=report['rows_per_split'][k] for k,ix in [('fit',fit),('screen',screen),('fresh',fresh)]): raise ValueError('SPLIT_COUNT')
    if len(set(fit)&set(fresh)) or len(set(fit)&set(screen)): raise ValueError('SPLIT_OVERLAP')
    with np.load(cache,allow_pickle=False) as z: data={k:z[k] for k in ('x','spectral','context')}
    with np.load(pred,allow_pickle=False) as z: pp={k:z[k] for k in ('teacher','baseline','R14')}
    t=pp['teacher']; n=len(rows)
    if t.shape!=(n,) or not np.isfinite(t).all() or any(v.shape!=(n,16,128) or not np.isfinite(v).all() for v in data.values()): raise ValueError('CACHE_SHAPE')
    # Recheck teacher observations against recorded baseline metrics before use.
    for key,ix in [('screen',screen),('fresh',fresh)]:
        actual=score(pp['baseline'][ix],t[ix],[rows[i] for i in ix]); exp=report['family_comparison']['R00']['evaluations'][key]
        for v,e in [('domain_accuracy',exp['swap_corrected']['accuracy']),('teacher_agreement',exp['paired_teacher_agreement']),('teacher_mae',exp['teacher_mae']),('residual_std',exp['residual_std'])]:
            if not np.isclose(actual[v],e,rtol=1e-7,atol=1e-8): raise ValueError('BASELINE_METRIC_REPLAY:'+key+':'+v)
    results={}; hashes={}
    for f in ('R00','R14'):
        record=report['family_comparison'][f]; path=root/(f+'-winner.npz'); hashes[f]=digest(path)
        if hashes[f]!=record['artifact_sha256']: raise ValueError('WINNER_HASH:'+f)
        with np.load(path,allow_pickle=False) as z:
            w=z['w']; b=float(z['b']); enc=json.loads(str(z['encoding']))
            if z['q'].size or z['powers'].size or z['u'].shape[0]: raise ValueError('NONAFFINE_ARTIFACT:'+f)
        if enc!=record['encoding']: raise ValueError('ENCODING_BINDING:'+f)
        blocks=[data['x']]; names=['original_spectral']
        if f=='R14':
            k=enc['rank']; blocks.extend([data['spectral'][:,:,:k],data['context'][:,:,:k]]); names.extend(['additional_spectral','position_moment'])
        full=np.concatenate([v.reshape(n,-1) for v in blocks],axis=1)@w.reshape(-1)+b
        np.testing.assert_allclose(full,pp['baseline' if f=='R00' else f],rtol=1e-6,atol=1e-6)
        print('NJHE11D SWEEP',f,flush=True); results[f]=dict(blocks=names,curves=sweep(blocks,w,b,t,rows,fit,screen,fresh,a.random_repeats))
    out=(a.output_root or root.parent.parent/'NJHE11D')/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]); out.mkdir(parents=True)
    result=dict(schema='nanojev.he11d.retention-frontier.v1',status='EXPLORATORY_CURVES_COMPLETE',production_admitted=False,source_report_sha256=digest(src),cache_sha256=digest(cache),predictions_sha256=digest(pred),artifact_hashes=hashes,baseline_replay='PASS',limits=['No Qwen or HE execution; previously observed NJHE11C fresh seeds are exploratory only','Variance fraction is empirical centered feature variance, not Shannon information or percentage of donor weights','Only available captured components are tested; omitted feature means are absorbed into bias','Refit uses fixed ridge penalty 100 on FIT teacher residuals; no new selection on fresh data','Active feature counts assume compact packing; actual encoder and encrypted runtime not tested'],results=results)
    (out/'report.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    with (out/'curve.csv').open('w',newline='',encoding='utf-8') as fh:
        columns=['reference','order','method','components','component_fraction','active_features','scoring_coefficients','retained_centered_variance','split','domain_accuracy','teacher_agreement','raw_accuracy','paired_ties','teacher_mae','residual_std','pairs','reserve','throughput','net_yield','expected_value']; writer=csv.DictWriter(fh,fieldnames=columns); writer.writeheader()
        for f,r in results.items():
            for q in r['curves']:
                for split,m in q['evaluations'].items(): writer.writerow(dict(reference=f,split=split,**{k:q[k] for k in columns if k in q},**{k:m[k] for k in columns if k in m},**m['domains']))
    print('NJHE11D REPORT',out/'report.json',flush=True); return 0

if __name__=='__main__':raise SystemExit(main())
