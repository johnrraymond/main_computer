"""SC23A: deterministic head contracts on native SC20C/SC22 game authority.
No model loading, deprecated readout execution, or production changes.
"""
from __future__ import annotations
import argparse, itertools, json, math, time
from collections import Counter
from fractions import Fraction as Q
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc22_probability as S
from tools import nanojev_sc19e_campaign as C
from tools import space_captain_preferences as P
from tools import nanojev_sc19e_bias_math as M
from tools import nanojev_sc22a_shim_smoke as A

AXES=A.AXES
HEADS=('component_probability','trajectory','preference')
NEUTRAL={'probability_levels':[0]*5,'preference_weights':[1]*7}
PROFILES={
    'security':{'probability_levels':[0,1,0,0,0],'preference_weights':[2,1,1,1,1,2,1]},
    'expansion':{'probability_levels':[1,0,0,0,0],'preference_weights':[1,1,1,1,2,1,2]},
    'commerce':{'probability_levels':[0,0,0,1,0],'preference_weights':[1,1,2,2,2,1,1]},
}
ARMS=('math','probability-math','mock-component','mock-trajectory','mock-preference','mock-all','personality')
ACTIVE={'mock-component':('component_probability',),'mock-trajectory':('trajectory',),'mock-preference':('preference',),'mock-all':HEADS,'personality':HEADS}

def need(ok,msg):
    if not ok: raise ValueError('SC23A_'+msg)

def profile(levels=None,weights=None):
    levels=list(NEUTRAL['probability_levels'] if levels is None else levels)
    weights=list(NEUTRAL['preference_weights'] if weights is None else weights)
    need(len(levels)==5 and all(type(x) in (int,float) and math.isfinite(x) and -1<=x<=1 for x in levels),'LEVEL_DOMAIN')
    need(len(weights)==7 and all(type(x) is int and 0<=x<=6 for x in weights),'PREFERENCE_DOMAIN')
    return dict(probability_levels=levels,preference_weights=weights)

def operands(data,i,mode):
    """Sufficient statistics only; retain scenario/time ordering for trajectory."""
    c,b=(data['candidates'][str(k)]['forecasts'] for k in (i,0))
    def delta(k,h):
        return [float(x)-float(y) for x,y in zip(c[k][h]['vector'],b[k][h]['vector'],strict=True)]
    def sign(x):return 1. if x>1e-8 else 0. if x< -1e-8 else .5
    w=list(data['view']['weights'])
    if mode=='component_probability':
        return dict(weights=w,component_win=[.65*sign(x)+.35*sign(y) for x,y in zip(delta('responsive',0),delta('responsive',1),strict=True)])
    need(mode=='trajectory','HEAD_UNKNOWN')
    return dict(weights=w,checkpoint_delta=[delta(k,h) for k in ('one','responsive') for h in (0,1)])

def mock(head,op,shim):
    """Future inference interface: (head, operands, personality)-> scalar.
    No teacher answer, legal action identity, or final score is passed in.
    """
    shim=profile(shim['probability_levels'],shim['preference_weights'])
    if head=='preference':
        need(set(op)=={'contrast'} and len(op['contrast'])==7 and all(type(x) is int and -8000<=x<=8000 for x in op['contrast']),'CONTRAST_DOMAIN')
        # Return signed weighted mean, not final valuation or a post-hoc answer bias.
        return float(M.projected(op['contrast'],shim['preference_weights']))
    w=op['weights'];need(len(w)==5 and all(type(x) in (int,float) and math.isfinite(x) and x>=0 for x in w) and sum(w)>0,'WEIGHT_DOMAIN')
    w=[a*2**b for a,b in zip(w,shim['probability_levels'])];w=[x/sum(w) for x in w]
    if head=='component_probability':
        x=op['component_win'];need(len(x)==5 and all(math.isfinite(v) and 0<=v<=1 for v in x),'COMPONENT_DOMAIN')
        return sum(a*b for a,b in zip(w,x))
    need(head=='trajectory','HEAD_UNKNOWN');x=op['checkpoint_delta'];need(len(x)==4 and all(len(v)==5 and all(math.isfinite(n) for n in v) for v in x),'TRAJECTORY_DOMAIN')
    def win(d):
        v=sum(a*b for a,b in zip(w,d));return 1. if v>1e-8 else 0. if v< -1e-8 else .5
    return sum(p*win(v) for p,v in zip((.325,.175,.325,.175),x))

def checked(head,value):
    need(type(value) in (int,float) and math.isfinite(value),'HEAD_NONFINITE')
    need((-42000<=value<=42000) if head=='preference' else (0<=value<=1+1e-12),'HEAD_RANGE')
    return float(value)

def score(d,caps,shim=NEUTRAL,active=HEADS,engine=mock,*,audit=False):
    """Actual replacement slots; exact evaluation exists only for inactive slots
    or explicit deterministic qualification. No automatic fallback on invalid output.
    """
    shim=profile(shim['probability_levels'],shim['preference_weights']);active=tuple(active)
    need(len(active)==len(set(active)) and set(active)<=set(HEADS),'HEAD_SELECTION')
    base=list(d['scores']);ids=list(d.get('eligibleFinalists',[0]));inc=max(range(len(base)),key=base.__getitem__)
    need(inc in ids and (d.get('securityEligible') is None or set(ids)<=set(d['securityEligible'])),'SECURITY')
    if len(ids)==1:return base,dict(rows=[],winner=inc,mockCalls=0,active=list(active),shim=shim)
    data=d['sc22'];trial=d['trialComposition'];need(trial['eligible']==ids and not trial['control'],'COMPOSITION')
    components=trial['components'];rel={str(k):v for k,v in (d.get('plannerExperiment') or {}).get('relative',{}).items()}
    deep={c['index']:c for c in d['finalists']};ref=P.quantized(deep[0]['paths'],caps)
    rows=[];calls=0;values=[];exactrows=[]
    for j,i in enumerate(ids):
        row=dict(index=i,operands={},used={},exact={});x=P.quantized(deep[i]['paths'],caps)
        # Exact independent references for mock qualification, not passed to engine.
        adjusted=dict(data,view=dict(data['view'],weights=[w*2**s for w,s in zip(data['view']['weights'],shim['probability_levels'])]))
        for h in HEADS:
            op=({'contrast':list(M.contrast(x,ref))} if h=='preference' else operands(data,i,h));row['operands'][h]=op
            if audit or h not in active:
                truth=float(M.difference(x,ref,M.shard(shim['preference_weights']))) if h=='preference' else S.independent(adjusted['view'],adjusted['candidates'][str(i)],adjusted['candidates']['0'],h)
                row['exact'][h]=truth
            if h in active:
                raw=checked(h,engine(h,op,shim));calls+=1
            else:raw=checked(h,row['exact'][h])
            if audit:need(abs(raw-row['exact'][h])<1e-9,'MOCK_ORACLE_PARITY')
            row['used'][h]=raw
        u,g,b,t,m=(components[k][j] for k in ('utility','geometric','bottleneck','trajectory','minimax'))
        r=.4*float(rel.get(str(i),0.));need(abs(base[i]-(.75*u+.0625*(g+b+t+m)+r))<1e-9,'BASE_DRIFT')
        # SC20A centered, bounded preference term. Neutral exact cancels.
        w=shim['preference_weights'];center=float(M.projected(row['operands']['preference']['contrast'],[1]*7))
        offset=float(P.MAX_OFFSET)*(row['used']['preference']-sum(w)/7*center)/42000
        need(abs(offset)<=float(P.MAX_OFFSET)+1e-12,'PREFERENCE_BOUND')
        val=.75*u+.0625*(b+m+row['used']['component_probability']+row['used']['trajectory'])+r+offset
        row.update(offset=offset,value=val);rows.append(row);values.append(val)
        if audit and shim==NEUTRAL:
            exactrows.append(dict(index=i,exact={h:row['exact'][h] for h in S.MODES},used={h:row['exact'][h] for h in S.MODES}))
    winner=ids[max(range(len(ids)),key=lambda j:(values[j],ids[j]==inc,base[ids[j]],-ids[j]))]
    if audit and shim==NEUTRAL:
        oracle=S.compose(base,ids,components,rel,exactrows,'probability-math');need(winner==oracle['winner'] and all(abs(x-y)<1e-10 for x,y in zip(values,oracle['exactValues'])),'NEUTRAL_SC22_PARITY')
    return S.F.selected_scores(base,ids,winner),dict(rows=rows,winner=winner,mockCalls=calls,active=list(active),shim=shim),

def qualify_design(data,i):
    """Same exact 43-row design; neutral, signed strengths, OA+foldover, unseen, scale."""
    rows=[]
    for r in A.design(True):
        d=A.changed(data,r);shim=profile(r['levels']);out={}
        for h in S.MODES:
            v=mock(h,operands(data,i,h),shim);truth=S.independent(d['view'],d['candidates'][str(i)],d['candidates']['0'],h)
            need(abs(v-truth)<1e-9,'DESIGN_PARITY');out[h]=v
        rows.append(dict(id=r['id'],levels=r['levels'],values=out))
    return rows

def scorer(arm,person='security'):
    def run(d,caps,actor):
        if arm in ('math','probability-math'):return S.evaluate(d,arm)
        shim=PROFILES[person] if arm=='personality' else NEUTRAL
        scores,rec=score(d,caps,shim,ACTIVE[arm],audit=True)
        # Mock calls are recorded separately from neural calls, always zero here.
        return scores,rec,0
    return run

def campaign(out,scenario,seed,turns,arm,person='security'):
    res=C.campaign(out,scenario,seed,turns,4,arm,planner=S.planner_for('math' if arm=='math' else 'probability-math'),scorer=scorer(arm,person))
    counts=Counter();kinds=Counter()
    for line in (out/'records.jsonl').read_text().splitlines():
        r=json.loads(line);d=r.get('detail') or {};e=d.get('experimental') or {}
        counts['mockCalls']+=e.get('mockCalls',0);counts['evaluatedDecisions']+=bool(e.get('rows'));counts['forced']+=bool(d) and not e.get('rows')
        if 'active' in e:
            for h in e['active']:kinds[h]+=len(e['rows'])
            need(r['keys'][e['winner']]==r['key'] and e['winner'] in d['eligible'],'RECEIPT_SELECTION')
    need(res['modelCalls']==0,'NEURAL_CALLS');return dict({k:v for k,v in res.items() if k not in ('ticks','finalState')},**counts,headCalls=dict(kinds),personality=person if arm=='personality' else None,finalStateHash=C.digest(res['finalState']))

def run(root,seed,scenario,turns,arms,person):
    root.mkdir(parents=True,exist_ok=False);results=[]
    C.B.S.write(root/'plan.json',dict(schema='sc23a.deterministic.v1',sourceSHA256={Path(__file__).name:C.B.S.sha(__file__),**C.P.source_hashes(),**S.X.source_hashes()},law=C.B.S.law_hashes(),seed=seed,scenario=scenario,turns=turns,arms=arms,person=person,productionAdmitted=False))
    for arm in arms:
        r=campaign(root/arm,scenario,seed,turns,arm,person);results.append(r)
        reference=next((x for x in results if x['policy']=='probability-math'),None)
        if reference and arm in ACTIVE and arm!='personality':need(r['finalStateHash']==reference['finalStateHash'],'CAMPAIGN_NEUTRAL_PARITY')
        C.B.S.write(root/'summary.json',dict(status='IN_PROGRESS',reports=results,productionAdmitted=False))
    out=dict(status='COMPLETE',reports=results,comparisons=C.comparisons(results),productionAdmitted=False);C.B.S.write(root/'summary.json',out);return out

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--seed',type=int,default=62027170);p.add_argument('--scenario',choices=C.SCENARIOS,default='directed');p.add_argument('--turns',type=int,default=4);p.add_argument('--arms',nargs='+',choices=ARMS,default=['math','probability-math','mock-all','personality']);p.add_argument('--personality',choices=PROFILES,default='security');a=p.parse_args()
    need(1<=a.turns<=30 and len(set(a.arms))==len(a.arms),'RUN_CONFIG');need('probability-math' in a.arms and all(a.arms.index('probability-math')<a.arms.index(x) for x in a.arms if x in ACTIVE),'MATCHED_REFERENCE');run(a.root,a.seed,a.scenario,a.turns,a.arms,a.personality)
if __name__=='__main__':main()
