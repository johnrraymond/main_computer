"""SC23A stable-base witness: exact refactor of native SC18/SC20C score slots.
Preserves the original objective. SC22 probability composition is a separate challenger.
No neural engine or deprecated readout is selected by this module.
"""
from __future__ import annotations
import argparse, json, math, zipfile
from collections import Counter
from pathlib import Path
from tools import nanojev_sc23a_deterministic as T
from tools import nanojev_sc08b_gs04b3d as D
S,C=T.S,T.C
HEADS=('geometric_capability','faculty_trajectory')


def contract(head,panels):
    T.need(len(panels)==8 and all(len(v)==7 and all(math.isfinite(x) and 0<=x<=1 for x in v) for v in panels),'CAPABILITY_DOMAIN')
    if head=='geometric_capability':return {'panels':panels}
    T.need(head=='faculty_trajectory','STABLE_HEAD');return {'faculty_means':[math.fsum(v[j] for v in panels)/8 for j in range(7)]}


def mock(head,operands,weights):
    T.need(len(weights)==7 and all(type(w) in (int,float) and math.isfinite(w) and w>=0 for w in weights) and sum(weights)>0,'STABLE_WEIGHTS')
    w=[x/sum(weights) for x in weights]
    if head=='faculty_trajectory':
        v=operands['faculty_means'];T.need(len(v)==7 and all(math.isfinite(x) and 0<=x<=1 for x in v),'TRAJECTORY_MEAN_DOMAIN');return math.fsum(a*b for a,b in zip(w,v))
    T.need(head=='geometric_capability','STABLE_HEAD')
    # Exact native shifted geometric reduction and per-checkpoint quantization.
    z=[]
    for panel in operands['panels']:
        v=math.exp(math.fsum(a*math.log(b+.05) for a,b in zip(w,panel)))-.05
        z.append(round(min(1.,max(0.,v))*1000))
    return sum(z)/8000


def score(d,caps,weights=(1,)*7,active=HEADS,engine=mock,audit=False):
    """Preserve U/B/minimax/relative/security; replace only G and T.
    On a neutral audit the two independent implementations must agree.
    Head output, not the reference output, is used to compose candidate scores.
    """
    base=list(d['scores']);ids=list(d.get('eligibleFinalists',[0]));inc=max(range(len(base)),key=base.__getitem__);active=tuple(active)
    T.need(inc in ids and set(active)<=set(HEADS) and len(set(active))==len(active) and (d.get('securityEligible') is None or set(ids)<=set(d['securityEligible'])),'STABLE_SECURITY')
    if len(ids)==1:return base,dict(winner=inc,rows=[],mockCalls=0,active=list(active),weights=list(weights))
    trial=d['trialComposition'];T.need(trial['eligible']==ids and not trial['control'],'STABLE_COMPOSITION');components=trial['components'];rel={str(k):v for k,v in (d.get('plannerExperiment') or {}).get('relative',{}).items()};deep={c['index']:c for c in d['finalists']};rows=[];calls=0
    for j,i in enumerate(ids):
        panels=[list(map(float,v)) for h in deep[i]['paths'] for v in D.faculties(h,caps)]
        ops={h:contract(h,panels) for h in HEADS};u,g,b,t,m=(components[k][j] for k in ('utility','geometric','bottleneck','trajectory','minimax'))
        old={'geometric_capability':g,'faculty_trajectory':t};used={}
        for h in HEADS:
            # If inactive the existing neutral mathematical component is retained.
            value=engine(h,ops[h],weights) if h in active else old[h];calls+=h in active
            T.need(type(value) in (int,float) and math.isfinite(value) and 0<=value<=1+1e-12,'STABLE_HEAD_RANGE');used[h]=float(value)
            if audit and tuple(weights)==(1,)*7:T.need(abs(used[h]-old[h])<1e-10,'STABLE_SLOT_PARITY')
        r=.4*float(rel.get(str(i),0.));v=.75*u+.0625*(used[HEADS[0]]+b+used[HEADS[1]]+m)+r
        T.need(abs(base[i]-(.75*u+.0625*(g+b+t+m)+r))<1e-9,'STABLE_NATIVE_SCORE_DRIFT')
        if audit and tuple(weights)==(1,)*7:T.need(abs(v-base[i])<1e-10,'STABLE_VALUE_PARITY')
        rows.append(dict(index=i,operands=ops,used=used,reference=old,value=v))
    winner=max(rows,key=lambda z:(z['value'],z['index']==inc,base[z['index']],-z['index']))['index']
    if audit and tuple(weights)==(1,)*7:T.need(winner==inc,'STABLE_ACTION_PARITY')
    return S.F.selected_scores(base,ids,winner),dict(winner=winner,rows=rows,mockCalls=calls,active=list(active),weights=list(weights))


def archive_check(archive):
    """Source-bound native SC18 campaign decision replay, not constructed fixtures."""
    prefix='evidence/production/';stats=Counter()
    with zipfile.ZipFile(archive) as z:
        def load(n):
            e=json.loads(z.read(n));T.need(e['hash']==C.B.digest(e['payload']),'ARCHIVE_RECEIPT_HASH');return e['payload']
        plan=load(prefix+'plan.json');T.need(plan['schema']==C.P.SCHEMA and plan['runtimeSources']==C.P.source_hashes() and plan['law']==C.B.S.law_hashes(),'ARCHIVE_SOURCE_DRIFT')
        initial=load(prefix+'worlds/small-world/initial.json')['state'];caps={p:[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(3)}
        names=sorted(n for n in z.namelist() if n.startswith(prefix+'worlds/small-world/checkpoints/step-') and n.endswith('.json'));T.need(len(names)==19*plan['spec']['turns'],'ARCHIVE_COVERAGE');s=initial
        for n in names:
            p=load(n);d=p.get('decision')
            if d:
                actor=d['actor'];native=d['selected'];scores,e=score(d,caps[actor//6],audit=True);T.need(d['legalKeys'][e['winner']]==native and scores==d['scores'],'ARCHIVE_SELECTION_PARITY')
                # Recompute each single substitution from the same lawful candidate forecasts.
                for h in HEADS:
                    one,_=score(d,caps[actor//6],active=(h,),audit=True);T.need(one==scores,'ARCHIVE_SINGLE_PARITY')
                stats['decisions']+=1;stats['mockCalls']+=e['mockCalls'];stats['candidateRows']+=len(e['rows']);stats['informative']+=bool(e['rows']);stats['singleSlotDecisions']+=2
                v=C.B.game('current','legal',state=s,actor=actor);T.need(v['keys']==d['legalKeys'],'ARCHIVE_LEGAL_DRIFT');r=C.B.game('current','apply',state=s,actor=actor,key=native,keys=v['keys'],scores=scores,stateHash=v['stateHash']);T.need(r['receipt']==d['receipt'],'ARCHIVE_ACTION_RECEIPT');s=r['state']
            else:s=C.B.game('current','tick',state=s)['state']
            T.need(s==p['state'],'ARCHIVE_STATE_REPLAY');C.B.validate_state(s);stats['replayTransitions']+=1
        return dict(status='PASS',counts=dict(stats),finalStateHash=C.digest(s),archiveSHA256=C.B.S.sha(archive),sourceSHA256=plan['runtimeSources'],law=plan['law'],modelCalls=0)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--archive',type=Path);p.add_argument('--turns',type=int,default=2);p.add_argument('--seed',type=int,default=62027183);p.add_argument('--scenario',choices=C.SCENARIOS,default='peace');a=p.parse_args();T.need(1<=a.turns<=30,'TURN_BOUND');a.root.mkdir(parents=True,exist_ok=False)
    if a.archive:C.B.S.write(a.root/'archive.json',archive_check(a.archive));print('SC23A ARCHIVE PASS',flush=True)
    def scorer(d,caps,actor):
        v,e=score(d,caps,audit=True);return v,e,0
    r=C.campaign(a.root/'native',a.scenario,a.seed,a.turns,4,'stable-mock',planner=S.planner_for('math'),scorer=scorer);C.B.S.write(a.root/'summary.json',dict(status='COMPLETE',report={k:v for k,v in r.items() if k not in ('ticks','finalState')},finalStateHash=C.digest(r['finalState']),productionAdmitted=False,sourceSHA256={Path(__file__).name:C.B.S.sha(__file__),Path(T.__file__).name:C.B.S.sha(T.__file__)},law=C.B.S.law_hashes()))
if __name__=='__main__':main()
