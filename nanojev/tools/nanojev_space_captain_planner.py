"""SC18: bounded capital-security selection on the SC14B atomic authority.
Historical authorities remain byte-identical. No neural or experimental relative,
reconnaissance, enemy-intent or economic-observation scoring is admitted.
"""
from __future__ import annotations
import argparse
import json
import subprocess
from pathlib import Path
from tools import nanojev_sc14b_experiment as B

S, RP, RUN, T = B.S, B.RP, B.RUN, B.T
require, digest = B.require, B.digest
SCHEMA = 'sc18.space-captain.atomic-security.v1'
POLICY = 'SC18/75-25/v3/security-tier/math'
BRIDGE = Path(__file__).with_name('space_captain_security.js')


def source_hashes():
    return B.source_hashes() | {Path(__file__).name:S.sha(__file__), BRIDGE.name:S.sha(BRIDGE)}


def validate_spec(spec):
    B.validate_spec(spec)
    require(spec['plannerRevision']=='SC18' and spec['mathOnly'] and spec['neuralInfluence']==0 and
            spec['policies']=={str(i):POLICY for i in range(B.POLITIES)} and spec['securityBound']==12,'SC18_SPEC_DRIFT')


def plan_for(seed,turns,base,width):
    p=B.plan_for(seed,turns,base,0.,width)
    p.update(schema=SCHEMA,runner=S.sha(__file__),runtimeSources=source_hashes(),securityBridge=S.sha(BRIDGE))
    p['spec'].update(plannerRevision='SC18',policies={str(i):POLICY for i in range(B.POLITIES)},securityBound=12)
    validate_spec(p['spec']);return p


def forecast(state,actor,caps,width):
    p=subprocess.run(['node',str(BRIDGE)],input=json.dumps(dict(op='plan',variant='current',state=state,
                     actor=actor,capitalIDs=caps,width=width),allow_nan=False),encoding='utf-8',capture_output=True,timeout=900)
    require(p.returncode==0,'SC18_FORECAST_REFUSED: '+p.stderr[-6000:]);return json.loads(p.stdout)


def security_tier(e,keys):
    rows=e['rows'];qs=e['qs']
    require(e['bound']==12 and e['caps'] and len(set(e['caps']))==len(e['caps']) and
            len(qs)==len(set(qs)) and len(rows)==len(keys),'SC18_ENVELOPE_SHAPE')
    require(all(type(e['stats'][k]) is int and e['stats'][k]>=0 for k in ('orders','ticks')),'SC18_ENVELOPE_COUNTS')
    for i,row in enumerate(rows):
        require(row['i']==i and row['key']==keys[i] and [r['q'] for r in row['risks']]==qs,'SC18_ENVELOPE_ROOT_DRIFT')
        risks=row['risks'];joint=row['joint']
        require((joint is not None)==(len(qs)>1) and (joint is None or joint['q']==qs),'SC18_COALITION_DRIFT')
        for r in risks+([joint] if joint else []):
            require(type(r['safe']) is int and r['safe'] in (0,1) and ((r['witness'] is None)==bool(r['safe'])),'SC18_WITNESS_DRIFT')
        require(row['losses']==sum(not r['safe'] for r in risks) and row['jointLoss']==int(joint is not None and not joint['safe']),'SC18_LOSS_DRIFT')
    best=min((r['jointLoss'],r['losses']) for r in rows)
    return [r['i'] for r in rows if (r['jointLoss'],r['losses'])==best]


def compose_plan(p,keys,caps,spec):
    original=p['originalIndices'];indices=p['selection']['indices'];deep=p['deep'];e=p['security']
    require(len(original)<=spec['width']+1 and 0 in original and len(set(original))==len(original) and
            indices[:len(original)]==original and indices==[c['index'] for c in deep] and
            len(set(indices))==len(indices) and all(type(i) is int and 0<=i<len(keys) for i in indices),'SC18_SCREEN_DRIFT')
    allowed=security_tier(e,keys) if e is not None else list(range(len(keys)))
    extras=[] if any(i in allowed for i in original) else sorted(allowed,key=lambda i:(-p['short'][i],i))[:2]
    require(indices[len(original):]==extras and all(p['selection']['reason'][str(i)]=='security' for i in extras),'SC18_PROMOTION_DRIFT')
    base=dict(p,deep=deep[:len(original)],selection=dict(p['selection'],indices=original,
              reason={k:v for k,v in p['selection']['reason'].items() if int(k) in original}))
    ordinary=B.compose_forecast(base,keys,caps,spec,None)
    d=B.compose_forecast(p,keys,caps,spec,None) if extras else ordinary
    finalists=[c for c in deep if c['index'] in allowed];require(finalists,'SC18_EMPTY_SECURITY_FRONTIER')
    eligible=[finalists[j]['index'] for j in B.R.eligible_finalists(finalists)]
    if eligible!=d['eligibleFinalists']:
        dd=dict(d,finalists=finalists,deepMathScores=[c['score'] for c in finalists],eligibleFinalists=eligible)
        trial=B.C.compose(dd,caps,spec['compositionControl'])
        d=dict(d,eligibleFinalists=eligible,trialComposition=trial)
        scores=B.C.selection(d,trial);floor=min(trial['values'])-1
        d['scores']=[float(x if i in eligible else min(x,floor)) for i,x in enumerate(scores)]
    winner=max(range(len(keys)),key=d['scores'].__getitem__);require(winner in eligible,'SC18_SELECTION_OUTSIDE_SECURITY_TIER')
    chosen=next(c for c in deep if c['index']==winner)
    return dict(d,selectedPlan=[{'hypothesis':k,'responseHypothesis':h['responseHypothesis'],
                'conditionalOrders':h['orders'],'potential':h['values']} for k,h in enumerate(chosen['paths'])],
                goal=POLICY,security=e,securityEligible=allowed if e is not None else None,
                originalIndices=original,ordinarySelected=keys[max(range(len(keys)),key=ordinary['scores'].__getitem__)],securityPromotions=extras)


def infer(w,model):
    require(model is None and w.spec['mathOnly'],'SC18_MATH_ONLY')
    view=B.game(w.variant,'legal',state=w.state,actor=w.actor);keys=view['keys']
    if len(keys)==1:return view,{'scores':[0.],'modelCalls':0,'appliedPolicy':'forced'}
    caps=w.initial_capitals[w.actor//6];p=forecast(w.state,w.actor,caps,w.spec['width'])
    require(p['keys']==keys and p['stateHash']==view['stateHash'],'SC18_PLANNER_ROOT_DRIFT')
    return view,compose_plan(p,keys,caps,w.spec)


class Store(B.Store):
    """Reuse the SC14B sealed chain and check the versioned selection receipt."""
    def __init__(self,root,lab=RP.LAB,mode='replay'):
        self.root,self.lab,self.mode=Path(root).resolve(),Path(lab).resolve(),mode
        e=RP.envelope(self.root/'plan.json');self.plan=e['payload']
        require(self.plan['schema']==SCHEMA and e['binding']==digest(self.plan),'SC18_PLAN_DRIFT')
        require(self.plan['law']==S.law_hashes(self.lab) and self.plan['runtimeSources']==source_hashes() and
                self.plan['runner']==S.sha(__file__) and self.plan['bridge']==S.sha(B.BRIDGE) and
                self.plan['securityBridge']==S.sha(BRIDGE),'SC18_SOURCE_DRIFT')
        validate_spec(self.plan['spec']);pre=RP.read(self.root/'topology-preflight.json')
        require(digest(pre)==self.plan['preflightDigest'] and pre['status']=='PASS' and pre['initialHash']==self.plan['preflightInitialHash'],'SC18_PREFLIGHT_DRIFT')
        initial=RP.envelope(self.root/'worlds'/RUN/'initial.json')['payload']
        require(initial['stateHash']==pre['initialHash'],'SC18_INITIAL_PREFLIGHT_DRIFT');B.validate_initial(initial['state'])
        self.caps={p:[n['id'] for n in initial['state']['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(B.POLITIES)}

    def verify_action(self,item,state,spec,t,actor,i):
        d=item['decision'];keys=d['legalKeys']
        self.verify_basic(item,state,dict(spec,width=spec['width']+2),t,actor,i)
        if len(keys)==1:
            require(d['modelCalls']==0 and d['appliedPolicy']=='forced' and d['scores']==[0.],'SC18_FORCED_DRIFT');return
        p={'originalIndices':d['originalIndices'],'security':d['security'],'selection':d['nomination'],
           'deep':d['finalists'],'short':d['shortScores'],'unassisted':d['unassistedTrajectories'],
           'rootFaculties':d['rootFaculties'],'rootLocalRunway':d['rootLocalRunway'],
           'localRunwayKeys':d['localRunwayKeys'],'tradeScreen':d['tradeScreen'],'observationHash':d['observationHash']}
        require(state['actors'][actor]['role']=='military' or p['security'] is None,'SC18_NONMILITARY_SECURITY')
        expected=compose_plan(p,keys,self.caps[actor//6],spec)
        require(all(digest(d[k])==digest(v) for k,v in expected.items()),'SC18_DECISION_RECEIPT_DRIFT')


class World(B.World):
    """SC14B action, tick, schedule and commit methods are inherited unchanged."""
    def __init__(self,root,plan):
        self.root,self.plan,self.spec=Path(root).resolve(),plan,plan['spec'];self.variant=self.spec['variant']
        self.folder=self.root/'worlds'/RUN/'checkpoints'
        initial=B.game(self.variant,'start',seed=self.spec['seed']);B.validate_initial(initial['state'])
        require(initial['stateHash']==plan['preflightInitialHash'],'SC18_INITIAL_PREFLIGHT_DRIFT')
        S.sealed(self.root/'plan.json',digest(plan),plan);self.folder.mkdir(parents=True,exist_ok=True)
        self.binding=digest({'plan':digest(plan),'spec':self.spec,'initial':digest(initial)})
        S.sealed(self.folder.parent/'initial.json',self.binding,initial)
        store=Store(root);data=store.load(RUN);self.step,self.state=data['verifiedSteps'],data['frames'][-1]['state']
        self.initial_capitals=store.caps;self.calls=sum(f.get('decision',{}).get('modelCalls',0) for f in data['frames'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--base',type=Path,default=S.BASE)
    p.add_argument('--seed',type=int,default=62027018);p.add_argument('--turns',type=int,default=12);p.add_argument('--width',type=int,default=4)
    p.add_argument('--neural-influence',type=float,choices=(0.,),default=0.);p.add_argument('--verify',action='store_true');a=p.parse_args(argv)
    root=a.root.resolve();base=a.base.resolve()
    if a.verify:
        data=Store(root).load(RUN);require(data['complete'],'SC18_INCOMPLETE_RECORDING')
        print(json.dumps({'root':str(root),'status':'COMPLETE','verifiedSteps':data['verifiedSteps'],'modelCalls':0}),flush=True);return 0
    require(1<=a.turns<=30 and 1<=a.width<=12 and -(2**31)<=a.seed<2**31,'SC18_BOUNDS')
    for name in S.SOURCE_NAMES:
        src=(base/name).resolve();require(root!=src and root not in src.parents and src not in root.parents,'Output overlaps historical source')
    from tools.nanojev_sc08_set1_honest_smoke import lock
    with lock(root):
        try:
            pre=B.game('current','preflight',seed=a.seed);require(pre['status']=='PASS' and len(pre['checks'])==B.ACTORS and pre['tick']==1,'SC18_PREFLIGHT_INCOMPLETE')
            prepath=root/'topology-preflight.json'
            if prepath.exists():require(RP.read(prepath)==pre,'SC18_PREFLIGHT_RESUME_DRIFT')
            else:S.write(prepath,pre)
            plan=plan_for(a.seed,a.turns,base,a.width);plan.update(preflightInitialHash=pre['initialHash'],preflightDigest=digest(pre))
            w=World(root,plan);session=S.Session(w,'sim',base,model_factory=T.no_model,scorer=infer)
            session.worker();require(w.complete and not session.error,session.error or 'SC18_INCOMPLETE');data=Store(root).load(RUN)
            result={'root':str(root),'verifiedSteps':data['verifiedSteps'],'turns':w.state['t'],'metrics':w.state['metrics'],
                    'population':sum(n['population'] for n in w.state['systems']),'modelCalls':w.calls,
                    'polities':[{'id':p['id'],'name':p['name'],'systems':sum(n['owner']==p['id'] for n in w.state['systems']),
                                'population':sum(n['population'] for n in w.state['systems'] if n['owner']==p['id'])} for p in w.state['polities']]}
            S.write(root/'summary.json',result);print('SC18 COMPLETE',json.dumps(result),flush=True)
        except Exception as e:
            if not (root/'failure.json').exists():
                import traceback
                S.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()})
            raise
    return 0

if __name__=='__main__':raise SystemExit(main())
