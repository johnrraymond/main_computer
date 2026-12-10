"""Opt-in SC08 screening trial; 75/25 composition and game laws unchanged."""
from __future__ import annotations
import argparse,json
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_screening as N
from tools import nanojev_sc08b_omission_screen as O
from tools import nanojev_sc08b_composition_trial as C
T,S,RP,RUN,R=C.T,C.S,C.RP,C.RUN,C.R
SCHEMA='sc08.transform.omission-trial.v1'

def infer(w,model=None):
    S.require(model is None,'MATH_ONLY_TRIAL');actor=w.actor;view=T.game(w.variant,'legal',state=w.state,actor=actor);keys=view['keys']
    if len(keys)==1:return view,{'scores':[0.],'modelCalls':0,'appliedPolicy':'forced'}
    caps=w.initial_capitals[actor//6];args=dict(state=w.state,actor=actor,capitalIDs=caps,width=w.spec['width'])
    p=N.rpc(w.variant,'screen',**args);S.require(p['keys']==keys and p['stateHash']==view['stateHash'],'ROOT_DRIFT')
    old=p['selection']['indices'];f=N.components(p,caps);method=w.spec['screeningMethod'];idx=O.nominate(keys,p['selection'],p['rootLocalRunway'],f,method)
    b=N.rpc(w.variant,'deepen',**args,indices=idx);S.require(b['keys']==keys and b['stateHash']==p['stateHash'] and b['observationHash']==p['observationHash'],'DEEP_ROOT_DRIFT')
    finalists=b['deep'];S.require([x['index'] for x in finalists]==idx,'NOMINATION_DRIFT');raw=[x['score'] for x in finalists];eligible=[idx[j] for j in R.eligible_finalists(finalists)]
    for x in finalists:x['nomination']='screen:'+method
    d={'legalKeys':keys,'shortScores':p['short'],'unassistedTrajectories':p['unassisted'],'rootFaculties':p['rootFaculties'],'rootLocalRunway':p['rootLocalRunway'],'localRunwayKeys':p['localRunwayKeys'],'tradeScreen':p['tradeScreen'],'nomination':{'method':method,'indices':idx,'baseline':p['selection'],'components':{k:v.tolist() for k,v in f.items()}},'finalists':finalists,'deepMathScores':raw,'deepAdjustedScores':raw,'eligibleFinalists':eligible,'observationHash':p['observationHash'],'modelCalls':0,'appliedPolicy':'trajectory-math','neuralStatus':'MATH_ONLY','neural':{'status':'MATH_ONLY'}}
    trial=C.compose(d,caps,False);d['trialComposition']=trial;d['scores']=C.selection(d,trial);winner=int(np.argmax(d['scores']));chosen=next(x for x in finalists if x['index']==winner)
    d['selectedPlan']=[{'hypothesis':k,'responseHypothesis':h['responseHypothesis'],'conditionalOrders':h['orders'],'potential':h['values']} for k,h in enumerate(chosen['paths'])];d['goal']='Original seven-capability 75/25 composition; screening '+method
    return view,d

def source_hashes():
    return C.source_hashes()|{n:S.sha(N.HERE/n) for n in ('nanojev_sc08b_screening.py','nanojev_sc08b_omission_trial.py','nanojev_sc08b_omission_screen.py','sc08b_transform_screen.js')}

def plan_for(variant,seed,turns,base,method,width=4):
    S.require(method in O.METHODS,'UNKNOWN_SCREENING_METHOD');p=C.plan_for(variant,seed,turns,base,False,width)
    p.update(schema=SCHEMA,runner=S.sha(__file__),runtimeSources=source_hashes(),screeningBridge=S.sha(N.BRIDGE))
    p['spec'].update(screeningMethod=method,plannerRevision='03-composition-omission-trial',policies={str(i):'v3-math-75-25-screen-'+method for i in range(2)})
    return p

class Store(C.Store):
    def __init__(self,root,lab=RP.LAB,mode='replay'):
        self.root,self.lab,self.mode=Path(root).resolve(),Path(lab).resolve(),mode
        p=RP.envelope(self.root/'plan.json');self.plan=p['payload'];spec=self.plan['spec']
        S.require(self.plan['schema']==SCHEMA and p['binding']==RP.digest(self.plan),'SCREEN_PLAN_DRIFT')
        S.require(self.plan['law']==S.law_hashes(self.lab) and self.plan['runtimeSources']==source_hashes() and self.plan['bridge']==S.sha(R.BRIDGE) and self.plan['screeningBridge']==S.sha(N.BRIDGE),'SCREEN_SOURCE_DRIFT')
        S.require(spec['mathOnly'] and spec['neuralInfluence']==0 and not spec['compositionControl'] and spec['mode']=='sim' and spec['screeningMethod'] in O.METHODS,'SCREEN_SPEC_DRIFT')
        initial=RP.envelope(self.root/'worlds'/RUN/'initial.json')['payload']['state'];self.caps={p:[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)}
    def verify_action(self,item,state,spec,t,actor,i):
        super().verify_action(item,state,spec,t,actor,i);d=item['decision'];keys=d['legalKeys']
        if len(keys)==1:return
        n=d['nomination'];f={k:np.asarray(v) for k,v in n['components'].items()};ids=O.nominate(keys,n['baseline'],d['rootLocalRunway'],f,spec['screeningMethod'])
        S.require(n['method']==spec['screeningMethod'] and n['indices']==ids==[a['index'] for a in d['finalists']],'SCREEN_NOMINATION_DRIFT')

class World(C.World):
    def __init__(self,root,plan):
        self.root,self.plan,self.spec=Path(root),plan,plan['spec'];self.variant=self.spec['variant'];self.folder=self.root/'worlds'/RUN/'checkpoints'
        S.sealed(self.root/'plan.json',RP.digest(plan),plan);self.folder.mkdir(parents=True,exist_ok=True)
        initial=T.game(self.variant,'start',seed=self.spec['seed']);self.binding=RP.digest({'plan':RP.digest(plan),'spec':self.spec,'initial':RP.digest(initial)});S.sealed(self.folder.parent/'initial.json',self.binding,initial)
        data=Store(root).load(RUN);self.step,self.state=data['verifiedSteps'],data['frames'][-1]['state'];self.initial_capitals={p:[n['id'] for n in initial['state']['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)};self.calls=0

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--version',choices=['current','restructured'],default='current');p.add_argument('--method',choices=O.METHODS,required=True);p.add_argument('--replay',action='store_true');p.add_argument('--headless',action='store_true');p.add_argument('--root',type=Path);p.add_argument('--base',type=Path,default=S.BASE);p.add_argument('--seed',type=int,default=62027015);p.add_argument('--turns',type=int,default=6);p.add_argument('--width',type=int,default=4);p.add_argument('--port',type=int,default=0);p.add_argument('--no-browser',action='store_true');a=p.parse_args(argv)
    S.require(1<=a.turns<=30 and 1<=a.width<=12 and -(2**31)<=a.seed<2**31,'Invalid bounds');root=(a.root or a.base/f'SC08-omission-{a.version}-{a.method}-01').resolve()
    if a.replay:
        if not (root/'plan.json').is_file():p.error(f'No recording at {root}')
        return S.serve(Store(root),None,a.port,a.no_browser)
    for n in S.SOURCE_NAMES:
        src=(a.base/n).resolve();S.require(root!=src and root not in src.parents and src not in root.parents,'Output overlaps historical source')
    from tools.nanojev_sc08_set1_honest_smoke import lock
    with lock(root):
        w=World(root,plan_for(a.version,a.seed,a.turns,a.base,a.method,a.width))
        if not a.headless:return S.serve(Store(root,mode='sim'),R.Session(w,'sim',a.base,model_factory=T.no_model,scorer=infer),a.port,a.no_browser)
        session=S.Session(w,'sim',a.base,model_factory=T.no_model,scorer=infer);session.worker();S.require(w.complete and not session.error,session.error or 'INCOMPLETE');data=Store(root).load(RUN);print(json.dumps({'root':str(root),'verifiedSteps':data['verifiedSteps'],'turns':w.state['t'],'metrics':w.state['metrics'],'population':sum(n['population'] for n in w.state['systems']),'modelCalls':w.calls}),flush=True)
    return 0
if __name__=='__main__':raise SystemExit(main())
