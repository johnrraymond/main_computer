"""0139: guarded signed-axis intervention, then unchanged aggregate continuation.
Research only. Independent diagnostic axes never enter the intervention objective.
"""
from __future__ import annotations
import argparse, math, shutil, tempfile, time
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import torch
from tools import nanojev_gamer_v1_wobble_verification_0138 as W
from tools import nanojev_gamer_v1_extended_aggregate_convergence_0137 as H
L,R,P,C,O=H.L,H.R,H.P,H.C,H.O
need=L.need
TAG='G12_0139_POLAR'; RADII=(.0005,.002,.005); ALPHAS=(.25,.5,1.); BLOCK=10; END=120
MIN_AXIS_GAIN=.001; FUNCTION_DRIFT=.01; KL_FACTOR=1.05; K=4

def emit(k,x):print(TAG+'_'+k+' '+L.json.dumps(x,sort_keys=True,allow_nan=False),flush=True)

def fresh():
    rows=[]
    for i,(n,o) in enumerate(zip(('Mina','Tobin','Edda','Rian','Sela','Niall','Vera','Oren'),('buckle','pencil','token','ribbon','bead','plate','card','coin'))):
        x=319841+727*i;y=191+17*i;z=43+11*i
        for kind,q,a,b in [('math',f'Subtract {x+y} from {x}. State the signed result.',-y,y),('math',f'Compute (-{y}) + (-{z}).',-y-z,y+z),('preserve',f'Which number is closer to zero, {-x} or {-y}?',-y,-x),('preserve',f'{n} put a {o} in a blue chest rather than a green crate. Which container holds the {o}, chest or crate?','chest','crate')]:
            rows.append({'id':L.digest(q)[:24],'kind':kind,'prompt':q,'answer':str(a),'wrong':str(b)})
    return rows

class AxisJoint:
    """Stream the exact signed fixed axes of 0138 and the functional coordinates.
    The centered-axis sum is linear across excitation blocks. Adjoint expands
    the shared axis cotangent into each block; no full Jacobian or retained graph.
    """
    def __init__(self,d,common,blocks,ref,common_scale,axis_scale):
        self.device=d.device; self.common_scale=common_scale; self.axis_scale=axis_scale
        self.nc=common.values().numel(); self.np=sum(x.size for x in ref.axes); self.nb=len(blocks)
        self.target_axis=torch.cat([torch.as_tensor(x/max(W.norm(x),W.EPS),device=d.device,dtype=torch.float32).flatten() for x in ref.axes])/math.sqrt(len(ref.axes))
        fs=list(common.blocks);off=0
        for b in blocks:
            n=len(b.length)*4; coeff=[]
            for u,axis in zip(ref.coeffs,ref.axes):
                v=(u-u.mean(axis=0,keepdims=True))[off:off+n].T/max(W.norm(axis),W.EPS)/math.sqrt(len(ref.axes))
                coeff.append(torch.as_tensor(v,device=d.device,dtype=torch.float32))
            def f(call,b=b,coeff=tuple(coeff)):
                out=call(input_ids=b.x,attention_mask=b.mask,output_hidden_states=True,use_cache=False,return_dict=True)
                idx=(b.length[:,None]-1)*torch.arange(4,device=b.x.device)[None,:]//3;row=torch.arange(len(b.length),device=b.x.device)[:,None]
                need(len(out.hidden_states)==len(coeff),'AXIS_LAYER_DRIFT')
                return torch.cat([(u@h[row,idx].float().reshape(-1,h.shape[-1])).flatten() for u,h in zip(coeff,out.hidden_states)])
            fs.append(f);off+=n
        need(off==ref.x.shape[1] and self.nb>0 and self.np>0,'AXIS_LAYOUT')
        self.raw=L.Operator(d.model,fs);self.calls=self.raw.calls
    def pack(self,x):
        need(x.numel()==self.nc+self.nb*self.np,'AXIS_PACK_SHAPE')
        return torch.cat((x[:self.nc]*self.common_scale,x[self.nc:].reshape(self.nb,self.np).sum(0)*self.axis_scale))
    def values(self):return self.pack(self.raw.values())
    def j(self,v):return self.pack(self.raw.j(v))
    def jt(self,u):
        need(u.numel()==self.nc+self.np,'AXIS_ADJOINT_SHAPE')
        return self.raw.jt(torch.cat((u[:self.nc]*self.common_scale,(u[self.nc:]*self.axis_scale).repeat(self.nb))))
    def target(self,parent_common):return torch.cat((parent_common*self.common_scale,self.target_axis*self.axis_scale)).double()

def intervention_geometry_ok(rec):
    return (rec['axis_gain']>=MIN_AXIS_GAIN and rec['functional_vector_drift']<=FUNCTION_DRIFT*rec['functional_residual_before'] and rec['functional_residual_after']<=rec['functional_residual_before']*(1+FUNCTION_DRIFT) and rec['actual_l2']<=rec['radius']*rec['alpha']*1.01 and rec['anchor_after']<=rec['anchor_before']*1.001)

def intervention_fit_ok(ok,guard,loss,parent_kl):
    return bool(ok and not any(loss.values()) and guard['kl']<=parent_kl*KL_FACTOR+1e-7)

def loss_sets(parent,after):
    return {k:sorted(v-R.sets(after)[k]) for k,v in R.sets(parent).items()}

def alignment(d,s,pa,common,ct,banks,refs,base,parent,out):
    """One bounded intervention, selected on fit-only signed axes and guards."""
    parent_common=common.values().detach().clone();rn=P.norm(ct-parent_common.double());need(rn>0,'ZERO_PARENT_RESIDUAL')
    p0,_=refs['preservation'].measure(W.anchors(d,banks['preservation']));axis0=p0['axis_relative_rms'];need(axis0>0,'ZERO_PARENT_AXIS_DRIFT')
    op=AxisJoint(d,common,banks['preservation'],refs['preservation'],1/rn,1/axis0);target=op.target(parent_common);before=op.values().double();res=target-before
    need(abs(float(res[:op.nc].norm()))<1e-6 and math.isclose(float(res[op.nc:].norm()),1.,rel_tol=3e-4,abs_tol=3e-4),'AXIS_MEASURE_MISMATCH')
    snap=L.Snapshot(d.ps);parent_state=s.c.A.state_hash(d.ps);trials=[];solves=[];selected=None;start=time.monotonic();pairs=0
    try:
        for radius in RADII:
            W.mark(f'alignment: inverse proposal radius {radius:g}');calls=dict(op.calls);mask=O.Masked(op,1.,1392026,float('inf'))
            g,scale,pred,receipt=O.propose(mask,res,radius,K,[],True);used=max(op.calls['jvp']-calls['jvp'],op.calls['vjp']-calls['vjp']);pairs+=used
            solves.append({'radius':radius,'pairs':used,'solver':receipt});need(pairs<=len(RADII)*(K+1),'ALIGNMENT_PAIR_BUDGET')
            if g is None or scale<=0:
                del g;P.cleanup(pa.device);continue
            for alpha in ALPHAS:
                W.mark(f'alignment: trial radius {radius:g} alpha {alpha:g}');snap.move(g,scale*alpha);value=common.values().double();drift=P.norm(value-parent_common.double());rnow=P.norm(ct-value);p,_=refs['preservation'].measure(W.anchors(d,banks['preservation']));gain=1-p['axis_relative_rms']/axis0;mv=snap.diff();actual=op.values().double();rec={'radius':radius,'alpha':alpha,'actual_l2':mv['l2'],'changed':mv['changed'],'eligible':mv['eligible'],'axis_before':axis0,'axis_after':p['axis_relative_rms'],'axis_gain':gain,'anchor_before':p0['anchor_relative_rms'],'anchor_after':p['anchor_relative_rms'],'functional_residual_before':rn,'functional_residual_after':rnow,'functional_vector_drift':drift,'predicted_joint_ratio':float((res-alpha*pred).norm()/res.norm()),'actual_joint_ratio':float((target-actual).norm()/res.norm()),'accepted':False}
                if intervention_geometry_ok(rec):
                    score=R.fit_eval(d,s.c,pa,long=True);ok,guard=H.gate(base,parent,score,pa.max_kl);loss=loss_sets(parent,score);rec['guard']=guard;rec['all_parent_fit_losses']=loss
                    rec['accepted']=intervention_fit_ok(ok,guard,loss,parent['historical']['preservation']['mean_kl'])
                trials.append(rec);emit('ALIGNMENT_TRIAL',rec)
                if rec['accepted']:selected=rec;break
            del g;P.cleanup(pa.device)
            if selected:break
            snap.restore()
        if selected is None:snap.restore()
        report={'status':'ALIGNMENT_ACCEPTED' if selected else 'NO_QUALIFIED_ALIGNMENT','selected':selected,'trials':trials,'solves':solves,'derivative_pairs':pairs,'seconds':time.monotonic()-start,'parent_state_sha256':parent_state,'state_sha256':s.c.A.state_hash(d.ps),'diagnostic_used_for_selection':False}
        if not selected:need(report['state_sha256']==parent_state,'ALIGNMENT_ROLLBACK_FAILED')
        return report
    except BaseException:snap.restore();raise


def context(a):
    root=Path(a.root).resolve();out=Path(a.output).resolve() if a.output else root/'g1-g2-polar-alignment-0139';need(out.parent==root and out.name.startswith('g1-g2-polar-alignment-0139'),'OUTPUT_SCOPE')
    wout=root/'g1-g2-wobble-verification-0138-090';need((wout/'result.json').is_file(),'WAIT_FOR_0138_FINAL_REPORT')
    s=W.context(SimpleNamespace(root=str(root),output=str(wout),device=a.device,start=90));q=L.read(wout/'result.json');need(q['identity']==L.digest(s.ident) and L.read(wout/'identity.json')==s.ident,'0138_IDENTITY_DRIFT');need(q['status']=='WOBBLE_DIAGNOSTIC_COMPLETE' and q['replay_trajectory_match'] and q['reference_restored'] and not q['alignment_performed'] and not q['production_modified'] and not q['confirmation_accessed'] and not q['fresh_accessed'],'0138_REPLAY_NOT_QUALIFIED');need(q['original_wobble']['observed_wobble'],'0138_WOBBLE_NOT_ESTABLISHED');need(all(L.sha(wout/n)==v for n,v in q['assets'].items()),'0138_EVIDENCE_DRIFT')
    ident={'source':L.sha(__file__),'0138_result_sha256':L.sha(wout/'result.json'),'0138_identity':q['identity'],'0137_identity':s.ident['0137_identity'],'parent':s.blocks[100][1],'radii':list(RADII),'alphas':list(ALPHAS),'axis_gain_min':MIN_AXIS_GAIN,'function_drift_max':FUNCTION_DRIFT,'kl_factor':KL_FACTOR,'krylov':K,'block':BLOCK,'end':END,'fresh_digest':L.digest(fresh()),'cost_comparator':'extra control steps to meet or exceed alignment plus continuation pair count after both complete 20 steps','time_limit':None,'research_only':True,'confirmation_unused':True};s.out139=out;s.id139=ident;s.q138=q;s.wout=wout;return s


def polarity(rows):
    """Magnitude alternation without assuming the original odd/even phase survives."""
    w=W.wobble(rows);o=w['phase']['weight_l2']['odd'];e=w['phase']['weight_l2']['even'];p=w['weight_phase_agreement'];eligible=w['n']==10 and w['accepted']==10 and w['adjacent_pairs']==9 and o is not None and e is not None and o+e>0
    return {'qualified':bool(eligible),'normalized_amplitude':abs(o-e)/(o+e) if o is not None and e is not None and o+e>0 else None,'absolute_amplitude':abs(o-e) if o is not None and e is not None else None,'phase_agreement_either':max(p,1-p) if p is not None else None,'wobble':w}

def effect(control,aligned):
    a,b=control['phase'],aligned['phase'];qa,qb=a['normalized_amplitude'],b['normalized_amplitude'];valid=a['qualified'] and b['qualified'] and qa is not None and qb is not None and qa>=.2 and a['phase_agreement_either']>=.8
    return {'qualified':bool(valid),'amplitude_ratio':qb/qa if valid else None,'absolute_amplitude_ratio':b['absolute_amplitude']/a['absolute_amplitude'] if valid else None,'suppressed':bool(valid and qb<=.5*qa and b['absolute_amplitude']<=.5*a['absolute_amplitude']),'control_residual_ratio':control['common_ratio'],'aligned_residual_ratio':aligned['common_ratio'],'control_end_residual':control['trajectory'][-1]['common_residual'],'aligned_end_residual':aligned['trajectory'][-1]['common_residual'],'control_optimizer_seconds_including_diagnostics':control['optimizer_seconds'],'aligned_optimizer_seconds_including_diagnostics':aligned['optimizer_seconds']}


def run_block(d,s,pa,M,layout,desired,base,plan_source,common,ct,targetop,tt,spec,banks,refs,arm,offset,previous,stale,length=BLOCK):
    folder=s.out139/arm/f'step-{offset+length}';ident=L.digest(s.id139);folder.mkdir(parents=True,exist_ok=True)
    if (folder/'receipt.json').exists():
        rr,q=H.verify_block(folder,ident,previous,offset,offset+length);need(all(L.sha(folder/n)==v for n,v in q['diagnostic_assets'].items()),'BLOCK_DIAGNOSTIC_DRIFT');H.replay_checkpoint(s.c,d,folder/'student.pt',rr);emit('BLOCK_REUSED',{'arm':arm,'step':rr['end']});return rr,q
    pa.steps=length;source=R.fit_eval(d,s.c,pa,long=True);start=time.monotonic();original_emit=H.emit
    with tempfile.TemporaryDirectory(prefix='trace-',dir=folder) as tmp:
        trace=W.WeightTrace(d.ps,Path(tmp));obs=W.Observer(d,banks,refs,common,ct,[],targetop,tt,folder,trace,lambda:H.target_readout(M,spec));obs.start=offset
        try:
            obs.capture(offset,'replay')
            def hook(k,v):
                original_emit(k,v)
                if k=='STEP_BEGIN':W.mark(f'{arm}: continuation {v["step"]}')
                if k=='STEP':
                    obs.capture(v['step'],'replay',v['accepted']);L.atomic(folder/'observations-progress.json',obs.rows)
            H.emit=hook
            try:q=H.continue_block(d,s.c,M,layout,desired,base,source,plan_source,pa,H.ROW,H.SEED,offset,stale)
            finally:H.emit=original_emit
        finally:trace.close()
    rows=W.fit_rows(q);observed={x['step']:x for x in obs.rows if x.get('weights')};need(all(math.isclose(x['weight_l2'],observed[x['step']]['weights']['l2'],rel_tol=1e-4,abs_tol=1e-9) for x in rows),'WEIGHT_TRACE_NORM_DRIFT')
    L.atomic(folder/'observations.json',obs.rows);q['phase']=polarity(rows);q['geometry']=W.summarize_replay(obs.rows);q['pole_start']=obs.rows[0]['poles'];q['pole_end']=obs.rows[-1]['poles'];q['elapsed_with_diagnostics']=time.monotonic()-start;q['diagnostic_assets']={p.name:L.sha(p) for p in folder.iterdir() if p.name=='observations.json' or p.suffix=='.npz'}
    rr=H.save_block(folder,ident,previous,offset,offset+length,q,d.ps);emit('BLOCK_LOCKED',{'arm':arm,'step':rr['end'],'phase':q['phase'],'common_ratio':q['common_ratio'],'pairs':q['derivative_pairs']});return rr,q


def score_channels(rows):
    return {f'{k}_{m}':{x['id'] for x in rows if x['kind']==k and (x['margin']>0 if m=='sym_choice' else x[m])} for k in ('math','preserve') for m in ('sym_choice','choice_correct','free_correct')}

@torch.no_grad()
def evaluate(d,s,pa,original,base_hash,endpoints):
    out=s.out139;need((out/'fit-lock.json').is_file(),'EVAL_BEFORE_LOCK');deck=fresh();original.restore();need(s.c.A.state_hash(d.ps)==base_hash,'BASE_RESTORE');W.mark('scoring original on new independent deck');baseline,ref=L.fresh_eval(d,s.c.R,deck);L.atomic(out/'new-baseline.json',baseline)
    # Previously exposed 0137 deck is a paired historical diagnostic, not confirmation.
    W.mark('scoring original on exposed 0137 deck');oldbase,oldref=L.fresh_eval(d,s.c.R,H.fresh());L.atomic(out/'exposed-baseline.json',oldbase)
    parent_folder,parent_rr,_=s.blocks[100]; states={'parent':(parent_folder/'student.pt',parent_rr),**endpoints};allq={}
    for name,(path,rr) in states.items():
        W.mark(f'evaluating locked {name}');H.replay_checkpoint(s.c,d,path,rr);W.mark(f'{name}: historical functionality');historical=R.observe(d,s.c,pa);W.mark(f'{name}: new independent deck');new,_=L.fresh_eval(d,s.c.R,deck,ref);W.mark(f'{name}: exposed 0137 deck');old,_=L.fresh_eval(d,s.c.R,H.fresh(),oldref);q={'historical':historical,'new':new,'exposed':old};L.atomic(out/f'{name}-evaluation.json',q);allq[name]=q
    original_hist=L.read(s.source/'baseline-eval.json');p=allq['parent'];summary={}
    for name,q in allq.items():
        if name=='parent':continue
        summary[name]={'historical':R.comparison(original_hist,p['historical'],q['historical'],s.c,pa.max_kl),'new_independent':R.score_sets(score_channels(baseline),score_channels(p['new']),score_channels(q['new'])),'exposed_0137':R.score_sets(score_channels(oldbase),score_channels(p['exposed']),score_channels(q['exposed'])),'all_parent_new_losses':{k:sorted(v-score_channels(q['new'])[k]) for k,v in score_channels(p['new']).items()},'all_parent_exposed_losses':{k:sorted(v-score_channels(q['exposed'])[k]) for k,v in score_channels(p['exposed']).items()}}
    return summary


def live(a,s):
    out=s.out139;ident=L.digest(s.id139);need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',s.id139)
    if (out/'result.json').is_file():
        q=L.read(out/'result.json');need(q['identity']==ident and all(L.sha(out/n)==v for n,v in q['assets'].items()),'RESULT_DRIFT');need(all(v['checkpoint_sha256'] is None or L.sha((out/n).parent/'student.pt')==v['checkpoint_sha256'] for n,v in q['checkpoint_receipts'].items()),'RESULT_CHECKPOINT_DRIFT');emit('REUSED',{'report':str(out/'result.json'),'status':q['status']});return
    need(shutil.disk_usage(out).free>24_000_000_000,'INSUFFICIENT_DISK_RESERVE');W.mark('loading frozen original');d,m=L.setup(s.b,s.c);pa=s.pa;pa.fit_rows=P.deck(d,d.train,s.c.A);pa.dev_rows=P.deck(d,d.dev,s.c.A);pa.fresh_rows=R.fresh();original=L.Snapshot(d.ps);h=s.c.A.state_hash(d.ps);need(h==L.read(s.old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT')
    W.mark('building inherited functional operator');M=P.Measure(d,m,pa.fit_rows);layout=C.case_layout(d,m,s.c.A);target=L.read(s.old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h and len(desired)==len(M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT')
    pad=d.tok.pad_token_id if d.tok.pad_token_id is not None else d.tok.eos_token_id;banks={'preservation':[x for x in m.blocks if x.kind=='pres'],'diagnostic':[L.DeckBlock([L.chat(d.tok,p) for p in W.PROBES[i:i+2]],'diagnostic',pad,d.device) for i in range(0,len(W.PROBES),2)]};del m
    W.mark('building original polar references and fit baseline');refs={k:W.PolarReference(W.anchors(d,v)) for k,v in banks.items()};base=R.fit_eval(d,s.c,pa,long=True);common,ct,_=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{})
    need(not {x['prompt'] for x in fresh()} & ({x['prompt'] for x in H.fresh()}|set(W.PROBES)|{x['r']['prompt'] for cohort in (d.train,d.dev,d.pres,d.dp) for x in cohort}),'FRESH_COLLISION')
    report={'identity':ident,'certification':False,'confirmation_accessed':False,'production_modified':False,'historical_safety_at_parent':L.read(s.source/'result.json')['evaluation']['historical']['historical_safety'],'alignment':None,'arms':{},'reference_restored':False};endpoints={}
    try:
        W.mark('rebuilding original frozen target plan');H.replay_checkpoint(s.c,d,s.old/'arms'/'0.01-precise'/'student.pt',s.parent['parent']);plan_source=R.fit_eval(d,s.c,pa,long=True);spec,_=H.target_plan(M,layout,desired,base,plan_source,pa.margin);targetop,tt=H.targeted_operator(M,spec)
        folder,rr,q=s.blocks[100];parent_path=folder/'student.pt';H.replay_checkpoint(s.c,d,parent_path,rr);parent=R.fit_eval(d,s.c,pa,long=True);need(H.accuracy(base,parent)[1]==q['final_counts'] and H.close(P.norm(ct-common.values().double()),q['trajectory'][-1]['common_residual']),'PARENT_REPLAY_DRIFT');parent_poles={k:refs[k].measure(W.anchors(d,v))[0] for k,v in banks.items()};report['parent_poles']=parent_poles;prior_observations=L.read(s.wout/'observations.json');recorded=[x for x in prior_observations if x['phase']=='survey' and x['step']==100];need(len(recorded)==1 and all(math.isclose(parent_poles[k][metric],recorded[0]['poles'][k][metric],rel_tol=3e-5,abs_tol=1e-7) for k in banks for metric in ('axis_relative_rms','anchor_relative_rms','gram_relative_rms')),'0138_PARENT_POLAR_REPLAY_DRIFT')
        ad=out/'alignment';ad.mkdir(exist_ok=True);ap=ad/'receipt.json'
        if ap.exists():
            ar=L.read(ap);al=L.read(ad/'trial-report.json');need(ar['identity']==ident and ar['parent_sha256']==rr['checkpoint_sha256'] and ar['report_sha256']==L.sha(ad/'trial-report.json') and ar['state_sha256']==al['state_sha256'],'ALIGNMENT_RECEIPT_DRIFT')
            if al['selected']:H.replay_checkpoint(s.c,d,ad/'student.pt',ar)
            else:need(ar['state_sha256']==rr['state_sha256'] and ar['checkpoint_sha256'] is None,'REJECTED_ALIGNMENT_DRIFT')
        else:
            al=alignment(d,s,pa,common,ct,banks,refs,base,parent,ad);al['post_poles']={k:refs[k].measure(W.anchors(d,v))[0] for k,v in banks.items()};L.atomic(ad/'trial-report.json',al);ar={'identity':ident,'parent_sha256':rr['checkpoint_sha256'],'report_sha256':L.sha(ad/'trial-report.json'),'checkpoint_sha256':R.save_checkpoint(ad/'student.pt',d.ps) if al['selected'] else None,'state_sha256':al['state_sha256']};L.lock(ap,ar)
        report['alignment']=al
        if not al['selected']:
            report['status']='NO_QUALIFIED_POLAR_INTERVENTION';report['interpretation']='No sufficiently large safe axis correction found within the predeclared budget; the Wobble hypothesis was not tested.'
        else:
            for arm,path,receipt in [('control',parent_path,rr),('aligned',ad/'student.pt',ar)]:
                H.replay_checkpoint(s.c,d,path,receipt);previous=receipt['checkpoint_sha256'];stale=0;offset=100;blocks=[]
                while offset<END:
                    br,bq=run_block(d,s,pa,M,layout,desired,base,plan_source,common,ct,targetop,tt,spec,banks,refs,arm,offset,previous,stale);blocks.append({'receipt':br,'fit':bq});path=out/arm/f'step-{offset+BLOCK}'/'student.pt';previous=br['checkpoint_sha256'];stale=bq['stale'];offset=br['end'];receipt=br
                    if bq['stop']!='STEP_LIMIT' or offset!=br['requested_end']:break
                report['arms'][arm]=blocks;endpoints[arm]=(path,receipt)
            a1,b1=report['arms']['control'],report['arms']['aligned'];effects=[effect(x['fit'],y['fit']) for x,y in zip(a1,b1)];report['window_effects']=effects
            diag0=parent_poles['diagnostic']['axis_relative_rms'];diag1=al['post_poles']['diagnostic']['axis_relative_rms'];report['independent_axis_gain']=1-diag1/diag0 if diag0>0 else None;report['diagnostic_axis_intervention_qualified']=bool(report['independent_axis_gain'] is not None and report['independent_axis_gain']>=MIN_AXIS_GAIN)
            report['recurrence_observed']=bool(len(effects)==2 and effects[0]['suppressed'] and effects[1]['qualified'] and effects[1]['amplitude_ratio']>=.75 and b1[1]['fit']['phase']['phase_agreement_either']>=.8 and b1[1]['fit']['phase']['normalized_amplitude']>b1[0]['fit']['phase']['normalized_amplitude'])
            # Keep the same-length comparison intact; then give the control the
            # extra derivative work used by alignment, rounded up to a whole step.
            cp=sum(x['fit']['derivative_pairs'] for x in a1);apairs=sum(x['fit']['derivative_pairs'] for x in b1)+al['derivative_pairs'];report['derivative_cost']={'control':cp,'aligned_including_intervention':apairs,'alignment':al['derivative_pairs']};report['time_with_diagnostics']={'control':sum(x['fit']['elapsed_with_diagnostics'] for x in a1),'aligned_including_intervention':al['seconds']+sum(x['fit']['elapsed_with_diagnostics'] for x in b1),'alignment':al['seconds']}
            if a1[-1]['receipt']['end']==END and b1[-1]['receipt']['end']==END and 0<apairs-cp<=len(RADII)*(K+1):
                extra=math.ceil((apairs-cp)/(pa.krylov+1));path,pr=endpoints['control'];H.replay_checkpoint(s.c,d,path,pr);br,bq=run_block(d,s,pa,M,layout,desired,base,plan_source,common,ct,targetop,tt,spec,banks,refs,'cost_control',END,pr['checkpoint_sha256'],a1[-1]['fit']['stale'],length=extra);report['cost_control']={'receipt':br,'fit':bq,'total_pairs':cp+bq['derivative_pairs'],'target_pairs':apairs,'pairs_matched_or_exceeded':cp+bq['derivative_pairs']>=apairs};endpoints['cost_control']=(out/'cost_control'/f'step-{END+extra}'/'student.pt',br)
            report['wobble_intervention_qualified']=bool(report['diagnostic_axis_intervention_qualified'] and effects and effects[0]['qualified']);report['status']='POLAR_INTERVENTION_COMPLETE';report['interpretation']='Matched continuation lengths and an extra aggregate-cost comparator where feasible. Suppression and recurrence are descriptive; the intervention does not uniquely isolate polar causality or establish accuracy.'
            if not report['diagnostic_axis_intervention_qualified']:report['interpretation']+=' The independent measured axes did not meet the intervention threshold; a negative Wobble outcome is inconclusive about global polar alignment.'
            lock={'identity':ident,'alignment':ar,'endpoints':{k:v[1] for k,v in endpoints.items()},'blocks':{k:[v['receipt'] for v in rows] for k,rows in report['arms'].items()},'cost_control':report.get('cost_control',{}).get('receipt'),'fresh_accessed_during_fit':False};L.lock(out/'fit-lock.json',lock);report['evaluation']=evaluate(d,s,pa,original,h,endpoints)
    finally:
        W.mark('restoring original model');original.restore();need(s.c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE_FAILED');report['reference_restored']=True
    report['assets']={str(p.relative_to(out)).replace('\\','/'):L.sha(p) for p in out.rglob('*') if p.is_file() and p.name!='result.json' and not p.name.endswith('.tmp') and p.suffix!='.pt'};report['checkpoint_receipts']={str(p.relative_to(out)).replace('\\','/'):L.read(p) for p in out.rglob('receipt.json')};L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'report':str(out/'result.json'),'alignment':al['selected'],'window_effects':report.get('window_effects'),'independent_axis_gain':report.get('independent_axis_gain'),'recurrence_observed':report.get('recurrence_observed'),'certification':False})


def selftest(device):
    candidate={'axis_gain':.002,'functional_vector_drift':.0005,'functional_residual_before':.1,'functional_residual_after':.1005,'actual_l2':.0001,'radius':.0005,'alpha':.25,'anchor_before':.03,'anchor_after':.029}
    need(intervention_geometry_ok(candidate),'FIXTURE_SAFE_AXIS')
    for k,v in [('axis_gain',.0001),('functional_vector_drift',.01),('functional_residual_after',.102),('actual_l2',.0002),('anchor_after',.031)]:need(not intervention_geometry_ok({**candidate,k:v}),'FIXTURE_GEOMETRY_REFUSAL:'+k)
    need(intervention_fit_ok(True,{'kl':.001},{'choice':[]},.001) and not intervention_fit_ok(True,{'kl':.001},{'choice':['lost']},.001) and not intervention_fit_ok(True,{'kl':.002},{'choice':[]},.001),'FIXTURE_FUNCTION_GUARD')
    class Toy(torch.nn.Module):
        def __init__(self):super().__init__();self.p=torch.nn.Parameter(torch.tensor([1.,2.,3.],device=device))
        def forward(self,input_ids,**kw):
            x=input_ids.float().unsqueeze(-1)*self.p;return SimpleNamespace(hidden_states=(x,x.square()))
    model=Toy();d=SimpleNamespace(model=model,device=device,ps=tuple(model.parameters()));x=torch.tensor([[1,2,3,4],[3,2,1,0]],device=device);b=SimpleNamespace(x=x,mask=torch.tensor([[1,1,1,1],[1,1,1,0]],device=device),length=torch.tensor([4,3],device=device));blocks=[b,b];ref=W.PolarReference(W.anchors(d,blocks));common=L.Operator(model,[lambda call:call(input_ids=x).hidden_states[0].flatten()]);op=AxisJoint(d,common,blocks,ref,2.,3.);target=op.target(common.values());need(float((op.values().double()-target).norm())<1e-5,'FIXTURE_REFERENCE_ZERO')
    with torch.no_grad():model.p[0].add_(.1)
    measure,_=ref.measure(W.anchors(d,blocks));need(math.isclose(float((op.values().double()-target)[op.nc:].norm()),measure['axis_relative_rms']*3,rel_tol=1e-5,abs_tol=1e-6),'FIXTURE_AXIS_EQUIVALENCE')
    v=(torch.tensor([.1,-.3,.2],device=device),);u=torch.linspace(-1,1,len(target),device=device);j=op.j(v);jt=op.jt(u);need(math.isclose(float(j@u),float(L.dot(jt,v)),rel_tol=1e-5,abs_tol=1e-5),'FIXTURE_ADJOINT');snap=L.Snapshot(d.ps);before=op.values();snap.move(v,1e-3);after=op.values();snap.restore();need(float(((after-before)/1e-3-j).norm())/max(float(j.norm()),1e-8)<.005,'FIXTURE_JVP_FD')
    r=target-op.values().double();g,sc,pred,receipt=O.propose(O.Masked(op,1.,1392026,float('inf')),r,.05,4,[],True);need(g is not None and sc>0,'FIXTURE_INVERSE');snap.move(g,sc);need(float((target-op.values().double()).norm())<float(r.norm()),'FIXTURE_INVERSE_REDUCTION');snap.restore();need(torch.equal(op.values(),before),'FIXTURE_ROLLBACK')
    def rows(odd,even):return [{'step':i,'accepted':True,'weight_l2':odd if i%2 else even,'reduction':.01,'targeted_residual':1.,'kl':.001} for i in range(101,111)]
    c={'phase':polarity(rows(3,1)),'common_ratio':.9,'optimizer_seconds':1.,'trajectory':[{'common_residual':.1}]};a={'phase':polarity(rows(1,1.1)),'common_ratio':.8,'optimizer_seconds':1.,'trajectory':[{'common_residual':.1}]};flip={'phase':polarity(rows(1,3)),'common_ratio':.9,'optimizer_seconds':1.,'trajectory':[{'common_residual':.1}]};need(effect(c,a)['suppressed'] and not effect(c,flip)['suppressed'],'FIXTURE_PHASE_FLIP');need(len({x['id'] for x in fresh()})==32,'FIXTURE_DECK');emit('SELFTEST',{'signed_axes_match_0138':True,'streamed_adjoint':True,'finite_difference':True,'inverse_reduces_joint_residual':True,'phase_flip_not_suppression':True,'alignment_geometry_and_fit_guards':True,'fresh_unique':True,'live_qwen':False,'device':device})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED')
    if a.command=='selftest':selftest(a.device);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED')
    with W.Progress():
        W.mark('checking completed 0138 evidence');s=context(a);emit('AUDIT',{'ready':True,'parent_step':100,'output':str(s.out139),'0138_diagnostics':s.q138['diagnostics'],'alignment_radii':RADII,'alignment_pair_budget':len(RADII)*(K+1),'continuation_pair_budget_per_arm':100,'extra_cost_control_max_pairs':15,'arms':['control','aligned'],'windows':[110,120],'fresh_cases':len(fresh()),'time_limit':None,'production_modified':False})
        if a.command=='run':live(a,s)

if __name__=='__main__':main()
