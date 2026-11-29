"""0134: matched continuation from immutable 0133 recovery endpoints (research only)."""
from __future__ import annotations
import argparse, math, time
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_perturbation_recovery_0133 as R
P=R.P; L=R.L; need=L.need
TAG='G12_0134_CONTINUATION'
ARMS=('unchanged','gradient','inverse','targeted','poles','combined')
PRECISE=P.MODES['precise']; BOTH=P.MODES['calibrated']
PARENT_ID='44ae5c1a90c3361ca06511a3870e749a2cb4aa9c0a99b3682df9e2f07e02edd3'
PARENT_LOCK='ff0dbe1ebb731477b365d1ece5dde1a82033c1d5c9384219f9a99f904ba6cba2'
PARENTS={'0.01-precise':'9ab483fa30232aeb05d236260b20a5ad9c055839ceb8c3070e51a7b79ad24640','0.03-precise':'7b8f98a970851afe80d11df783b342f2bbea472a81e426b0c15a01c9bb1e957b'}
def emit(k,v):print(TAG+'_'+k+' '+L.json.dumps(v,sort_keys=True,allow_nan=False),flush=True)

def fresh():
    rows=[]
    def add(kind,q,a,b):rows.append({'kind':kind,'id':L.digest(q)[:24],'prompt':q,'answer':str(a),'wrong':str(b)})
    for i in range(8):
        x=6871+173*i;y=43+11*i;z=17+3*i
        add('math',f'Find the exact value of {x} - {x+y}.',-y,y)
        add('math',f'Subtract negative {z} from negative {y}.',z-y,-y-z)
        add('preserve',f'Which is the greater integer: {-x} or {-y}?',-y,-x)
    for n,o,p,w in [('Nora','lantern','attic','kitchen'),('Emil','wallet','drawer','closet'),('Tariq','ruler','studio','hall'),('Inez','notebook','cabinet','garage')]:
        add('preserve',f'{n} left the {o} in the {p}. In which room or place is the {o}?',p,w)
    return rows

def context(a):
    root=Path(a.root).resolve();old=root/'g1-g2-perturbation-recovery-0133';pi=L.read(old/'identity.json');report=L.read(old/'result.json');fl=L.read(old/'fit-lock.json');need(L.digest(pi)==report['identity']==fl['identity']==PARENT_ID,'0133_IDENTITY');need(L.sha(old/'fit-lock.json')==report['fit_lock_sha256']==PARENT_LOCK,'0133_LOCK_DRIFT');need(report['status']=='FUNCTIONAL_RECOVERY_NOT_ESTABLISHED' and report['reference_restored'] and not report['confirmation_accessed'] and not report['production_modified'],'0133_RESULT');need(L.sha(R.__file__)==pi['source'],'0133_SOURCE_DRIFT')
    need(a.batch==pi['config']['batch'],'BATCH_MUST_MATCH_LOCKED_0133_COORDINATES');pa=SimpleNamespace(root=str(root),output=None,**pi['config']);b,c,_,recomputed=R.context(pa);need(recomputed==pi,'0133_INHERITED_DRIFT');b.batch=a.batch
    parents={}
    for name in a.parents:
        folder=old/'arms'/name;rr=L.read(folder/'receipt.json');need(rr==fl['arms'][name] and rr['identity']==PARENT_ID and rr['state_sha256']==PARENTS[name],'PARENT_RECEIPT');need(rr['target_sha256']==L.sha(old/'target-measurements.json') and rr['fit_sha256']==L.sha(folder/'fit.json') and rr['checkpoint_sha256']==L.sha(folder/'student.pt'),'PARENT_ASSET_DRIFT:'+name);parents[name]=rr
    out=Path(a.output).resolve() if a.output else root/'g1-g2-recovery-continuation-0134';need(out.parent==root and out.name.startswith('g1-g2-recovery-continuation-0134'),'OUTPUT_SCOPE');ident={'source':L.sha(__file__),'parent_result':L.sha(old/'result.json'),'parent_identity':PARENT_ID,'parent_lock':PARENT_LOCK,'parents':parents,'target_sha256':L.sha(old/'target-measurements.json'),'config':{k:getattr(a,k) for k in ('device','batch','parents','arms','steps','krylov','radius','max_radius','max_kl','long_budget','target_boost','pole_cap')},'fresh_digest':L.digest(fresh()),'research_only':True,'confirmation_unused':True};return b,c,old,out,ident

def case_layout(d,m,A):
    """Each coordinate gets its fitting identity, including both option orders."""
    it=ip=0;last=[];layouts=[]
    for b in m.blocks:
        if b.kind=='choice':
            n=len(b.signs);last=[A.key(x) for x in d.train[it:it+n]];it+=n;layout={'choice':last+[i for i in last for _ in range(2)]}
        elif b.kind=='answer':
            need(len(last)==len(b.answers),'ANSWER_LAYOUT');ids=[i for i,(_,tok) in zip(last,b.answers) for _ in tok];layout={'margin':ids,'logp':ids}
        else:
            n=len(b.length)//2;keys=[A.key(x) for x in d.pres[ip:ip+n]];ip+=n;need(b.top is not None,'TOP_TOKENS_MISSING');layout={'pres':[i for i in keys for _ in range(2*b.top.shape[-1])]+keys+[i for i in keys for _ in range(2)]}
        layouts.append(layout)
    need(it==len(d.train) and ip==len(d.pres),'CASE_LAYOUT_COUNT');return layouts

def loss_weights(M,layout,desired,current,base,source,boost):
    bs,ss=R.sets(base),R.sets(source);missing={k:bs[k]-ss[k] for k in bs};active={'choice':missing['choice'],'margin':missing['choice']|missing['free']|missing['strict']|missing['marked'],'pres':missing['preservation']}
    weights=[]
    for i,(target,now,scale) in enumerate(zip(desired,current,M.scales)):
        w={}
        for k in PRECISE:
            if k not in target:continue
            ids=layout[i][k];need(len(ids)==target[k].numel(),'CASE_LAYOUT_COORDINATES:'+k)
            # Residual magnitude supplements case-level loss priority. Fixed at parent.
            r=((target[k]-now[k])*scale[k].cpu()).abs();w[k]=(1+(r/r.square().mean().sqrt().clamp_min(1e-7)).clamp(max=3)/3)*(torch.tensor([boost if j in active[k] else 1. for j in ids]))
        weights.append(w)
    return weights,{k:sorted(v) for k,v in missing.items()}

def bind(M,groups,desired,weights,extra):
    fs=[];ts=[];seg=[];off=0
    for raw,z,s,w in zip(M.blocks,desired,M.scales,weights):
        keys=[k for k in groups if k in z]
        if not keys:continue
        fac={k:s[k]*extra.get(k,1.)*w.get(k,torch.ones((),device=s[k].device)).to(s[k].device) for k in keys}
        def f(call,raw=raw,keys=keys,fac=fac):
            v=raw(call);return torch.cat([v[k]*fac[k] for k in keys])
        fs.append(f);ts.extend(z[k].to(fac[k].device)*fac[k] for k in keys)
        for k in keys:n=z[k].numel();seg.append((k,off,off+n));off+=n
    return L.Operator(M.d.model,fs),torch.cat(ts).double(),seg

def solve(d,c,M,layout,desired,base,source,a,arm):
    start=time.monotonic();current=M.capture();weights=[{} for _ in current];extra={};groups=BOTH if arm in ('poles','combined') else PRECISE
    missing={k:sorted(R.sets(base)[k]-R.sets(source)[k]) for k in R.sets(base)}
    if arm in ('targeted','combined'):weights,missing=loss_weights(M,layout,desired,current,base,source,a.target_boost)
    if arm in ('poles','combined'):
        extra,_=P.calibration(M,current,desired);extra={k:min(a.pole_cap,v) for k,v in extra.items()}
    op,target,seg=bind(M,groups,desired,weights,extra);common,ct,cs=bind(M,PRECISE,desired,[{} for _ in current],{});r0=target-op.values().double();common0=ct-common.values().double();_,allseg=M.bind(P.FAMILIES);radius=a.radius;prior=source;hist=[];budget=a.steps*(a.krylov+1);limit=budget if arm=='gradient' else a.steps;spent=0;accepted_path=0.;stale=0
    emit('ARM_BEGIN',{'arm':arm,'initial_common_residual':P.norm(common0),'initial_objective':P.norm(r0),'pole_scales':extra,'missing_fit':missing,'derivative_pair_budget':0 if arm=='unchanged' else budget})
    if arm=='unchanged':limit=0
    for i in range(limit):
        before=op.values().double();r=target-before;rn=P.norm(r)
        if rn<=1e-7 or radius<1e-7 or stale>=3:break
        emit('STEP_BEGIN',{'arm':arm,'step':i+1,'residual':rn,'radius':radius,'spent_pairs':spent})
        calls=dict(op.calls)
        if arm=='gradient':
            step=op.jt(r.float());wn=L.vnorm(step);need(wn>0 and math.isfinite(wn),'ZERO_GRADIENT');j=op.j(step).double();# Cauchy step in the same linearized objective, bounded by radius.
            sc=min(radius/wn,max(0.,float(r@j)/max(float(j@j),1e-30)));pred=j*sc;info={'method':'cauchy_gradient'}
        else:step,sc,pred,info=R.direction(op,r,radius,a.krylov)
        used=op.calls['jvp']-calls['jvp'];need(used==op.calls['vjp']-calls['vjp'],'DERIVATIVE_PAIR_COUNT');spent+=used;need(spent<=budget,'DERIVATIVE_BUDGET')
        snap=L.Snapshot(d.ps);selected=None;trials=[]
        try:
            for alpha in (1.,.5,.25,.125):
                snap.move(step,sc*alpha);now=op.values().double();rem=target-now;ratio=P.norm(rem)/rn;rec={'alpha':alpha,'ratio':ratio,'families':P.family(rem,seg),'predicted_ratio':P.norm(r-alpha*pred)/rn,'prediction_error':P.norm(now-before-alpha*pred),'accepted':False}
                if ratio<1-1e-6:
                    after=R.fit_eval(d,c,a);ok,detail=R.fit_guard(base,prior,after,a.max_kl);rec['guard']=detail
                    if ok:
                        mv=snap.diff();rec['movement']={k:mv[k] for k in ('l2','changed','eligible')};ok=mv['l2']<=radius*alpha*1.01
                    if ok:
                        rec['accepted']=True;prior=after;selected=rec;accepted_path+=mv['l2'];rec['common_families']=P.family(ct-common.values().double(),cs);rec['all_families']=P.family(M.pack(desired,P.FAMILIES)-M.pack(M.capture(),P.FAMILIES),allseg);rec['fit_identity_scores']=R.score_sets(R.sets(base),R.sets(source),R.sets(after))
                trials.append(rec);emit('TRIAL',{'arm':arm,'step':i+1,**{k:v for k,v in rec.items() if k!='fit_identity_scores'}})
                if selected:break
            if selected is None:snap.restore();radius*=.5;stale+=1
            else:
                stale=0;ratio=(1-selected['ratio'])/max(1-selected['predicted_ratio'],1e-12);radius=min(a.max_radius,radius*1.5) if ratio>.75 and selected['alpha']==1 else radius*.5 if ratio<.25 else radius
        except BaseException:snap.restore();raise
        finally:del step,snap;P.cleanup(a.device)
        hist.append({'step':i+1,'before':rn,'solver':info,'trials':trials,'selected':selected,'next_radius':radius,'spent_pairs':spent,'calls':dict(op.calls),'memory':L.memory(d.device)})
    final=M.capture();cf=ct-common.values().double();all0=M.pack(desired,P.FAMILIES)-M.pack(current,P.FAMILIES);all1=M.pack(desired,P.FAMILIES)-M.pack(final,P.FAMILIES);_,allseg=M.bind(P.FAMILIES)
    return {'arm':arm,'history':hist,'initial_common_residual':P.norm(common0),'final_common_residual':P.norm(cf),'common_ratio':P.norm(cf)/max(P.norm(common0),1e-30),'objective_ratio':P.norm(target-op.values().double())/max(P.norm(r0),1e-30),'initial_families':P.family(all0,allseg),'final_families':P.family(all1,allseg),'signed_residual':all1.cpu().tolist(),'pole_scales':extra,'missing_fit':missing,'target_weights':[{k:v.tolist() for k,v in w.items()} for w in weights],'fit':R.fit_eval(d,c,a,long=True),'state_sha256':c.A.state_hash(d.ps),'seconds':time.monotonic()-start,'derivative_pairs':spent,'derivative_pair_budget':0 if arm=='unchanged' else budget,'calls':dict(op.calls),'common_calls':dict(common.calls),'correction_path_l2':accepted_path}

@torch.no_grad()
def observe(d,c,a,deck,ref=None):
    old=R.observe(d,c,a);rows,dist=L.fresh_eval(d,c.R,deck,ref);old['new_fresh']=rows;return old,dist

def fresh_scores(base,damage,parent,after):
    def sets(rows):
        return {f'{kind}_{metric}':{x['id'] for x in rows if x['kind']==kind and (x['margin']>0 if metric=='sym_choice' else x[metric])} for kind in ('math','preserve') for metric in ('sym_choice','free_correct')}
    b,s,p,t=map(sets,(base,damage,parent,after));orig=R.score_sets(b,s,t);cont=R.score_sets(b,p,t)
    # Historical symmetrized choices and exact free generation are separate primary channels.
    strict=lambda rows:{'both_orders':{x['id'] for x in rows if x['choice_correct']}}
    both_order=R.score_sets(strict(base),strict(damage),strict(after))['both_orders']
    counts=lambda q,key:sum(len(x[key]) for x in q.values());n=counts(orig,'damage_ids');r=counts(orig,'recovered_ids');loss=counts(orig,'newly_lost_ids')
    return {'from_damage':orig,'from_parent':cont,'both_order_diagnostic':both_order,'damage_count':n,'recovered_count':r,'new_losses':loss,'remaining_losses':counts(orig,'unrecovered_ids'),'continuation_recovered':counts(cont,'recovered_ids'),'continuation_new_losses':counts(cont,'newly_lost_ids'),'mean_kl':sum(x['kl'] for x in after)/len(after),'max_kl':max(x['kl'] for x in after),'exact_generation_damage':sum(len(v['damage_ids']) for k,v in orig.items() if k.endswith('free_correct'))}

def live(a,b,c,old,out,ident):
    need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',ident);identity=L.digest(ident);
    if (out/'result.json').exists():
        result=L.read(out/'result.json');need(result['identity']==identity and result['fit_lock_sha256']==L.sha(out/'fit-lock.json'),'RESULT_DRIFT');locked=L.read(out/'fit-lock.json');need(locked['identity']==identity,'FIT_LOCK_DRIFT')
        for key,rr in locked['arms'].items():
            dest=out/'arms'/key;need(L.read(dest/'receipt.json')==rr and L.sha(dest/'fit.json')==rr['fit_sha256'] and L.sha(dest/'evaluation.json')==result['evaluation_sha256'][key],'COMPLETED_ARM_DRIFT');ck=old/'arms'/key.split('/')[0]/'student.pt' if key.endswith('/unchanged') else dest/'student.pt';need(L.sha(ck)==rr['checkpoint_sha256'],'COMPLETED_CHECKPOINT_DRIFT')
        emit('RESULT_REUSED',{'status':result['status'],'pass_arms':result['pass_arms'],'report':str(out/'result.json')});return
    deck=fresh();d,m=L.setup(b,c);a.fit_rows=P.deck(d,d.train,c.A);a.dev_rows=P.deck(d,d.dev,c.A);a.fresh_rows=R.fresh();need(not {x['prompt'] for x in deck}&({x['r']['prompt'] for s in (d.train,d.dev,d.pres,d.dp) for x in s}|{x['prompt'] for x in R.fresh()+P.fresh()+L.fresh_cards()}),'FRESH_COLLISION');L.lock(out/'deck.json',{'new':deck,'0133_fresh':a.fresh_rows});original=L.Snapshot(d.ps);h=c.A.state_hash(d.ps);parent_report=L.read(old/'result.json');need(h==parent_report['original_state_sha256'],'ORIGINAL_DRIFT');M=P.Measure(d,m,a.fit_rows);layout=case_layout(d,m,c.A);del m;target=L.read(old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h,'TARGET_ORIGINAL');need(len(desired)==len(M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT');base=R.fit_eval(d,c,a,long=True);need(not base['historical']['preservation']['lost'] and c.A.graph_state(d)['review']['passed'],'BASE_GUARD');receipts={};start=time.monotonic()
    try:
        for name,pr in ident['parents'].items():
            folder=old/'arms'/name;R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==pr['state_sha256'],'PARENT_STATE');source=R.fit_eval(d,c,a,long=True)
            for arm in a.arms:
                key=name+'/'+arm;dest=out/'arms'/name/arm;rp=dest/'receipt.json';ck=dest/'student.pt';R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==pr['state_sha256'],'PARENT_RESTORE')
                if rp.exists():
                    rr=L.read(rp);need(rr['identity']==identity and rr['parent']==pr and rr['fit_sha256']==L.sha(dest/'fit.json') and rr['checkpoint_sha256']==(pr['checkpoint_sha256'] if arm=='unchanged' else L.sha(ck)),'RESUME_DRIFT');emit('REUSED',{'arm':key})
                else:
                    fit=solve(d,c,M,layout,desired,base,source,a,arm);L.atomic(dest/'fit.json',fit);ch=pr['checkpoint_sha256'] if arm=='unchanged' else R.save_checkpoint(ck,d.ps);rr={'identity':identity,'parent':pr,'fit_sha256':L.sha(dest/'fit.json'),'checkpoint_sha256':ch,'state_sha256':fit['state_sha256'],'arm':key};L.lock(rp,rr);emit('FIT_LOCKED',{'arm':key,'common_ratio':fit['common_ratio'],'derivative_pairs':fit['derivative_pairs'],'state_sha256':fit['state_sha256']})
                receipts[key]=rr;P.cleanup(a.device)
        L.lock(out/'fit-lock.json',{'identity':identity,'arms':receipts,'fresh_digest':ident['fresh_digest']});original.restore();need(c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE');base_eval,ref=observe(d,c,a,deck);L.atomic(out/'baseline-eval.json',base_eval);results={}
        for name,pr in ident['parents'].items():
            folder=old/'arms'/name;level=float(name.split('-')[0]);original.restore();R.perturb(d.ps,level,R.SEED);need(c.A.state_hash(d.ps)==pr['source_sha256'],'DAMAGE_REPLAY');damaged,_=observe(d,c,a,deck,ref);L.atomic(out/f'{name}-damage-eval.json',damaged);R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);parent,_=observe(d,c,a,deck,ref);L.atomic(out/f'{name}-parent-eval.json',parent)
            for arm in a.arms:
                key=name+'/'+arm;dest=out/'arms'/name/arm;rr=receipts[key];ck=folder/'student.pt' if arm=='unchanged' else dest/'student.pt';R.load_checkpoint(ck,d.ps,rr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==rr['state_sha256'],'ENDPOINT_REPLAY');after=parent if arm=='unchanged' else observe(d,c,a,deck,ref)[0];hist=R.comparison(base_eval,damaged,after,c,a.max_kl);cont=R.comparison(base_eval,parent,after,c,a.max_kl);new=fresh_scores(base_eval['new_fresh'],damaged['new_fresh'],parent['new_fresh'],after['new_fresh']);passed=bool(hist['pass'] and new['damage_count'] and not new['remaining_losses'] and not new['new_losses'] and new['mean_kl']<=a.max_kl and not new['both_order_diagnostic']['newly_lost_ids'] and not new['both_order_diagnostic']['unrecovered_ids']);rec={'historical':hist,'continuation':cont,'new_fresh':new,'pass':passed};L.atomic(dest/'evaluation.json',{'receipt':rr,'score':after,'comparison':rec});results[key]=rec;emit('EVAL',{'arm':key,'historical_pass':hist['pass'],'historical_recovered':hist['heldout_recovered_count'],'historical_damage':hist['heldout_damage_count'],'safety':hist['historical_safety'],'fresh_damage':new['damage_count'],'fresh_recovered':new['recovered_count'],'fresh_new_losses':new['new_losses'],'fresh_continuation_recovered':new['continuation_recovered'],'pass':passed});P.cleanup(a.device)
    finally:original.restore();need(c.A.state_hash(d.ps)==h,'FINAL_ORIGINAL_RESTORE')
    passed=[k for k,v in results.items() if v['pass']];summary={}
    for name in ident['parents']:
        summary[name]={}
        for arm in a.arms:
            key=name+'/'+arm;q=results[key];f=L.read(out/'arms'/key/'fit.json');n=q['new_fresh'];hist=q['historical'];cont=q['continuation'];summary[name][arm]={'fit_common_ratio':f['common_ratio'],'derivative_pairs':f['derivative_pairs'],'seconds':f['seconds'],'historical_fit_recovered':hist['fit_recovered_count'],'historical_heldout_recovered':hist['heldout_recovered_count'],'historical_heldout_damage':hist['heldout_damage_count'],'additional_historical_fit_recovered':cont['fit_recovered_count'],'additional_historical_heldout_recovered':cont['heldout_recovered_count'],'fresh_recovered':n['recovered_count'],'fresh_damage':n['damage_count'],'fresh_continuation_recovered':n['continuation_recovered'],'fresh_continuation_new_losses':n['continuation_new_losses'],'historical_safety':hist['historical_safety'],'pass':q['pass']}
    report={'identity':identity,'fit_lock_sha256':L.sha(out/'fit-lock.json'),'status':'PASS_CONTINUATION_RECOVERY_DIAGNOSTIC' if passed else 'COMPLETE_RECOVERY_NOT_ESTABLISHED','pass_arms':passed,'summary':summary,'arms':results,'evaluation_sha256':{k:L.sha(out/'arms'/k/'evaluation.json') for k in results},'reference_restored':True,'confirmation_accessed':False,'production_modified':False,'certification':False,'seconds':time.monotonic()-start};L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'pass_arms':passed,'report':str(out/'result.json'),'reference_restored':True})

def lifecycle_fixture(device):
    # Run the same optimizer/guard loop across all six modes without Qwen assets.
    torch.manual_seed(1342027);model=torch.nn.Sequential(torch.nn.Linear(3,4),torch.nn.Tanh(),torch.nn.Linear(4,2)).to(device);x=torch.randn(4,3,device=device);ps=tuple(model.parameters());d=SimpleNamespace(model=model,ps=ps,device=device);M=object.__new__(P.Measure);M.d=d
    def raw(call):
        v=call(x).flatten();return {'choice':v[:2],'margin':v[2:4],'logp':v[2:4],'pres':v[4:6],'moment':v[6:7],'gram':v[7:8]}
    M.blocks=[raw];M.scales=[{k:torch.ones_like(v) for k,v in raw(model).items()}];M.ref=M.capture();desired=M.initial();layout=[{'choice':['a','b'],'margin':['a','b'],'pres':['a','b']}];orig=L.Snapshot(ps);R.perturb(ps,.03,1342027);parent=L.Snapshot(ps)
    def fit(lost=False):
        return {'historical':{'choice':[{'id':'a','correct':not lost},{'id':'b','correct':True}],'free':[],'preservation':{'scores':[],'mean_kl':0.}},'strict':[],'long':[]}
    base=fit();source=fit(True);a=SimpleNamespace(device=device,steps=1,krylov=3,radius=.1,max_radius=.2,max_kl=.1,target_boost=4.,pole_cap=1000.);c=SimpleNamespace(A=SimpleNamespace(state_hash=lambda ps:L.digest([p.detach().cpu().tolist() for p in ps])))
    original_eval=R.fit_eval;R.fit_eval=lambda *args,**kwargs:fit()
    try:
        for arm in ARMS:
            parent.restore();q=solve(d,c,M,layout,desired,base,source,a,arm);need(q['derivative_pairs']<=q['derivative_pair_budget'],'FIXTURE_BUDGET');need(q['common_ratio']<=1.000001,'FIXTURE_CONTRACTION:'+arm)
            if arm=='unchanged':need(not q['history'] and q['derivative_pairs']==0,'FIXTURE_CONTROL')
            if arm in ('targeted','combined'):need(q['target_weights'][0]['choice'][0]>=4 and q['missing_fit']['choice']==['a'],'FIXTURE_TARGET_WEIGHT')
            if arm in ('poles','combined'):need(set(q['pole_scales'])=={'moment','gram'},'FIXTURE_POLES')
    finally:R.fit_eval=original_eval;orig.restore()


def selftest(device):
    torch.manual_seed(1342026);model=torch.nn.Sequential(torch.nn.Linear(3,4),torch.nn.Tanh(),torch.nn.Linear(4,2)).to(device);x=torch.randn(6,3,device=device);ps=tuple(model.parameters());original=L.Snapshot(ps);raw=lambda call:{'choice':call(x).flatten()};M=SimpleNamespace(d=SimpleNamespace(model=model),blocks=[raw],scales=[{'choice':torch.ones(12,device=device)}]);target=[{'choice':raw(model)['choice'].detach().cpu()}];R.perturb(ps,.03,1342026);parent=L.Snapshot(ps);op,t,seg=bind(M,('choice',),target,[{'choice':torch.linspace(1,3,12)}],{});r=t-op.values().double();step,sc,pred,info=R.direction(op,r,.1,8);parent.move(step,sc);need(P.norm(t-op.values().double())<P.norm(r),'WEIGHTED_INVERSE_CONTRACTION');parent.restore();need(torch.equal(r,t-op.values().double()),'PARENT_RESTORE');g=op.jt(r.float());j=op.j(g).double();alpha=min(.1/L.vnorm(g),float(r@j)/float(j@j));parent.move(g,alpha);need(P.norm(t-op.values().double())<P.norm(r),'GRADIENT_CONTRACTION');original.restore();need(torch.equal(raw(model)['choice'].detach().cpu(),target[0]['choice']),'ORIGINAL_RESTORE');
    def row(i,yes):return {'id':i,'kind':'math','choice_correct':yes,'margin':1. if yes else -1.,'free_correct':False,'kl':0.}
    z=fresh_scores([row('a',True),row('b',True)],[row('a',False),row('b',True)],[row('a',False),row('b',True)],[row('a',True),row('b',False)]);need(z['recovered_count']==1 and z['new_losses']==1 and z['continuation_new_losses']==1,'FRESH_IDENTITY');need(len(fresh())==len({x['id'] for x in fresh()}),'FRESH_UNIQUE');lifecycle_fixture(device);emit('SELFTEST',{'device':device,'six_arm_lifecycle':True,'weighted_inverse':True,'cauchy_gradient':True,'parent_restore':True,'original_restore':True,'fresh_identity':True,'fresh_unique':True,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--parents',nargs='+',choices=tuple(PARENTS),default=list(PARENTS));p.add_argument('--arms',nargs='+',choices=ARMS,default=list(ARMS));p.add_argument('--batch',type=int,default=2);p.add_argument('--steps',type=int,default=4);p.add_argument('--krylov',type=int,default=4);p.add_argument('--radius',type=float,default=.003);p.add_argument('--max-radius',type=float,default=.025);p.add_argument('--max-kl',type=float,default=.1);p.add_argument('--long-budget',type=int,default=128);p.add_argument('--target-boost',type=float,default=4.);p.add_argument('--pole-cap',type=float,default=1000.);a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED');need(a.steps>=1 and a.krylov>=2 and a.batch>=1 and 0<a.radius<=a.max_radius<=.1 and 0<a.max_kl<=.1 and 20<a.long_budget<=512 and 1<=a.target_boost<=20 and 1<=a.pole_cap<=1000 and len(set(a.parents))==len(a.parents) and len(set(a.arms))==len(a.arms),'CONFIG')
    if a.command=='selftest':selftest(a.device);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED');b,c,old,out,ident=context(a);n=len(a.parents)*sum(x!='unchanged' for x in a.arms);budget=n*a.steps*(a.krylov+1)
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':ident,'output':str(out),'max_derivative_pairs':budget,'max_checkpoint_bytes':n*596049920*4,'fresh_cases':len(fresh()),'confirmation_unused':True});return
    live(a,b,c,old,out,ident)
if __name__=='__main__':main()
