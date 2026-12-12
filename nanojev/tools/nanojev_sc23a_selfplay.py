"""SC23A deterministic all-civilization native self-play and per-position audit.
Same common planner, separate immutable profile per polity; no neural invocation.
"""
from __future__ import annotations
import argparse, json, math
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from copy import deepcopy
from tools import nanojev_sc23a_deterministic as T
S,C=T.S,T.C


def play(root,seed,scenario,turns,profiles,cache=None):
    """Run all 18 institutions with the same head contracts and native law.
    Cache only identical complete state and actor, across matched campaigns.
    It is never keyed by the chosen order, personality or result.
    """
    T.need(len(profiles)==3,'CIVILIZATION_COUNT');profiles=[T.profile(p['probability_levels'],p['preference_weights']) for p in profiles]
    root.mkdir(parents=True,exist_ok=False);g=C.Game();cache={} if cache is None else cache
    counts=Counter();heads=Counter();byciv={str(p):Counter() for p in range(3)};ticks=[];records=[];spec=C.spec_for(seed,turns,4);planner=S.planner_for('probability-math')
    try:
        s=g.call('start',seed=seed,scenario=scenario);initial=deepcopy(s);caps={p:[n['id'] for n in s['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(3)}
        C.B.S.write(root/'initial.json',initial)
        with (root/'records.jsonl').open('w',encoding='utf-8') as f:
            def record(r):records.append(r);f.write(C.encoded(r)+'\n');f.flush()
            for turn in range(turns):
                for actor in [(i+turn)%18 for i in range(18)]:
                    civ=actor//6;person=profiles[civ];k=(C.digest(s),actor);w=SimpleNamespace(variant='current',state=s,actor=actor,initial_capitals=caps,spec=spec)
                    if k not in cache:cache[k]=planner(w,None);counts['plannerCalls']+=1
                    else:counts['cacheHits']+=1
                    view,d=deepcopy(cache[k]);keys=view['keys'];neutral,nr=T.score(d,caps[civ],T.NEUTRAL,audit=True)
                    # Actual single-head substitutions against identical state; exact neutral parity must hold.
                    for h in T.HEADS:
                        one,rec=T.score(d,caps[civ],T.NEUTRAL,active=(h,),audit=True);T.need(one==neutral,'SINGLE_SLOT_ACTION_PARITY');counts['singleSlotCalls']+=rec['mockCalls']
                    scores,e=T.score(d,caps[civ],person,audit=True);winner=max(range(len(scores)),key=scores.__getitem__)
                    T.need(e['winner']==winner and winner in d.get('eligibleFinalists',[0]),'SELECTION')
                    counts['mockCalls']+=e['mockCalls'];byciv[str(civ)]['mockCalls']+=e['mockCalls'];byciv[str(civ)]['decisions']+=1
                    changed=winner!=nr['winner'];counts['personalityOverrides']+=changed;byciv[str(civ)]['personalityOverrides']+=changed
                    # Native Taguchi differential qualification on all eligible alternatives.
                    if e['rows']:
                        for row in e['rows']:
                            i=row['index'];heads.update(T.HEADS)
                            design=T.qualify_design(d['sc22'],i);counts['nativeDesignRows']+=len(design);counts['nativeDesignOutputs']+=2*len(design)
                            # Capture only compact outputs, never a neural prediction or expected value supplied as input.
                            row['design']=design
                        counts['evaluatedDecisions']+=1;byciv[str(civ)]['evaluatedDecisions']+=1
                    else:counts['forced']+=1
                    r=C.B.game('current','apply',state=s,actor=actor,key=keys[winner],keys=keys,scores=scores,stateHash=view['stateHash']);s=r['state'];C.B.validate_state(s)
                    record(dict(kind='action',actor=actor,key=keys[winner],keys=keys,scores=scores,receipt=r['receipt'],detail=dict(eligible=d.get('eligibleFinalists',[0]),securityEligible=d.get('securityEligible'),profile=person,neutralWinner=keys[nr['winner']],experimental=e)))
                    for p in range(3):byciv[str(p)]['capitalLossCheckpoints']+=not all(s['systems'][i]['owner']==p for i in caps[p])
                r=C.B.game('current','tick',state=s);s=r['state'];C.B.validate_state(s);ticks.append(r['summary']);record(dict(kind='tick',summary=r['summary']))
                for p in range(3):byciv[str(p)]['capitalLossCheckpoints']+=not all(s['systems'][i]['owner']==p for i in caps[p])
                print('SC23A SELFPLAY',root.name,turn+1,'totals',r['summary']['totals'],flush=True)
        T.need(C.replay(initial,records)==s,'NATIVE_REPLAY');T.need(s['metrics']['invalid']==0,'INVALID_ORDERS')
        out=dict(status='COMPLETE',seed=seed,scenario=scenario,turns=turns,profiles=profiles,modelCalls=0,replayTransitions=len(records),final=ticks[-1]['totals'],finalStateHash=C.digest(s),counts=dict(counts),headCalls=dict(heads),byCivilization={k:dict(v) for k,v in byciv.items()},productionAdmitted=False)
        C.B.S.write(root/'report.json',out);return out
    finally:g.close()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--seed',type=int,default=62027191);p.add_argument('--scenario',choices=C.SCENARIOS,default='peace');p.add_argument('--turns',type=int,default=1);a=p.parse_args();T.need(1<=a.turns<=30,'TURN_BOUND');a.root.mkdir(parents=True,exist_ok=False)
    C.B.S.write(a.root/'plan.json',dict(schema='sc23a.selfplay.v1',law=C.B.S.law_hashes(),sources={str(x.name):C.B.S.sha(x) for x in (Path(__file__),Path(T.__file__),Path(S.__file__),Path(T.M.__file__),Path(T.P.__file__),Path(T.A.__file__))}|C.P.source_hashes()|S.X.source_hashes(),productionAdmitted=False))
    cache={};neutral=play(a.root/'neutral',a.seed,a.scenario,a.turns,[T.NEUTRAL]*3,cache);people=play(a.root/'personalities',a.seed,a.scenario,a.turns,[T.PROFILES[n] for n in ('security','expansion','commerce')],cache);C.B.S.write(a.root/'summary.json',dict(status='COMPLETE',reports=[neutral,people],productionAdmitted=False))
if __name__=='__main__':main()
