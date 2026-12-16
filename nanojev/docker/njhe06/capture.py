"""Bind the SC26A reader and capture real full-prompt final-head inputs."""
import argparse, json, statistics, sys, time
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from head_math import HIDDEN,ARMS,references,digest_file,source_digest
from tools import nanojev_sc26a_execution_smoke as E
T,S,A,H=E.T,E.S,E.A,E.H


def need(ok,msg):
    if not ok:raise ValueError(msg)


def source_check():
    expected=json.loads((HERE/'source_manifest.json').read_text())
    actual={p:source_digest(HERE.parents[1]/p) for p in expected}
    need(actual==expected,'SC26A_OR_HE_SOURCE_DRIFT')
    return actual


def cases(view,d,obs):
    """SC26A comparison frontiers along the unmodified mathematical path."""
    A.cases_for(view,d,obs)
    scores=d['scores']; inc=max(range(len(scores)),key=scores.__getitem__)
    reps=E.family_representatives(view,d); kind=E.activity(view,inc)
    need(reps[kind]==inc,'ORIGINAL_ANCHOR_DRIFT')
    for stage,indices in [('strategic',list(reps.values())),('execution',[i for i in d['eligibleFinalists'] if E.activity(view,i)==kind])]:
        local=E.conditional_detail(d,inc,indices)
        supported,_,_=T.supported_cases(view,local,obs,1)
        if supported:
            c=supported[0]; ctx=A.project(c,view,local,obs,A.forecasts(c,local))
            yield stage,c,ctx


def scout(root,seed,scenario):
    """One native mathematical round; no sampled action is applied."""
    got={}; planner=E.X.planner_for('relative'); game=E.G.Game()
    def planning(w,model):
        view,d=planner(w,model); obs=game.call('view',state=w.state,actor=w.actor)
        need(obs['actor']['id']==w.actor,'OBSERVATION_ACTOR_DRIFT')
        if len(got)<2:
            for stage,c,ctx in cases(view,d,obs):
                if stage not in got:got[stage]=dict(case=c,context=ctx,phase=T.phase_at(0,3),stage=stage,origin='matched native math-only first round')
        return view,d
    try:r=E.G.campaign(root/'math-scout',scenario,seed,1,4,'math',planner=planning,scorer=lambda d,caps,actor:(list(d['scores']),{},0))
    finally:game.close()
    need(r['modelCalls']==0 and r['overrides']==0 and r['replayTransitions']==19,'SCOUT_AUTHORITY_DRIFT')
    need(set(got)=={'strategic','execution'},'SC26A_STAGE_FIXTURE_MISSING')
    return [got[k] for k in ('strategic','execution')]


def receipts(paths):
    rows=[]
    for p in paths:
        p=Path(p); d=json.loads(p.read_text(encoding='utf-8-sig')); stage=d['case']['id'].split('-')[1]
        need(stage in ('strategic','execution'),'NOT_SC26A_STAGE_RECEIPT')
        regen=S.prompts(d['case'],d['context'],d['phase'])
        for channel in S.CHANNELS:
            need(d['prompts'][channel]==[dict(W=w,forward=regen[channel][w,False],reverse=regen[channel][w,True]) for w in S.D.W],'PROMPT_RECEIPT_DRIFT')
        rows.append(dict(case=d['case'],context=d['context'],phase=d['phase'],stage=stage,origin=str(p),receiptSHA256=digest_file(p)))
    need(len(rows)==2 and {r['stage'] for r in rows}=={'strategic','execution'},'REQUIRE_ONE_CONTEXT_PER_STAGE')
    return sorted(rows,key=lambda r:r['stage'],reverse=True)


def capture(a):
    source=source_check(); root=Path(a.out); fixtures=receipts(a.context) if a.context else scout(root,a.seed,a.scenario)
    H.save(root/'selected-contexts.json',fixtures)
    reader=A.load_reader(a); torch=reader.torch; model=reader.model; head=model.get_output_embeddings()
    need(head is model.lm_head and head.weight.shape[1]==HIDDEN and getattr(head,'bias',None) is None,'SC26A_NATIVE_HEAD_CONTRACT')
    intervention=reader.prepare(); need(H.LAYER==13 and H.STRENGTH==.10 and intervention['layer']==13,'INTERVENTION_CONTRACT')
    records=[]
    def capture_one(prompt,arm):
        captured=[]
        def hook(_m,args):
            t=args[0]; need(t.ndim==3 and t.shape[0]==1 and t.shape[-1]==HIDDEN,'HEAD_INPUT_ABI'); captured.append(t[0,-1].detach().float().cpu().numpy().copy())
        h=head.register_forward_pre_hook(hook)
        t=time.perf_counter()
        try:r=reader.forward(prompt,arm)
        finally:h.remove()
        if a.device=='cuda':torch.cuda.synchronize()
        need(len(captured)==1,'NATIVE_HEAD_CAPTURE_COUNT'); ids,labels=H.encode_choice(reader.tok,prompt)
        need(r['labelTokenIDs']==labels and r['inputSHA256']==H.digest(ids),'READER_ABI_DRIFT')
        rows=head.weight.detach()[labels].float().cpu().numpy().copy()
        return captured[0],rows,dict(r,arm=arm,sequence_tokens=len(ids),promptSHA256=H.digest(prompt),native_full_forward_seconds=time.perf_counter()-t)
    for f in fixtures:
        ps=S.prompts(f['case'],f['context'],f['phase'])
        groups=[(c,w) for c in S.CHANNELS for w in S.D.W] if getattr(a,'full_battery',False) else [('phase',100)]
        for channel,scale in groups:
            x=[]; w=[]; ref=[]; reads=[]
            for arm in ARMS:
                for rev in (False,True):
                    prompt=ps[channel][scale,rev]; h,weights,r=capture_one(prompt,arm); x.append(h);w.append(weights);ref.append(r['logits']);reads.append(dict(r,reverse=rev,channel=channel,W=scale));print('NJHE06 CAPTURE',f['stage'],arm,rev,r['sequence_tokens'],flush=True)
            x,w,ref=map(np.asarray,(x,w,ref)); calculated=references(x,w)
            need(np.max(np.abs(calculated-ref))<=0.001,'NATIVE_HEAD_PROJECTION_PARITY')
            # Native matched batched two-row projection timing, excluding backbone.
            with torch.inference_mode():
                tx=torch.as_tensor(x,device=a.device,dtype=torch.float32);tw=torch.as_tensor(w,device=a.device,dtype=torch.float32)
                def dot():return torch.bmm(tw,tx.unsqueeze(-1)).squeeze(-1)
                def sync():
                    if a.device=='cuda':torch.cuda.synchronize()
                for _ in range(10):dot()
                sync(); times=[]
                for _ in range(30):
                    t=time.perf_counter();dot();sync();times.append(time.perf_counter()-t)
            path=root/f'fixture-{len(records)}.npz';np.savez(path,hidden=x,weight=w,logits=ref)
            records.append(dict(stage=f['stage'],channel=channel,W=scale,case=f['case'],phase=f['phase'],origin=f['origin'],reads=reads,fixture=path.name,sha256=digest_file(path),native_projection_max_abs=float(np.max(np.abs(calculated-ref))),native_projection_wall_seconds=statistics.median(times),native_projection_samples=times,receiptSHA256=f.get('receiptSHA256')))
    reader.assert_frozen();need(reader.calls==2+6*len(records),'NATIVE_CALL_ACCOUNTING')
    # Native-only reference for mass; a two-row projection cannot supply it.
    manifest=dict(schema='nanojev.he06.sc26a_head.v1',identity=reader.identity,source_sha256=source,head=dict(kind='native_lm_head',hidden=HIDDEN,vocabulary=int(head.weight.shape[0]),tied_embeddings=head.weight.data_ptr()==model.get_input_embeddings().weight.data_ptr(),bias=False,weight_dtype=str(head.weight.dtype),intervention=intervention,terminal_mass='native reference only; full vocabulary encrypted qualification pending'),rows=records,native_model_calls=reader.calls,context_sha256=digest_file(root/'selected-contexts.json'),scope='selected vocabulary projection from native final normalized hidden vectors; no encrypted backbone',production_modified=False,qualification=False)
    H.save(root/'manifest.json',manifest);print('NJHE06 PASS_NATIVE_SC26A_HEAD',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--full-battery',action='store_true');p.add_argument('--out',required=True);p.add_argument('--context',action='append',default=[]);p.add_argument('--seed',type=int,default=A.SEED);p.add_argument('--scenario',choices=E.G.SCENARIOS,default='directed');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);capture(p.parse_args())
