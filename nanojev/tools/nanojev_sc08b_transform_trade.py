"""SC08 policy refinement, with V1 transitions, session, and replay contracts."""
from __future__ import annotations
import argparse
import json
import math
import subprocess
import time
from pathlib import Path
from tools import nanojev_sc08b_transform as T

S, RP, RUN = T.S, T.RP, T.RUN
require, digest = T.require, T.digest
BRIDGE = Path(__file__).with_name('sc08b_transform_trade.js')
SCHEMA = 'sc08.transform.small-world.v3'
INFLUENCES = (0., 2.5, 5., 10.)


def game(variant, op, **kwargs):
    if op != 'plan':
        return T.game(variant, op, **kwargs)
    p = subprocess.run(['node', str(BRIDGE)], input=json.dumps(dict(op=op, variant=variant, **kwargs), allow_nan=False),
                       encoding='utf-8', capture_output=True, timeout=300)
    require(p.returncode == 0, 'TRADE_PLANNER_REFUSED: ' + p.stderr[-4000:])
    return json.loads(p.stdout)


def plan_for(variant, seed, turns, mode, base, math_only, width, influence=5.):
    require(influence in INFLUENCES, 'Invalid neural influence')
    math_only = bool(math_only or influence == 0 or mode == 'player')
    p = T.plan_for(variant, seed, turns, mode, base, math_only, width)
    p.update(schema=SCHEMA, bridge=S.sha(BRIDGE), runner=S.sha(__file__))
    p['runtimeSources'].update({'sc08b_transform_game.js': S.sha(T.BRIDGE),
                                'nanojev_sc08b_transform.py': S.sha(T.__file__)})
    p['spec'].update(plannerRevision=3, neuralInfluence=0. if math_only else influence)
    return p


class Store(T.Store):
    def __init__(self, root, lab=RP.LAB, mode='replay'):
        self.root, self.lab, self.mode = Path(root).resolve(), Path(lab).resolve(), mode
        require((self.root/'plan.json').is_file(), f'No refined recording at {self.root}; run simulation first')
        p = RP.envelope(self.root/'plan.json')
        self.plan = p['payload']
        require(self.plan['schema'] == SCHEMA and p['binding'] == digest(self.plan), 'Not a sealed refined plan')
        require(self.plan['law'] == S.law_hashes(self.lab), 'Recorded game-law source differs')
        require(self.plan['bridge'] == S.sha(BRIDGE) and self.plan['runtimeSources']['sc08b_transform_game.js'] == S.sha(T.BRIDGE), 'Recorded planner/experimental law differs')
        require(self.plan['spec']['variant'] in ('current','restructured'), 'Invalid variant')

    def verify_action(self, item, state, spec, t, actor, i):
        super().verify_action(item,state,spec,t,actor,i)
        d=item['decision']
        if 'finalists' in d:
            raw=d['deepMathScores']; adj=d['deepAdjustedScores']; ids=[x['index'] for x in d['finalists']]
            require(len(raw)==len(adj)==len(ids) and all(math.isfinite(x) for x in raw+adj), 'Invalid trajectory score receipt')
            require(all(abs(a-b)<=.025*spec['neuralInfluence']/10/2+1e-10 for a,b in zip(raw,adj)), 'Neural bound exceeded')
            eligible=eligible_finalists(d['finalists'])
            require(d['eligibleFinalists']==[ids[j] for j in eligible] and d['legalKeys'].index(d['selected']) in d['eligibleFinalists'], 'Dominated selection')


class World(T.World):
    def __init__(self, root, plan):
        self.root,self.plan,self.spec=Path(root),plan,plan['spec']
        self.variant=self.spec['variant']; self.folder=self.root/'worlds'/RUN/'checkpoints'
        S.sealed(self.root/'plan.json',digest(plan),plan)
        self.folder.mkdir(parents=True,exist_ok=True)
        initial=T.game(self.variant,'start',seed=self.spec['seed'])
        self.binding=digest({'plan':digest(plan),'spec':self.spec,'initial':digest(initial)})
        S.sealed(self.folder.parent/'initial.json',self.binding,initial)
        data=Store(root).load(RUN)
        self.step,self.state=data['verifiedSteps'],data['frames'][-1]['state']
        self.initial_capitals={p:[n['id'] for n in initial['state']['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)}
        self.calls=sum(f.get('decision',{}).get('modelCalls',0) for f in data['frames'])

    def manual(self,key=None):
        if key is not None:return super().manual(key)
        started=time.monotonic();require(self.actor is not None and self.spec['mode']=='player','Not player turn')
        view,d=infer(self,None)
        if d['appliedPolicy']=='forced':d['appliedPolicy']='trajectory-math'
        self.action(view,d,'delegated',started)
        if self.actor is None and not self.complete:self.tick()


def dominance_vector(candidate):
    # Compare like-for-like scenarios and checkpoints; include raw retention
    # and population, which can otherwise disappear in saturated ratios.
    values=[]
    for h in candidate['paths']:
        require(len(h['vectors'])==len(h['trace'])-1==4,'Invalid dominance path')
        for v,m in zip(h['vectors'],h['trace'][1:]):
            values.extend(v)
            values.extend(m[k] for k in ('minCapitalHeld','minTerritory','capitalPopulation','population','capitalFood','capitalEnergy','capitalFleet','fleet','capacity'))
    require(values and all(math.isfinite(x) for x in values),'Invalid dominance vector')
    return values


def eligible_finalists(finalists):
    vs=[dominance_vector(c) for c in finalists]
    require(vs and len({len(v) for v in vs})==1,'Incompatible dominance vectors')
    eps=1e-10
    def dominates(a,b):
        return all(x>=y-eps for x,y in zip(a,b)) and any(x>y+eps for x,y in zip(a,b))
    return [i for i,v in enumerate(vs) if not any(j!=i and dominates(w,v) for j,w in enumerate(vs))]


def infer(world,model):
    actor=world.actor;view=T.game(world.variant,'legal',state=world.state,actor=actor);keys=view['keys']
    if len(keys)==1:return view,{'scores':[0.], 'modelCalls':0,'appliedPolicy':'forced'}
    p=game(world.variant,'plan',state=world.state,actor=actor,capitalIDs=world.initial_capitals[actor//6],width=world.spec['width'])
    require(p['keys']==keys and p['stateHash']==view['stateHash'],'Planner root drift')
    finalists=p['deep'];idx=[x['index'] for x in finalists];short=p['short'];raw=[x['score'] for x in finalists]
    eligible=eligible_finalists(finalists);require(eligible,'Empty nondominated frontier')
    influence=world.spec['neuralInfluence'];adjusted=raw[:];calls=0;neural={'status':'MATH_ONLY'};applied='trajectory-math'
    if model is not None and influence>0:
        import numpy as np
        _,_,B4,cap=model
        # Retain the frozen, qualified prompt representation. Dominance and
        # selection use richer mathematics; no new unqualified neural task.
        x=np.asarray([[B4.D.faculties(h,world.initial_capitals[actor//6]) for h in c['paths']] for c in finalists])
        require(x.shape==(len(idx),2,4,7) and np.isfinite(x).all(),'Invalid trajectory faculties')
        geo=B4.S.panels(x)['geometric'].mean((1,2));gate=B4.E.discrimination(geo,idx.index(0))
        neural={'status':'NONDISCRIMINATING','gate':gate};applied='trajectory-math-nondiscriminating'
        if gate['pass'] and len(eligible)>1:
            rows=B4.wide_rows([keys[i] for i in idx],x)
            for _,_,prompt in rows:cap.N.native_ids(cap.h.tok,prompt,[],0,special=True,max_length=cap.context)
            start=cap.calls
            _,detail,_,hashes=cap.score({'candidates':[{'key':keys[i]} for i in idx]},'A',rows,None)
            wide=B4.W.finite(detail['wide'],len(idx));ranks=B4.S.ranks(wide)
            adjusted=[float(a+.025*(influence/10)*(r-.5)) for a,r in zip(raw,ranks)]
            calls=cap.calls-start;applied='trajectory-Wide-bounded'
            neural={'status':'APPLIED','gate':gate,'wide':wide.tolist(),'ranks':ranks.tolist(),'prompts':rows,'tokenHashes':hashes,'faculties':x.tolist()}
    floor=min(adjusted)-2;scores=[floor+float(x) for x in short]
    for j in eligible:scores[idx[j]]=adjusted[j]
    winner=max(range(len(keys)),key=scores.__getitem__);chosen=finalists[idx.index(winner)]
    require(idx.index(winner) in eligible,'Dominated/nonfinalist selection')
    return view,{'scores':scores,'shortScores':short,'unassistedTrajectories':p['unassisted'],'rootFaculties':p['rootFaculties'],
                 'rootLocalRunway':p['rootLocalRunway'],'localRunwayKeys':p['localRunwayKeys'],
                 'tradeScreen':p['tradeScreen'],'nomination':p['selection'],'finalists':finalists,'deepMathScores':raw,'deepAdjustedScores':adjusted,
                 'eligibleFinalists':[idx[j] for j in eligible],'observationHash':p['observationHash'],'modelCalls':calls,
                 'appliedPolicy':applied,'neuralStatus':neural['status'],'neural':neural,
                 'goal':'Preserve differentiated strategic opportunities, bilateral trade surplus and recurring resource coverage',
                 'selectedPlan':[{'hypothesis':k,'responseHypothesis':h['responseHypothesis'],'conditionalOrders':h['orders'],'potential':h['values']} for k,h in enumerate(chosen['paths'])]}


class Session(S.Session):
    def worker(self):
        super().worker()
        if self.world.complete:
            print(f'SC08 SIMULATION COMPLETE: {self.world.spec["turns"]} turns, {self.world.calls} model calls. Replay server remains active; Ctrl+C to exit.',flush=True)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--version',choices=['current','restructured'],default='current')
    modes=p.add_mutually_exclusive_group();modes.add_argument('--sim','-sim',action='store_true');modes.add_argument('--replay','-replay',action='store_true')
    p.add_argument('--math-only',action='store_true');p.add_argument('--neural-influence',type=float,choices=INFLUENCES,default=5.)
    p.add_argument('--seed',type=int,default=62027015);p.add_argument('--turns',type=int,default=6);p.add_argument('--width',type=int,default=4)
    p.add_argument('--base',type=Path,default=S.BASE);p.add_argument('--root',type=Path);p.add_argument('--port',type=int,default=0);p.add_argument('--no-browser',action='store_true')
    a=p.parse_args(argv);mode='replay' if a.replay else 'sim' if a.sim else 'player';base=a.base.resolve()
    math_only=a.math_only or a.neural_influence==0; suffix='-math' if math_only else '' if a.neural_influence==5 else f'-wide{a.neural_influence:g}'
    label='player' if mode=='player' else 'sim';root=(a.root or base/f'SC08-transform-{a.version}-{label}{suffix}-03').resolve()
    if mode=='replay':
        if not (root/'plan.json').is_file():p.error(f'No recording: {root}. Run matching -Sim first or specify -Root.')
        return S.serve(Store(root),None,a.port,a.no_browser)
    require(1<=a.turns<=30 and 1<=a.width<=12 and -(2**31)<=a.seed<2**31,'Invalid experiment bounds')
    for name in S.SOURCE_NAMES:
        src=(base/name).resolve();require(root!=src and root not in src.parents and src not in root.parents,'Output overlaps historical source')
    from tools.nanojev_sc08_set1_honest_smoke import lock
    with lock(root):
        plan=plan_for(a.version,a.seed,a.turns,mode,base,math_only,a.width,a.neural_influence);world=World(root,plan)
        factory=T.no_model if plan['spec']['mathOnly'] else S.frozen_model
        return S.serve(Store(root,mode=mode),Session(world,mode,base,model_factory=factory,scorer=infer),a.port,a.no_browser)


if __name__=='__main__':raise SystemExit(main())
