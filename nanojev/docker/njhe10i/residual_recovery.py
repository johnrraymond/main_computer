"""NJHE11C: recover information around the frozen NJHE10I affine scorer.
Research only. No directional shim, service, or live HE changes.
"""
from __future__ import annotations
import argparse, json, time, uuid
from pathlib import Path
import numpy as np
import residual_bakeoff as old
from rewrite import artifact, evaluate, packed, causal, corrected_op, apply, run, fuse, ridge
from survey import schedule
base=old.base
ROOT=base.ROOT.parent/'NJHE11C'
SCREEN=62028820
FRESH=(62028821,62028822,62028823,62028824)
DOMAINS=('expected_value','net_yield','reserve','throughput')
LAYERS=tuple(sorted({0,*[j for i,j in base.endpoints(4) if j<=26]}))


def residual_fit(x,r,lam,strength=1.):
    x=np.asarray(x,float); mu=x.mean(0); sd=np.maximum(x.std(0),1e-6)
    w,b=ridge((x-mu)/sd,r,lam); w=w/sd
    return strength*w,float(strength*(b-mu@w))


def extended(p,extra_w,extra_b):
    return artifact(np.r_[p['w'],extra_w],float(p['b'])+extra_b)


def position_weights(n):
    """Fixed zero-mean moment of projected embeddings within each original bin."""
    return np.linspace(-1.,1.,n,dtype=np.float32)/n if n>1 else np.zeros(n,np.float32)


def encode_public(embeddings,basis,complement,encoding):
    """Reference requester encoder for experimental artifacts, not service code.
    Uses frozen noncontextual token embeddings and public fixed linear pooling.
    """
    a=np.asarray(embeddings,np.float32); u=np.asarray(basis,np.float32)
    if a.ndim!=2 or not len(a) or a.shape[1]!=u.shape[0]: raise ValueError('PUBLIC_ENCODING_SHAPE')
    z=a@u; parts=np.array_split(np.arange(len(a)),16)
    def pool(v,moment=False):
        return np.stack([position_weights(len(ix))@v[ix] if moment else v[ix].mean(0) if len(ix) else np.zeros(v.shape[1],np.float32) for ix in parts]).reshape(-1)
    result=[pool(z)]; kind=encoding['kind']; k=encoding.get('rank',0)
    if kind in ('spectral','combined'):
        result.append(pool(a@np.asarray(complement[:,:k],np.float32)))
    if kind in ('position_moment','combined'): result.append(pool(z[:,:k],True))
    if kind not in ('base','spectral','position_moment','combined'): raise ValueError('UNKNOWN_ENCODING')
    return np.concatenate(result)


def extra_basis(source,p):
    # Preserve the actual stored 128 columns, not a recomputed approximation.
    u=np.asarray(p['basis'],float); v=np.asarray(source.basis()['spectral'],float)
    if v.shape[0]!=u.shape[0] or v.shape[1]<256 or not np.allclose(u.T@u,np.eye(128),atol=1e-5):
        raise ValueError('SPECTRAL_BASIS_CONTRACT')
    if not np.allclose((u.T@v[:,:128])@(v[:,:128].T@u),np.eye(128),atol=1e-4):
        raise ValueError('SPECTRAL_SUBSPACE_DRIFT')
    a=v[:,128:256]; a=a-u@(u.T@a); q,r=np.linalg.qr(a)
    if np.min(abs(np.diag(r)))<1e-6: raise ValueError('COMPLEMENT_RANK')
    return q


def capture(source,rows,p,fit):
    t=source.t; m=source.model.model; n=len(rows); fitmap={int(i):j for j,i in enumerate(fit)}
    extra=extra_basis(source,p); proj=t.as_tensor(np.c_[p['basis'],extra],dtype=t.float32,device=source.device)
    orig=proj[:,:128].contiguous(); ep=proj[:,128:].contiguous()
    x=np.empty((n,16,128),np.float32); sx=np.empty_like(x); cx=np.empty_like(x)
    hidden=np.empty((n,1024),np.float32)
    stages=np.empty((len(LAYERS),len(fit),16,128),np.float32)
    for i,lens,data,mask in source.batches(rows):
        with t.inference_mode():
            o=m(input_ids=data,attention_mask=mask,use_cache=False,return_dict=True,output_hidden_states=True)
            a=np.zeros((len(lens),16,data.shape[1]),np.float32); c=np.zeros_like(a)
            for j,num in enumerate(lens):
                for k,part in enumerate(np.array_split(np.arange(num),16)):
                    if len(part): a[j,k,part]=1/len(part); c[j,k,part]=position_weights(len(part))
                h=o.hidden_states[26][j,:num].float(); w=t.arange(1,num+1,dtype=t.float32,device=source.device)
                hidden[i+j]=((h*w[:,None]).sum(0)/w.sum()).cpu().numpy()
            A=t.as_tensor(a,device=source.device); C=t.as_tensor(c,device=source.device)
            h0=o.hidden_states[0].float(); z=h0@orig; sl=slice(i,i+len(lens))
            x[sl]=t.bmm(A,z).cpu().numpy(); sx[sl]=t.bmm(A,h0@ep).cpu().numpy(); cx[sl]=t.bmm(C,z).cpu().numpy()
            js=[j for j in range(len(lens)) if i+j in fitmap]
            if js:
                dst=[fitmap[i+j] for j in js]
                for k,l in enumerate(LAYERS):
                    stages[k,dst]=t.bmm(A[js],o.hidden_states[l][js].float()@orig).cpu().numpy()
            del o
        if i==0 or (i+len(lens))%64==0 or i+len(lens)==n: print('NJHE11C CAPTURE',i+len(lens),'/',n,flush=True)
    return dict(x=x,spectral=sx,context=cx,hidden=hidden,stages=stages,extra_basis=extra)


def repair_candidates(p,stages,teacher,original_fit,lam_values=(10.,100.,1000.),strengths=(.25,.5,1.)):
    """Replay original grouped chain, then repair intermediate residuals.
    stages indexed only by development rows; original_fit indexes that subset.
    Tail fixed. Add fused repaired-minus-original delta to exact source scorer.
    """
    n,nb,rank=stages[0].shape; c=causal(nb,'prefix'); z=stages[0,original_fit].astype(float); ops=[]
    for target in stages[1:,original_fit]:
        op=corrected_op(z,target.astype(float),c,1.); ops.append(op); z=apply(z,op)
    tail,b=ridge(stages[-1,original_fit].reshape(len(original_fit),-1),teacher[original_fit],.1)
    tail=tail.reshape(nb,rank); w0,b0=fuse(ops,tail,b); replay=artifact(w0,b0)
    y0=evaluate(stages[0],p); yr=evaluate(stages[0],replay)
    err=float(np.max(abs(y0-yr)))
    if not np.allclose(y0,yr,rtol=.005,atol=.002): raise ValueError(f'ORIGINAL_CHAIN_REPLAY_MISMATCH:{err:g}')
    for scope in ('last','all'):
        for lam in lam_values:
            for strength in strengths:
                z=stages[0].astype(float); repaired=[]; before=[]; after=[]
                for j,op in enumerate(ops):
                    target=stages[j+1].astype(float); pred=apply(z,op)
                    before.append(float(np.sqrt(np.mean((pred-target)**2))))
                    if scope=='all' or j==len(ops)-1:
                        # Correct each existing local+causal operator, not the final readout.
                        adjusted=corrected_op(z,target,c,lam,op)
                        op=(c,*[a+strength*(b_-a) for a,b_ in zip(op[1:],adjusted[1:])])
                    z=apply(z,op); repaired.append(op); after.append(float(np.sqrt(np.mean((z-target)**2))))
                w,b1=fuse(repaired,tail,b); delta=artifact(p['w']+(w-w0).reshape(-1),float(p['b'])+b1-b0)
                # Exact adjoint fusion of repaired chain, then anchored source delta.
                expected=y0+(z*tail).sum((1,2))+b-yr
                np.testing.assert_allclose(evaluate(stages[0],delta),expected,rtol=1e-6,atol=1e-6)
                yield f'chain-{scope}-{lam:g}-{strength:g}',delta,dict(chain_replay_max_abs=err,fit_stage_rmse_before=before,fit_stage_rmse_after=after)


def domain_score(y,t,rows):
    # The upstream metrics routine expects all four families; avoid empty means
    # and invalid JSON for a single-family screen. Antisym makes both rows of
    # each pair correct or incorrect together.
    ya=base.h.antisym(y,rows); ta=base.h.antisym(t,rows)
    accuracy=float(np.mean(np.sign(ya)==np.array([r['gold'] for r in rows])))
    return dict(swap_corrected=dict(pair_accuracy=accuracy,accuracy=accuracy,pairs=len(rows)//2),
                paired_teacher_agreement=float(np.mean(np.sign(ya)==np.sign(ta))),
                teacher_mae=float(np.mean(abs(t-y))),residual_std=float(np.std(t-y)))


def key(q,sc,name): return (-base.pair_acc(q),-q['paired_teacher_agreement'],q['teacher_mae'],sc['proxy_cost'],name)

def select(data,t,rows,p,fit,screen,original_fit):
    x=data['x'].reshape(len(rows),-1); sx=data['spectral']; cx=data['context']; residual=t[fit]-evaluate(x[fit],p)
    sr=[rows[i] for i in screen]; records=[]; winners={}; failures={}
    def add(f,name,model,features,encoding,meta=None):
        q=old.score(evaluate(features[screen],model),t[screen],sr); sc=schedule(model)
        if sc['ct_ct'] or sc['secret_depth'] or sc['coefficients']>8193: raise ValueError('AFFINE_BUDGET')
        rec=dict(family=f,id=name,screen=q,schedule=sc,encoding=encoding,**(meta or {})); records.append(rec)
        k=key(q,sc,name)
        if f not in winners or k<winners[f][0]: winners[f]=(k,name,model,features,encoding)
    add('R00','baseline',artifact(p['w'],p['b']),x,{'kind':'base'})
    # Domain-specific residuals use only declared task-family routing, not gold labels.
    # Include no-op per domain and choose separately on the screen cohort.
    family=np.array([r['family'] for r in rows]); routed={}; domains={}
    for d in DOMAINS:
        ft=fit[family[fit]==d]; ss=screen[family[screen]==d]; rr=t[ft]-evaluate(x[ft],p)
        rrrows=[rows[i] for i in ss]; choices=[]
        def domain_add(name,m):
            q=domain_score(evaluate(x[ss],m),t[ss],rrrows); sc=schedule(m)
            records.append(dict(family='R11',domain=d,id=name,screen=q,schedule=sc,encoding={'kind':'base','route':d}))
            choices.append((key(q,sc,name),name,m))
        domain_add('baseline',artifact(p['w'],p['b']))
        for lam in (10.,100.,1000.):
            for strength in (.25,.5,1.):
                w,b=residual_fit(x[ft],rr,lam,strength); domain_add(f'domain-{lam:g}-{strength:g}',artifact(p['w']+w,float(p['b'])+b))
        _,name,m=min(choices,key=lambda a:a[0]); routed[d]=m; domains[d]=name
    # Expanded fixed public linear representation; preserve original coefficients.
    for f,kind,raw in [('R12','spectral',sx),('R13','position_moment',cx)]:
        for k in (16,32,64,128):
            e=raw[:,:,:k].reshape(len(rows),-1); features=np.c_[x,e]
            for lam in (10.,100.,1000.):
                for strength in (.5,1.):
                    w,b=residual_fit(e[fit],residual,lam,strength)
                    add(f,f'{kind}-{k}-{lam:g}-{strength:g}',extended(p,w,b),features,dict(kind=kind,rank=k))
    # Both new feature types together, still one affine dot product (<=8192 inputs).
    for k in (32,64,128):
        e=np.c_[sx[:,:,:k].reshape(len(rows),-1),cx[:,:,:k].reshape(len(rows),-1)]; features=np.c_[x,e]
        for lam in (10.,100.,1000.):
            for strength in (.5,1.):
                w,b=residual_fit(e[fit],residual,lam,strength)
                add('R14',f'combined-{k}-{lam:g}-{strength:g}',extended(p,w,b),features,dict(kind='combined',rank=k))
    try:
        for name,m,meta in repair_candidates(p,data['stages'],t[fit],original_fit):
            add('R15',name,m,x,{'kind':'base'},meta)
    except ValueError as exc: failures['R15']=str(exc)
    return records,winners,routed,domains,failures


def route_predict(x,rows,models):
    y=np.empty(len(rows)); families=np.array([r['family'] for r in rows]);
    if not set(families)<=set(models): raise ValueError('UNKNOWN_PUBLIC_DOMAIN')
    for d,m in models.items():
        ix=np.flatnonzero(families==d)
        if len(ix): y[ix]=evaluate(x[ix],m)
    return y


def main():
    cli=argparse.ArgumentParser(description=__doc__); cli.add_argument('--source-report',type=Path,required=True)
    cli.add_argument('--prior-report',type=Path,help='Optional NJHE11B report for independent baseline replay')
    cli.add_argument('--cache',type=Path,help='Reuse NJHE11C information-data.npz with matching sidecar')
    cli.add_argument('--device',choices=['cuda','cpu'],default='cuda'); cli.add_argument('--batch',type=int,default=4); cli.add_argument('--threads',type=int,default=4); cli.add_argument('--output-root',type=Path,default=ROOT)
    a=cli.parse_args();
    if min(a.batch,a.threads)<1: cli.error('positive batch and threads required')
    root=(a.output_root/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8])).resolve(); root.mkdir(parents=True)
    report=dict(schema='nanojev.he11c.residual-information.v1',status='RUNNING',production_admitted=False,candidate=old.CANDIDATE,screen_seed=SCREEN,fresh_seeds=list(FRESH),prior_fresh_reused_for_fit=list(old.FRESH),limits=['Research only; no directional or production changes','Domain routing requires a declared public task family; no inferred routing or privacy claim','Expanded encodings require separate requester implementation; packed clear arithmetic only, live HE not run','Original affine source kept immutable; repaired artifacts are experimental'])
    persist=lambda:base.save(root/'report.json',report); persist();print('NJHE11C REPORT',root/'report.json',flush=True)
    try:
        prior,path,p,rows=old.load_source(a.source_report); idx=base.splits(rows); cases=len(rows)//((len(base.SEEDS)+len(old.FRESH))*8)
        d=base.deck((*base.SEEDS,*old.FRESH,SCREEN,*FRESH),cases)
        if rows!=sum([d[s] for s in (*base.SEEDS,*old.FRESH)],[]): raise ValueError('DEVELOPMENT_DECK_DRIFT')
        rows+=sum([d[s] for s in (SCREEN,*FRESH)],[])
        seed=np.array([r['seed'] for r in rows]); fit=np.flatnonzero(np.isin(seed,(*base.SEEDS[2:4],*old.FRESH))); screen=np.flatnonzero(seed==SCREEN); fresh=np.flatnonzero(np.isin(seed,FRESH)); original_fit=np.flatnonzero(np.isin(seed[fit],base.SEEDS[2:4])); gold=np.array([r['gold'] for r in rows])
        base.save(root/'deck.json',rows)
        binding=dict(source_report=base.digest(a.source_report),artifact=base.digest(path),deck=base.digest(root/'deck.json'),code=base.digest(Path(__file__)),prior_code=base.digest(Path(old.__file__)),host_code=base.digest(Path(base.__file__)),dependencies={str(f.relative_to(base.NANO)):base.digest(f) for f in [base.HERE/'rewrite.py',base.HERE.parent/'njhe10h'/'host.py',base.HERE.parent/'njhe10'/'host.py',base.HERE.parent/'njhe10'/'survey.py',base.HERE.parent/'njhe09e'/'host.py',base.HERE.parent/'njhe09e'/'experiment.py']},source=prior['source'],device=a.device,batch=a.batch,threads=a.threads,layers=list(LAYERS));report['binding']=binding;report['rows_per_split']=dict(fit=len(fit),screen=len(screen),fresh=len(fresh),original_fit=len(original_fit));persist()
        if a.cache:
            meta=json.loads(a.cache.with_suffix('.json').read_text(encoding='utf-8'))
            if meta['binding']!=binding or meta['sha256']!=base.digest(a.cache): raise ValueError('CACHE_BINDING_MISMATCH')
            with np.load(a.cache,allow_pickle=False) as z: data={k:z[k] for k in z.files}
        else:
            source=base.Live(a)
            if source.identity!=prior['source']: raise ValueError('DONOR_IDENTITY_MISMATCH')
            data=capture(source,rows,p,fit);del source
        shapes=dict(x=(len(rows),16,128),spectral=(len(rows),16,128),context=(len(rows),16,128),hidden=(len(rows),1024),stages=(len(LAYERS),len(fit),16,128),extra_basis=(1024,128))
        for k,shape in shapes.items():
            if data[k].shape!=shape or not np.isfinite(data[k]).all(): raise ValueError('INVALID_CAPTURE:'+k)
        t,rank=base.teacher_probe(data['hidden'],idx['probe'],gold,128)
        if rank!=prior['teachers']['26']['effective_rank']: raise ValueError('TEACHER_RANK_MISMATCH')
        x=data['x'].reshape(len(rows),-1); y=evaluate(x,p)
        def measure(v,ix):return old.score(v[ix],t[ix],[rows[i] for i in ix])
        rec=next(r for r in prior['candidates'] if r['id']==old.CANDIDATE)
        old.replay_check(measure(y,idx['screen']),rec['screen']);old.replay_check(measure(y,idx['confirm']),prior['confirmation'][old.CANDIDATE]);report['baseline_replay']='PASS'
        if a.prior_report:
            b=json.loads(a.prior_report.read_text(encoding='utf-8'))
            if b['schema']!='nanojev.he11b.residual-bakeoff.v1' or b['binding']['source_report']!=binding['source_report'] or b['binding']['artifact']!=binding['artifact']: raise ValueError('PRIOR_REPORT_BINDING')
            old.replay_check(measure(y,np.flatnonzero(np.isin(seed,old.FRESH))),b['evaluations']['fresh_confirmation']['baseline']);report['prior_replay']='PASS'
        cache=root/'information-data.npz';np.savez_compressed(cache,**data);base.save(cache.with_suffix('.json'),dict(binding=binding,sha256=base.digest(cache)));report['cache_sha256']=base.digest(cache);persist()
        print('NJHE11C OFFLINE BAKEOFF',flush=True)
        records,winners,routed,domains,failures=select(data,t,rows,p,fit,screen,original_fit);report['screen_trials']=records;report['trial_count']=len(records);report['blocked_families']=failures
        # Freeze screen selections before evaluating independent confirmation rows.
        routed_screen=old.score(route_predict(x[screen],[rows[i] for i in screen],routed),t[screen],[rows[i] for i in screen]);routed_cost=max((schedule(m) for m in routed.values()),key=lambda s:s['proxy_cost']);rkey=key(routed_screen,routed_cost,'domain-routed')
        selection={f:dict(id=v[1],hash=base.artifact_hash(v[2]),encoding=v[4]) for f,v in winners.items()};selection['R11']=dict(id='domain-routed',domains=domains,hashes={d:base.artifact_hash(m) for d,m in routed.items()})
        selected=min([(v[0],f) for f,v in winners.items()]+[(rkey,'R11')])[1];report['selected_family']=selected;base.save(root/'frozen-selection.json',selection);report['selection_sha256']=base.digest(root/'frozen-selection.json');persist()
        results={}; predictions={'teacher':t,'baseline':y}; subsets=[('fresh',fresh),('screen',screen),('historical',idx['confirm']),*((str(s),np.flatnonzero(seed==s)) for s in FRESH)]
        for f,(_,name,m,features,encoding) in winners.items():
            yy=evaluate(features,m);predictions[f]=yy
            np.testing.assert_allclose(packed(features[fresh],m),yy[fresh],atol=1e-7,rtol=1e-7)
            dest=root/(f+'-winner.npz');np.savez(dest,**m,basis=p['basis'],bins=p['bins'],extra_basis=data['extra_basis'],encoding=np.array(json.dumps(encoding)))
            results[f]=dict(id=name,encoding=encoding,schedule=schedule(m),artifact_sha256=base.digest(dest),public_projection_coefficients=int(p['basis'].size+(1024*encoding.get('rank',0) if encoding['kind'] in ('spectral','combined') else 0)),evaluations={k:measure(yy,ix) for k,ix in subsets})
        yr=route_predict(x,rows,routed);predictions['R11']=yr; hashes={}
        for d,m in routed.items():
            ix=fresh[np.array([rows[i]['family']==d for i in fresh])];np.testing.assert_allclose(packed(x[ix],m),yr[ix],atol=1e-7,rtol=1e-7)
            dest=root/('R11-'+d+'.npz');np.savez(dest,**m,basis=p['basis'],bins=p['bins']);hashes[d]=base.digest(dest)
        results['R11']=dict(id='domain-routed',domains=domains,artifact_hashes=hashes,schedule=routed_cost,stored_scoring_coefficients=sum(schedule(m)['coefficients'] for m in routed.values()),evaluations={k:measure(yr,ix) for k,ix in subsets})
        report['family_comparison']=results;np.savez_compressed(root/'predictions.npz',**predictions)
        a0=results['R00']['evaluations']['fresh']; a1=results[selected]['evaluations']['fresh']; improved=base.pair_acc(a1)>base.pair_acc(a0) and a1['paired_teacher_agreement']>=a0['paired_teacher_agreement'] and a1['teacher_mae']<=a0['teacher_mae']
        report['status']='FRESH_INFORMATION_IMPROVEMENT' if improved else 'NO_QUALIFIED_INFORMATION_IMPROVEMENT';report['he']='NOT_RUN_PACKED_CLEAR_ONLY';report['selected_fresh_delta']=dict(domain_accuracy=base.pair_acc(a1)-base.pair_acc(a0),teacher_agreement=a1['paired_teacher_agreement']-a0['paired_teacher_agreement'],mae=a1['teacher_mae']-a0['teacher_mae'],residual_std=a1['residual_std']-a0['residual_std']);return 0
    except BaseException as exc: report.update(status='BLOCKED_OR_INTERRUPTED',error=f'{type(exc).__name__}: {exc}');raise
    finally: persist();print('NJHE11C',report['status'],'REPORT',root/'report.json',flush=True)

if __name__=='__main__':raise SystemExit(main())
