"""Opt-in V3 math-only trial of the original seven-capability composition.
No change to V3 planning, legal actions, dominance, game laws or replay authority.
"""
from __future__ import annotations
import argparse, json, time
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_transform_trade as R
from tools import nanojev_sc08b_composition_diagnostic as Q
T,S,RP,RUN=R.T,R.S,R.RP,R.RUN
SCHEMA='sc08.transform.composition-trial.v1'


def compose(d,caps,control=False):
    """The same fixed 75/25 raw composition used by the retrospective diagnostic."""
    keys=d['legalKeys'];idx=[c['index'] for c in d['finalists']]
    eligible=d['eligibleFinalists'];js=[idx.index(i) for i in eligible]
    S.require(eligible==[idx[j] for j in R.eligible_finalists(d['finalists'])],'DOMINANCE_DRIFT')
    f=Q.component_scores([[Q.D.faculties(h,caps) for h in d['finalists'][j]['paths']] for j in js], [d['deepMathScores'][j] for j in js])
    v=f['utility'] if control else Q.compositions(f)['utility+all-four-raw-25']
    return {'eligible':eligible,'components':{k:x.tolist() for k,x in f.items()},'values':v.tolist(),'control':bool(control)}


def selection(d,trial):
    floor=min(trial['values'])-2
    scores=[float(floor+x) for x in d['shortScores']]
    for i,v in zip(trial['eligible'],trial['values']):scores[i]=v
    return scores


def infer(world,model=None):
    S.require(model is None,'MATH_ONLY_TRIAL')
    view,d=R.infer(world,None)
    if len(view['keys'])==1:return view,d
    keys=view['keys'];caps=world.initial_capitals[world.actor//6];d['legalKeys']=keys
    trial=compose(d,caps,world.spec['compositionControl'])
    d['trialComposition']=trial;d['scores']=selection(d,trial)
    winner=int(np.argmax(d['scores']));chosen=next(x for x in d['finalists'] if x['index']==winner)
    d['selectedPlan']=[{'hypothesis':k,'responseHypothesis':h['responseHypothesis'],'conditionalOrders':h['orders'],'potential':h['values']} for k,h in enumerate(chosen['paths'])]
    d['goal']='V3 mathematical control' if trial['control'] else 'V3 utility plus original D1/D2 seven-capability composition'
    return view,d


def source_hashes():
    here=Path(__file__).resolve().parent
    return {n:S.sha(here/n) for n in ('nanojev_sc08b_composition_trial.py','nanojev_sc08b_composition_diagnostic.py','nanojev_sc08b_gs04b3d.py','strategic_composition.py','nanojev_sc08b_transform_trade.py','sc08b_transform_trade.js','sc08b_transform_game.js','nanojev_sc08b_transform.py','sc08b_smoke_game.js','nanojev_sc08b_smoke.py','sc08b_gs04b3c.js','sc08b_gs04b3a.js','nanojev_sc08b_replay.py','sc08b_replay.js')}


def plan_for(variant,seed,turns,base,control=False,width=4):
    p=R.plan_for(variant,seed,turns,'sim',base,True,width,0.)
    p.update(schema=SCHEMA,runner=S.sha(__file__),runtimeSources=source_hashes())
    p['spec'].update(compositionControl=bool(control),plannerRevision='03-composition-trial',policies={str(i):'v3-math-control' if control else 'v3-math-75-25' for i in range(2)})
    return p


class Store(T.Store):
    def __init__(self,root,lab=RP.LAB,mode='replay'):
        self.root,self.lab,self.mode=Path(root).resolve(),Path(lab).resolve(),mode
        p=RP.envelope(self.root/'plan.json');self.plan=p['payload']
        S.require(self.plan['schema']==SCHEMA and p['binding']==RP.digest(self.plan),'TRIAL_PLAN_DRIFT')
        S.require(self.plan['law']==S.law_hashes(self.lab) and self.plan['runtimeSources']==source_hashes() and self.plan['bridge']==S.sha(R.BRIDGE),'TRIAL_SOURCE_DRIFT')
        S.require(self.plan['spec']['mathOnly'] and self.plan['spec']['neuralInfluence']==0 and self.plan['spec']['mode']=='sim','TRIAL_SPEC_DRIFT')
        initial=RP.envelope(self.root/'worlds'/RUN/'initial.json')['payload']['state']
        self.caps={p:[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)}
    def verify_action(self,item,state,spec,t,actor,i):
        super().verify_action(item,state,spec,t,actor,i);d=item['decision']
        if len(d['legalKeys'])==1:return
        trial=compose(d,self.caps[actor//6],spec['compositionControl'])
        S.require(RP.digest(trial)==RP.digest(d['trialComposition']),'TRIAL_COMPONENT_DRIFT')
        S.require(np.allclose(selection(d,trial),d['scores'],rtol=0,atol=1e-10),'TRIAL_SELECTION_DRIFT')


class World(R.World):
    def __init__(self,root,plan):
        self.root,self.plan,self.spec=Path(root),plan,plan['spec'];self.variant=self.spec['variant'];self.folder=self.root/'worlds'/RUN/'checkpoints'
        S.sealed(self.root/'plan.json',RP.digest(plan),plan);self.folder.mkdir(parents=True,exist_ok=True)
        initial=T.game(self.variant,'start',seed=self.spec['seed'])
        self.binding=RP.digest({'plan':RP.digest(plan),'spec':self.spec,'initial':RP.digest(initial)})
        S.sealed(self.folder.parent/'initial.json',self.binding,initial)
        data=Store(root).load(RUN);self.step,self.state=data['verifiedSteps'],data['frames'][-1]['state'];self.initial_capitals={p:[n['id'] for n in initial['state']['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)};self.calls=0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--version',choices=['current','restructured'],default='current');p.add_argument('--control',action='store_true');p.add_argument('--replay',action='store_true');p.add_argument('--headless',action='store_true');p.add_argument('--root',type=Path);p.add_argument('--base',type=Path,default=S.BASE);p.add_argument('--seed',type=int,default=62027015);p.add_argument('--turns',type=int,default=6);p.add_argument('--width',type=int,default=4);p.add_argument('--port',type=int,default=0);p.add_argument('--no-browser',action='store_true');a=p.parse_args(argv)
    S.require(1<=a.turns<=30 and 1<=a.width<=12 and -(2**31)<=a.seed<2**31,'Invalid bounds')
    root=(a.root or a.base/f'SC08-composition-{a.version}-{"control" if a.control else "75-25"}-01').resolve()
    if a.replay:
        if not (root/'plan.json').is_file():p.error(f'No recording at {root}')
        return S.serve(Store(root),None,a.port,a.no_browser)
    for n in S.SOURCE_NAMES:
        src=(a.base/n).resolve();S.require(root!=src and root not in src.parents and src not in root.parents,'Output overlaps historical source')
    from tools.nanojev_sc08_set1_honest_smoke import lock
    with lock(root):
        w=World(root,plan_for(a.version,a.seed,a.turns,a.base,a.control,a.width))
        if not a.headless:return S.serve(Store(root,mode='sim'),R.Session(w,'sim',a.base,model_factory=T.no_model,scorer=infer),a.port,a.no_browser)
        session=S.Session(w,'sim',a.base,model_factory=T.no_model,scorer=infer);session.worker();S.require(w.complete and not session.error,session.error or 'INCOMPLETE');print(json.dumps({'root':str(root),'turns':w.state['t'],'metrics':w.state['metrics'],'population':sum(n['population'] for n in w.state['systems']),'modelCalls':w.calls}),flush=True)
    return 0
if __name__=='__main__':raise SystemExit(main())
