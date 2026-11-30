"""0136: full 2^3 objective/direction/radius factorial; time measured, never a cutoff."""
from __future__ import annotations
import argparse, itertools, math, random, time
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_orthogonal_recovery_0135 as O
C=O.C; R=O.R; P=O.P; L=O.L; need=L.need
TAG='G12_0136_OBJECTIVE'
FACTORS=('targeted','inverse','magnitude')
PARENT_SCREEN='g1-g2-orthogonal-recovery-0135-30fb494aba9b'
SCREEN_ID='30fb494aba9b23a3f01f55c399e9c56af990cf42f480a5d6ca4cc3b26190cac3'
SCREEN_LOCK='3a89317d25e171f2f77c9fe3cf155e7289b4dd4dd496234fa8307d9ad106af52'
TOL=1e-10
accuracy=O.accuracy; gate=O.gate

def emit(k,v):print(TAG+'_'+k+' '+L.json.dumps(v,sort_keys=True,allow_nan=False),flush=True)

def design(active=FACTORS,fixed=None):
    fixed=fixed or {};need(set(active)|set(fixed)==set(FACTORS) and not set(active)&set(fixed) and len(active)==len(set(active)),'FACTOR_PARTITION')
    return [{**fixed,**dict(zip(active,bits))} for bits in itertools.product((0,1),repeat=len(active))]

def fresh():
    rows=[]
    def add(k,q,a,b):rows.append({'kind':k,'id':L.digest(q)[:24],'prompt':q,'answer':str(a),'wrong':str(b)})
    for i in range(8):
        x=172391+419*i;y=117+19*i;z=29+7*i
        add('math',f'What signed number must be added to {x+y} to obtain {x}?',-y,y)
        add('math',f'Evaluate negative {y} minus positive {z}.',-y-z,z-y)
        add('preserve',f'Which of {-x} and {-y} lies farther to the left on the number line?',-x,-y)
    for n,o,p,w in [('Soren','compass','trunk','cupboard'),('Mira','scarf','alcove','pantry'),('Tessa','coin','pouch','vase'),('Felix','ticket','folder','bookcase')]:
        add('preserve',f'{n} put a {o} inside the {p}, not the {w}. Where is the {o}?',p,w)
    return rows

def target_plan(M,layout,desired,base,source,margin):
    """Frozen fitting-only missing identities; canonical signed choices, canonical
    preservation signed to original correct class, and gold greedy token margins
    (a proxy, NOT a differentiable marked-answer or exact-generation score).
    Normalize each identity within its channel by number of selected coordinates.
    """
    b,s=R.sets(base),R.sets(source);missing={k:b[k]-s[k] for k in b};spec=[]
    for i,z in enumerate(desired):
        for k in ('choice','margin','pres'):
            if k not in z:continue
            ids=layout[i][k];n=z[k].numel();need(len(ids)==n,'LAYOUT_LENGTH')
            if k=='choice':need(n%3==0,'CHOICE_LAYOUT');indices=range(n//3);wanted=missing['choice']
            elif k=='pres':
                count=len(set(ids));need(count>0 and n>=3*count,'PRES_LAYOUT');indices=range(n-3*count,n-2*count);wanted=missing['preservation']
            else:indices=range(n);wanted=missing['marked']|missing['free']|missing['strict']
            for j in indices:
                if ids[j] not in wanted:continue
                sign=1. if k!='pres' or float(z[k][j])>0 else -1.
                if k!='margin':need(sign*float(z[k][j])>0,'ORIGINAL_MARGIN_NOT_POSITIVE:'+ids[j])
                # For originally correct choices, require a positive margin no larger
                # than the original. Greedy token proxy uses a small positive floor.
                eps=margin if k=='margin' else min(margin,sign*float(z[k][j]))
                spec.append({'block':i,'family':k,'index':j,'id':ids[j],'sign':sign,'threshold':eps})
    counts={};channels={}
    for v in spec:
        key=(v['family'],v['id']);counts[key]=counts.get(key,0)+1;channels.setdefault(v['family'],set()).add(v['id'])
    for v in spec:v['scale']=1/math.sqrt(counts[(v['family'],v['id'])]*len(channels[v['family']])*len(channels))
    covered={k:sorted({v['id'] for v in spec if v['family']==k}) for k in ('choice','margin','pres')}
    need(set(covered['choice'])==missing['choice'] and set(covered['pres'])==missing['preservation'] and set(covered['margin'])==missing['marked']|missing['free']|missing['strict'],'MISSING_TARGET_COORDINATES')
    return spec,{'missing_fit':{k:sorted(v) for k,v in missing.items()},'coordinates':spec,'covered':covered,'token_proxy':'gold answer including EOS; not marked-answer correctness'}

def targeted_operator(M,spec):
    fs=[];dev=M.d.device
    for i,raw in enumerate(M.blocks):
        entries=[v for v in spec if v['block']==i]
        if not entries:continue
        def f(call,raw=raw,entries=entries):
            v=raw(call);return torch.stack([-torch.relu(v[e['family']][e['index']].new_tensor(e['threshold'])-e['sign']*v[e['family']][e['index']])*e['scale'] for e in entries])
        fs.append(f)
    need(bool(fs),'NO_DAMAGED_FIT_TARGETS');return L.Operator(M.d.model,fs),torch.zeros(len(spec),device=dev,dtype=torch.float64)

def target_readout(M,spec):
    vals=M.capture();return [{'id':e['id'],'family':e['family'],'index':e['index'],'block':e['block'],'signed_margin':e['sign']*float(vals[e['block']][e['family']][e['index']]),'threshold':e['threshold']} for e in spec]

def solve(d,c,M,layout,desired,base,source,a,row,seed):
    start=time.monotonic();spec,manifest=target_plan(M,layout,desired,base,source,a.margin);common,ct,_=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{});targetop,tt=targeted_operator(M,spec);op,target=(targetop,tt) if row['targeted'] else (common,ct)
    common0=P.norm(ct-common.values().double());target0=P.norm(tt-targetop.values().double());radius=a.high_radius if row['magnitude'] else a.low_radius;prior=source;score,counts=accuracy(base,source);points=[{'seconds':0.,'accuracy':score,'counts':counts,'common_residual':common0,'targeted_residual':target0}];hist=[];spent=0;stale=0;stop='STEP_LIMIT';budget=a.steps*(a.krylov+1);limit=a.steps if row['inverse'] else budget
    manifest['initial_margins']=target_readout(M,spec)
    emit('TARGET_PLAN',{'missing_fit':manifest['missing_fit'],'covered':manifest['covered'],'coordinate_count':len(spec),'initial_common_residual':common0,'initial_targeted_residual':target0,'targeted':bool(row['targeted'])})
    for i in range(limit):
        want=a.krylov if row['inverse'] else 1;cost=want+1 if row['inverse'] else 1
        if spent+cost>budget:stop='PAIR_BUDGET';break
        if stale>=a.stall:stop='STALLED';break
        before=op.values().double();r=target-before;rn=P.norm(r)
        if rn<=1e-7:stop='OBJECTIVE_TOLERANCE';break
        emit('STEP_BEGIN',{'step':i+1,'pairs':spent,'objective':rn,'radius':radius,'targeted':bool(row['targeted'])})
        calls=dict(op.calls);mask=O.Masked(op,1.,seed,float('inf'));g,sc,pred,receipt=O.propose(mask,r,radius,want,[],bool(row['inverse']));used=max(op.calls['jvp']-calls['jvp'],op.calls['vjp']-calls['vjp']);spent+=used;need(spent<=budget,'PAIR_BUDGET_EXCEEDED');trials=[];selected=None
        if g is not None and sc>0 and L.vnorm(g)>0:
            snap=L.Snapshot(d.ps)
            try:
                cap=radius/max(L.vnorm(g)*sc,1e-30);alphas=[]
                for alpha in a.alphas:
                    alpha=min(cap,alpha)
                    if alpha>0 and not any(math.isclose(alpha,x,rel_tol=1e-6,abs_tol=1e-12) for x in alphas):alphas.append(alpha)
                for alpha in alphas:
                    t=time.monotonic();snap.move(g,sc*alpha);now=op.values().double();rr=P.norm(target-now)/rn;rec={'alpha':alpha,'ratio':rr,'predicted_ratio':P.norm(r-alpha*pred)/rn,'prediction_error':P.norm(now-before-alpha*pred),'accepted':False}
                    if rr<1-1e-6:
                        after=R.fit_eval(d,c,a,long=True);ok,detail=gate(base,selected[1] if selected else prior,after,a.max_kl);rec['guard']=detail
                        if ok:
                            mv=snap.diff();ok=mv['l2']<=radius*1.01;rec['movement']={k:mv[k] for k in ('l2','changed','eligible')}
                        if ok:
                            rec['accuracy'],rec['counts']=accuracy(base,after);rec['feasible']=True
                            if selected is None or (round(rec['accuracy'],10),-rr)>(round(selected[0]['accuracy'],10),-selected[0]['ratio']):
                                if selected:selected[0]['superseded']=True
                                rec['accepted']=True;selected=(rec,after)
                                cr=P.norm(ct-common.values().double());tr=P.norm(tt-targetop.values().double());L.sync(d.device);ready=time.monotonic()-start;rec['committed_seconds']=ready;points.append({'seconds':ready,'accuracy':rec['accuracy'],'counts':rec['counts'],'common_residual':cr,'targeted_residual':tr});emit('COMMIT',{'step':i+1,'alpha':alpha,'accuracy':rec['accuracy'],'seconds':ready,'common_residual':cr,'targeted_residual':tr})
                    L.sync(d.device);rec['ready_seconds']=time.monotonic()-start;rec['trial_seconds']=time.monotonic()-t;trials.append(rec);emit('TRIAL',{'step':i+1,**{k:v for k,v in rec.items() if k!='counts'}})
                    # Same first-feasible search policy in all arms. If requested,
                    # --all-alphas compares alternatives from the same parent.
                    if selected and not a.all_alphas:break
                if selected:
                    rec,prior=selected
                    if alpha!=rec['alpha']:snap.move(g,sc*rec['alpha'])
                    rec['endpoint_selected']=True;stale=0
                else:snap.restore();stale+=1
            except BaseException:snap.restore();raise
            finally:del snap
        else:stale+=1
        del g;P.cleanup(a.device);L.sync(d.device);hist.append({'step':i+1,'solver':receipt,'trials':trials,'accepted':bool(selected),'spent_pairs':spent,'seconds':time.monotonic()-start});emit('STEP',{'step':i+1,'accepted':bool(selected),'accuracy':points[-1]['accuracy'],'pairs':spent,'seconds':hist[-1]['seconds'],'common_residual':points[-1]['common_residual'],'targeted_residual':points[-1]['targeted_residual']})
    optimizer_seconds=time.monotonic()-start;final=R.fit_eval(d,c,a,long=True);fa,fc=accuracy(base,final);need(fc==points[-1]['counts'],'FIT_REPLAY_DRIFT');ok,fg=gate(base,prior,final,a.max_kl);end=P.norm(ct-common.values().double());te=P.norm(tt-targetop.values().double());manifest['final_margins']=target_readout(M,spec)
    return {'factors':row,'mask_seed':seed,'trajectory':points,'history':hist,'initial_accuracy':score,'final_accuracy':fa,'final_counts':fc,'final_guard':fg,'guard_pass':ok,'common_ratio':end/max(common0,1e-30),'targeted_initial':target0,'targeted_final':te,'targeted_ratio':te/target0 if target0>1e-12 else None,'target_manifest':manifest,'derivative_pairs':spent,'optimizer_seconds':optimizer_seconds,'seconds':time.monotonic()-start,'stop':stop,'state_sha256':c.A.state_hash(d.ps)}

def summarize(qs,rows,control):
    horizon=max(1e-9,max(q['optimizer_seconds'] for q in qs));byrow=[]
    for i,row in enumerate(rows):
        rs=[q for q in qs if q['arm'].split('/')[1].startswith(f'r{i:03d}-')];need(bool(rs),'REPLICATE_COVERAGE');aucs=[O.auc(q['trajectory'],horizon) for q in rs];byrow.append({'row':i,'factors':row,'all_fit_guards_pass':all(q['guard_pass'] for q in rs),'accuracy_auc':sum(aucs)/len(aucs),**{k:sum(q[k] for q in rs)/len(rs) for k in ('final_accuracy','common_ratio','targeted_final','optimizer_seconds','derivative_pairs')}})
    keys=('accuracy_auc','final_accuracy','common_ratio','targeted_final','optimizer_seconds');effects={}
    active=[f for f in FACTORS if len({r[f] for r in rows})==2]
    for n in range(1,len(active)+1):
        for fs in itertools.combinations(active,n):
            hi=[q for q in byrow if math.prod(2*q['factors'][f]-1 for f in fs)==1];lo=[q for q in byrow if q not in hi];effects['*'.join(fs)]={k:sum(q[k] for q in hi)/len(hi)-sum(q[k] for q in lo)/len(lo) for k in keys}
    ranked=sorted((q for q in byrow if q['all_fit_guards_pass']),key=lambda q:(-round(q['accuracy_auc'],10),-round(q['final_accuracy'],10),q['common_ratio'],q['row']));winner=ranked[0] if ranked and ranked[0]['final_accuracy']>control['final_accuracy']+TOL else None
    return {'unchanged':control,'common_auc_horizon_seconds':horizon,'auc_horizons_seconds':[600,1800,3600,7200,14400],'rows':byrow,'factorial_effects':effects,'fit_ranked_rows':[q['row'] for q in ranked],'fit_nominated_row':winner['row'] if winner else None,'fixed_horizon_auc':{q['arm']:{str(t):O.auc(q['trajectory'],t) for t in (600,1800,3600,7200,14400)} for q in qs}}

def interpret(summary,results):
    out={}
    for parent,s in summary.items():
        control=s['unchanged']['final_accuracy'];arms=[q for q in s['rows'] if q['all_fit_guards_pass']];groups={str(i):[q for q in arms if q['factors']['targeted']==i and q['final_accuracy']>control+TOL] for i in (0,1)};out[parent]={'aggregate_fit_gain_rows':[q['row'] for q in groups['0']],'targeted_fit_gain_rows':[q['row'] for q in groups['1']],'fresh_continuation_gain_arms':[k for k,v in results.items() if k.startswith(parent+'/') and v['new_fresh']['continuation_recovered']>0 and not v['new_fresh']['continuation_new_losses']],'claim':'finite-budget factorial evidence only; neither failure proves impossibility nor fitting gain proves generalization'}
    return out

def context(a,rows):
    root=Path(a.root).resolve();pa=SimpleNamespace(root=str(root),output=None,device=a.device,batch=2,parents=a.parents,arms=list(C.ARMS),steps=4,krylov=4,radius=.003,max_radius=.025,max_kl=.1,long_budget=128,target_boost=4.,pole_cap=1000.)
    b,c,old,_,parent=C.context(pa);screen=root/PARENT_SCREEN;q=L.read(screen/'result.json');lock=L.read(screen/'fit-lock.json');need(q['identity']==lock['identity']==SCREEN_ID and q['fit_lock_sha256']==L.sha(screen/'fit-lock.json')==SCREEN_LOCK,'0135_LOCK_DRIFT');need(q['status']=='ORTHOGONAL_SCREEN_COMPLETE' and not q['pass_arms'] and q['reference_restored'] and not q['confirmation_accessed'] and not q['production_modified'],'0135_STATUS');need(len(q['arms'])==8,'0135_COVERAGE')
    cfg={k:v for k,v in vars(a).items() if k not in ('command','root','output')};ident={'source':L.sha(__file__),'0135_source':L.sha(O.__file__),'0134_source':L.sha(C.__file__),'0135_result':L.sha(screen/'result.json'),'0135_lock':SCREEN_LOCK,'parent':parent,'config':cfg,'design':rows,'aliases':{},'fresh_digest':L.digest(fresh()),'research_only':True,'confirmation_unused':True};out=Path(a.output).resolve() if a.output else root/('g1-g2-objective-factorial-0136-'+L.digest(ident)[:12]);need(out.parent==root and out.name.startswith('g1-g2-objective-factorial-0136'),'OUTPUT_SCOPE');return b,c,old,out,ident

def live(a,b,c,old,out,ident):
    need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',ident);identity=L.digest(ident);rows=ident['design'];deck=fresh();jobs=[(i,seed) for i in range(len(rows)) for seed in a.mask_seeds];random.Random(a.order_seed).shuffle(jobs);L.lock(out/'execution-order.json',{'jobs':[list(j) for j in jobs]});parents=ident['parent']['parents']
    if (out/'result.json').exists():
        q=L.read(out/'result.json');locked=L.read(out/'fit-lock.json');need(q['identity']==locked['identity']==identity and q['fit_lock_sha256']==L.sha(out/'fit-lock.json'),'RESULT_DRIFT');need(set(locked['arms'])=={f'{n}/r{i:03d}-s{s}' for n in parents for i,s in jobs},'LOCK_COVERAGE')
        for key,rr in locked['arms'].items():
            dest=out/'arms'/key;need(L.read(dest/'receipt.json')==rr and L.sha(dest/'fit.json')==rr['fit_sha256'] and L.sha(dest/'student.pt')==rr['checkpoint_sha256'] and L.sha(dest/'evaluation.json')==q['evaluation_sha256'][key],'COMPLETED_ARM_DRIFT:'+key)
        emit('RESULT_REUSED',{'report':str(out/'result.json'),'status':q['status']});return
    start=time.monotonic();d,m=L.setup(b,c);a.fit_rows=P.deck(d,d.train,c.A);a.dev_rows=P.deck(d,d.dev,c.A);a.fresh_rows=R.fresh();need(not {x['prompt'] for x in deck}&({x['r']['prompt'] for s in (d.train,d.dev,d.pres,d.dp) for x in s}|{x['prompt'] for x in O.fresh()+C.fresh()+R.fresh()+P.fresh()+L.fresh_cards()}),'FRESH_COLLISION');L.lock(out/'deck.json',{'fresh':deck});original=L.Snapshot(d.ps);h=c.A.state_hash(d.ps);need(h==L.read(old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT');M=P.Measure(d,m,a.fit_rows);layout=C.case_layout(d,m,c.A);del m;target=L.read(old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h and len(desired)==len(M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT');base=R.fit_eval(d,c,a,long=True);need(not base['historical']['preservation']['lost'] and c.A.graph_state(d)['review']['passed'],'BASE_GUARD');receipts={};fitrows={};controls={};results={};summary={}
    try:
        for name,pr in parents.items():
            folder=old/'arms'/name;R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==pr['state_sha256'],'PARENT_STATE');source=R.fit_eval(d,c,a,long=True);score,counts=accuracy(base,source);controls[name]={'accuracy_auc':score,'final_accuracy':score,'counts':counts,'state_sha256':pr['state_sha256'],'kl':source['historical']['preservation']['mean_kl']};L.lock(out/f'{name}-control.json',controls[name]);fitrows[name]=[]
            for i,seed in jobs:
                key=f'{name}/r{i:03d}-s{seed}';dest=out/'arms'/key;rp=dest/'receipt.json';ck=dest/'student.pt'
                if rp.exists():
                    rr=L.read(rp);need(rr['identity']==identity and rr['parent']==pr and rr['factors']==rows[i] and rr['mask_seed']==seed and L.sha(dest/'fit.json')==rr['fit_sha256'] and L.sha(ck)==rr['checkpoint_sha256'],'RESUME_DRIFT:'+key);q=L.read(dest/'fit.json');need(q['state_sha256']==rr['state_sha256'],'RESUME_STATE_DRIFT');emit('REUSED',{'arm':key})
                else:
                    R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==pr['state_sha256'],'PARENT_RESTORE');emit('ARM_BEGIN',{'arm':key,'factors':rows[i],'seed':seed,'time_limit':None,'pair_budget':a.steps*(a.krylov+1)})
                    q=solve(d,c,M,layout,desired,base,source,a,rows[i],seed);L.atomic(dest/'fit.json',q);ch=R.save_checkpoint(ck,d.ps);rr={'identity':identity,'parent':pr,'factors':rows[i],'mask_seed':seed,'fit_sha256':L.sha(dest/'fit.json'),'checkpoint_sha256':ch,'state_sha256':q['state_sha256']};L.lock(rp,rr);emit('FIT_LOCKED',{'arm':key,'accuracy_trajectory':q['trajectory'][-1]['accuracy'],'final_accuracy':q['final_accuracy'],'common_ratio':q['common_ratio'],'pairs':q['derivative_pairs'],'seconds':q['seconds'],'stop':q['stop']})
                receipts[key]=rr;fitrows[name].append({'arm':key,'factors':rows[i],'seed':seed,**{k:q[k] for k in ('final_accuracy','common_ratio','guard_pass','seconds','derivative_pairs','stop','targeted_initial','targeted_final','trajectory','target_manifest','targeted_ratio','optimizer_seconds')}});P.cleanup(a.device)
        # Fit-only selection BEFORE any development or fresh scoring.
        for name,qs in fitrows.items():
            summary[name]=summarize(qs,rows,controls[name])
        L.lock(out/'fit-ranking.json',{'identity':identity,'summary':summary,'selection':'common_observed_horizon_auc_then_final_accuracy_then_common_residual_with_tolerance','fresh_accessed':False});L.lock(out/'fit-lock.json',{'identity':identity,'arms':receipts,'ranking_sha256':L.sha(out/'fit-ranking.json'),'fresh_digest':ident['fresh_digest']})
        original.restore();need(c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE');base_eval,ref=C.observe(d,c,a,deck);L.atomic(out/'baseline-eval.json',base_eval)
        for name,pr in parents.items():
            folder=old/'arms'/name;original.restore();R.perturb(d.ps,float(name.split('-')[0]),R.SEED);need(c.A.state_hash(d.ps)==pr['source_sha256'],'DAMAGE_REPLAY');damaged,_=C.observe(d,c,a,deck,ref);L.atomic(out/f'{name}-damage-eval.json',damaged);R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==pr['state_sha256'],'CONTROL_REPLAY');parent,_=C.observe(d,c,a,deck,ref);L.atomic(out/f'{name}-parent-eval.json',parent)
            for i,seed in jobs:
                key=f'{name}/r{i:03d}-s{seed}';dest=out/'arms'/key;rr=receipts[key];R.load_checkpoint(dest/'student.pt',d.ps,rr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==rr['state_sha256'],'ENDPOINT_REPLAY');after,_=C.observe(d,c,a,deck,ref);hist=R.comparison(base_eval,damaged,after,c,a.max_kl);cont=R.comparison(base_eval,parent,after,c,a.max_kl);new=C.fresh_scores(base_eval['new_fresh'],damaged['new_fresh'],parent['new_fresh'],after['new_fresh']);marked_complete=all(not hist['splits'][split]['marked']['unrecovered_ids'] and not hist['splits'][split]['marked']['newly_lost_ids'] for split in ('fit','dev','fresh'));passed=bool(hist['pass'] and marked_complete and new['damage_count'] and not new['remaining_losses'] and not new['new_losses'] and new['mean_kl']<=a.max_kl and not new['both_order_diagnostic']['newly_lost_ids'] and not new['both_order_diagnostic']['unrecovered_ids']);q={'historical':hist,'continuation':cont,'new_fresh':new,'historical_marked_complete':marked_complete,'pass':passed};L.atomic(dest/'evaluation.json',{'receipt':rr,'score':after,'comparison':q});results[key]=q;emit('EVAL',{'arm':key,'historical_safety':hist['historical_safety'],'fresh_damage':new['damage_count'],'fresh_recovered':new['recovered_count'],'fresh_new_losses':new['new_losses'],'additional_historical_recovery':cont['heldout_recovered_count'],'pass':passed});P.cleanup(a.device)
    finally:original.restore();need(c.A.state_hash(d.ps)==h,'FINAL_ORIGINAL_RESTORE')
    passed=[k for k,q in results.items() if q['pass']];report={'identity':identity,'fit_lock_sha256':L.sha(out/'fit-lock.json'),'status':'OBJECTIVE_FACTORIAL_COMPLETE','summary':summary,'fit_rows':fitrows,'interpretation':interpret(summary,results),'aliases':ident['aliases'],'pass_arms':passed,'arms':results,'evaluation_sha256':{k:L.sha(out/'arms'/k/'evaluation.json') for k in results},'reference_restored':True,'confirmation_accessed':False,'production_modified':False,'certification':False,'seconds':time.monotonic()-start};L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'report':str(out/'result.json'),'fit_nominations':{k:v['fit_nominated_row'] for k,v in summary.items()},'pass_arms':passed,'reference_restored':True})


def selftest(device):
    rows=design();need(len(rows)==8 and len({tuple(r[f] for f in FACTORS) for r in rows})==8,'FULL_FACTORIAL');need(len(design(('targeted',),{'inverse':0,'magnitude':0}))==2,'FIXED_DESIGN')
    # Actual differentiable fixture: shared model parameters with an intact choice,
    # a missing marked-answer proxy and a missing canonical preservation choice.
    model=torch.nn.Linear(2,2,bias=False).to(device);ps=tuple(model.parameters());x=torch.eye(2,device=device);d=SimpleNamespace(model=model,ps=ps,device=device);M=object.__new__(P.Measure);M.d=d
    with torch.no_grad():model.weight.copy_(torch.tensor([[.4,.4],[.4,.4]],device=device))
    def raw(call):
        v=call(x).flatten();return {'choice':torch.stack([v[0],v[0],v[0]]),'margin':v[1:2],'pres':torch.stack([v[2],-v[2],v[2]]),'moment':v[3:4],'gram':v[3:4].square()}
    M.blocks=[raw];M.ref=M.capture();M.scales=[{k:torch.ones_like(v) for k,v in raw(model).items()}];desired=M.initial();layout=[{'choice':['c']*3,'margin':['m'],'pres':['p']*3}];orig=L.Snapshot(ps)
    def fit(*args,**kwargs):
        with torch.no_grad():v=raw(model);return {'historical':{'choice':[{'id':'c','correct':float(v['choice'][0])>0}],'free':[],'preservation':{'scores':[{'id':'p','baseline_margin':1.,'current_margin':float(-v['pres'][1])}],'mean_kl':0.}},'strict':[],'long':[{'id':'m','marked_correct':float(v['margin'][0])>0}]}
    # preservation canonical coordinate is index 0 in this three-coordinate
    # fixture, and corresponds to the same positive signed margin as the score.
    base=fit()
    with torch.no_grad():model.weight.copy_(torch.tensor([[.4,-.2],[-.2,.4]],device=device))
    source=fit();parent=L.Snapshot(ps);need(accuracy(base,source)[0]==1/3,'FIXTURE_DAMAGE');spec,man=target_plan(M,layout,desired,base,source,.05);need(man['covered']=={'choice':[],'margin':['m'],'pres':['p']},'TARGET_SELECTION');op,t=targeted_operator(M,spec);need(float((t-op.values()).norm())>0,'HINGE_ACTIVE');g=op.jt((t-op.values()).float());need(float(L.vnorm(g))>0,'HINGE_GRADIENT');del g
    c=SimpleNamespace(A=SimpleNamespace(state_hash=lambda ps:L.digest([p.detach().cpu().tolist() for p in ps])));a=SimpleNamespace(device=device,steps=2,krylov=2,low_radius=.05,high_radius=.2,margin=.05,max_kl=.1,stall=3,alphas=[1.,.5,.25,.125],all_alphas=False);oldfit=R.fit_eval;R.fit_eval=fit;qs=[]
    try:
        for i,row in enumerate(rows):
            parent.restore();q=solve(d,c,M,layout,desired,base,source,a,row,1362026);need(q['guard_pass'] and q['derivative_pairs']<=6 and q['final_accuracy']>=q['initial_accuracy'] and q['targeted_final']<=q['targeted_initial']+1e-6,'FIXTURE_LIFECYCLE');qs.append({'arm':f'fixture/r{i:03d}-s1362026',**q})
        need(any(q['factors']['targeted'] and q['final_accuracy']==1. for q in qs),'TARGET_FUNCTIONAL_RECOVERY');s=summarize(qs,rows,{'final_accuracy':1/3});need(len(s['factorial_effects'])==7,'INTERACTION_COVERAGE')
        # Ranking ties: AUC sub-ULP differences must not outrank residuals.
        tie=[]
        for i,row in enumerate(rows):tie.append({'arm':f'fixture/r{i:03d}-s1362026','factors':row,'guard_pass':True,'trajectory':[{'seconds':0.,'accuracy':.8755555555555555+(1e-16 if i==0 else 0.)}],'final_accuracy':.8755555555555555,'common_ratio':1-i/10,'targeted_final':1.,'optimizer_seconds':1.,'derivative_pairs':1})
        ss=summarize(tie,rows,{'final_accuracy':.8755555555555555});need(ss['fit_ranked_rows'][0]==7 and ss['fit_nominated_row'] is None,'RANKING_TOLERANCE');need(len({x['prompt'] for x in fresh()})==28 and not {x['prompt'] for x in fresh()}&{x['prompt'] for x in O.fresh()+C.fresh()+R.fresh()+P.fresh()+L.fresh_cards()},'FRESH_COLLISION')
    finally:R.fit_eval=oldfit;orig.restore()
    need(all(torch.equal(p.cpu(),v) for p,v in zip(ps,orig.data)),'RESTORE');emit('SELFTEST',{'device':device,'full_factorial':True,'targeted_hinge':True,'functional_recovery_fixture':True,'eight_arm_lifecycle':True,'paired_budget':True,'ranking_tolerance':True,'interaction_coverage':True,'restoration':True,'fresh_unique':True,'live_qwen':False})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run','design'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--array',choices=('L2','L4','L8'),default='L8');p.add_argument('--factors',nargs='+',choices=FACTORS);p.add_argument('--fixed',nargs='*',default=[]);p.add_argument('--parents',nargs='+',choices=tuple(C.PARENTS),default=['0.01-precise']);p.add_argument('--steps',type=int,default=6);p.add_argument('--krylov',type=int,default=4);p.add_argument('--stall',type=int,default=3);p.add_argument('--low-radius',type=float,default=.0005);p.add_argument('--high-radius',type=float,default=.005);p.add_argument('--margin',type=float,default=.1);p.add_argument('--max-kl',type=float,default=.1);p.add_argument('--long-budget',type=int,default=128);p.add_argument('--alphas',type=float,nargs='+',default=[1.,2.,.5,.25,.125,.0625]);p.add_argument('--all-alphas',action='store_true');p.add_argument('--order-seed',type=int,default=1362027);a=p.parse_args();a.device=a.device or ('cpu' if a.command in ('design','selftest') else 'cuda');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED');need(a.steps>=1 and a.krylov>=2 and a.stall>=1 and 0<a.low_radius<a.high_radius<=.025 and 0<a.margin<=2 and 0<a.max_kl<=.1 and a.long_budget==128 and all(math.isfinite(v) and v>0 for v in a.alphas) and len(set(a.parents))==len(a.parents),'CONFIG');a.mask_seeds=[1362026]
    if a.command=='selftest':selftest(a.device);return
    fixed={}
    for s in a.fixed:
        f,sep,v=s.partition('=');need(sep and f in FACTORS and v in ('low','high') and f not in fixed,'FIXED_SYNTAX_FACTOR=low|high');fixed[f]=int(v=='high')
    n=int(a.array[1:]);active=a.factors or [f for f in FACTORS if f not in fixed][:int(math.log2(n))];need(2**len(active)==n,'ARRAY_FACTOR_COUNT');fixed={**{f:0 for f in FACTORS if f not in active},**fixed};a.fixed=fixed;a.factors=active;rows=design(active,fixed);jobs=n*len(a.parents);info={'array':a.array,'active':active,'fixed':fixed,'design':rows,'aliases':{},'arms':jobs,'max_derivative_pairs':jobs*a.steps*(a.krylov+1),'inverse_rounds_per_arm':a.steps,'gradient_rounds_per_arm':a.steps*(a.krylov+1),'time_limit':None,'max_checkpoint_bytes':jobs*596049920*4,'fresh_cases':len(fresh()),'confirmation_unused':True,'low_high':{'magnitude':[a.low_radius,a.high_radius]},'line_search':'all_alphas' if a.all_alphas else 'first_feasible','participation':1.,'poles':False,'hard_linearized_constraints':False,'nonlinear_guards':True}
    if a.command=='design':emit('DESIGN',info);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED');b,c,old,out,ident=context(a,rows)
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':ident,'output':str(out),**info});return
    live(a,b,c,old,out,ident)

if __name__=='__main__':main()
