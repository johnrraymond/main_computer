"""0141: fixed-budget, two-move counterfactuals against sealed 0140 control.
Read-only inherited inputs; no promotion, no production writes, no 0140 writes.
"""
from __future__ import annotations
import argparse, math, shutil, time
from pathlib import Path
from types import SimpleNamespace
import torch
import numpy as np
from tools import nanojev_gamer_v1_continuation_bakeoff_0140 as B
A,H,W,L,R,P,C,O=B.A,B.H,B.W,B.L,B.R,B.P,B.C,B.O
need=L.need
TAG='G12_0141_WOBBLE_CAUSALITY'
ARMS=('natural','suppressed','amplified','reversed','equal')
PARENTS=(100,112,118); RADIUS=.0005; RESEARCH_CAP=.00075; MATCH=.01
# Fixed, outcome-independent design. Magnitude scheduling, not direction reversal.
def schedule(a,b,arm):
    need(arm in ARMS and min(a,b)>0 and math.isfinite(a+b),'SCHEDULE_INPUT')
    total=a+b; signed=(a-b)/total
    k={'natural':signed,'suppressed':signed*.5,'amplified':math.copysign((1+abs(signed))*.5,signed),'reversed':-signed,'equal':0.}[arm]
    return (total*(1+k)/2,total*(1-k)/2)

def amp(a,b):return abs(a-b)/(a+b) if a+b>0 else None

def emit(k,x):print(TAG+'_'+k+' '+L.json.dumps(x,sort_keys=True,allow_nan=False),flush=True)

def fresh():
    rows=[]
    for i in range(6):
        x=718327+1823*i;y=389+31*i;z=107+17*i
        for kind,q,a,b in [('math',f'Find the signed integer difference {x} - {x+y}.',-y,y),('math',f'Subtract {y} from negative {z}.',-z-y,y-z),('preserve',f'Which integer is farther to the left on the number line, {-x} or {-y}?',-x,-y),('preserve',f'Container {y} holds a marble and container {z} holds a feather. Which container holds the feather?',z,y)]:
            rows.append({'id':L.digest(q)[:24],'kind':kind,'prompt':q,'answer':str(a),'wrong':str(b)})
    return rows

def context(a):
    root=Path(a.root).resolve();s=B.context(SimpleNamespace(root=str(root),output=None,device=a.device));source=s.out139;ident=L.digest(s.id139)
    need((source/'identity.json').is_file() and L.read(source/'identity.json')==s.id139,'0140_IDENTITY_DRIFT')
    prev=s.blocks[100][1]['checkpoint_sha256'];blocks={100:s.blocks[100]};rows={};points={};coordinates={}
    for end in (110,120):
        folder=B.block_folder(source,'control',end);need((folder/'receipt.json').is_file(),f'WAIT_FOR_SEALED_0140_CONTROL_{end}')
        rr,q=H.verify_block(folder,ident,prev,end-10,end);need(rr['end']==end and q['stop']=='STEP_LIMIT' and len(q['history'])==10 and all(h['accepted'] for h in q['history']),'0140_CONTROL_NOT_COMPLETE')
        need(H.close(q['trajectory'][0]['common_residual'],blocks[end-10][2]['trajectory'][-1]['common_residual']) and q['trajectory'][0]['counts']==blocks[end-10][2]['final_counts'],'0140_CONTROL_CHAIN_DRIFT')
        blocks[end]=(folder,rr,q);prev=rr['checkpoint_sha256']
        for step in range(end-10,end+1):
            name=f'replay-{step:04d}.npz';path=folder/name;need(name in q['diagnostic_assets'] and L.sha(path)==q['diagnostic_assets'][name],'SEALED_COORDINATE_DRIFT:'+str(step))
            with np.load(path,allow_pickle=False) as f:coordinates[step]=(f['functional'].copy(),f['targeted'].copy())
        rows.update({r['step']:r for r in W.fit_rows(q)});points.update({end-10+i:p for i,p in enumerate(q['trajectory'])})
    parents=tuple(a.parents);need(len(set(parents))==len(parents) and all(p in (100,110,112,118) for p in parents),'PARENT_SELECTION')
    out=Path(a.output).resolve() if a.output else root/'g1-g2-wobble-causality-0141';need(out.parent==root and out.name.startswith('g1-g2-wobble-causality-0141') and out!=source,'OUTPUT_SCOPE')
    schedules={str(p):{arm:list(schedule(rows[p+1]['weight_l2'],rows[p+2]['weight_l2'],arm)) for arm in ARMS} for p in parents}
    need(all(max(v)<=RESEARCH_CAP for arms in schedules.values() for v in arms.values()),'RESEARCH_CAP_EXCEEDED')
    identity={'source':L.sha(__file__),'0140_identity':ident,'0140_source':L.sha(B.__file__),'control_receipts':{str(k):v[1] for k,v in blocks.items()},'parents':list(parents),'schedules':schedules,'arms':list(ARMS),'solver_radius':RADIUS,'research_cap':RESEARCH_CAP,'movement_tolerance':MATCH,'fresh_digest':L.digest(fresh()),'retained_endpoints':bool(a.retain_endpoints),'research_only':True,'production_modified':False,'confirmation_unused':True}
    return SimpleNamespace(s=s,source=source,blocks=blocks,rows=rows,points=points,coordinates=coordinates,out=out,identity=identity,parents=parents,schedules=schedules)

def relmatch(x,y,tol=MATCH):return abs(x-y)<=tol*max(abs(y),1e-30)

def replay_match(rec,row,point):
    return (rec['guard_pass'] and rec['pairs']==5 and relmatch(rec['actual_l2'],row['weight_l2'],.001) and H.close(rec['common_after'],point['common_residual']) and H.close(rec['targeted_after'],point['targeted_residual']) and H.close(rec['kl'],point['kl']) and rec['counts']==point['counts'])

def coordinates_match(common,ct,targetop,tt,expected):
    values=((common.values().double()-ct).cpu().numpy(),(targetop.values().double()-tt).cpu().numpy())
    return all(a.shape==b.shape and np.allclose(a,b,rtol=2e-5,atol=2e-6) for a,b in zip(values,expected))

def one(d,s,pa,common,ct,targetop,tt,base,prior,goal,natural=None):
    """Recompute the inherited inverse at the current state; change only scalar
    step length. Historical alpha is replayed exactly for the natural arm.
    No search by residual, no fallback to a different movement budget."""
    start=time.monotonic();before=common.values().double();r=ct-before;rn=P.norm(r);t0=P.norm(tt-targetop.values().double());calls=dict(common.calls)
    need(rn>1e-7,'ZERO_FUNCTIONAL_RESIDUAL');mask=O.Masked(common,1.,H.SEED,float('inf'));g,sc,pred,solver=O.propose(mask,r,RADIUS,pa.krylov,[],True)
    dc={k:common.calls[k]-calls[k] for k in ('jvp','vjp')};pairs=max(dc.values());rec={'requested_l2':goal,'pairs':pairs,'derivatives':dc,'solver':solver,'common_before':rn,'targeted_before':t0,'guard_pass':False,'movement_matched':False}
    if g is None or sc<=0 or L.vnorm(g)<=0:
        rec.update(status='NO_DIRECTION',seconds=time.monotonic()-start);return rec,prior,None
    snap=L.Snapshot(d.ps);committed=False
    try:
        raw=L.vnorm(g);scale=sc*natural['alpha'] if natural is not None else goal/raw
        attempts=[];mv=None
        # One derivative solve, up to three norm-only adjustments to account
        # for parameter rounding. No fit observations enter this adjustment.
        for _ in range(1 if natural is not None else 3):
            if not math.isfinite(scale) or scale<=0 or scale*raw>RESEARCH_CAP*1.01:break
            snap.move(g,scale);mv=snap.diff();actual=mv['l2'];attempts.append({'scale':scale,'actual_l2':actual})
            if relmatch(actual,goal):break
            if actual<=0:break
            scale*=goal/actual
        rec['norm_attempts']=attempts
        if mv is not None:rec['last_attempt_l2']=mv['l2']
        if mv is None or not relmatch(mv['l2'],goal) or mv['l2']>RESEARCH_CAP*1.01:
            rec.update(status='MOVEMENT_BUDGET_UNREACHABLE',seconds=time.monotonic()-start);return rec,prior,None
        now=common.values().double();after=R.fit_eval(d,s.c,pa,long=True);ok,guard=H.gate(base,prior,after,pa.max_kl);loss=A.loss_sets(prior,after);acc,counts=H.accuracy(base,after);delta=(now-before).detach().cpu();predicted=pred*(scale/sc)
        rec.update(actual_l2=mv['l2'],changed=mv['changed'],eligible=mv['eligible'],movement_matched=True,common_after=P.norm(ct-now),targeted_after=P.norm(tt-targetop.values().double()),functional_delta_l2=P.norm(delta),predicted_common_after=P.norm(r-predicted),prediction_error=P.norm(now-before-predicted),guard=guard,kl=guard['kl'],all_prior_losses=loss,accuracy=acc,counts=counts,guard_pass=bool(ok and not any(loss.values())),seconds=time.monotonic()-start)
        rec['status']='MEASURED' if rec['guard_pass'] else 'FIT_GUARD_REJECTED';committed=rec['guard_pass']
        return rec,after if committed else prior,delta if committed else None
    finally:
        if not committed:snap.restore()
        del g,snap;P.cleanup(pa.device)

def pair_summary(steps,start,end,net):
    a,b=(x['actual_l2'] for x in steps);total=a+b;gain=1-end/start
    return {'path_l2':total,'net_l2':net,'weight_cosine':max(-1.,min(1.,(net*net-a*a-b*b)/(2*a*b))), 'absolute_amplitude':abs(a-b),'normalized_amplitude':amp(a,b),'signed_amplitude':(a-b)/total,'functional_gain':gain,'gain_per_pair':gain/sum(x['pairs'] for x in steps),'gain_per_weight_path':gain/total,'gain_per_solver_second':gain/max(sum(x['seconds'] for x in steps),1e-30),'first_gain_per_weight':(1-steps[0]['common_after']/start)/a,'second_gain_per_weight':(1-end/steps[0]['common_after'])/b,'second_absolute_gain':steps[0]['common_after']-end,'targeted_change':steps[-1]['targeted_after']-steps[0]['targeted_before'],'final_accuracy':steps[-1]['accuracy'],'final_kl':steps[-1]['kl']}

def compare(records):
    natural=records['natural'];out={}
    for arm,r in records.items():
        valid=natural['qualified'] and r['qualified']
        if valid:
            n,m=natural['summary'],r['summary'];valid=relmatch(m['path_l2'],n['path_l2']) and r['derivatives']==natural['derivatives']
        out[arm]={'matched':bool(valid),'gain_difference_vs_natural':m['functional_gain']-n['functional_gain'] if valid else None,'gain_per_pair_difference':m['gain_per_pair']-n['gain_per_pair'] if valid else None,'amplitude_difference':m['normalized_amplitude']-n['normalized_amplitude'] if valid else None,'signed_amplitude_difference':m['signed_amplitude']-n['signed_amplitude'] if valid else None,'targeted_change_difference':m['targeted_change']-n['targeted_change'] if valid else None,'second_gain_per_weight_difference':m['second_gain_per_weight']-n['second_gain_per_weight'] if valid else None,'functional_increment_cosine_difference':m['functional_increment_cosine']-n['functional_increment_cosine'] if valid and m['functional_increment_cosine'] is not None and n['functional_increment_cosine'] is not None else None,'independent':({k:{'gained':sorted(set(v)-set(natural['independent_sets'][k])),'lost':sorted(set(natural['independent_sets'][k])-set(v))} for k,v in r['independent_sets'].items()} if valid else None)}
    return out

def asset_report(folder,identity,parent,parent_fresh_sha):
    rr=L.read(folder/'receipt.json');q=L.read(folder/'report.json');need(rr['identity']==identity and rr['parent_state_sha256']==parent and rr['parent_fresh_sha256']==parent_fresh_sha and rr['report_sha256']==L.sha(folder/'report.json') and rr['fit_sha256']==L.sha(folder/'fit-before-independent.json'),'ARM_RECEIPT_DRIFT')
    if rr.get('endpoint_sha256'):need(L.sha(folder/'student.pt')==rr['endpoint_sha256'],'ARM_ENDPOINT_DRIFT')
    return q

def live(a,x):
    s=x.s;out=x.out;ident=L.digest(x.identity);need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',x.identity)
    if (out/'result.json').exists():
        q=L.read(out/'result.json');need(q['identity']==ident and all(L.sha(out/k)==v for k,v in q['assets'].items()),'RESULT_DRIFT');emit('REUSED',{'report':str(out/'result.json'),'status':q['status']});return
    size=x.blocks[100][0].joinpath('student.pt').stat().st_size;need(shutil.disk_usage(out).free>size*(4+(len(x.parents)*len(ARMS) if a.retain_endpoints else 0))+2_000_000_000,'DISK_RESERVE')
    W.mark('0141 loading frozen original');d,m=L.setup(s.b,s.c);pa=s.pa;pa.fit_rows=P.deck(d,d.train,s.c.A);pa.dev_rows=P.deck(d,d.dev,s.c.A);pa.fresh_rows=R.fresh();original=L.Snapshot(d.ps);h=s.c.A.state_hash(d.ps);need(h==L.read(s.old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT')
    report={};parents={}
    try:
        M=P.Measure(d,m,pa.fit_rows);layout=C.case_layout(d,m,s.c.A);target=L.read(s.old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h and len(desired)==len(M.ref) and all(set(u)==set(v) and all(u[k].shape==v[k].shape and torch.allclose(u[k],v[k].cpu(),atol=2e-5,rtol=2e-5) for k in u) for u,v in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT');del m
        W.mark('0141 original fit baseline');base=R.fit_eval(d,s.c,pa,long=True);common,ct,_=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{})
        need(not {v['prompt'] for v in fresh()}&({v['prompt'] for v in B.fresh()+A.fresh()+H.fresh()+H.D.fresh()+O.fresh()+C.fresh()+R.fresh()+P.fresh()+L.fresh_cards()}|set(W.PROBES)|{v['r']['prompt'] for cohort in (d.train,d.dev,d.pres,d.dp) for v in cohort}),'FRESH_COLLISION')
        W.mark('0141 reconstructing frozen target plan');H.replay_checkpoint(s.c,d,s.old/'arms'/'0.01-precise'/'student.pt',s.parent['parent']);source=R.fit_eval(d,s.c,pa,long=True);spec,manifest=H.target_plan(M,layout,desired,base,source,pa.margin);need(manifest['coordinates']==s.parentfit['target_manifest']['coordinates'],'TARGET_PLAN_DRIFT');targetop,tt=H.targeted_operator(M,spec)
        for p in x.parents:
            if p in x.blocks:folder,rr,_=x.blocks[p];parents[p]=(folder/'student.pt',rr)
        # Rebuild intermediate parents from the sealed 110 checkpoint using
        # the exact historical first-feasible alpha, verifying every step.
        wanted=sorted(set(x.parents)-set(parents));missing=[]
        for p in wanted:
            folder=out/'parents'/str(p);rp=folder/'receipt.json'
            if rp.exists():
                rr=L.read(rp);need(rr['identity']==ident and rr['step']==p and rr['source']==x.blocks[110][1]['checkpoint_sha256'] and rr['fit_sha256']==L.sha(folder/'replay.json') and rr['checkpoint_sha256']==L.sha(folder/'student.pt'),'REPLAY_PARENT_DRIFT');parents[p]=(folder/'student.pt',rr)
            else:missing.append(p)
        if missing:
            folder,rr,_=x.blocks[110];H.replay_checkpoint(s.c,d,folder/'student.pt',rr);prior=R.fit_eval(d,s.c,pa,long=True);need(H.accuracy(base,prior)[1]==x.points[110]['counts'] and H.close(P.norm(ct-common.values().double()),x.points[110]['common_residual']),'REPLAY_START_DRIFT');replay=[]
            for step in range(111,max(missing)+1):
                W.mark(f'0141 exact replay {step}');r=x.rows[step];q,prior,_=one(d,s,pa,common,ct,targetop,tt,base,prior,r['weight_l2'],r);need(replay_match(q,r,x.points[step]) and coordinates_match(common,ct,targetop,tt,x.coordinates[step]),f'HISTORICAL_REPLAY_MISMATCH_{step}');replay.append(q);emit('REPLAY',{'step':step,'verified':True,'common_residual':q['common_after'],'actual_l2':q['actual_l2']})
                if step in wanted:
                    f=out/'parents'/str(step)
                    if step in parents:need(s.c.A.state_hash(d.ps)==parents[step][1]['state_sha256'],'REPLAY_EXISTING_PARENT_DRIFT');continue
                    f.mkdir(parents=True,exist_ok=True);L.atomic(f/'replay.json',replay);rec={'identity':ident,'step':step,'source':rr['checkpoint_sha256'],'fit_sha256':L.sha(f/'replay.json'),'state_sha256':s.c.A.state_hash(d.ps),'checkpoint_sha256':R.save_checkpoint(f/'student.pt',d.ps)};L.lock(f/'receipt.json',rec);parents[step]=(f/'student.pt',rec)
        for p in x.parents:
            path,pr=parents[p];W.mark(f'0141 parent {p}');H.replay_checkpoint(s.c,d,path,pr);parentfit=R.fit_eval(d,s.c,pa,long=True);initial=P.norm(ct-common.values().double());need(H.close(initial,x.points[p]['common_residual']) and H.accuracy(base,parentfit)[1]==x.points[p]['counts'] and coordinates_match(common,ct,targetop,tt,x.coordinates[p]),'PARENT_FUNCTION_DRIFT');parent_snap=L.Snapshot(d.ps)
            # Fixed deck is scored independently; never used to select or adjust arms.
            parent_fresh,ref=L.fresh_eval(d,s.c.R,fresh());parent_sets={k:sorted(v) for k,v in A.score_channels(parent_fresh).items()};parent_deck_path=out/'parents'/str(p)/'independent.json';L.lock(parent_deck_path,parent_fresh);parent_fresh_sha=L.sha(parent_deck_path);records={}
            for arm in ARMS:
                folder=out/'arms'/str(p)/arm;folder.mkdir(parents=True,exist_ok=True)
                if (folder/'receipt.json').exists():records[arm]=asset_report(folder,ident,pr['state_sha256'],parent_fresh_sha);emit('ARM_REUSED',{'parent':p,'arm':arm});continue
                parent_snap.restore();need(s.c.A.state_hash(d.ps)==pr['state_sha256'],'ARM_PARENT_DRIFT');prior=parentfit;steps=[];deltas=[];goals=x.schedules[str(p)][arm];started=time.monotonic()
                for i,goal in enumerate(goals):
                    W.mark(f'0141 {p} {arm} move {i+1}');row=x.rows[p+i+1] if arm=='natural' else None;q,prior,delta=one(d,s,pa,common,ct,targetop,tt,base,prior,goal,row);steps.append(q);emit('MOVE',{'parent':p,'arm':arm,'move':i+1,**q})
                    if not q['guard_pass']:break
                    deltas.append(delta)
                    if row is not None:
                        q['sealed_coordinates_match']=coordinates_match(common,ct,targetop,tt,x.coordinates[p+i+1]);q['natural_replay_match']=replay_match(q,row,x.points[p+i+1]) and q['sealed_coordinates_match']
                        if not q['natural_replay_match']:q['status']='NATURAL_REPLAY_MISMATCH';emit('NATURAL_REPLAY_MISMATCH',{'parent':p,'move':i+1});break
                complete=len(steps)==2 and len(deltas)==2 and all(q['status']=='MEASURED' for q in steps);derivatives={k:sum(q['derivatives'][k] for q in steps) for k in ('jvp','vjp')};summary=None;qualified=False
                if complete:
                    summary=pair_summary(steps,initial,steps[-1]['common_after'],parent_snap.diff()['l2']);summary['functional_increment_cosine']=W.cosine(deltas[0].numpy(),deltas[1].numpy());summary['functional_pair_net_over_path']=P.norm(deltas[0]+deltas[1])/max(P.norm(deltas[0])+P.norm(deltas[1]),1e-30);qualified=bool(all(q['pairs']==5 for q in steps) and relmatch(summary['path_l2'],sum(goals)) and abs(summary['signed_amplitude']-(goals[0]-goals[1])/sum(goals))<=.02)
                rec={'parent':p,'arm':arm,'planned_l2':goals,'steps':steps,'qualified':qualified,'summary':summary,'derivatives':derivatives,'seconds_before_independent':time.monotonic()-started,'endpoint_state_sha256':s.c.A.state_hash(d.ps) if complete else None,'parent_state_sha256':pr['state_sha256'],'known_historical_endpoint_state_sha256':x.blocks[p+2][1]['state_sha256'] if arm=='natural' and p+2 in x.blocks else None,'status':'QUALIFIED' if qualified else 'NOT_QUALIFIED'}
                L.atomic(folder/'fit-before-independent.json',rec);fit_sha=L.sha(folder/'fit-before-independent.json');ep=None
                if qualified:
                    if a.retain_endpoints:ep=R.save_checkpoint(folder/'student.pt',d.ps)
                    W.mark(f'0141 {p} {arm} independent evaluation');ind,_=L.fresh_eval(d,s.c.R,fresh(),ref);rec['independent_sets']={k:sorted(v) for k,v in A.score_channels(ind).items()};rec['independent_rows']=ind;rec['independent_vs_parent']={k:{'gained':sorted(set(v)-set(parent_sets[k])),'lost':sorted(set(parent_sets[k])-set(v))} for k,v in rec['independent_sets'].items()}
                L.atomic(folder/'report.json',rec);L.lock(folder/'receipt.json',{'identity':ident,'parent_state_sha256':pr['state_sha256'],'fit_sha256':fit_sha,'parent_fresh_sha256':parent_fresh_sha,'report_sha256':L.sha(folder/'report.json'),'endpoint_sha256':ep});records[arm]=rec;emit('ARM',{'parent':p,'arm':arm,'qualified':qualified,'summary':summary})
                del deltas;P.cleanup(pa.device)
            report[str(p)]={'parent_receipt':pr,'parent_independent_sets':parent_sets,'arms':records,'contrasts':compare(records)};emit('CONTRAST',{'parent':p,'contrasts':report[str(p)]['contrasts']});del parent_snap,ref
    finally:
        original.restore();need(s.c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE_FAILED')
    contrasts={arm:[{'parent':int(p),**v['contrasts'][arm]} for p,v in report.items()] for arm in ARMS if arm!='natural'}
    complete=all(v['contrasts'][arm]['matched'] for v in report.values() for arm in ARMS)
    result={'identity':ident,'status':'MATCHED_COUNTERFACTUALS_COMPLETE' if complete else 'PARTIAL_OR_UNQUALIFIED_COUNTERFACTUALS','parents':report,'contrasts':contrasts,'reference_restored':True,'production_modified':False,'confirmation_accessed':False,'certification':False,'interpretation':'Local matched path-length and derivative-count intervention on two-move magnitude schedule; not proof of global causality or of simultaneity. Parent checkpoints chosen from observed history, not independent random samples. Failed guards or unmatched movement are inconclusive. Fresh outcomes are descriptive and never enter arm selection.','assets':{p.relative_to(out).as_posix():L.sha(p) for p in out.rglob('*') if p.is_file() and p.name!='result.json' and p.suffix not in ('.tmp',)}};L.atomic(out/'result.json',result);emit('RESULT',{'status':result['status'],'report':str(out/'result.json'),'contrasts':contrasts})

def selftest():
    for a,b in ((.0005,.000026),(.000115,.000027),(.00002,.00009)):
        for arm in ARMS:
            u,v=schedule(a,b,arm);need(math.isclose(u+v,a+b,rel_tol=1e-12) and min(u,v)>0,'TEST_PATH');k=amp(u,v)
            if arm=='amplified':need(k>amp(a,b),'TEST_AMPLIFIED')
            if arm=='suppressed':need(math.isclose(k,amp(a,b)/2),'TEST_SUPPRESSED')
            if arm=='reversed':need(math.isclose(u,b) and math.isclose(v,a),'TEST_REVERSED')
            if arm=='equal':need(u==v,'TEST_EQUAL')
    need(len({q['id'] for q in fresh()})==24,'TEST_DECK');emit('SELFTEST',{'schedules':True,'path_matching':True,'fresh_unique':True,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cpu','cuda'),default='cuda');p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--parents',nargs='+',type=int,default=list(PARENTS));p.add_argument('--retain-endpoints',action='store_true');a=p.parse_args()
    if a.command=='selftest':selftest();return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED')
    with W.Progress():
        x=context(a);emit('AUDIT',{'ready':True,'parents':list(x.parents),'schedules':x.schedules,'arms':list(ARMS),'max_solver_pairs_per_arm':10,'replay_steps_upper_bound':max(0,max(x.parents)-110),'output':str(x.out),'production_modified':False,'retain_endpoints':a.retain_endpoints,'cuda_available':torch.cuda.is_available()})
        if a.command=='run':
            need(torch.cuda.is_available(),'CUDA_REQUIRED');free,total=torch.cuda.mem_get_info();need(free>=int(3.5*1024**3),f'GPU_BUSY_OR_INSUFFICIENT_FREE_VRAM: {free} bytes free; do not interrupt 0140; use an idle compatible GPU');live(a,x)

if __name__=='__main__':main()
