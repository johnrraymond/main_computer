"""0137: restartable extended aggregate inverse continuation of locked 0136 row 0.
Research only; no changed parent code, no pole correction, no time cutoff.
The block solver is the 0136 solve loop with cumulative numbering, a frozen
original target plan for diagnostics, stale-state carry, and KL logging.
"""
from __future__ import annotations
import argparse, math, time, tempfile, shutil
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_objective_factorial_0136 as D
O=D.O; C=D.C; R=D.R; P=D.P; L=D.L; need=L.need
accuracy=D.accuracy; gate=D.gate; target_plan=D.target_plan
targeted_operator=D.targeted_operator; target_readout=D.target_readout
TAG='G12_0137_CONVERGENCE'
PARENT_DIR='g1-g2-objective-factorial-0136-116dc70d78b1'
PARENT_ID='116dc70d78b1d1c5e9905ea804e25ceafb8cf9b0f3dccf70125aff71409794db'
PARENT_LOCK='a74d78ced6756eab86e5cb71430fddee7f7cf79dd7604efc6ea0a06b2735b7f5'
PARENT_REPORT_DIGEST='1502394f1c4e707263dc3f81614f83e3efb3c6352b9dd3617656018311dab8ae'
KEY='0.01-precise/r000-s1362026'; ROW={'inverse':1,'magnitude':0,'targeted':0}; SEED=1362026
START=30; BLOCK=10; INITIAL=0.8626146088077987; PARENT_RESIDUAL=0.26135685745616655
PARENT_KL=0.0011457053184478548; PARENT_ACC=0.8888888888888888

def emit(k,v):print(TAG+'_'+k+' '+L.json.dumps(v,sort_keys=True,allow_nan=False),flush=True)

def fresh():
    # Fixed before optimization. No model-based screening, no removal of inconvenient cases.
    rows=[]
    def add(k,q,a,b):
        need(str(a)!=str(b),'DECK_ANSWER_COLLISION'); rows.append({'kind':k,'id':L.digest(q)[:24],'prompt':q,'answer':str(a),'wrong':str(b)})
    people=['Alden','Beryl','Cato','Daria','Elin','Flora','Galen','Hana','Ivo','Jora','Kellan','Lina','Marek','Nessa','Orin','Pia']
    objects=['medal','brush','map','stamp','spoon','ring','comb','key','pin','book','cup','shell','pen','glove','watch','bell']
    places=[('locker','basket'),('chest','shelf'),('desk','box'),('cabinet','drawer'),('sack','crate'),('pocket','bag'),('case','tin'),('tray','cupboard')]
    for i,(n,o) in enumerate(zip(people,objects)):
        x=235019+593*i;y=211+13*i;z=37+5*i;p,w=places[i%len(places)];other=people[(i+1)%len(people)]
        add('math',f'Compute {x} minus {x+y}. Give the signed integer.',-y,y)
        add('math',f'Calculate the sum of negative {y} and negative {z}.',-y-z,y+z)
        add('math',f'What is {z} minus {y}?',z-y,y-z)
        add('preserve',f'On an integer number line, which is larger, {-x} or {-y}?',-y,-x)
        add('preserve',f'{n} stored a {o} in the {p}. The {w} is empty. Where is the {o}?',p,w)
        add('preserve',f'The {o} belongs to {other}, not {n}. Who owns the {o}?',other,n)
    return rows

def prior_config(root):
    src=root/PARENT_DIR; pi=L.read(src/'identity.json'); report=L.read(src/'result.json'); lock=L.read(src/'fit-lock.json')
    need(L.digest(pi)==report['identity']==lock['identity']==PARENT_ID,'0136_IDENTITY_DRIFT')
    need(L.digest(report)==PARENT_REPORT_DIGEST,'0136_REPORT_CONTENT_DRIFT')
    need(L.sha(src/'fit-lock.json')==report['fit_lock_sha256']==PARENT_LOCK,'0136_FIT_LOCK_DRIFT')
    need(report['status']=='OBJECTIVE_FACTORIAL_COMPLETE' and report['reference_restored'] and not report['confirmation_accessed'] and not report['production_modified'],'0136_STATUS')
    need(pi['source']==L.sha(D.__file__) and pi['0135_source']==L.sha(O.__file__),'0136_SOLVER_SOURCE_DRIFT')
    cfg=pi['config']; need(cfg['steps']==30 and cfg['device']=='cuda' and cfg['krylov']==4 and cfg['low_radius']==.0005 and cfg['max_kl']==.1 and cfg['stall']==3 and cfg['long_budget']==128 and cfg['margin']==.1 and cfg['alphas']==[1.,2.,.5,.25,.125,.0625] and not cfg['all_alphas'] and cfg['parents']==['0.01-precise'] and cfg['mask_seeds']==[SEED],'0136_CONFIG_DRIFT')
    need(pi['design'][0]==ROW and report['summary']['0.01-precise']['fit_nominated_row']==0,'0136_WRONG_ARM')
    folder=src/'arms'/KEY; rr=L.read(folder/'receipt.json'); q=L.read(folder/'fit.json')
    need(rr==lock['arms'][KEY] and rr['identity']==PARENT_ID and rr['factors']==ROW and rr['mask_seed']==SEED,'0136_RECEIPT_DRIFT')
    need(rr['fit_sha256']==L.sha(folder/'fit.json') and rr['checkpoint_sha256']==L.sha(folder/'student.pt') and rr['state_sha256']==q['state_sha256'],'0136_ASSET_DRIFT')
    need(L.sha(folder/'evaluation.json')==report['evaluation_sha256'][KEY],'0136_EVAL_DRIFT')
    need(q['stop']=='STEP_LIMIT' and len(q['history'])==START and all(v['accepted'] for v in q['history']) and q['derivative_pairs']==150 and q['guard_pass'],'0136_ENDPOINT_NOT_QUALIFIED')
    need(q['trajectory'][-1]['accuracy']==PARENT_ACC and math.isclose(q['trajectory'][-1]['common_residual'],PARENT_RESIDUAL,abs_tol=1e-12) and math.isclose(q['final_guard']['kl'],PARENT_KL,abs_tol=1e-9),'0136_ENDPOINT_METRICS')
    return src,pi,rr,q

def context(a):
    root=Path(a.root).resolve();src,pi,rr,q=prior_config(root)
    pa=SimpleNamespace(root=str(root),output=None,command='run',**pi['config']);b,c,old,_,replayed=D.context(pa,pi['design']);need(replayed==pi,'0136_INHERITED_CONTEXT_DRIFT')
    out=Path(a.output).resolve() if a.output else root/'g1-g2-extended-aggregate-convergence-0137'
    need(out.parent==root and out.name.startswith('g1-g2-extended-aggregate-convergence-0137'),'OUTPUT_SCOPE')
    ident={'source':L.sha(__file__),'parent_identity':PARENT_ID,'parent_lock':PARENT_LOCK,'parent_report_digest':PARENT_REPORT_DIGEST,'parent_receipt':rr,'target_sha256':L.sha(old/'target-measurements.json'),'config':{'device':a.device,'through':a.through,'block':BLOCK,'solver':pi['config'],'time_limit':None},'fresh_digest':L.digest(fresh()),'research_only':True,'confirmation_unused':True}
    return b,c,old,src,out,ident,pa,q

def continue_block(d,c,M,layout,desired,base,source,plan_source,a,row,seed,offset,stale_in):
    start=time.monotonic();spec,manifest=target_plan(M,layout,desired,base,plan_source,a.margin);common,ct,_=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{});targetop,tt=targeted_operator(M,spec);op,target=(targetop,tt) if row['targeted'] else (common,ct)
    common0=P.norm(ct-common.values().double());target0=P.norm(tt-targetop.values().double());radius=a.high_radius if row['magnitude'] else a.low_radius;prior=source;score,counts=accuracy(base,source);points=[{'seconds':0.,'accuracy':score,'counts':counts,'common_residual':common0,'targeted_residual':target0,'kl':source['historical']['preservation']['mean_kl']}];hist=[];spent=0;stale=stale_in;stop='STEP_LIMIT';budget=a.steps*(a.krylov+1);limit=a.steps if row['inverse'] else budget
    manifest['initial_margins']=target_readout(M,spec)
    emit('TARGET_PLAN',{'missing_fit':manifest['missing_fit'],'covered':manifest['covered'],'coordinate_count':len(spec),'initial_common_residual':common0,'initial_targeted_residual':target0,'targeted':bool(row['targeted'])})
    for i in range(limit):
        want=a.krylov if row['inverse'] else 1;cost=want+1 if row['inverse'] else 1
        if spent+cost>budget:stop='PAIR_BUDGET';break
        if stale>=a.stall:stop='STALLED';break
        before=op.values().double();r=target-before;rn=P.norm(r)
        if rn<=1e-7:stop='OBJECTIVE_TOLERANCE';break
        emit('STEP_BEGIN',{'step':offset+i+1,'pairs':spent,'objective':rn,'radius':radius,'targeted':bool(row['targeted'])})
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
                                cr=P.norm(ct-common.values().double());tr=P.norm(tt-targetop.values().double());L.sync(d.device);ready=time.monotonic()-start;rec['committed_seconds']=ready;points.append({'seconds':ready,'accuracy':rec['accuracy'],'counts':rec['counts'],'common_residual':cr,'targeted_residual':tr,'kl':detail['kl']});emit('COMMIT',{'step':offset+i+1,'alpha':alpha,'accuracy':rec['accuracy'],'seconds':ready,'common_residual':cr,'targeted_residual':tr})
                    L.sync(d.device);rec['ready_seconds']=time.monotonic()-start;rec['trial_seconds']=time.monotonic()-t;trials.append(rec);emit('TRIAL',{'step':offset+i+1,**{k:v for k,v in rec.items() if k!='counts'}})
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
        del g;P.cleanup(a.device);L.sync(d.device);hist.append({'step':offset+i+1,'solver':receipt,'trials':trials,'accepted':bool(selected),'spent_pairs':spent,'seconds':time.monotonic()-start});emit('STEP',{'step':offset+i+1,'accepted':bool(selected),'accuracy':points[-1]['accuracy'],'pairs':spent,'seconds':hist[-1]['seconds'],'common_residual':points[-1]['common_residual'],'targeted_residual':points[-1]['targeted_residual']})
    optimizer_seconds=time.monotonic()-start;final=R.fit_eval(d,c,a,long=True);fa,fc=accuracy(base,final);need(fc==points[-1]['counts'],'FIT_REPLAY_DRIFT');ok,fg=gate(base,prior,final,a.max_kl);end=P.norm(ct-common.values().double());te=P.norm(tt-targetop.values().double());manifest['final_margins']=target_readout(M,spec)
    return {'factors':row,'mask_seed':seed,'trajectory':points,'history':hist,'initial_accuracy':score,'final_accuracy':fa,'final_counts':fc,'final_guard':fg,'guard_pass':ok,'common_ratio':end/max(common0,1e-30),'targeted_initial':target0,'targeted_final':te,'targeted_ratio':te/target0 if target0>1e-12 else None,'target_manifest':manifest,'derivative_pairs':spent,'optimizer_seconds':optimizer_seconds,'seconds':time.monotonic()-start,'stop':stop,'stale':stale,'state_sha256':c.A.state_hash(d.ps)}


def block_path(out,n):return out/'checkpoints'/f'step-{n:04d}'

def verify_block(folder,identity,previous,start,limit):
    rr=L.read(folder/'receipt.json');q=L.read(folder/'fit.json')
    need(rr['identity']==identity and rr['previous']==previous and rr['start']==start and rr['requested_end']==limit,'BLOCK_CHAIN_DRIFT')
    need(rr['fit_sha256']==L.sha(folder/'fit.json') and rr['checkpoint_sha256']==L.sha(folder/'student.pt') and rr['state_sha256']==q['state_sha256'],'BLOCK_ASSET_DRIFT')
    need(q['guard_pass'] and rr['end']==start+len(q['history']) and start<=rr['end']<=limit and (rr['end']==limit or q['stop']!='STEP_LIMIT'),'BLOCK_ENDPOINT_DRIFT')
    return rr,q

def save_block(folder,identity,previous,start,limit,q,ps):
    need(not (folder/'receipt.json').exists(),'IMMUTABLE_BLOCK_EXISTS');need(q['guard_pass'],'FIT_GUARD_FAILED')
    L.atomic(folder/'fit.json',q);ch=R.save_checkpoint(folder/'student.pt',ps)
    rr={'identity':identity,'previous':previous,'start':start,'requested_end':limit,'end':start+len(q['history']),'fit_sha256':L.sha(folder/'fit.json'),'checkpoint_sha256':ch,'state_sha256':q['state_sha256']}
    L.lock(folder/'receipt.json',rr);return rr

def replay_checkpoint(c,d,path,rr):
    R.load_checkpoint(path,d.ps,rr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==rr['state_sha256'],'CHECKPOINT_STATE_DRIFT')

def close(a,b):return math.isclose(a,b,rel_tol=2e-5,abs_tol=2e-6)

def evaluate_locked(d,c,a,old,src,out,original,h,ident,endpoint,folder):
    # Fresh prompts reach the model only after the immutable endpoint lock exists.
    need((out/'fit-lock.json').exists(),'EVALUATION_BEFORE_LOCK');deck=fresh();orig_parent=ident['parent_receipt']['parent'];original.restore();need(c.A.state_hash(d.ps)==h,'ORIGINAL_REPLAY')
    base_eval,ref=C.observe(d,c,a,deck);L.atomic(out/'baseline-eval.json',base_eval)
    original.restore();R.perturb(d.ps,.01,R.SEED);need(c.A.state_hash(d.ps)==orig_parent['source_sha256'],'DAMAGE_REPLAY');damaged,_=C.observe(d,c,a,deck,ref);L.atomic(out/'damage-eval.json',damaged)
    replay_checkpoint(c,d,old/'arms'/'0.01-precise'/'student.pt',orig_parent);p0,_=C.observe(d,c,a,deck,ref);L.atomic(out/'0133-parent-eval.json',p0)
    replay_checkpoint(c,d,src/'arms'/KEY/'student.pt',ident['parent_receipt']);p30,_=C.observe(d,c,a,deck,ref);L.atomic(out/'step-0030-eval.json',p30)
    replay_checkpoint(c,d,folder/'student.pt',endpoint);after,_=C.observe(d,c,a,deck,ref);L.atomic(out/'endpoint-eval.json',after)
    historical=R.comparison(base_eval,damaged,after,c,a.max_kl);cont=R.comparison(base_eval,p30,after,c,a.max_kl);total=R.comparison(base_eval,p0,after,c,a.max_kl)
    new=C.fresh_scores(base_eval['new_fresh'],damaged['new_fresh'],p30['new_fresh'],after['new_fresh'])
    new_from_0133=C.fresh_scores(base_eval['new_fresh'],damaged['new_fresh'],p0['new_fresh'],after['new_fresh'])
    # Report both-order recovery relative to the actual step-30 start, not only initial damage.
    strict=lambda rows:{'both_orders':{x['id'] for x in rows if x['choice_correct']}}
    new['both_order_from_step30']=R.score_sets(strict(base_eval['new_fresh']),strict(p30['new_fresh']),strict(after['new_fresh']))['both_orders']
    denom=sum(len(v['damage_ids']) for v in new['from_parent'].values());new['continuation_damage_count']=denom
    new['continuation_informative']=bool(denom);new['continuation_primary_gain']=bool(denom and new['continuation_recovered'] and not new['continuation_new_losses'])
    # Count actual regressions relative to the starting checkpoint, including damage-created correct answers.
    channels=lambda rows:{f'{kind}_{metric}':{x['id'] for x in rows if x['kind']==kind and (x['margin']>0 if metric=='sym_choice' else x[metric])} for kind in ('math','preserve') for metric in ('sym_choice','free_correct','choice_correct')}
    oldsets,newsets=map(channels,(p30['new_fresh'],after['new_fresh']));new['all_step30_losses']={k:sorted(v-newsets[k]) for k,v in oldsets.items()}
    return {'historical':historical,'continuation_from_step30':cont,'continuation_from_0133':total,'new_fresh':new,'new_fresh_from_0133':new_from_0133,'certification':False,'claim':'fixed-endpoint exploratory recovery, not independent replication or general preservation certification'}

def live(a,b,c,old,src,out,ident,pa,parentfit):
    need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',ident);identity=L.digest(ident);L.lock(out/'fresh-deck.json',{'digest':ident['fresh_digest'],'cases':fresh(),'policy':'evaluate only after endpoint lock; all cases scored'})
    # Checkpoint chain is validated before a completed run can be reused.
    if (out/'result.json').exists():
        report=L.read(out/'result.json');lock=L.read(out/'fit-lock.json');need(report['identity']==lock['identity']==identity and report['fit_lock_sha256']==L.sha(out/'fit-lock.json'),'RESULT_DRIFT');prev=ident['parent_receipt']['checkpoint_sha256'];n=START
        for limit in range(START+BLOCK,a.through+1,BLOCK):
            folder=block_path(out,limit);rr,q=verify_block(folder,identity,prev,n,limit);need(rr==lock['blocks'][str(limit)],'RESULT_BLOCK_DRIFT');prev=rr['checkpoint_sha256'];n=rr['end']
            if q['stop']!='STEP_LIMIT':break
        need(n==lock['final_step'] and rr==lock['endpoint'],'RESULT_ENDPOINT_DRIFT');need(all(L.sha(out/name)==sha for name,sha in report['evaluation_sha256'].items()),'EVALUATION_DRIFT');emit('RESULT_REUSED',{'report':str(out/'result.json'),'status':report['status']});return
    start_time=time.monotonic();d,m=L.setup(b,c);pa.fit_rows=P.deck(d,d.train,c.A);pa.dev_rows=P.deck(d,d.dev,c.A);pa.fresh_rows=R.fresh();deck=fresh();need(not {x['prompt'] for x in deck}&({x['r']['prompt'] for s in (d.train,d.dev,d.pres,d.dp) for x in s}|{x['prompt'] for x in D.fresh()+O.fresh()+C.fresh()+R.fresh()+P.fresh()+L.fresh_cards()}),'FRESH_COLLISION')
    original=L.Snapshot(d.ps);h=c.A.state_hash(d.ps);need(h==L.read(old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT');M=P.Measure(d,m,pa.fit_rows);layout=C.case_layout(d,m,c.A);del m
    target=L.read(old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h and len(desired)==len(M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT')
    base=R.fit_eval(d,c,pa,long=True);need(not base['historical']['preservation']['lost'] and c.A.graph_state(d)['review']['passed'],'BASE_GUARD');blocks={};trajectory=[];hist=[];prev=ident['parent_receipt']['checkpoint_sha256'];n=START;stale=0;elapsed=0.;pairs=150;stop='STEP_LIMIT'
    try:
        replay_checkpoint(c,d,old/'arms'/'0.01-precise'/'student.pt',ident['parent_receipt']['parent']);plan_source=R.fit_eval(d,c,pa,long=True)
        spec,manifest=target_plan(M,layout,desired,base,plan_source,pa.margin);need(manifest['coordinates']==parentfit['target_manifest']['coordinates'],'TARGET_PLAN_DRIFT')
        replay_checkpoint(c,d,src/'arms'/KEY/'student.pt',ident['parent_receipt']);source=R.fit_eval(d,c,pa,long=True);op,t,_=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{});res=P.norm(t-op.values().double());del op,t
        need(close(res,PARENT_RESIDUAL) and close(source['historical']['preservation']['mean_kl'],PARENT_KL) and accuracy(base,source)[1]==parentfit['final_counts'],'PARENT_FUNCTION_REPLAY_DRIFT');emit('PARENT_READY',{'step':START,'residual':res,'accuracy':accuracy(base,source)[0],'kl':source['historical']['preservation']['mean_kl'],'fresh_accessed':False})
        trajectory=[{'step':START,'seconds':0.,'accuracy':accuracy(base,source)[0],'common_residual':res,'kl':source['historical']['preservation']['mean_kl'],'targeted_residual':parentfit['targeted_final'],'counts':accuracy(base,source)[1]}]
        for limit in range(START+BLOCK,a.through+1,BLOCK):
            folder=block_path(out,limit);pa.steps=limit-n
            if (folder/'receipt.json').exists():
                rr,q=verify_block(folder,identity,prev,n,limit);replay_checkpoint(c,d,folder/'student.pt',rr);emit('CHECKPOINT_REUSED',{'step':rr['end']})
            else:
                # Never optimize after a prior endpoint was sealed for evaluation.
                need(not (out/'fit-lock.json').exists(),'SEALED_ENDPOINT_CANNOT_CONTINUE');emit('BLOCK_BEGIN',{'from':n,'through':limit,'time_limit':None,'remaining_pair_budget':pa.steps*(pa.krylov+1)})
                q=continue_block(d,c,M,layout,desired,base,source,plan_source,pa,ROW,SEED,n,stale);rr=save_block(folder,identity,prev,n,limit,q,d.ps)
            need(close(q['trajectory'][0]['common_residual'],trajectory[-1]['common_residual']) and q['trajectory'][0]['counts']==trajectory[-1]['counts'],'BLOCK_START_REPLAY_DRIFT')
            # 0136 first-feasible means one commit per accepted iteration; map its trajectory to accepted step numbers.
            committed=[v['step'] for v in q['history'] if v['accepted']];need(len(committed)==len(q['trajectory'])-1,'COMMIT_COUNT_DRIFT')
            for step,point in zip(committed,q['trajectory'][1:]):trajectory.append({**point,'step':step,'seconds':elapsed+point['seconds']})
            for v in q['history']:hist.append({**v,'cumulative_pairs':pairs+v['spent_pairs'],'cumulative_seconds':elapsed+v['seconds']})
            elapsed+=q['optimizer_seconds'];pairs+=q['derivative_pairs'];n=rr['end'];prev=rr['checkpoint_sha256'];blocks[str(limit)]=rr;stale=q['stale'];stop=q['stop'];source=R.fit_eval(d,c,pa,long=True);need(accuracy(base,source)[1]==q['final_counts'],'CHECKPOINT_FIT_REPLAY_DRIFT')
            emit('CHECKPOINT_LOCKED',{'step':n,'requested_end':limit,'residual':trajectory[-1]['common_residual'],'ratio_from_0136_start':trajectory[-1]['common_residual']/INITIAL,'accuracy':q['final_accuracy'],'kl':q['final_guard']['kl'],'cumulative_pairs':pairs,'optimizer_seconds_since_step30':elapsed,'stop':stop});P.cleanup(a.device)
            if stop!='STEP_LIMIT':break
        lock={'identity':identity,'blocks':blocks,'endpoint':rr,'final_step':n,'stop':stop,'fresh_digest':ident['fresh_digest'],'fresh_accessed_during_fit':False};L.lock(out/'fit-lock.json',lock)
        L.atomic(out/'trajectory.json',{'original_0136_trajectory':parentfit['trajectory'],'continuation':trajectory,'history':hist,'cumulative_pairs':pairs,'optimizer_seconds_since_step30':elapsed})
        evaluation=evaluate_locked(d,c,pa,old,src,out,original,h,ident,rr,folder);L.atomic(out/'evaluation.json',evaluation)
    finally:original.restore();need(c.A.state_hash(d.ps)==h,'FINAL_ORIGINAL_RESTORE')
    names=['baseline-eval.json','damage-eval.json','0133-parent-eval.json','step-0030-eval.json','endpoint-eval.json','evaluation.json','trajectory.json'];report={'identity':identity,'fit_lock_sha256':L.sha(out/'fit-lock.json'),'status':'EXTENDED_AGGREGATE_CONVERGENCE_COMPLETE','final_step':n,'stop':stop,'cumulative_pairs':pairs,'residual':trajectory[-1]['common_residual'],'ratio_from_0136_start':trajectory[-1]['common_residual']/INITIAL,'ratio_from_step30':trajectory[-1]['common_residual']/PARENT_RESIDUAL,'final_accuracy':q['final_accuracy'],'final_kl':q['final_guard']['kl'],'optimizer_seconds_since_step30':elapsed,'evaluation':evaluation,'evaluation_sha256':{name:L.sha(out/name) for name in names},'reference_restored':True,'confirmation_accessed':False,'production_modified':False,'certification':False,'session_seconds':time.monotonic()-start_time};L.atomic(out/'result.json',report);emit('RESULT',{'report':str(out/'result.json'),'final_step':n,'stop':stop,'residual':report['residual'],'accuracy':report['final_accuracy'],'kl':report['final_kl'],'fresh_continuation_damage':evaluation['new_fresh']['continuation_damage_count'],'fresh_continuation_recovered':evaluation['new_fresh']['continuation_recovered'],'historical_safety':evaluation['historical']['historical_safety'],'status':report['status']})

def selftest(device):
    # Verify actual solver continuation on a differentiable fixture, including a
    # disk checkpoint round trip. No live Qwen weights or confirmation data.
    torch.manual_seed(1372026);model=torch.nn.Linear(2,2,bias=False).to(device);ps=tuple(model.parameters());x=torch.eye(2,device=device);d=SimpleNamespace(model=model,ps=ps,device=device);M=object.__new__(P.Measure);M.d=d
    with torch.no_grad():model.weight.copy_(torch.tensor([[.4,.4],[.4,.4]],device=device))
    def raw(call):
        v=call(x).flatten();return {'choice':torch.stack([v[0],v[0],v[0]]),'margin':v[1:2],'pres':torch.stack([v[2],-v[2],v[2]]),'moment':v[3:4],'gram':v[3:4].square()}
    M.blocks=[raw];M.ref=M.capture();M.scales=[{k:torch.ones_like(v) for k,v in raw(model).items()}];desired=M.initial();layout=[{'choice':['c']*3,'margin':['m'],'pres':['p']*3}];original=L.Snapshot(ps)
    def fit(*args,**kwargs):
        with torch.no_grad():v=raw(model);return {'historical':{'choice':[{'id':'c','correct':float(v['choice'][0])>0}],'free':[],'preservation':{'scores':[{'id':'p','baseline_margin':1.,'current_margin':float(-v['pres'][1])}],'mean_kl':0.}},'strict':[],'long':[{'id':'m','marked_correct':float(v['margin'][0])>0}]}
    base=fit()
    with torch.no_grad():model.weight.copy_(torch.tensor([[.4,-.2],[-.2,.4]],device=device))
    source=fit();parent=L.Snapshot(ps);c=SimpleNamespace(A=SimpleNamespace(state_hash=lambda ps:L.digest([p.detach().cpu().tolist() for p in ps])));a=SimpleNamespace(device=device,steps=6,krylov=4,low_radius=.05,high_radius=.2,margin=.05,max_kl=.1,stall=3,alphas=[1.,2.,.5,.25,.125,.0625],all_alphas=False);oldfit=R.fit_eval;R.fit_eval=fit
    try:
        # Compare the copied loop directly against unmodified 0136.
        q0=D.solve(d,c,M,layout,desired,base,source,a,ROW,SEED);expected=c.A.state_hash(ps);parent.restore();a.steps=3
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'block';q1=continue_block(d,c,M,layout,desired,base,source,source,a,ROW,SEED,30,0);rr=save_block(folder,'fixture','parent',30,33,q1,ps);need(verify_block(folder,'fixture','parent',30,33)==(rr,q1),'CHECKPOINT_ROUNDTRIP');parent.restore();replay_checkpoint(c,d,folder/'student.pt',rr);q2=continue_block(d,c,M,layout,desired,base,fit(),source,a,ROW,SEED,33,q1['stale']);need(c.A.state_hash(ps)==expected,'SEGMENTED_SOLVER_DRIFT');need(q2['final_counts']==q0['final_counts'] and q1['derivative_pairs']+q2['derivative_pairs']==q0['derivative_pairs'],'SEGMENTED_BUDGET_DRIFT');need(q2['history'][-1]['step']==36 and q2['guard_pass'],'CUMULATIVE_STEP_DRIFT');need(q2['trajectory'][-1]['common_residual']==q0['trajectory'][-1]['common_residual'],'SEGMENTED_RESIDUAL_DRIFT')
            # Tamper detection without changing the actual checkpoint.
            with (folder/'fit.json').open('a',encoding='utf-8') as file:file.write(' ')
            try:verify_block(folder,'fixture','parent',30,33)
            except Exception as exc:need('BLOCK_ASSET_DRIFT' in str(exc),'UNEXPECTED_TAMPER_ERROR')
            else:raise AssertionError('TAMPER_NOT_REJECTED')
        need(len(fresh())==96 and len({x['id'] for x in fresh()})==96 and not {x['prompt'] for x in fresh()}&{x['prompt'] for x in D.fresh()+O.fresh()+C.fresh()+R.fresh()+P.fresh()+L.fresh_cards()},'FRESH_UNIQUENESS');need(sum(x['kind']=='math' for x in fresh())==48,'FRESH_BALANCE')
    finally:R.fit_eval=oldfit;original.restore()
    need(all(torch.equal(p.detach().cpu(),v) for p,v in zip(ps,original.data)),'ORIGINAL_RESTORE');emit('SELFTEST',{'device':device,'unmodified_0136_solver_equivalence':True,'segmented_state_equivalence':True,'derivative_budget_equivalence':True,'checkpoint_roundtrip':True,'tamper_rejected':True,'fresh_unique':True,'original_restored':True,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cuda','cpu'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--through',type=int,default=100,help='cumulative step target, multiple of ten above 30; fixed per run identity');a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.through>START and (a.through-START)%BLOCK==0,'THROUGH_MULTIPLE_OF_TEN');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED')
    if a.command=='selftest':selftest(a.device);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED');b,c,old,src,out,ident,pa,q=context(a);n=(a.through-START)//BLOCK;emit('AUDIT',{'ready':True,'parent':str(src),'output':str(out),'identity':L.digest(ident),'parent_step':START,'through':a.through,'additional_iterations':a.through-START,'max_additional_derivative_pairs':(a.through-START)*5,'checkpoint_interval':BLOCK,'checkpoint_bytes':n*596049920*4,'checkpoint_peak_bytes':(n+1)*596049920*4,'free_bytes':shutil.disk_usage(out if out.exists() else out.parent).free,'fresh_cases':len(fresh()),'fresh_digest':ident['fresh_digest'],'time_limit':None,'solver_unchanged':True,'poles':False,'confirmation_unused':True,'parent_receipt':ident['parent_receipt']})
    if a.command=='run':live(a,b,c,old,src,out,ident,pa,q)

if __name__=='__main__':main()
