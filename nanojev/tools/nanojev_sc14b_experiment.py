"""SC14B forward expanded-universe challenger; installed-route network valuation."""
from __future__ import annotations
import argparse
import json
import math
import subprocess
import time
from pathlib import Path

import numpy as np
from tools import nanojev_sc11b_experiment as X

C, R, T, S, RP, RUN = X.C, X.R, X.T, X.S, X.RP, X.RUN
require, digest = S.require, RP.digest
SCHEMA = 'sc14b.space-captain.network.v1'
POLITIES, ACTORS, SYSTEMS, STRIDE = 3, 18, 18, 19
KINDS = ('capital','farm','reactor','mine','fabricator','shipyard')
HERE = Path(__file__).resolve().parent
BRIDGE = HERE / 'sc14b_network_trade.js'


def source_hashes():
    return X.source_hashes() | {n:S.sha(HERE/n) for n in
        ('nanojev_sc14b_experiment.py','sc13a_expanded_game.js','sc14b_network_trade.js','sc14b_network_flow.js')}


def validate_spec(spec):
    X.validate_spec(spec)
    require(spec['variant']=='current' and spec['mode']=='sim' and spec['screeningMethod']=='v3' and
            spec['composition']=='75-25' and spec['neuralScoring']=='wait-relative' and
            spec['topology']=={'polities':POLITIES,'actors':ACTORS,'systems':SYSTEMS,'stepsPerTurn':STRIDE} and
            set(spec['policies'])=={'0','1','2'}, 'SC14B_SPEC_DRIFT')


def plan_for(seed, turns, base, influence=5., width=4, variant='current'):
    p = X.plan_for(variant, seed, turns, 'sim', base, '75-25', 'v3', influence, width, 'wait-relative')
    p.update(schema=SCHEMA, runner=S.sha(__file__), bridge=S.sha(BRIDGE), runtimeSources=source_hashes())
    spec=p['spec']; label=spec['policies']['0']
    spec.update(plannerRevision='SC14B', policies={str(i):label for i in range(POLITIES)},
                topology={'polities':POLITIES,'actors':ACTORS,'systems':SYSTEMS,'stepsPerTurn':STRIDE})
    validate_spec(spec)
    return p


def game(variant, op, **kwargs):
    p=subprocess.run(['node',str(BRIDGE)],input=json.dumps(dict(op=op,variant=variant,**kwargs),allow_nan=False),
                     encoding='utf-8',capture_output=True,timeout=900 if op=='plan' else 300)
    require(p.returncode==0, 'SC14B_GAME_REFUSED: '+p.stderr[-6000:])
    return json.loads(p.stdout)


def validate_state(s):
    require((len(s['polities']),len(s['actors']),len(s['systems']))==(POLITIES,ACTORS,SYSTEMS), 'SC14B_DIMENSIONS')
    require(all(p['id']==i for i,p in enumerate(s['polities'])) and
            all(a['id']==i and a['p']==i//6 for i,a in enumerate(s['actors'])) and
            all(n['id']==i and n['owner'] in range(POLITIES) for i,n in enumerate(s['systems'])), 'SC14B_IDENTITIES')
    require(all(sum(n['kind']==k for n in s['systems'])==3 for k in KINDS), 'SC14B_RESOURCE_COUNTS')
    require(all(0<=l['a']<l['b']<SYSTEMS and l['capacity']>0 for l in s['links']) and
            len({(l['a'],l['b']) for l in s['links']})==len(s['links']), 'SC14B_LANES')
    require(s['acted']==[(j+s['t'])%ACTORS for j in range(len(s['acted']))] and len(s['acted'])<=ACTORS,
            'SC14B_SCHEDULE')
    require(s['metrics']['invalid']==0,'SC14B_INVALID_ORDERS')


def validate_initial(s):
    validate_state(s)
    require(s['t']==0 and not s['acted'], 'SC14B_INITIAL_TURN')
    require(all(sum(n['kind']==k and n['owner']==p for n in s['systems'])==1
                for p in range(POLITIES) for k in KINDS), 'SC14B_INITIAL_DISTRIBUTION')
    for p in range(POLITIES):
        neighbors={s['systems'][l['b'] if s['systems'][l['a']]['owner']==p else l['a']]['owner']
                   for l in s['links'] if (s['systems'][l['a']]['owner']==p)!=(s['systems'][l['b']]['owner']==p)}
        require(neighbors==set(range(POLITIES))-{p}, 'SC14B_MISSING_ALTERNATIVE_PARTNER')


def compose_forecast(p, keys, caps, spec, model):
    """Consume the unchanged V3 forecast schema; delegate all scoring to SC08/SC11B."""
    require((model is None)==spec['mathOnly'], 'SC14B_MODEL_MODE_MISMATCH')
    finalists=p['deep'];idx=[c['index'] for c in finalists];raw=[c['score'] for c in finalists]
    require(idx==p['selection']['indices'] and 0 in idx and len(idx)==len(set(idx)), 'SC14B_NOMINATION_DRIFT')
    eligible=[idx[j] for j in R.eligible_finalists(finalists)]
    require(eligible, 'SC14B_EMPTY_ELIGIBLE')
    d={'legalKeys':keys,'shortScores':p['short'],'unassistedTrajectories':p['unassisted'],
       'rootFaculties':p['rootFaculties'],'rootLocalRunway':p['rootLocalRunway'],'localRunwayKeys':p['localRunwayKeys'],
       'tradeScreen':p['tradeScreen'],'nomination':p['selection'],'finalists':finalists,'deepMathScores':raw,
       'eligibleFinalists':eligible,'observationHash':p['observationHash']}
    trial=C.compose(d,caps,spec['compositionControl']);d['trialComposition']=trial
    d.update(X.neural_receipt(d,caps,model,spec['neuralInfluence'],spec['neuralScoring']))
    d['scores']=X.final_scores(d,trial,spec)
    winner=max(range(len(keys)),key=d['scores'].__getitem__)
    require(winner in eligible,'SC14B_NONELIGIBLE_SELECTION')
    chosen=next(c for c in finalists if c['index']==winner)
    d['selectedPlan']=[{'hypothesis':k,'responseHypothesis':h['responseHypothesis'],
                        'conditionalOrders':h['orders'],'potential':h['values']} for k,h in enumerate(chosen['paths'])]
    d['goal']='75-25 / v3 / Wide '+str(spec['neuralInfluence'])+' / wait-relative'
    return d


def infer(w,model):
    actor=w.actor; view=game(w.variant,'legal',state=w.state,actor=actor);keys=view['keys']
    require((model is None)==w.spec['mathOnly'],'SC14B_MODEL_MODE_MISMATCH')
    if len(keys)==1:return view,{'scores':[0.],'modelCalls':0,'appliedPolicy':'forced'}
    caps=w.initial_capitals[w.state['actors'][actor]['p']]
    p=game(w.variant,'plan',state=w.state,actor=actor,capitalIDs=caps,width=w.spec['width'])
    require(p['keys']==keys and p['stateHash']==view['stateHash'],'SC14B_PLANNER_ROOT_DRIFT')
    return view,compose_forecast(p,keys,caps,w.spec,model)


class Store(S.SmokeStore):
    def __init__(self,root,lab=RP.LAB,mode='replay'):
        self.root,self.lab,self.mode=Path(root).resolve(),Path(lab).resolve(),mode
        e=RP.envelope(self.root/'plan.json');self.plan=e['payload']
        require(self.plan['schema']==SCHEMA and e['binding']==digest(self.plan),'SC14B_PLAN_DRIFT')
        require(self.plan['law']==S.law_hashes(self.lab) and self.plan['runtimeSources']==source_hashes() and
                self.plan['runner']==S.sha(__file__) and self.plan['bridge']==S.sha(BRIDGE),'SC14B_SOURCE_DRIFT')
        validate_spec(self.plan['spec'])
        pre=RP.read(self.root/'topology-preflight.json')
        require(digest(pre)==self.plan['preflightDigest'] and pre['status']=='PASS' and
                pre['initialHash']==self.plan['preflightInitialHash'],'SC14B_PREFLIGHT_DRIFT')
        initial_record=RP.envelope(self.root/'worlds'/RUN/'initial.json')['payload']
        require(initial_record['stateHash']==pre['initialHash'],'SC14B_INITIAL_PREFLIGHT_DRIFT')
        initial=initial_record['state'];validate_initial(initial)
        self.caps={p:[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(POLITIES)}

    def list(self):
        rows=RP.ReplayStore.list(self)
        for row in rows:
            row.update(turns=row['steps']//STRIDE,policies=self.plan['spec']['policies'])
        return rows

    def verify_basic(self, item, state, spec, t, actor, i):
        d, r = item['decision'], item['decision']['receipt']
        require(item['kind']=='action' and state['t']==t and d['turn']==t+1 and
                d['actor']==r['actor']==actor and r['authority']=='SC07AB' and r['invariants'] is True and
                d['selected']==r['key'] and d['policy']==spec['policies'][str(actor//6)] and
                state['acted']==[(j+t)%ACTORS for j in range((i-1)%STRIDE+1)], f'Invalid decision receipt {i}')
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

    def verify_action(self, item, state, spec, t, actor, i):
        d = item['decision']
        self.verify_basic(item, state, spec, t, actor, i)
        keys = d['legalKeys']
        if len(keys) == 1:
            S.require(d['modelCalls'] == 0, 'SC14B_FORCED_CALLS')
            return
        trial = C.compose(d, self.caps[actor // 6], spec['compositionControl'])
        S.require(RP.digest(trial) == RP.digest(d['trialComposition']), 'SC14B_COMPOSITION_DRIFT')
        n = d['nomination']; idx = [x['index'] for x in d['finalists']]
        S.require(spec['screeningMethod'] == 'v3' and n['indices'] == idx, 'SC14B_SCREEN_DRIFT')
        raw, adjusted, neural = d['deepMathScores'], d['deepAdjustedScores'], d['neural']
        S.require(raw == [c['score'] for c in d['finalists']] and d['modelCalls'] <= len(idx), 'SC14B_FINALIST_RECEIPT_DRIFT')
        status = neural['status']
        S.require(d['neuralStatus'] == status and status in ('MATH_ONLY','NONDISCRIMINATING','APPLIED') and
                  (status == 'MATH_ONLY') == spec['mathOnly'], 'SC14B_NEURAL_STATUS_DRIFT')
        policy = {'MATH_ONLY':'trajectory-math', 'NONDISCRIMINATING':'trajectory-math-nondiscriminating', 'APPLIED':'trajectory-Wide-bounded'}[status]
        S.require(d['appliedPolicy'] == policy, 'SC14B_NEURAL_POLICY_DRIFT')
        if not spec['mathOnly']:
            from tools import nanojev_sc08b_gs04b4 as B4
            x = np.asarray([[B4.D.faculties(h, self.caps[actor // 6]) for h in c['paths']] for c in d['finalists']])
            gate = B4.E.discrimination(B4.S.panels(x)['geometric'].mean((1,2)), idx.index(0))
            S.require(gate == neural['gate'] and (status == 'APPLIED') == (gate['pass'] and len(trial['eligible']) > 1), 'SC14B_GATE_DRIFT')
            if status == 'APPLIED':
                ranks = B4.S.ranks(B4.W.finite(neural['wide'], len(idx)))
                expected = [float(a + .025 * spec['neuralInfluence'] / 10 * (r - .5)) for a, r in zip(raw, ranks)]
                if spec['neuralScoring'] == 'wait-relative':
                    receipt, expected = X.scoring_receipt(raw, neural['wide'], idx, spec['neuralInfluence'])
                    recorded = neural.get('scoring', {})
                    S.require(set(recorded) == set(receipt) and
                              all(recorded[k] == receipt[k] for k in receipt if k != 'offsets') and
                              len(recorded['offsets']) == len(idx) and
                              np.allclose(recorded['offsets'], receipt['offsets'], rtol=0, atol=1e-12),
                              'SC14B_SCORING_RECEIPT_DRIFT')
                else:
                    S.require('scoring' not in neural, 'SC14B_UNEXPECTED_SCORING_RECEIPT')
                S.require(np.allclose(ranks, neural['ranks'], rtol=0, atol=1e-12) and
                          np.allclose(adjusted, expected, rtol=0, atol=1e-12) and
                          neural['faculties'] == x.tolist() and
                          neural['prompts'] == B4.wide_rows([keys[j] for j in idx], x) and
                          len(neural['tokenHashes']) == len(idx), 'SC14B_WIDE_RECEIPT_DRIFT')
        if status != 'APPLIED':
            S.require('scoring' not in neural and raw == adjusted and d['modelCalls'] == 0, 'SC14B_INACTIVE_NEURAL_DRIFT')
        S.require(np.allclose(X.final_scores(d, trial, spec), d['scores'], rtol=0, atol=1e-10), 'SC14B_SCORE_DRIFT')

    def load(self, run):
        # Expanded-world checkpoint chain; historical readers stay immutable.
        path = self.world(run)
        initial = RP.envelope(path / 'initial.json')
        spec = self.spec(run, initial)
        binding, state = initial['binding'], initial['payload']['state']
        require(state['t'] == 0 and state['acted'] == [] and
                (len(state['actors']), len(state['polities']), len(state['systems'])) == (ACTORS,POLITIES,SYSTEMS), 'Unsupported initial state')
        validate_initial(state)
        frames = [{'step':0, 'kind':'initial', 'state':state, 'memory':{}}]
        files = sorted((path/'checkpoints').glob('step-*.json'))
        require(len(files) <= spec['turns']*STRIDE, 'Excess checkpoint count')
        for i, file in enumerate(files, 1):
            t,j = divmod(i-1,STRIDE)
            require(file.name == f'step-{i:08d}.json', 'Missing or out-of-order checkpoint')
            item = RP.envelope(file, binding)['payload']
            require(item['step'] == i and item['previous'] == digest(state) and item['stateDigest'] == digest(item['state']) and
                    item['previousMemory'] == item['memoryDigest'] == digest({}) and item['memory'] == {}, f'Broken state/commitment chain at {i}')
            state = item['state']
            validate_state(state)
            frame = {'step':i, 'kind':item['kind'], 'state':state, 'memory':{}}
            if j < ACTORS:
                self.verify_action(item,state,spec,t,(j+t)%ACTORS,i)
                d = item['decision']
                frame['decision'] = {k:d.get(k) for k in ('actor','turn','policy','appliedPolicy','source','modelCalls','numericCandidateEvaluations','decisionSeconds','selected','receipt','goal','selectedPlan','neuralStatus')}
                frame['decision']['legalCount'] = len(d['legalKeys'])
                if 'composition' in d:
                    frame['decision']['composition'] = {'gate':d['composition']['gate']}
            else:
                summary = item['measurement']['summary']
                require(item['kind']=='tick' and state['t']==summary['turn']==t+1 and not state['acted'] and summary['invariants'] is True, f'Invalid tick receipt at {i}')
            require(state['metrics']['invalid']==0 and (len(state['actors']),len(state['polities']),len(state['systems']))==(ACTORS,POLITIES,SYSTEMS), f'Invalid recorded state at {i}')
            frames.append(frame)
        return {'run':run,'spec':spec,'binding':binding,'verifiedSteps':len(files),'stepsPerTurn':STRIDE,
                'complete':len(files)==spec['turns']*STRIDE,'frames':frames,
                'verification':'SC14B sealed state chain, topology and recorded scoring receipts checked; no inference or transition re-execution.'}



class World(S.World):
    def __init__(self,root,plan):
        self.root,self.plan,self.spec=Path(root).resolve(),plan,plan['spec'];self.variant=self.spec['variant']
        self.folder=self.root/'worlds'/RUN/'checkpoints'
        initial=game(self.variant,'start',seed=self.spec['seed']);validate_initial(initial['state'])
        require(initial['stateHash']==plan['preflightInitialHash'],'SC14B_INITIAL_PREFLIGHT_DRIFT')
        S.sealed(self.root/'plan.json',digest(plan),plan);self.folder.mkdir(parents=True,exist_ok=True)
        self.binding=digest({'plan':digest(plan),'spec':self.spec,'initial':digest(initial)})
        S.sealed(self.folder.parent/'initial.json',self.binding,initial)
        store=Store(root);data=store.load(RUN);self.step,self.state=data['verifiedSteps'],data['frames'][-1]['state']
        self.initial_capitals=store.caps;self.calls=sum(f.get('decision',{}).get('modelCalls',0) for f in data['frames'])

    @property
    def complete(self):return self.step==self.spec['turns']*STRIDE

    @property
    def actor(self):
        t,j=divmod(self.step,STRIDE)
        return None if j==ACTORS or self.complete else (j+t)%ACTORS

    def tick(self):
        require(self.actor is None and not self.complete,'SC14B_TICK_NOT_READY')
        r=game(self.variant,'tick',state=self.state);validate_state(r['state'])
        self.commit({'kind':'tick','measurement':{'summary':r['summary']}},r['state'])

    def action(self,view,decision,source,started):
        actor=self.actor;keys=view['keys'];scores=[float(x) for x in decision['scores']]
        require(actor is not None and keys and len(keys)==len(scores) and all(math.isfinite(x) for x in scores),'SC14B_INVALID_SCORE_VECTOR')
        selected=keys[max(range(len(keys)),key=scores.__getitem__)]
        r=game(self.variant,'apply',state=self.state,actor=actor,key=selected,keys=keys,scores=scores,stateHash=view['stateHash'])
        validate_state(r['state'])
        d=dict(decision,scores=scores,actor=actor,turn=self.state['t']+1,policy=self.spec['policies'][str(self.state['actors'][actor]['p'])],
               source=source,selected=selected,legalKeys=keys,receipt=r['receipt'],numericCandidateEvaluations=len(keys),decisionSeconds=time.monotonic()-started)
        self.commit({'kind':'action','decision':d},r['state'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,required=True);p.add_argument('--base',type=Path,default=S.BASE)
    p.add_argument('--seed',type=int,default=62027017);p.add_argument('--turns',type=int,default=12)
    p.add_argument('--width',type=int,default=4);p.add_argument('--neural-influence',type=float,choices=R.INFLUENCES,default=5.)
    p.add_argument('--version',choices=('current',),default='current')
    modes=p.add_mutually_exclusive_group();modes.add_argument('--verify',action='store_true');modes.add_argument('--replay',action='store_true');modes.add_argument('--preflight-only',action='store_true')
    p.add_argument('--port',type=int,default=0);p.add_argument('--no-browser',action='store_true')
    a=p.parse_args(argv);root=a.root.resolve();base=a.base.resolve()
    if a.replay:return S.serve(Store(root),None,a.port,a.no_browser)
    if a.verify:
        data=Store(root).load(RUN);require(data['complete'],'SC14B_INCOMPLETE_RECORDING')
        print(json.dumps({'root':str(root),'status':'COMPLETE','verifiedSteps':data['verifiedSteps'],
                          'modelCalls':sum(f.get('decision',{}).get('modelCalls',0) for f in data['frames'])}),flush=True);return 0
    require(1<=a.turns<=30 and 1<=a.width<=12 and -(2**31)<=a.seed<2**31,'SC14B_BOUNDS')
    for name in S.SOURCE_NAMES:
        src=(base/name).resolve();require(root!=src and root not in src.parents and src not in root.parents,'Output overlaps historical source')
    from tools.nanojev_sc08_set1_honest_smoke import lock
    with lock(root):
        try:
            # A disposable all-wait law/observation check, not an intelligence campaign.
            pre=game(a.version,'preflight',seed=a.seed)
            require(pre['status']=='PASS' and len(pre['checks'])==ACTORS and pre['tick']==1,'SC14B_PREFLIGHT_INCOMPLETE')
            prepath=root/'topology-preflight.json'
            if prepath.exists():require(RP.read(prepath)==pre,'SC14B_PREFLIGHT_RESUME_DRIFT')
            else:S.write(prepath,pre)
            print('SC14B PREFLIGHT',json.dumps(pre),flush=True)
            if a.preflight_only:return 0
            plan=plan_for(a.seed,a.turns,base,a.neural_influence,a.width,a.version)
            plan['preflightInitialHash']=pre['initialHash']
            plan['preflightDigest']=digest(pre)
            w=World(root,plan)
            factory=T.no_model if w.spec['mathOnly'] else S.frozen_model
            session=S.Session(w,'sim',base,model_factory=factory,scorer=infer)
            session.worker();require(w.complete and not session.error,session.error or 'SC14B_INCOMPLETE')
            data=Store(root).load(RUN)
            result={'root':str(root),'verifiedSteps':data['verifiedSteps'],'turns':w.state['t'],'metrics':w.state['metrics'],
                    'population':sum(n['population'] for n in w.state['systems']),'modelCalls':w.calls,
                    'polities':[{'id':p['id'],'name':p['name'],'systems':sum(n['owner']==p['id'] for n in w.state['systems']),
                                 'population':sum(n['population'] for n in w.state['systems'] if n['owner']==p['id'])} for p in w.state['polities']]}
            S.write(root/'summary.json',result);print('SC14B COMPLETE',json.dumps(result),flush=True)
        except Exception as e:
            if not (root/'failure.json').exists():
                import traceback
                S.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()})
            raise
    return 0


if __name__=='__main__':raise SystemExit(main())
