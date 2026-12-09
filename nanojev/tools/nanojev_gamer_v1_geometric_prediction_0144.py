"""0144: sealed historical calibration and prospective geometric prediction.
Research-only; uses the inherited 0137 inverse and fit guards without editing them.
"""
from __future__ import annotations
import argparse, hashlib, json, math, shutil, time, traceback
from pathlib import Path
from types import SimpleNamespace
import numpy as np

TAG='G12_0144_GEOMETRY'
HISTORY=tuple(range(100,300,10)); PROSPECTIVE=tuple(range(300,400,10))
ALPHAS=(.25,.5,.75,1.,1.5,2.)
CONTROL_ALPHAS=(1.,2.,.5,.25,.125,.0625)
RIDGE=4.; MIN_GAIN=0.00025
FEATURES={
 'spectrum':('first_gain','alpha','log_rayleigh','log_eigen_max','log_eigen_min'),
 'orientation':('first_gain','alpha','alignment','projection_gain'),
 'conditioning':('first_gain','alpha','log_condition','kernel_residual','projection_gain'),
 'curvature':('first_gain','alpha','nonlinear_error','curvature_alignment'),
 'coupling':('first_gain','alpha','projection_gain','kernel_residual','curvature_alignment','log_condition'),
}
FEATURES['hybrid']=tuple(dict.fromkeys(k for fs in FEATURES.values() for k in fs))
FEATURES['first_only']=('first_gain','alpha')  # inexpensive predictive baseline
METHODS=tuple(FEATURES)

def require(ok, message):
    if not ok: raise RuntimeError(TAG+'_'+message)
def emit(event, data): print(TAG+'_'+event+' '+json.dumps(data,sort_keys=True,allow_nan=False),flush=True)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(4*1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def atomic(path, obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,indent=2,sort_keys=True,allow_nan=False),encoding='utf-8');tmp.replace(path)
def lock(path,obj):
    if Path(path).exists():require(read(path)==obj,'LOCK_DRIFT '+str(path))
    else:atomic(path,obj)
def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def spectrum_features(r,k0,k1,q0,q1):
    """Two residual-seeded Lanczos directions, not the full Jacobian spectrum."""
    rn=np.linalg.norm(r);require(rn>0,'ZERO_PROBE_RESIDUAL');a=float(q0@k0)
    if q1 is None:
        eigen=np.array([max(a,1e-30)]);basis=k0[:,None]
    else:
        b=float(q1@k0);c=float(q1@k1);eigen=np.maximum(np.linalg.eigvalsh([[a,b],[b,c]]),1e-30);basis=np.stack([k0,k1],axis=1)
    projected=basis@np.linalg.lstsq(basis,r,rcond=1e-9)[0]
    return {'log_rayleigh':float(np.log(max(a,1e-30))), 'log_eigen_max':float(np.log(eigen[-1])), 'log_eigen_min':float(np.log(eigen[0])), 'log_condition':float(np.log(eigen[-1]/eigen[0])), 'alignment':float((r@k0)/(rn*max(np.linalg.norm(k0),1e-30))), 'projection_gain':float(1-np.linalg.norm(r-projected)/rn), 'kernel_residual':float(np.linalg.norm(k0-a*q0)/max(np.linalg.norm(k0),1e-30))}

def fit(rows, method):
    keys=FEATURES[method];require(bool(rows),'EMPTY_CALIBRATION');x=np.array([[v['features'][k] for k in keys] for v in rows]);y=np.array([v['gain'] for v in rows]);mu=x.mean(0);sd=x.std(0);sd=np.where(sd>1e-12,sd,1.);z=(x-mu)/sd;ym=float(y.mean());w=np.linalg.solve(z.T@z+RIDGE*np.eye(len(keys)),z.T@(y-ym))
    return {'keys':list(keys),'mean':mu.tolist(),'scale':sd.tolist(),'intercept':ym,'weights':w.tolist()}
def predict(model, features):
    x=np.array([features[k] for k in model['keys']]);z=(x-np.array(model['mean']))/np.array(model['scale']);return float(model['intercept']+z@np.array(model['weights']))
def choose(models, candidates, natural):
    require(natural in candidates,'MISSING_NATURAL_CANDIDATE');out={}
    for name,model in models.items():
        scores={k:predict(model,v['features']) for k,v in candidates.items()};best=max(scores,key=lambda k:(scores[k],k==natural));selected=best if scores[best]-scores[natural]>=MIN_GAIN else natural
        out[name]={'selected':selected,'predicted_gain':scores[selected],'predicted_uplift':scores[selected]-scores[natural],'scores':scores}
    return out

def train(windows):
    rows=[{'parent':w['parent'],**r} for w in windows for r in w['candidates'].values()];models={m:fit(rows,m) for m in METHODS};loo={m:[] for m in METHODS}
    for w in windows:
        train_rows=[r for r in rows if r['parent']!=w['parent']];valid=w['candidates']
        if not train_rows or w['natural'] not in valid:continue
        # Retrospective descriptive cross-validation. 290 is known, not blind.
        decisions=choose({m:fit(train_rows,m) for m in METHODS},valid,w['natural'])
        for m,dec in decisions.items():
            actual=valid[dec['selected']]['gain'];base=valid[w['natural']]['gain'];loo[m].append({'parent':w['parent'],'selected':dec['selected'],'gain':actual,'uplift':actual-base,'prediction_error':dec['predicted_gain']-actual,'qualified':valid[dec['selected']]['qualified']})
    return {'models':models,'retrospective_grouped_cv':loo,'calibration_parents':[w['parent'] for w in windows],'rows':len(rows),'known_positive_290_not_blind':True}

def inherited():
    import torch
    from tools import nanojev_gamer_v1_extended_aggregate_convergence_0137 as H
    from tools import nanojev_gamer_v1_wobble_verification_0138 as W
    return torch,H,W

def context(args):
    torch,H,W=inherited();root=Path(args.root).resolve();out=Path(args.output).resolve() if args.output else root/('g1-g2-geometric-prediction-0144-smoke' if args.command=='smoke' else 'g1-g2-geometric-prediction-0144');require(out.parent==root and out.name.startswith('g1-g2-geometric-prediction-0144'),'OUTPUT_SCOPE');s=W.context(SimpleNamespace(root=str(root),output=None,device=args.device,start=90));parents={100:(s.blocks[100][0]/'student.pt',s.blocks[100][1])};p143=root/'g1-g2-coupled-continuation-0143';report=read(p143/'result.json');require(report['status']=='COUPLED_CONTINUATION_COMPLETE' and report['final_step']==300 and report['reference_restored'] and not report['production_modified'] and not report['confirmation_accessed'],'0143_NOT_COMPLETE')
    # Verify control lineage, not the selected 290 branch. Start 300 from control.
    prev=parents[100][1]['checkpoint_sha256'];p140=root/'g1-g2-continuation-bakeoff-0140'
    for n in range(110,301,10):
        folder=(p140 if n<=200 else p143)/'control'/f'step-{n}';rr=read(folder/'receipt.json');q=read(folder/'fit.json');require(rr['previous']==prev and rr['start']==n-10 and rr['end']==rr['requested_end']==n,f'PARENT_CHAIN step={n} expected_previous={prev} observed={rr}');require(rr['checkpoint_sha256']==sha(folder/'student.pt') and rr['fit_sha256']==sha(folder/'fit.json') and rr['state_sha256']==q['state_sha256'] and q['guard_pass'] and q['stop']=='STEP_LIMIT',f'PARENT_ASSET step={n} folder={folder}')
        if n>=200:require(rr==report['control'][str(n)]['receipt'],f'0143_CONTROL_RECEIPT step={n}')
        if n>200:
            for asset in ('receipt.json','fit.json','student.pt'):
                expected=report['assets'][f'control/step-{n}/{asset}']; observed=rr['checkpoint_sha256'] if asset=='student.pt' else rr['fit_sha256'] if asset=='fit.json' else sha(folder/asset);require(expected==observed,f'0143_ASSET step={n} asset={asset} expected={expected} observed={observed}')
        parents[n]=(folder/'student.pt',rr);prev=rr['checkpoint_sha256'];emit('PARENT_VERIFIED',{'step':n,'path':str(folder),'residual':q['trajectory'][-1]['common_residual']})
    ident={'source':sha(__file__),'solver':sha(H.__file__),'0143_report_sha256':sha(p143/'result.json'),'parents':{str(n):r for n,(_,r) in parents.items()},'history':list(HISTORY),'prospective':list(PROSPECTIVE),'smoke_only':args.command=='smoke','alphas':list(ALPHAS),'features':{k:list(v) for k,v in FEATURES.items()},'ridge':RIDGE,'min_gain':MIN_GAIN,'deck_sha256':digest(deck()),'research_only':True,'device':args.device};return s,parents,out,ident

def deck():
    # Fixed before any live observations; distinct from 0137/0139 prompts.
    rows=[]
    for i in range(12):
        x=481237+379*i;y=163+19*i;z=37+7*i
        cases=[('math',f'Find the signed difference when {x+y} is taken away from {x}.',-y,y),('preserve',f'Between the integers {-x} and {-z}, identify the greater integer.',-z,-x)]
        for k,q,a,b in cases:rows.append({'id':digest(q)[:24],'kind':k,'prompt':q,'answer':str(a),'wrong':str(b)})
    return rows

class Live:
    def __init__(self,s,out):
        torch,H,W=inherited();self.torch,self.H,self.W=torch,H,W;self.s=s;self.out=out;self.L,self.R,self.P,self.C,self.O=H.L,H.R,H.P,H.C,H.O;self.pa=s.pa;self.d,m=self.L.setup(s.b,s.c);d=self.d;pa=self.pa;pa.fit_rows=self.P.deck(d,d.train,s.c.A);pa.dev_rows=self.P.deck(d,d.dev,s.c.A);pa.fresh_rows=self.R.fresh();self.original=self.L.Snapshot(d.ps);self.original_hash=s.c.A.state_hash(d.ps);require(self.original_hash==read(s.old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT');self.M=self.P.Measure(d,m,pa.fit_rows);self.layout=self.C.case_layout(d,m,s.c.A);target=read(s.old/'target-measurements.json');self.desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];require(target['original_state_sha256']==self.original_hash and len(self.desired)==len(self.M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(self.desired,self.M.ref)),'TARGET_REPLAY_DRIFT');self.base=self.fit();self.op,self.target,_=self.C.bind(self.M,self.C.PRECISE,self.desired,[{} for _ in self.desired],{});self.load((s.old/'arms'/'0.01-precise'/'student.pt',s.parent['parent']));self.plan_source=self.fit();spec,manifest=H.target_plan(self.M,self.layout,self.desired,self.base,self.plan_source,pa.margin);require(manifest['coordinates']==s.parentfit['target_manifest']['coordinates'],'TARGET_PLAN_DRIFT');self.targetop,self.tt=H.targeted_operator(self.M,spec);require(not {v['prompt'] for v in deck()} & {x['r']['prompt'] for cohort in (d.train,d.dev,d.pres,d.dp) for x in cohort},'DECK_COLLISION');self.independent_base=None;self.independent_ref=None
    def fit(self):return self.R.fit_eval(self.d,self.s.c,self.pa,long=True)
    def load(self,parent):self.H.replay_checkpoint(self.s.c,self.d,*parent)
    def restore(self):self.original.restore();require(self.s.c.A.state_hash(self.d.ps)==self.original_hash,'REFERENCE_RESTORE_FAILED')
    def residual(self):return float((self.target-self.op.values().double()).norm())
    def propose(self,r):
        before=dict(self.op.calls);mask=self.O.Masked(self.op,1.,self.H.SEED,float('inf'));g,sc,pred,receipt=self.O.propose(mask,r,self.pa.low_radius,self.pa.krylov,[],True);cost={k:self.op.calls[k]-before[k] for k in ('jvp','vjp')};require(max(cost.values())<=self.pa.krylov+1,f'INVERSE_BUDGET {cost}');return g,sc,pred,receipt,cost
    def probe(self,r):
        q0=r/r.norm();mask=self.O.Masked(self.op,1.,self.H.SEED,float('inf'));before=dict(self.op.calls);k0=mask.kernel(q0);w=k0-q0*(q0@k0);q1=w/w.norm() if float(w.norm())>max(1e-12,float(k0.norm())*1e-10) else None;k1=mask.kernel(q1) if q1 is not None else None;cost={k:self.op.calls[k]-before[k] for k in ('jvp','vjp')};cpu=lambda x:x.detach().cpu().numpy() if x is not None else None;features=spectrum_features(*map(cpu,(r,k0,k1,q0,q1)));require(max(cost.values())<=2,f'PROBE_BUDGET {cost}');return features,cost
    def guard(self,prior,score):
        ok,guard=self.H.gate(self.base,prior,score,self.pa.max_kl);losses={k:sorted(v-self.R.sets(score)[k]) for k,v in self.R.sets(prior).items()};return bool(ok and not any(losses.values())),{'guard':guard,'prior_losses':losses}
    def move(self,snap,g,sc,alpha):
        # Candidate proposal stored on CPU to avoid keeping an extra full model on GPU.
        snap.restore()
        with self.torch.no_grad():
            for p,v in zip(self.d.ps,g):p.add_(v.to(p.device),alpha=sc*alpha)
    def independent(self):
        require(self.independent_ref is not None,'INDEPENDENT_BEFORE_REFERENCE')
        with self.torch.no_grad():rows,_=self.L.fresh_eval(self.d,self.s.c.R,deck(),self.independent_ref)
        out={}
        for kind in ('math','preserve'):
            pair=[(x,y) for x,y in zip(rows,self.independent_base) if x['kind']==kind];out[kind]={'choice_correct':sum(x['choice_correct'] for x,_ in pair),'free_correct':sum(x['free_correct'] for x,_ in pair),'mean_reference_kl':float(np.mean([x['kl'] for x,_ in pair])),'margin_rms':float(np.sqrt(np.mean([(x['margin']-y['margin'])**2 for x,y in pair]))),'choice_ids':[x['id'] for x,_ in pair if x['choice_correct']],'free_ids':[x['id'] for x,_ in pair if x['free_correct']]}
        return out
    def control(self,parent,n,ident):
        folder=self.out/'control'/f'step-{n+10}';folder.mkdir(parents=True,exist_ok=True);H=self.H
        if (folder/'receipt.json').exists():rr,q=H.verify_block(folder,ident,parent[1]['checkpoint_sha256'],n,n+10);return (folder/'student.pt',rr),q
        self.load(parent);prior=self.fit();self.pa.steps=10;q=H.continue_block(self.d,self.s.c,self.M,self.layout,self.desired,self.base,prior,self.plan_source,self.pa,H.ROW,H.SEED,n,0);require(q['stop']=='STEP_LIMIT' and len(q['history'])==10 and all(x['accepted'] for x in q['history']),f'CONTROL_STOP parent={n} stop={q["stop"]} accepted={[x["accepted"] for x in q["history"]]}');rr=H.save_block(folder,ident,parent[1]['checkpoint_sha256'],n,n+10,q,self.d.ps);return (folder/'student.pt',rr),q
    def window(self,parent,n,models=None,smoke=False):
        path=self.out/'windows'/f'{n}.json';planpath=self.out/'windows'/f'{n}-predictions.json';receiptpath=self.out/'windows'/f'{n}-receipt.json';pros=models is not None
        if path.exists():
            require(receiptpath.exists() and read(receiptpath)=={'window_sha256':sha(path),'prediction_sha256':sha(planpath)},f'WINDOW_RECEIPT_MISSING_OR_DRIFT {receiptpath}');result=read(path);require(result['parent_sha256']==parent[1]['checkpoint_sha256'] and result['predictor_digest']==(digest(models) if pros else None),f'WINDOW_IDENTITY_DRIFT {n}');require(result['prediction_sha256']==sha(planpath),f'PREDICTION_DRIFT {n}');return result
        self.load(parent);prior=self.fit();snap=self.L.Snapshot(self.d.ps);r0=self.target-self.op.values().double();rn=float(r0.norm());start=time.monotonic();g,sc,pred,receipt,firstcost=self.propose(r0);require(g is not None and sc>0,f'NO_FIRST_PROPOSAL parent={n} solver={receipt}');wn=self.L.vnorm(g)*sc;gcpu=tuple(v.detach().cpu() for v in g);del g;self.P.cleanup(self.pa.device);firstseconds=time.monotonic()-start;cap=self.pa.low_radius/max(wn,1e-30);candidates={};rejected={};natural=None
        try:
            # Include inherited fallback scales; duplicate capped values collapse.
            def key(a):return repr(float(min(cap,a)))
            for k in dict.fromkeys(key(a) for a in ((.5,1.) if smoke else ALPHAS+CONTROL_ALPHAS)):
                self.W.mark(f'0144 {n} pre-outcome features alpha={k}');t=time.monotonic();alpha=float(k);self.move(snap,gcpu,sc,alpha);r=self.target-self.op.values().double();after=float(r.norm());score=self.fit();ok,guard=self.guard(prior,score);mv=snap.diff()['l2'];acc,counts=self.H.accuracy(self.base,score);eligible=ok and mv<=self.pa.low_radius*1.01 and after<rn*(1-1e-6);info={'alpha':alpha,'first_residual':after,'first_l2':mv,'guard':guard,'accuracy':acc,'counts':counts}
                if not eligible:rejected[k]={**info,'forward_seconds':time.monotonic()-t};continue
                err=r0-r-alpha*pred;features={'alpha':alpha,'first_gain':1-after/rn,'nonlinear_error':2*float(err.norm())/(rn*max(alpha*alpha,1e-30)),'curvature_alignment':float(r@err)/max(float(r.norm()*err.norm()),1e-30)};forward_seconds=time.monotonic()-t;t=time.monotonic();geo,cost=self.probe(r);features.update(geo);candidates[k]={**info,'features':features,'probe_pairs':max(cost.values()),'probe_derivatives':cost,'forward_seconds':forward_seconds,'probe_seconds':time.monotonic()-t};emit('FEATURES',{'parent':n,'candidate':k,**candidates[k]})
            for a in CONTROL_ALPHAS:
                if key(a) in candidates:natural=key(a);break
            require(natural is not None,f'NO_GUARDED_NATURAL_FIRST parent={n} rejected={rejected}');predictions=choose(models,candidates,natural) if pros else {};plan={'parent':n,'parent_sha256':parent[1]['checkpoint_sha256'],'predictor_digest':digest(models) if pros else None,'natural':natural,'features':{k:v['features'] for k,v in candidates.items()},'predictions':predictions};lock(planpath,plan);emit('PREDICTIONS_LOCKED',{'parent':n,'natural':natural,'predictions':predictions,'path':str(planpath)})
            # No second solve has occurred before this point. Oracle labels cannot influence plan.
            for k,row in candidates.items():
                self.W.mark(f'0144 {n} oracle second solve alpha={k}');t=time.monotonic();self.move(snap,gcpu,sc,row['alpha']);prior2=self.fit();r=self.target-self.op.values().double();require(math.isclose(float(r.norm()),row['first_residual'],rel_tol=2e-5,abs_tol=2e-6),f'FIRST_REPLAY_DRIFT parent={n} alpha={k} expected={row["first_residual"]} observed={float(r.norm())}');s2=self.L.Snapshot(self.d.ps);g2,sc2,p2,solver,cost=self.propose(r);chosen=None;trials=[]
                if g2 is not None and sc2>0:
                    cap2=self.pa.low_radius/max(self.L.vnorm(g2)*sc2,1e-30)
                    for a in dict.fromkeys(min(cap2,x) for x in CONTROL_ALPHAS):
                        s2.move(g2,sc2*a);end=self.residual();score=self.fit();ok,guard=self.guard(prior2,score);acc,counts=self.H.accuracy(self.base,score);mv=s2.diff()['l2'];qualified=ok and mv<=self.pa.low_radius*1.01 and end<float(r.norm())*(1-1e-6);trial={'alpha':a,'end':end,'guard':guard,'accuracy':acc,'counts':counts,'l2':mv,'qualified':qualified};trials.append(trial)
                        if qualified:chosen=trial;break
                del g2;del s2;self.P.cleanup(self.pa.device);row.update({'qualified':chosen is not None,'second':chosen,'second_solver':solver,'second_trials':trials,'second_pairs':max(cost.values()),'second_derivatives':cost,'second_seconds':time.monotonic()-t,'gain':1-chosen['end']/rn if chosen else 0.,'state_sha256':self.s.c.A.state_hash(self.d.ps) if chosen else None});emit('ORACLE_OUTCOME',{'parent':n,'candidate':k,'gain':row['gain'],'qualified':row['qualified'],'second_pairs':row['second_pairs'],'second':chosen})
                # Predictions are immutable; independent labels are never inputs. Only
                # score selected and natural candidates, after their outcome is sealed.
                if pros and chosen and (k==natural or k in {v['selected'] for v in predictions.values()}):
                    evidence=self.out/'window-evidence'/f'{n}-{k}.json';locked={x:y for x,y in row.items() if x not in ('forward_seconds','probe_seconds','second_seconds')};lock(evidence,locked);row['independent']=self.independent()
            require(candidates[natural]['qualified'],f'NATURAL_SECOND_FAILED parent={n} candidate={candidates[natural]}');oracle=max((k for k,v in candidates.items() if v['qualified']),key=lambda k:candidates[k]['gain']);result={'parent':n,'parent_sha256':parent[1]['checkpoint_sha256'],'predictor_digest':digest(models) if pros else None,'prediction_sha256':sha(planpath),'natural':natural,'oracle':oracle,'first_pairs':max(firstcost.values()),'first_derivatives':firstcost,'first_seconds':firstseconds,'candidates':candidates,'rejected':rejected,'predictions':predictions,'parent_residual':rn,'fresh_used_for_selection':False};atomic(path,result);lock(receiptpath,{'window_sha256':sha(path),'prediction_sha256':sha(planpath)});emit('WINDOW_COMPLETE',{'parent':n,'natural_gain':candidates[natural]['gain'],'oracle_gain':candidates[oracle]['gain'],'report':str(path)});return result
        finally:snap.restore();del gcpu;self.P.cleanup(self.pa.device)

def comparison(w,q):
    """Compare each frozen policy with the next completed control at >= cost.
    A failed selected arm costs its complete attempted work and returns parent.
    Shared research work is charged separately; no claim of end-to-end speedup.
    """
    natural=w['candidates'][w['natural']];base_gain=natural['gain'];rn=w['parent_residual'];points=q['trajectory'];hist=q['history'];require(len(points)==len(hist)+1,'CONTROL_TRAJECTORY_NOT_ONE_COMMIT_PER_ATTEMPT');out={}
    # Same-parent native pair check: the extra probes must not alter the baseline.
    require(math.isclose(points[0]['common_residual'],rn,rel_tol=2e-5,abs_tol=2e-6),'CONTROL_PARENT_RESIDUAL_DRIFT')
    require(points[2]['counts']==natural['second']['counts'] and math.isclose(points[2]['kl'],natural['second']['guard']['guard']['kl'],rel_tol=2e-5,abs_tol=2e-7) and math.isclose(points[2]['common_residual'],natural['second']['end'],rel_tol=2e-5,abs_tol=2e-6),f'NATURAL_REPLAY_DRIFT parent={w["parent"]} expected={points[2]["common_residual"]} observed={natural["second"]["end"]}')
    fw=sum(v['forward_seconds'] for v in w['candidates'].values())+sum(v.get('forward_seconds',0.) for v in w['rejected'].values());probe_pairs=sum(v['probe_pairs'] for v in w['candidates'].values());probe_seconds=sum(v['probe_seconds'] for v in w['candidates'].values());all_pairs=w['first_pairs']+probe_pairs+sum(v['second_pairs'] for v in w['candidates'].values());all_seconds=w['first_seconds']+fw+probe_seconds+sum(v['second_seconds'] for v in w['candidates'].values())
    def match(cost,field):
        for i,h in enumerate(hist,1):
            if h[field]>=cost:return {'step':h['step'],'actual_cost':h[field],'residual':points[i]['common_residual'],'gain':1-points[i]['common_residual']/rn}
        return None
    for m,dec in w['predictions'].items():
        row=w['candidates'][dec['selected']];gain=row['gain'];probes=m not in ('curvature','first_only');pairs=w['first_pairs']+(probe_pairs if probes else 0)+row['second_pairs'];seconds=w['first_seconds']+fw+(probe_seconds if probes else 0)+row['second_seconds'];cm=match(pairs,'spent_pairs');tm=match(seconds,'seconds');changed=dec['selected']!=w['natural'];qualified=row['qualified'];ind=row.get('independent');nat=natural.get('independent');lost={}
        if ind is not None and nat is not None:
            for kind in ('math','preserve'):
                for c in ('choice_ids','free_ids'):lost[kind+'_'+c]=sorted(set(nat[kind][c])-set(ind[kind][c]))
        out[m]={'selected':dec['selected'],'intervention':changed,'qualified':qualified,'predicted_gain':dec['predicted_gain'],'predicted_uplift':dec['predicted_uplift'],'gain':gain,'uplift':gain-base_gain,'false_positive':changed and (not qualified or gain<=base_gain+MIN_GAIN),'missed_opportunity':not changed and w['candidates'][w['oracle']]['gain']>base_gain+MIN_GAIN,'pairs_including_prediction':pairs,'seconds_including_prediction':seconds,'gain_per_pair':gain/pairs,'gain_per_second':gain/max(seconds,1e-9),'matched_pair_control':cm,'matched_time_control':tm,'beats_pair_cost_control':bool(cm is not None and qualified and gain>cm['gain']),'beats_time_cost_control':bool(tm is not None and qualified and gain>tm['gain']),'independent':ind,'independent_losses_vs_natural':lost,'oracle_regret':w['candidates'][w['oracle']]['gain']-gain,'actual_opportunity':w['candidates'][w['oracle']]['gain']>base_gain+MIN_GAIN,'captured_opportunity':changed and qualified and gain>base_gain+MIN_GAIN}
    return {'parent':w['parent'],'natural_gain':base_gain,'natural_independent':natural.get('independent'),'oracle_gain':w['candidates'][w['oracle']]['gain'],'oracle_alpha':w['oracle'],'oracle_all_pairs':all_pairs,'oracle_all_seconds_excluding_independent':all_seconds,'control_pairs':q['derivative_pairs'],'control_seconds':q['optimizer_seconds'],'methods':out}

def summarize(windows):
    out={}
    for m in METHODS:
        rows=[w['methods'][m] for w in windows];n=len(rows);require(n>0,'NO_PROSPECTIVE_WINDOWS');out[m]={'windows':n,'interventions':sum(r['intervention'] for r in rows),'false_positives':sum(r['false_positive'] for r in rows),'actual_opportunities':sum(r['actual_opportunity'] for r in rows),'captured_opportunities':sum(r['captured_opportunity'] for r in rows),'missed_opportunities':sum(r['missed_opportunity'] for r in rows),'mean_absolute_prediction_error':float(np.mean([abs(r['predicted_gain']-r['gain']) for r in rows])),'mean_absolute_uplift_error':float(np.mean([abs(r['predicted_uplift']-r['uplift']) for r in rows])),'qualified_windows':sum(r['qualified'] for r in rows),'independent_scored_windows':sum(r['independent'] is not None for r in rows),'mean_oracle_regret':float(np.mean([r['oracle_regret'] for r in rows])),'mean_uplift':float(np.mean([r['uplift'] for r in rows])),'total_gain_per_pair':sum(r['gain'] for r in rows)/sum(r['pairs_including_prediction'] for r in rows),'total_gain_per_second':sum(r['gain'] for r in rows)/sum(r['seconds_including_prediction'] for r in rows),'pair_cost_comparisons':sum(r['matched_pair_control'] is not None for r in rows),'time_cost_comparisons':sum(r['matched_time_control'] is not None for r in rows),'pair_cost_wins':sum(r['beats_pair_cost_control'] for r in rows),'time_cost_wins':sum(r['beats_time_cost_control'] for r in rows),'independent_loss_windows':sum(any(r['independent_losses_vs_natural'].values()) for r in rows),'mean_gain_minus_pair_cost_control':float(np.mean([r['gain']-r['matched_pair_control']['gain'] for r in rows if r['matched_pair_control'] is not None])) if any(r['matched_pair_control'] is not None for r in rows) else None,'mean_gain_minus_time_cost_control':float(np.mean([r['gain']-r['matched_time_control']['gain'] for r in rows if r['matched_time_control'] is not None])) if any(r['matched_time_control'] is not None for r in rows) else None}
    qualified=[m for m,v in out.items() if v['pair_cost_comparisons']==v['time_cost_comparisons']==v['qualified_windows']==v['independent_scored_windows']==v['windows'] and v['mean_gain_minus_pair_cost_control']>0 and v['mean_gain_minus_time_cost_control']>0 and v['independent_loss_windows']==0]
    return {'methods':out,'qualified':qualified,'winner':max(qualified,key=lambda m:out[m]['mean_gain_minus_pair_cost_control']) if qualified else None,'qualification':'positive mean gain against at-least-cost controls on both clocks, all windows matched, zero independent correctness losses; exploratory, not certification'}

def run(args,s,parents,out,identity):
    out.mkdir(parents=True,exist_ok=True);require(not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');lock(out/'identity.json',identity);ident=digest(identity);finalpath=out/'result.json';failure=out/'last-failure.json'
    if finalpath.exists():
        report=read(finalpath);require(report['identity']==ident and all(sha(out/k)==v for k,v in report['assets'].items()),'RESULT_DRIFT');emit('REUSED',{'report':str(finalpath),'status':report['status']});return
    require(shutil.disk_usage(out).free>27_000_000_000,'DISK_RESERVE_27GB_REQUIRED');live=None;run_started=time.monotonic()
    try:
        live=Live(s,out);cal=[]
        for n in HISTORY:cal.append(live.window(parents[n],n))
        predictor=train(cal);lock(out/'predictor-lock.json',predictor);emit('PREDICTOR_LOCKED',{'path':str(out/'predictor-lock.json'),'rows':predictor['rows'],'parents':predictor['calibration_parents']})
        # Complete natural control first; predictors already frozen. Only its
        # parent receipts are passed into prospective windows.
        control={};control_parents={300:parents[300]}
        for n in PROSPECTIVE:
            live.W.mark(f'0144 control {n+1}-{n+10}');end,q=live.control(control_parents[n],n,ident);control_parents[n+10]=end;control[n]=q;emit('CONTROL_LOCKED',{'step':n+10,'residual':q['trajectory'][-1]['common_residual'],'pairs':q['derivative_pairs']})
        lock(out/'control-lock.json',{'parents':{str(n):p[1] for n,p in control_parents.items()},'predictor_sha256':sha(out/'predictor-lock.json')});live.restore()
        with live.torch.no_grad():live.independent_base,live.independent_ref=live.L.fresh_eval(live.d,live.s.c.R,deck())
        live.load(control_parents[300]);ind300=live.independent();live.load(control_parents[400]);ind400=live.independent();atomic(out/'independent-control-endpoints.json',{'300':ind300,'400':ind400});pros=[]
        for n in PROSPECTIVE:
            w=live.window(control_parents[n],n,predictor['models']);c=comparison(w,control[n]);lock(out/'comparisons'/f'{n}.json',c);pros.append(c);emit('PROSPECTIVE_COMPARISON',c)
        summary=summarize(pros);live.restore();assets={str(p.relative_to(out)).replace('\\','/'):sha(p) for p in out.rglob('*') if p.is_file() and p.name not in ('last-failure.json','result.json') and p.suffix in ('.json','.pt')};report={'status':'GEOMETRIC_PREDICTION_COMPLETE','identity':ident,'reference_restored':True,'production_modified':False,'confirmation_accessed':False,'certification':False,'current_invocation_elapsed_seconds':time.monotonic()-run_started,'control_final_step':400,'control_final_residual':control[390]['trajectory'][-1]['common_residual'],'control_pairs':sum(q['derivative_pairs'] for q in control.values()),'historical_research_pairs':sum(w['first_pairs']+sum(v['probe_pairs']+v['second_pairs'] for v in w['candidates'].values()) for w in cal),'prospective_research_pairs':sum(w['oracle_all_pairs'] for w in pros),'calibration':predictor,'prospective':pros,'summary':summary,'independent_control':{'300':ind300,'400':ind400},'assets':assets,'interpretation':'Common-parent counterfactual policy comparison, not a deployed 100-step winner trajectory. Prediction costs counted; calibration and oracle research costs separate. No independent labels used for prediction.'};atomic(finalpath,report);emit('COMPLETE',{'report':str(finalpath),'summary':summary});failure.unlink(missing_ok=True)
    except BaseException as exc:
        trace=traceback.format_exc();traceback.clear_frames(exc.__traceback__);restored=False;restore_error=None
        if live is not None:
            try:live.P.cleanup(args.device);live.restore();restored=True
            except BaseException as e:restore_error=repr(e)
        info={'status':'FAIL','error':str(exc),'traceback':trace,'reference_restored':restored,'restore_error':restore_error,'output':str(out)};atomic(failure,info);emit('FAIL',info);raise

def smoke(args,s,parents,out,identity):
    out.mkdir(parents=True,exist_ok=True);require(not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');lock(out/'identity.json',identity);live=None
    try:
        live=Live(s,out);w=live.window(parents[290],290,smoke=True);expected=read(Path(args.root)/'g1-g2-coupled-continuation-0143'/'result.json')['windows']['290']['screen'];native=w['candidates'][w['natural']];half=next((v for v in w['candidates'].values() if math.isclose(v['alpha'],.5)),None);require(half is not None and half['qualified'],'SMOKE_HALF_NOT_QUALIFIED');observed={'natural_end':native['second']['end'],'half_end':half['second']['end']};wanted={'natural_end':expected['control_two_move']['common_residual'],'half_end':expected['arms']['paired_preparation']['end']};ok=all(math.isclose(observed[k],v,rel_tol=2e-5,abs_tol=2e-6) for k,v in wanted.items());live.restore();report={'status':'PASS' if ok else 'FAIL','expected':wanted,'observed':observed,'reference_restored':True,'report':str(out/'smoke-result.json')};atomic(out/'smoke-result.json',report);emit('SMOKE',report);require(ok,f'SMOKE_REPLAY_MISMATCH expected={wanted} observed={observed}')
    except BaseException as exc:
        trace=traceback.format_exc();traceback.clear_frames(exc.__traceback__);restored=False
        if live is not None:
            try:live.P.cleanup(args.device);live.restore();restored=True
            except BaseException:pass
        failure={'status':'FAIL','error':str(exc),'traceback':trace,'reference_restored':restored,'output':str(out)};atomic(out/'last-failure.json',failure);emit('FAIL',failure);raise

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','smoke','run'));p.add_argument('--device',choices=('cuda',),default='cuda');p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');a=p.parse_args();torch,H,W=inherited();require(torch.cuda.is_available(),'CUDA_REQUIRED')
    with W.Progress():
        s,parents,out,identity=context(a);emit('AUDIT',{'ready':True,'output':str(out),'calibration_parents':list(HISTORY),'prospective_parents':list(PROSPECTIVE),'control_pair_budget':500,'maximum_window_pairs':5+len(set(ALPHAS+CONTROL_ALPHAS))*7,'maximum_total_pair_budget':500+30*(5+len(set(ALPHAS+CONTROL_ALPHAS))*7),'methods':list(METHODS),'production_modified':False,'parent_300':str(parents[300][0]),'independent_cases':len(deck()),'note':'No model writes outside output; source and checkpoint lineage verified.'})
        if a.command=='run':run(a,s,parents,out,identity)
        elif a.command=='smoke':smoke(a,s,parents,out,identity)
if __name__=='__main__':main()
