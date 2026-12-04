"""0143: unchanged sealed 200–300 control, then local two-move lookahead.
Research only. New output namespace. Independent scoring after fit lock.
"""
from __future__ import annotations
import argparse, math, time
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_continuation_bakeoff_0140 as B
from tools import nanojev_gamer_v1_wobble_causality_0141 as X
A,H,W,L,R,P,C,O=B.A,B.H,B.W,B.L,B.R,B.P,B.C,B.O
need=L.need
TAG='G12_0143_COUPLED'; START=200; END=300; BLOCK=10; RADIUS=.0005
# First move uses a fresh inverse with the specified radius, not an imposed norm.
ARMS={'paired_line_search':(RADIUS,1.),'paired_preparation':(RADIUS,.5), 'paired_expanded':(.001,1.)}
SECOND_ALPHAS=(1.,.75,1.25,.5,1.5,.25)
PAIR_COST=10; WIN_EPS=1e-6; KL_SLACK=1.01

def emit(k,v):print(TAG+'_'+k+' '+L.json.dumps(v,sort_keys=True,allow_nan=False),flush=True)

def fresh():
    rows=[]
    for i in range(6):
        x=963107+2339*i; y=467+37*i; z=149+19*i
        for k,q,a,b in [('math',f'Give the signed difference when {x+y} is taken away from {x}.',-y,y),('math',f'What is negative {z} minus positive {y}?',-z-y,y-z),('preserve',f'Of {-x} and {-y}, which value is greater?',-y,-x),('preserve',f'Locker {y} contains a lantern and locker {z} contains a whistle. Which locker contains the whistle?',z,y)]:
            rows.append({'id':L.digest(q)[:24],'kind':k,'prompt':q,'answer':str(a),'wrong':str(b)})
    return rows

def context(a):
    root=Path(a.root).resolve();s=B.context(SimpleNamespace(root=str(root),output=None,device=a.device));source=s.out139;old_id=L.digest(s.id139)
    need(L.read(source/'identity.json')==s.id139,'0140_IDENTITY_DRIFT')
    prev=s.blocks[100][1]['checkpoint_sha256'];prior=s.blocks[100][2];chain={}
    # The 0140 polar bakeoff failed AFTER control completion. Its result.json
    # is deliberately not a prerequisite: the sealed control chain is authority.
    for end in range(110,START+1,BLOCK):
        W.mark(f'0143 verifying inherited sealed control {end}');folder=B.block_folder(source,'control',end)
        need((folder/'receipt.json').is_file(),f'MISSING_0140_CONTROL_{end}')
        rr,q=H.verify_block(folder,old_id,prev,end-BLOCK,end)
        need(rr['end']==end and q['stop']=='STEP_LIMIT','0140_CONTROL_INCOMPLETE')
        need(H.close(q['trajectory'][0]['common_residual'],prior['trajectory'][-1]['common_residual']) and q['trajectory'][0]['counts']==prior['final_counts'],'0140_CONTROL_CHAIN_DRIFT')
        chain[str(end)]=rr;prev=rr['checkpoint_sha256'];prior=q
    out=Path(a.output).resolve() if a.output else root/'g1-g2-coupled-continuation-0143'
    need(out.parent==root and out.name.startswith('g1-g2-coupled-continuation-0143') and out!=source,'OUTPUT_SCOPE')
    identity={'source':L.sha(__file__),'0140_identity':old_id,'0140_source':L.sha(B.__file__),'0139_source':L.sha(A.__file__),'0137_source':L.sha(H.__file__),'0135_source':L.sha(O.__file__),'parent_chain':chain,'start':START,'end':END,'block':BLOCK,'arms':{k:list(v) for k,v in ARMS.items()},'second_alphas':list(SECOND_ALPHAS),'second_radius':RADIUS,'pair_budget_per_arm':PAIR_COST,'win_eps':WIN_EPS,'kl_slack':KL_SLACK,'fresh_digest':L.digest(fresh()),'extend_winners':not a.no_extension,'research_only':True,'production_modified':False,'confirmation_unused':True}
    s.out139=out;s.id139=identity
    return SimpleNamespace(s=s,out=out,identity=identity,parent=(folder/'student.pt',rr,q))

def control_prefix(q,n):
    """n attempted steps (not n successful commits); include rejected work."""
    need(0<n<=len(q['history']),'CONTROL_PREFIX_RANGE');point=q['trajectory'][0];it=iter(q['trajectory'][1:]);path=0.;accepted=0
    for h in q['history'][:n]:
        if h['accepted']:
            point=next(it);accepted+=1;tr=[t for t in h['trials'] if t.get('endpoint_selected')];need(len(tr)==1,'CONTROL_TRIAL_MISSING');path+=tr[0]['movement']['l2']
    last=q['history'][n-1];gain=1-point['common_residual']/q['trajectory'][0]['common_residual']
    return {**point,'attempts':n,'accepted':accepted,'pairs':last['spent_pairs'],'path_l2':path,'elapsed_seconds':last['seconds'],'gain':gain,'gain_per_pair':gain/max(last['spent_pairs'],1),'gain_per_second':gain/max(last['seconds'],1e-30),'gain_per_weight_path':gain/path if path>0 else None}

def noninferior_counts(candidate,control):
    return set(candidate)==set(control) and all(set(v['missing'])<=set(control[k]['missing']) and set(v['other_gains'])>=set(control[k]['other_gains']) for k,v in candidate.items())

def nominate(rec,control):
    return bool(rec['status']=='MEASURED' and rec['pairs']==control['pairs']==PAIR_COST and rec['derivatives']=={'jvp':PAIR_COST,'vjp':PAIR_COST} and rec['end']<control['common_residual']*(1-WIN_EPS) and rec['accuracy']>=control['accuracy'] and noninferior_counts(rec['counts'],control['counts']) and rec['kl']<=control['kl']*KL_SLACK)

def capped_alphas(g,sc,radius,alphas):
    cap=radius/max(L.vnorm(g)*sc,1e-30);out=[]
    for a in alphas:
        v=min(float(a),cap)
        if v>0 and not any(math.isclose(v,b,rel_tol=1e-6,abs_tol=1e-12) for b in out):out.append(v)
    return out

def move(d,s,pa,common,ct,targetop,tt,base,prior,radius,alphas,*,allow_uphill=False):
    """One inverse; fit-only line search. Restore on failure or exception.
    With allow_uphill, a fixed first move may be temporarily worse; every
    intermediate still passes preservation. Second move is recomputed at it.
    """
    started=time.monotonic();before=common.values().double();r=ct-before;rn=P.norm(r);t0=P.norm(tt-targetop.values().double());calls=dict(common.calls)
    rec={'before':rn,'targeted_before':t0,'radius':radius,'trials':[],'pairs':0,'derivatives':{'jvp':0,'vjp':0},'status':'NO_DIRECTION'}
    if rn<=1e-7:return {**rec,'seconds':time.monotonic()-started},prior,None
    mask=O.Masked(common,1.,H.SEED,float('inf'));g,sc,pred,solver=O.propose(mask,r,radius,pa.krylov,[],True)
    rec['derivatives']={k:common.calls[k]-calls[k] for k in ('jvp','vjp')};rec['pairs']=max(rec['derivatives'].values());rec['solver']=solver;need(rec['pairs']<=pa.krylov+1,'PAIR_BUDGET_EXCEEDED')
    if g is None or sc<=0 or L.vnorm(g)<=0:
        del g;P.cleanup(pa.device);return {**rec,'seconds':time.monotonic()-started},prior,None
    snap=L.Snapshot(d.ps);best=None;committed=False
    try:
        # Cheap forward-only scan first. Guard only the best remaining actual
        # endpoint; no redundant long generation for inferior line-search points.
        eligible=[]
        for alpha in capped_alphas(g,sc,radius,alphas):
            snap.move(g,sc*alpha);now=common.values().double();end=P.norm(ct-now);mv=snap.diff();tr={'alpha':alpha,'residual':end,'actual_l2':mv['l2'],'predicted_residual':P.norm(r-alpha*pred),'prediction_error':P.norm(now-before-alpha*pred),'guard_pass':False,'guard_tested':False}
            rec['trials'].append(tr)
            if not math.isfinite(end) or not 0<mv['l2']<=radius*1.01:continue
            if not allow_uphill and end>=rn*(1-WIN_EPS):continue
            eligible.append(tr)
        for tr in sorted(eligible,key=lambda v:(v['residual'],abs(v['alpha']-1))):
            snap.move(g,sc*tr['alpha']);now=common.values().double();need(H.close(P.norm(ct-now),tr['residual']),'LINE_SEARCH_REPLAY_DRIFT')
            after=R.fit_eval(d,s.c,pa,long=True);ok,guard=H.gate(base,prior,after,pa.max_kl);loss=A.loss_sets(prior,after);acc,counts=H.accuracy(base,after);tr.update(guard=guard,losses=loss,accuracy=acc,counts=counts,guard_tested=True,guard_pass=bool(ok and not any(loss.values())))
            if tr['guard_pass']:best=(tr,after);break
        if best is None:
            rec['status']='NO_GUARDED_MOVE';return {**rec,'seconds':time.monotonic()-started},prior,None
        tr,after=best;snap.move(g,sc*tr['alpha']);now=common.values().double();end=P.norm(ct-now);need(H.close(end,tr['residual']),'MOVE_REPLAY_DRIFT');delta=(now-before).detach().cpu()
        rec.update(status='MEASURED',alpha=tr['alpha'],after=end,actual_l2=tr['actual_l2'],accuracy=tr['accuracy'],counts=tr['counts'],kl=tr['guard']['kl'],targeted_after=P.norm(tt-targetop.values().double()),functional_delta_l2=P.norm(delta),seconds=time.monotonic()-started)
        committed=True;return rec,after,delta
    finally:
        if not committed:snap.restore()
        del g,snap;P.cleanup(pa.device)

def pair(d,s,pa,common,ct,targetop,tt,base,parent,arm,parent_snapshot=None):
    started=time.monotonic();radius,alpha=ARMS[arm];snap=parent_snapshot if parent_snapshot is not None else L.Snapshot(d.ps);start=P.norm(ct-common.values().double());records=[];deltas=[];success=False
    try:
        prior=parent
        for i,(rad,alphas) in enumerate(((radius,(alpha,)),(RADIUS,SECOND_ALPHAS)),1):
            W.mark(f'0143 {arm} move {i}');rec,prior,delta=move(d,s,pa,common,ct,targetop,tt,base,prior,rad,alphas,allow_uphill=i==1);records.append(rec);emit('MOVE',{'arm':arm,'move':i,**rec})
            if rec['status']!='MEASURED':break
            deltas.append(delta)
        pairs=sum(r['pairs'] for r in records);derivatives={k:sum(r['derivatives'][k] for r in records) for k in ('jvp','vjp')};need(pairs<=PAIR_COST,'ARM_BUDGET_EXCEEDED');result={'arm':arm,'status':'INCOMPLETE','moves':records,'pairs':pairs,'derivatives':derivatives,'start':start,'seconds':time.monotonic()-started}
        if len(deltas)!=2:return result
        first,last=records;end=last['after'];path=sum(r['actual_l2'] for r in records);gain=1-end/start;net=snap.diff()['l2'];result.update(status='MEASURED',end=end,gain=gain,gain_per_pair=gain/max(pairs,1),gain_per_second=gain/max(result['seconds'],1e-30),path_l2=path,gain_per_weight_path=gain/path,net_l2=net,normalized_amplitude=X.amp(first['actual_l2'],last['actual_l2']),signed_amplitude=(first['actual_l2']-last['actual_l2'])/path,functional_increment_cosine=W.cosine(deltas[0].numpy(),deltas[1].numpy()),accuracy=last['accuracy'],counts=last['counts'],kl=last['kl'],targeted_after=last['targeted_after'],state_sha256=s.c.A.state_hash(d.ps));success=True;return result
    finally:
        if not success:snap.restore()
        del snap;P.cleanup(pa.device)

def phase_description(phase):
    if phase is None:return None
    w=phase['wobble'];ratio=w['odd_even_weight_ratio'];agreement=phase['phase_agreement_either'];eligible=bool(phase['qualified'] and ratio is not None and ratio>0 and agreement is not None)
    return {**phase,'large_phase':('odd' if ratio>1 else 'even' if ratio<1 else 'equal') if ratio is not None else None,'observed_either_phase':bool(eligible and max(ratio,1/ratio)>=1.5 and agreement>=.8)}


def independent_metrics(base,rows):
    need(len(rows)==len(base) and len(rows)>0 and all(x['id']==y['id'] and x['kind']==y['kind'] for x,y in zip(base,rows)),'INDEPENDENT_ALIGNMENT')
    return {kind:{'cases':len(v),'mean_reference_kl':sum(y['kl'] for x,y in v)/len(v),'margin_rms_from_reference':math.sqrt(sum((x['margin']-y['margin'])**2 for x,y in v)/len(v)),'choice_correct':sum(y['choice_correct'] for x,y in v),'free_correct':sum(y['free_correct'] for x,y in v)} for kind in ('math','preserve') for v in [[(x,y) for x,y in zip(base,rows) if y['kind']==kind]] if v}

def screen(d,s,pa,common,ct,targetop,tt,base,parent,parent_rr,control,folder):
    ident=L.digest(s.id139);rp=folder/'receipt.json';report=folder/'screen.json';cp=folder/'student.pt';folder.mkdir(parents=True,exist_ok=True)
    if rp.exists():
        rr=L.read(rp);q=L.read(report);need(rr['identity']==ident and rr['parent_sha256']==parent_rr['checkpoint_sha256'] and rr['report_sha256']==L.sha(report) and rr['checkpoint_sha256']==q['checkpoint_sha256'] and q['control_two_move']==control,'SCREEN_RECEIPT_DRIFT')
        if q['winner'] is not None:need(rr['checkpoint_sha256']==L.sha(cp) and rr['state_sha256']==q['winner']['state_sha256'],'SCREEN_CHECKPOINT_DRIFT')
        else:need(rr['checkpoint_sha256'] is None and rr['state_sha256']==parent_rr['state_sha256'] and not cp.exists(),'NO_WINNER_RECEIPT_DRIFT')
        return rr,q
    need(not (s.out139/'fit-lock.json').exists(),'SEALED_SCREEN_MISSING');snap=L.Snapshot(d.ps);winner=None;ch=None;arms={};started=time.monotonic()
    try:
        for arm in ARMS:
            snap.restore();need(s.c.A.state_hash(d.ps)==parent_rr['state_sha256'],'SCREEN_PARENT_DRIFT');rec=pair(d,s,pa,common,ct,targetop,tt,base,parent,arm,parent_snapshot=snap);rec['nominated']=nominate(rec,control);arms[arm]=rec
            if rec['nominated'] and (winner is None or (rec['end'],rec['kl'],rec['path_l2'])<(winner['end'],winner['kl'],winner['path_l2'])):winner=rec;ch=R.save_checkpoint(cp,d.ps)
            emit('ARM',{'arm':arm,'summary':{k:v for k,v in rec.items() if k!='moves'}})
    finally:
        snap.restore();need(s.c.A.state_hash(d.ps)==parent_rr['state_sha256'],'SCREEN_ROLLBACK_DRIFT');del snap;P.cleanup(pa.device)
    if winner is None and cp.exists():cp.unlink()
    q={'control_two_move':control,'arms':arms,'winner':winner,'checkpoint_sha256':ch,'screen_pairs':sum(v['pairs'] for v in arms.values()),'screen_derivatives':{k:sum(v['derivatives'][k] for v in arms.values()) for k in ('jvp','vjp')},'screen_seconds':time.monotonic()-started,'fresh_used_for_selection':False}
    L.atomic(report,q);rr={'identity':ident,'parent_sha256':parent_rr['checkpoint_sha256'],'report_sha256':L.sha(report),'checkpoint_sha256':ch,'state_sha256':winner['state_sha256'] if winner else parent_rr['state_sha256']};L.lock(rp,rr);return rr,q

@torch.no_grad()
def evaluate(d,s,original,h,endpoints):
    out=s.out139;need((out/'fit-lock.json').exists(),'EVALUATION_BEFORE_LOCK');original.restore();need(s.c.A.state_hash(d.ps)==h,'BASE_RESTORE_DRIFT');deck=fresh();base,ref=L.fresh_eval(d,s.c.R,deck);L.atomic(out/'independent-original.json',base);scores={};sets={}
    for name,(path,rr) in endpoints.items():
        W.mark(f'0143 locked independent evaluation {name}');H.replay_checkpoint(s.c,d,path,rr);rows,_=L.fresh_eval(d,s.c.R,deck,ref);L.atomic(out/f'independent-{name}.json',rows);scores[name]=independent_metrics(base,rows);sets[name]=A.score_channels(rows)
    for name in scores:
        scores[name]['correctness_vs_200']={k:{'gained':sorted(v-sets['control-200'][k]),'lost':sorted(sets['control-200'][k]-v)} for k,v in sets[name].items()}
    return scores

def campaign(a,x,d,pa,common,ct,targetop,tt,base,run):
    """Orchestrate fitting only. The caller performs independent evaluation
    after the durable fit lock. Isolated fixture tests exercise this same path."""
    s=x.s;out=x.out;ident=L.digest(x.identity);parent_path,rr,q=x.parent;size=parent_path.stat().st_size
    controls={START:(parent_path,rr,q)};blocks={};windows={};endpoints={f'control-{START}':(parent_path,rr)}
    # Seal the entire continuation first. No speculative failure can undo it.
    for offset in range(START,END,BLOCK):
        path,pr,pq=controls[offset];W.mark(f'0143 control {offset+1}–{offset+BLOCK}');v=run('control',offset,BLOCK,pr['checkpoint_sha256'],pq['stale']);bpath,br,bq=v
        need(H.close(bq['trajectory'][0]['common_residual'],pq['trajectory'][-1]['common_residual']) and bq['trajectory'][0]['counts']==pq['final_counts'],'CONTROL_START_DRIFT');blocks[str(offset+BLOCK)]=v
        if br['end']>offset:controls[br['end']]=v;endpoints[f'control-{br["end"]}']=v[:2]
        if br['end']!=offset+BLOCK or bq['stop']!='STEP_LIMIT':break
    final=max(controls);control_stop=bq['stop'];control_seal={'identity':ident,'final_step':final,'stop':control_stop,'blocks':{k:v[1] for k,v in blocks.items()},'pairs':sum(v[2]['derivative_pairs'] for v in blocks.values())};L.lock(out/'control-complete.json',control_seal);emit('CONTROL_COMPLETE',{'step':final,'stop':control_stop,'new_pairs':control_seal['pairs']})
    for offset in range(START,END,BLOCK):
        if str(offset+BLOCK) not in blocks or blocks[str(offset+BLOCK)][1]['end']!=offset+BLOCK:break
        path,pr,pq=controls[offset];cq=blocks[str(offset+BLOCK)][2];comparator=control_prefix(cq,2);H.replay_checkpoint(s.c,d,path,pr);parent=R.fit_eval(d,s.c,pa,long=True);need(H.accuracy(base,parent)[1]==pq['final_counts'] and H.close(P.norm(ct-common.values().double()),pq['trajectory'][-1]['common_residual']),'SCREEN_PARENT_FIT_DRIFT');folder=out/'bakeoffs'/f'from-{offset}';W.mark(f'0143 paired bakeoff from {offset}')
        if not (folder/'receipt.json').exists():B.reserve(out,3*size+2_000_000_000)
        sr,sq=screen(d,s,pa,common,ct,targetop,tt,base,parent,pr,comparator,folder);info={'screen_receipt':sr,'screen':sq,'screen_plus_reference_pairs':sq['screen_pairs']+comparator['pairs'],'cost_matched_control':B.cost_comparator(blocks,offset,sq['screen_pairs']+comparator['pairs'])};windows[str(offset)]=info
        if sq['winner'] is not None:
            winner=sq['winner'];endpoints[f'winner-{offset+2}']=(folder/'student.pt',sr)
            if not a.no_extension:
                H.replay_checkpoint(s.c,d,folder/'student.pt',sr);need(H.close(P.norm(ct-common.values().double()),winner['end']) and H.accuracy(base,R.fit_eval(d,s.c,pa,long=True))[1]==winner['counts'],'WINNER_REPLAY_DRIFT');ep,er,eq=run(f'branch-{offset}',offset+2,BLOCK-2,sr['checkpoint_sha256'],0);need(H.close(eq['trajectory'][0]['common_residual'],winner['end']) and eq['trajectory'][0]['counts']==winner['counts'],'EXTENSION_START_DRIFT');endpoints[f'branch-{offset}-end-{er["end"]}']=(ep,er);info['extension']={'receipt':er,'residual':eq['trajectory'][-1]['common_residual'],'pairs':eq['derivative_pairs'],'stop':eq['stop'],'elapsed_seconds':eq['seconds'],'matched_step_control_residual':cq['trajectory'][-1]['common_residual'] if er['end']==offset+BLOCK else None,'total_pairs_including_screen_and_reference':sq['screen_pairs']+comparator['pairs']+eq['derivative_pairs'],'cost_matched_control':B.cost_comparator(blocks,offset,sq['screen_pairs']+comparator['pairs']+eq['derivative_pairs'])}
        emit('WINDOW',{'parent':offset,'winner':sq['winner']['arm'] if sq['winner'] else None,'screen_pairs':sq['screen_pairs'],'extension':info.get('extension')})
    lock={'identity':ident,'control':control_seal,'screens':{k:v['screen_receipt'] for k,v in windows.items()},'extensions':{k:v['extension']['receipt'] for k,v in windows.items() if 'extension' in v},'endpoints':{k:v[1] for k,v in endpoints.items()},'fresh_accessed_during_fit':False};L.lock(out/'fit-lock.json',lock)
    return controls,windows,endpoints,control_seal

def live(a,x):
    s=x.s;out=x.out;ident=L.digest(x.identity);need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',x.identity)
    if (out/'result.json').exists():q=B.verify_result(out,ident);emit('REUSED',{'status':q['status'],'report':str(out/'result.json')});return
    parent_path,rr,q=x.parent;size=parent_path.stat().st_size;B.reserve(out,5*size+2_000_000_000)
    W.mark('0143 loading frozen original');d,m=L.setup(s.b,s.c);pa=s.pa;pa.fit_rows=P.deck(d,d.train,s.c.A);pa.dev_rows=P.deck(d,d.dev,s.c.A);pa.fresh_rows=R.fresh();original=L.Snapshot(d.ps);h=s.c.A.state_hash(d.ps);need(h==L.read(s.old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT')
    try:
        M=P.Measure(d,m,pa.fit_rows);layout=C.case_layout(d,m,s.c.A);target=L.read(s.old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h and len(desired)==len(M.ref) and all(set(u)==set(v) and all(u[k].shape==v[k].shape and torch.allclose(u[k],v[k].cpu(),atol=2e-5,rtol=2e-5) for k in u) for u,v in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT')
        pad=d.tok.pad_token_id if d.tok.pad_token_id is not None else d.tok.eos_token_id;banks={'preservation':[v for v in m.blocks if v.kind=='pres'],'diagnostic':[L.DeckBlock([L.chat(d.tok,p) for p in W.PROBES[i:i+2]],'diagnostic',pad,d.device) for i in range(0,len(W.PROBES),2)]};del m
        refs={k:W.PolarReference(W.anchors(d,v)) for k,v in banks.items()};base=R.fit_eval(d,s.c,pa,long=True);common,ct,_=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{})
        need(not {v['prompt'] for v in fresh()}&({v['prompt'] for v in X.fresh()+B.fresh()+A.fresh()+H.fresh()+H.D.fresh()+O.fresh()+C.fresh()+R.fresh()+P.fresh()+L.fresh_cards()}|set(W.PROBES)|{v['r']['prompt'] for cohort in (d.train,d.dev,d.pres,d.dp) for v in cohort}),'FRESH_COLLISION')
        W.mark('0143 reconstructing frozen target plan');H.replay_checkpoint(s.c,d,s.old/'arms'/'0.01-precise'/'student.pt',s.parent['parent']);plan_source=R.fit_eval(d,s.c,pa,long=True);spec,manifest=H.target_plan(M,layout,desired,base,plan_source,pa.margin);need(manifest['coordinates']==s.parentfit['target_manifest']['coordinates'],'TARGET_PLAN_DRIFT');targetop,tt=H.targeted_operator(M,spec)
        H.replay_checkpoint(s.c,d,parent_path,rr);pfit=R.fit_eval(d,s.c,pa,long=True);need(H.accuracy(base,pfit)[1]==q['final_counts'] and H.close(P.norm(ct-common.values().double()),q['trajectory'][-1]['common_residual']) and H.close(pfit['historical']['preservation']['mean_kl'],q['final_guard']['kl']),'PARENT_REPLAY_DRIFT')
        def run(arm,offset,length,previous,stale):
            folder=B.block_folder(out,arm,offset+length)
            if not (folder/'receipt.json').exists():need(not (out/'fit-lock.json').exists(),'SEALED_BLOCK_MISSING');B.reserve(out,4*size+2_000_000_000)
            br,bq=A.run_block(d,s,pa,M,layout,desired,base,plan_source,common,ct,targetop,tt,spec,banks,refs,arm,offset,previous,stale,length=length);return folder/'student.pt',br,bq
        controls,windows,endpoints,control_seal=campaign(a,x,d,pa,common,ct,targetop,tt,base,run)
        final=control_seal['final_step'];control_stop=control_seal['stop'];evaluation=evaluate(d,s,original,h,endpoints)
        for key,info in windows.items():
            if 'extension' in info:
                er=info['extension']['receipt'];end=er['end'];branch=f'branch-{key}-end-{end}';control=f'control-{end}'
                if control in evaluation:
                    info['independent_matched_end']={'branch':branch,'control':control,'difference':{kind:{metric:evaluation[branch][kind][metric]-evaluation[control][kind][metric] for metric in ('mean_reference_kl','margin_rms_from_reference','choice_correct','free_correct')} for kind in ('math','preserve')}}
    finally:
        original.restore();need(s.c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE_FAILED')
    report={'identity':ident,'status':'COUPLED_CONTINUATION_COMPLETE' if final==END else 'CONTROL_STOPPED_EARLY','final_step':final,'control_stop':control_stop,'control_pairs':control_seal['pairs'],'control':{str(k):{'receipt':v[1],'residual':v[2]['trajectory'][-1]['common_residual'],'accuracy':v[2]['final_accuracy'],'kl':v[2]['final_guard']['kl'],'targeted_residual':v[2]['trajectory'][-1]['targeted_residual'],'phase':phase_description(v[2].get('phase'))} for k,v in controls.items()},'windows':windows,'independent':evaluation,'reference_restored':True,'production_modified':False,'confirmation_accessed':False,'certification':False,'interpretation':'Local pair lookahead vs natural control. Per-arm derivative budgets matched for nominees; movement is measured, not matched. Selection and extension costs include all screened arms plus the control comparison. Independent KL and margin RMS compare frozen-reference behavior on a new finite deck, not the full optimization objective.'};report['assets']={p.relative_to(out).as_posix():L.sha(p) for p in out.rglob('*') if p.is_file() and p.name!='result.json' and not p.name.endswith('.tmp')};L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'final_step':final,'control_residual':report['control'][str(final)]['residual'],'windows':len(windows),'winning_windows':sum(v['screen']['winner'] is not None for v in windows.values()),'report':str(out/'result.json')})

def selftest():
    need(len({r['id'] for r in fresh()})==24,'DECK_FIXTURE');need(max(v[0] for v in ARMS.values())==.001 and len(ARMS)==3,'DESIGN_FIXTURE');need(PAIR_COST==10,'BUDGET_FIXTURE');emit('SELFTEST',{'design':True,'fresh_unique':True,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cpu','cuda'),default='cuda');p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--no-extension',action='store_true',help='do not extend local winners; must be fixed at first run');a=p.parse_args()
    if a.command=='selftest':selftest();return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED')
    with W.Progress():
        x=context(a);emit('AUDIT',{'ready':True,'start':START,'through':END,'parent_residual':x.parent[2]['trajectory'][-1]['common_residual'],'windows':list(range(START,END,BLOCK)),'arms':{k:list(v) for k,v in ARMS.items()},'control_pair_budget':500,'screen_pair_budget':300,'extension_pair_budget':0 if a.no_extension else 400,'output':str(x.out),'cuda_available':torch.cuda.is_available(),'production_modified':False,'max_new_checkpoints':20 if a.no_extension else 30,'checkpoint_bytes':x.parent[0].stat().st_size})
        if a.command=='run':
            need(torch.cuda.is_available(),'CUDA_REQUIRED');free,_=torch.cuda.mem_get_info();need(free>=int(3.5*1024**3),'GPU_BUSY_OR_INSUFFICIENT_FREE_VRAM');live(a,x)

if __name__=='__main__':main()
