"""Historical Space Captain receipt qualification using canonical decision composition.
Different donor arms are separate public scoring circuits. No closed-loop claim.
"""
from pathlib import Path
import sys,time
import numpy as np
from survey import fit,predict,schedule

def replay(source,configs,explicit,max_stages=4):
    here=Path(__file__).resolve();sys.path.insert(0,str(here.parents[2]))
    from docker.njhe09a import host as A
    p=A.choose_report(explicit);report=A.load(p);audit=A.matched_source_audit(report);ref=Path(report['reference']);assert A.sha(ref)==report['referenceSHA256'],'REFERENCE_DRIFT';_,_,_,row,_=A.K.load_evidence(ref)
    seeds=sorted({r['seed'] for r in report['runs']});assert len(seeds)>=3,'NEED_THREE_INDEPENDENT_GAME_SEEDS';picked=seeds[-3:];stages={};binding={}
    for seed in picked:
        _,_,_,ss,hashes=A.workload(p,seed,historical_source_audit=audit);ss=[A.prune(s,row) for s in ss];chosen=[]
        for kind in ('strategic','execution'):
            chosen.extend([s for s in ss if s['decision']['stage']==kind][:max(1,max_stages//2)])
        assert {s['decision']['stage'] for s in chosen}=={'strategic','execution'},'MISSING_STAGE_KIND';stages[seed]=chosen;binding[str(seed)]=hashes
    def encode(st):
        xs=[];cs=[];targets=[];arms=[];t=source.t;cache={}
        for i in st['items']:
            q=i['request'][0];z=i['expected'];ids,labels=A.H.encode_choice(source.tok,q);assert A.H.digest(ids)==z['inputSHA256'] and list(labels)==z['labelTokenIDs'],'GAME_INPUT_DRIFT'
            if q not in cache:
                with t.inference_mode():
                    emb=source.model.model.embed_tokens(t.tensor(ids,device=source.device)).float();parts=np.array_split(np.arange(len(ids)),8);cache[q]=(t.stack([emb[int(v[0]):int(v[-1])+1].mean(0) if len(v) else t.zeros(source.h,device=source.device) for v in parts]).cpu().numpy(),[len(v) for v in parts])
            x,c=cache[q];xs.append(x);cs.append(c);targets.append(z['logits'][0]-z['logits'][1]);arms.append(z['arm'])
        return (np.array(xs,dtype=float),np.array(cs,dtype=float)),np.array(targets),np.array(arms)
    datasets={s:[(st,*encode(st)) for st in stages[s]] for s in picked};bases=source.basis();results=[]
    for c in configs:
        if c.get('fusion') or c.get('target','teacher')!='teacher':continue
        plans={};train=datasets[picked[0]]
        for arm in ('neutral','plus'):
            raw=(np.concatenate([x[0][a==arm] for _,x,y,a in train]),np.concatenate([x[1][a==arm] for _,x,y,a in train]));y=np.concatenate([y[a==arm] for _,x,y,a in train]);assert len(y)>0;plans[arm]=fit(raw,y,bases,c)
        rr=dict(id=c['id'],schedules={arm:schedule(plan) for arm,plan in plans.items()},sets={})
        for seed in picked[1:]:
            scores=[]
            for st,x,y,a in datasets[seed]:
                yp=np.zeros(len(y));assert set(a)<=set(plans)
                for arm,plan in plans.items():
                    mask=a==arm;yp[mask]=predict((x[0][mask],x[1][mask]),plan)
                vals=[dict(inputSHA256=i['expected']['inputSHA256'],labelTokenIDs=i['expected']['labelTokenIDs'],logits=[float(v)/2,-float(v)/2]) for i,v in zip(st['items'],yp)];scores.append(A.parity(st,vals,row))
            rr['sets'][str(seed)]=dict(stages=scores,stage_agreement=sum(z['stage_agreement'] for z in scores)/len(scores),pair_agreement=sum(z['pair_agreements'] for z in scores)/sum(z['pairs'] for z in scores),max_probability_error_pp=max(z['max_probability_error_pp'] for z in scores))
        results.append(rr)
    assert results,'NO_GAME_COMPATIBLE_CANDIDATES'
    return dict(status='HISTORICAL_GAME_DECISION_REPLAY_COMPLETE',source=str(p),source_sha256=A.sha(p),seeds=dict(calibration=picked[:1],validation=picked[1:2],confirmation=picked[2:]),receipt_hashes=binding,results=results,scope='fixed historical states; refitted arm-specific surrogates; no encrypted or closed-loop game qualification')
