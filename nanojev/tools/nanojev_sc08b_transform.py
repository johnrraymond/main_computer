"""Two isolated experimental Space Captain versions, with the existing live/replay UI."""
from __future__ import annotations
import argparse
import json
import math
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from tools import nanojev_sc08b_smoke as S

SCHEMA = 'sc08.transform.small-world.v1'
BRIDGE = Path(__file__).with_name('sc08b_transform_game.js')
RUN = S.RUN
require, digest, RP = S.require, S.digest, S.RP


def game(variant, op, **kwargs):
    p = subprocess.run(['node', str(BRIDGE)], input=json.dumps(dict(op=op, variant=variant, **kwargs), allow_nan=False),
                       encoding='utf-8', capture_output=True, timeout=300)
    require(p.returncode == 0, 'TRANSFORM_AUTHORITY_REFUSED: ' + p.stderr[-4000:])
    return json.loads(p.stdout)


def plan_for(variant, seed, turns, mode, base, math_only, width):
    p = S.plan_for(seed, turns, 'sim' if mode == 'sim' and not math_only else 'player', base)
    p.update(schema=SCHEMA, bridge=S.sha(BRIDGE), runner=S.sha(__file__))
    p['runtimeSources'].update({n: S.sha(BRIDGE.with_name(n)) for n in (
        'sc08b_smoke_game.js', 'nanojev_sc08b_smoke.py', 'sc08b_gs04b3c.js', 'sc08b_gs04b3a.js',
        'nanojev_sc08b_replay.py', 'sc08b_replay.js')})
    policy = 'trajectory-math' if math_only or mode == 'player' else 'trajectory-Wide-bounded'
    p['spec'].update(variant=variant, mode=mode, mathOnly=bool(math_only or mode == 'player'), width=width,
                     policies={str(i): policy for i in range(2)})
    return p


class Store(S.SmokeStore):
    def __init__(self, root, lab=RP.LAB, mode='replay'):
        self.root, self.lab, self.mode = Path(root).resolve(), Path(lab).resolve(), mode
        p = RP.envelope(self.root/'plan.json')
        self.plan = p['payload']
        require(self.plan['schema'] == SCHEMA and p['binding'] == digest(self.plan), 'Not a sealed transform plan')
        require(self.plan['law'] == S.law_hashes(self.lab), 'Recorded game-law source differs')
        require(self.plan['bridge'] == S.sha(BRIDGE), 'Recorded experimental law differs')
        require(self.plan['spec']['variant'] in ('current', 'restructured'), 'Invalid variant')

    def verify_action(self, item, state, spec, t, actor, i):
        d, r = item['decision'], item['decision']['receipt']
        require(item['kind']=='action' and state['t']==t and d['turn']==t+1 and
                d['actor']==r['actor']==actor and r['authority']=='SC07AB' and r['invariants'] is True and
                d['selected']==r['key'] and d['policy']==spec['policies'][str(actor//6)] and
                state['acted']==[(j+t)%12 for j in range((i-1)%S.STRIDE+1)], f'Invalid decision receipt {i}')
        keys, scores = d['legalKeys'], d['scores']
        require(keys and len(keys)==len(set(keys))==len(scores) and all(math.isfinite(x) for x in scores) and
                keys[max(range(len(scores)),key=scores.__getitem__)]==d['selected'], f'Invalid score vector {i}')
        require(type(d['modelCalls']) is int and d['modelCalls']>=0, 'Invalid call count')
        allowed = ('forced','trajectory-math','trajectory-Wide-bounded','trajectory-math-nondiscriminating') if spec['mode']=='sim' else ('player','trajectory-math')
        require(d['appliedPolicy'] in allowed, 'Unexpected transform policy')
        require((d['source'] in ('forced','inferred') if spec['mode']=='sim' else d['source'] in ('player','delegated')), 'Unexpected source')
        require(not spec['mathOnly'] or d['modelCalls']==0, 'Math control ran neural model')
        if d['source']=='forced': require(len(keys)==1 and d['modelCalls']==0,'Invalid forced receipt')
        if d.get('shortScores') is not None:
            require(len(d['shortScores'])==len(keys) and all(math.isfinite(x) for x in d['shortScores']), 'Missing root evaluation')
            ids=[x['index'] for x in d['finalists']]
            require(len(ids)==len(set(ids)) and all(0<=j<len(keys) for j in ids) and 0 in ids and keys.index(d['selected']) in ids, 'Invalid finalist selection')
            require(len(ids)<=spec['width']+1, 'Search width exceeded')

    def load(self, run):
        result = super().load(run)
        # Render only the selected prospective orders, not the entire search tree.
        for f in result['frames']:
            if f['kind']!='action': continue
            d = RP.envelope(self.world(run)/'checkpoints'/f"step-{f['step']:08d}.json", result['binding'])['payload']['decision']
            f['decision']['goal'] = d.get('goal')
            f['decision']['selectedPlan'] = d.get('selectedPlan')
            f['decision']['planEvents'] = {'variant':self.plan['spec']['variant'],'finalists':len(d.get('finalists',[])), 'neuralStatus':d.get('neuralStatus')}
        return result

    def html(self):
        return super().html().replace('<title>', '<title>SC08 '+self.plan['spec']['variant']+' — ', 1)


class World(S.World):
    def __init__(self, root, plan):
        self.root,self.plan,self.spec=Path(root),plan,plan['spec']
        self.variant=self.spec['variant']
        self.folder=self.root/'worlds'/RUN/'checkpoints'
        S.sealed(self.root/'plan.json',digest(plan),plan)
        self.folder.mkdir(parents=True,exist_ok=True)
        initial=game(self.variant,'start',seed=self.spec['seed'])
        self.binding=digest({'plan':digest(plan),'spec':self.spec,'initial':digest(initial)})
        S.sealed(self.folder.parent/'initial.json',self.binding,initial)
        data=Store(root).load(RUN)
        self.step,self.state=data['verifiedSteps'],data['frames'][-1]['state']
        self.initial_capitals={p:[n['id'] for n in initial['state']['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)}
        self.calls=sum(f.get('decision',{}).get('modelCalls',0) for f in data['frames'])

    def tick(self):
        require(self.actor is None and not self.complete,'Tick not ready')
        r=game(self.variant,'tick',state=self.state)
        self.commit({'kind':'tick','measurement':{'summary':r['summary']}},r['state'])

    def action(self, view, decision, source, started):
        actor=self.actor;keys=view['keys'];scores=[float(x) for x in decision['scores']]
        require(actor is not None and keys and len(keys)==len(scores) and all(math.isfinite(x) for x in scores),'Invalid complete score vector')
        selected=keys[max(range(len(keys)),key=scores.__getitem__)]
        r=game(self.variant,'apply',state=self.state,actor=actor,key=selected,keys=keys,scores=scores,stateHash=view['stateHash'])
        d=dict(decision,scores=scores,actor=actor,turn=self.state['t']+1,policy=self.spec['policies'][str(actor//6)],source=source,selected=selected,
               legalKeys=keys,receipt=r['receipt'],numericCandidateEvaluations=len(keys),decisionSeconds=time.monotonic()-started)
        self.commit({'kind':'action','decision':d},r['state'])

    def manual(self,key=None):
        started=time.monotonic();require(self.actor is not None and self.spec['mode']=='player','Not player turn')
        if key is None:
            view,d=infer(self,None)
            if d['appliedPolicy']=='forced':d['appliedPolicy']='trajectory-math'
        else:
            view=game(self.variant,'legal',state=self.state,actor=self.actor);require(key in view['keys'],'Illegal player order')
            d={'scores':[int(k==key) for k in view['keys']],'modelCalls':0,'appliedPolicy':'player'}
        self.action(view,d,'delegated' if key is None else 'player',started)
        if self.actor is None and not self.complete:self.tick()


def infer(world, model):
    actor=world.actor
    view=game(world.variant,'legal',state=world.state,actor=actor)
    keys=view['keys']
    if len(keys)==1:return view,{'scores':[0.], 'modelCalls':0,'appliedPolicy':'forced'}
    p=game(world.variant,'plan',state=world.state,actor=actor,capitalIDs=world.initial_capitals[actor//6],width=world.spec['width'])
    require(p['keys']==keys and p['stateHash']==view['stateHash'],'Planner root drift')
    finalists=p['deep']; idx=[x['index'] for x in finalists]; short=p['short']; raw=[x['score'] for x in finalists]
    adjusted=raw[:];calls=0;neural={'status':'MATH_ONLY'};applied='trajectory-math'
    if model is not None:
        import numpy as np
        G,H,B4,cap=model
        x=np.asarray([[B4.D.faculties(h,world.initial_capitals[actor//6]) for h in c['paths']] for c in finalists])
        require(x.shape==(len(idx),2,4,7) and np.isfinite(x).all(),'Invalid trajectory faculties')
        geo=B4.S.panels(x)['geometric'].mean((1,2));gate=B4.E.discrimination(geo,idx.index(0))
        neural={'status':'NONDISCRIMINATING','gate':gate}
        applied='trajectory-math-nondiscriminating'
        if gate['pass']:
            rows=B4.wide_rows([keys[i] for i in idx],x)
            for _,_,prompt in rows:cap.N.native_ids(cap.h.tok,prompt,[],0,special=True,max_length=cap.context)
            start=cap.calls
            _,detail,_,hashes=cap.score({'candidates':[{'key':keys[i]} for i in idx]},'A',rows,None)
            wide=B4.W.finite(detail['wide'],len(idx));ranks=B4.S.ranks(wide)
            # Rank only; maximum difference between two neural corrections is .025.
            adjusted=[float(a+.025*(r-.5)) for a,r in zip(raw,ranks)]
            calls=cap.calls-start;applied='trajectory-Wide-bounded'
            neural={'status':'APPLIED','gate':gate,'wide':wide.tolist(),'ranks':ranks.tolist(),'prompts':rows,'tokenHashes':hashes,'faculties':x.tolist()}
    # Non-finalists have real short scores but cannot defeat a deeply evaluated finalist.
    # The offset is explicit; scores are selection encodings, not common utility units.
    floor=min(adjusted)-2
    scores=[floor+float(x) for x in short]
    for i,a in zip(idx,adjusted):scores[i]=a
    winner=max(range(len(keys)),key=scores.__getitem__);chosen=finalists[idx.index(winner)]
    return view,{'scores':scores,'shortScores':short,'unassistedTrajectories':p['unassisted'],'finalists':finalists,'deepMathScores':raw,'deepAdjustedScores':adjusted,
                 'observationHash':p['observationHash'],'modelCalls':calls,'appliedPolicy':applied,'neuralStatus':neural['status'],'neural':neural,
                 'goal':'Preserve capabilities and develop balanced attainable futures',
                 'selectedPlan':[{'hypothesis':k,'conditionalOrders':h['orders'],'potential':h['values']} for k,h in enumerate(chosen['paths'])]}


@contextmanager
def no_model(base):
    yield None


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--version',choices=['current','restructured'],default='current')
    modes=p.add_mutually_exclusive_group();modes.add_argument('--sim','-sim',action='store_true');modes.add_argument('--replay','-replay',action='store_true')
    p.add_argument('--math-only',action='store_true');p.add_argument('--seed',type=int,default=62027015);p.add_argument('--turns',type=int,default=6)
    p.add_argument('--width',type=int,default=4);p.add_argument('--base',type=Path,default=S.BASE);p.add_argument('--root',type=Path);p.add_argument('--port',type=int,default=0);p.add_argument('--no-browser',action='store_true')
    a=p.parse_args(argv);mode='replay' if a.replay else 'sim' if a.sim else 'player'
    base=a.base.resolve();suffix='-math' if a.math_only else '';label='player' if mode=='player' else 'sim'
    root=(a.root or base/f'SC08-transform-{a.version}-{label}{suffix}-01').resolve()
    if mode=='replay':return S.serve(Store(root),None,a.port,a.no_browser)
    require(1<=a.turns<=30 and 1<=a.width<=12 and -(2**31)<=a.seed<2**31,'Invalid experiment bounds')
    for name in S.SOURCE_NAMES:
        src=(base/name).resolve();require(root!=src and root not in src.parents and src not in root.parents,'Output overlaps historical source')
    from tools.nanojev_sc08_set1_honest_smoke import lock
    with lock(root):
        plan=plan_for(a.version,a.seed,a.turns,mode,base,a.math_only,a.width);world=World(root,plan)
        factory=no_model if plan['spec']['mathOnly'] else S.frozen_model
        return S.serve(Store(root,mode=mode),S.Session(world,mode,base,model_factory=factory,scorer=infer),a.port,a.no_browser)


if __name__=='__main__':raise SystemExit(main())
