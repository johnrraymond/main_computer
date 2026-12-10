"""SC13A: topology, sealed cadence and frozen scoring parity; no model required."""
import copy
import json
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from tools import nanojev_sc13a_experiment as E
from tools import nanojev_sc08b_gs04b4 as B4


def state():
    return {'t':0,'acted':[], 'polities':[{'id':p} for p in range(3)],
            'actors':[{'id':i,'p':i//6} for i in range(18)],
            'systems':[{'id':i,'owner':i//6,'kind':E.KINDS[i%6]} for i in range(18)],
            'links':[{'a':p*6,'b':p*6+j,'capacity':8} for p in range(3) for j in range(1,6)]+[
                {'a':a,'b':b,'capacity':8} for a,b in [(0,6),(0,12),(6,12)]], 'metrics':{'invalid':0}}


def test_expanded_initial_and_capture():
    s=state();E.validate_initial(s)
    s['systems'][1]['owner']=1;E.validate_state(s)
    with pytest.raises(ValueError,match='SC13A_INITIAL_DISTRIBUTION'):E.validate_initial(s)
    s['systems'][1]['kind']='mine'
    with pytest.raises(ValueError,match='SC13A_RESOURCE_COUNTS'):E.validate_state(s)


def test_reject_missing_trade_partner():
    s=state();s['links'].pop()
    with pytest.raises(ValueError,match='SC13A_MISSING_ALTERNATIVE_PARTNER'):E.validate_initial(s)


def test_rotating_schedule():
    w=E.World.__new__(E.World);w.spec={'turns':12}
    for t in range(12):
        for j in range(19):
            w.step=t*19+j
            assert w.actor==(None if j==18 else (j+t)%18)
            assert not w.complete
    w.step=228;assert w.complete and w.actor is None


def test_planner_is_frozen_except_topology_bindings():
    old=(E.HERE/'sc08b_transform_trade.js').read_text()
    new=E.BRIDGE.read_text()
    a="const M=require('./sc08b_smoke_game.js'),C=require('./sc08b_gs04b3c.js'),T=require('./sc08b_transform_game.js');"
    b="const M=require('./sc13a_expanded_game.js'),C=require('./sc08b_gs04b3c.js'),T={...require('./sc08b_transform_game.js'),hypoth:M.hypoth,run:M.run};"
    assert old.count(a)==1 and new==old.replace(a,b)


def test_sealed_third_polity_checkpoint(tmp_path,monkeypatch):
    s=state(); spec={'id':E.RUN,'turns':1,'mode':'sim','mathOnly':True,'width':4,'policies':{str(p):'math' for p in range(3)}}
    w=E.World.__new__(E.World);w.root=tmp_path;w.spec=spec;w.plan={'spec':spec};w.step=0;w.calls=0;w.state=s
    w.folder=tmp_path/'worlds'/E.RUN/'checkpoints';w.folder.mkdir(parents=True)
    initial={'state':s};w.binding=E.digest({'plan':E.digest(w.plan),'spec':spec,'initial':E.digest(initial)})
    E.S.sealed(w.folder.parent/'initial.json',w.binding,initial)
    def game(variant,op,**kw):
        x=copy.deepcopy(kw['state'])
        if op=='tick':
            x['t']+=1;x['acted']=[]
            return {'state':x,'summary':{'turn':x['t'],'invariants':True}}
        actor=kw['actor'];x['acted'].append(actor)
        return {'state':x,'receipt':{'actor':actor,'key':kw['key'],'authority':'SC07AB','invariants':True}}
    w.variant='current';monkeypatch.setattr(E,'game',game)
    for i in range(18):
        assert w.actor==i
        w.action({'keys':['wait'],'stateHash':'stub'},{'scores':[0.],'modelCalls':0,'appliedPolicy':'forced'},'forced',0.)
    w.tick();assert w.complete
    store=E.Store.__new__(E.Store);store.root=tmp_path;store.plan=w.plan;store.caps={0:[0],1:[6],2:[12]}
    data=store.load(E.RUN)
    assert data['complete'] and data['verifiedSteps']==19 and data['stepsPerTurn']==19
    assert data['frames'][18]['decision']['actor']==17 and data['frames'][19]['state']['t']==1
    # A corrupt sealed payload is refused rather than silently accepted.
    f=w.folder/'step-00000018.json';record=json.loads(f.read_text());record['payload']['state']['acted'].pop();f.write_text(json.dumps(record))
    with pytest.raises(ValueError,match='Payload hash mismatch'):store.load(E.RUN)


class Capture:
    def __init__(self,d):
        self.calls=0;self.context=4096;self.h=SimpleNamespace(tok=None)
        self.N=SimpleNamespace(native_ids=lambda *a,**k:None);self.d=d
    def score(self,view,policy,rows,anchor):
        self.calls+=self.d['modelCalls'];n=self.d['neural']
        assert rows==n['prompts']
        return None,{'wide':n['wide']},None,n['tokenHashes']


@pytest.mark.parametrize('env',['SC13A_HYBRID_ZIP','SC13A_MATH_ZIP'])
def test_recorded_sc12_scoring_parity(env):
    path=os.environ.get(env)
    if not path:pytest.skip(env+' not supplied')
    count=0
    with zipfile.ZipFile(path) as z:
        names={n.replace('\\','/'):n for n in z.namelist()}
        read=lambda n:json.loads(z.read(names[n]))['payload']
        root=next(n[:-len('/plan.json')] for n in names if n.endswith('/plan.json'))
        spec=read(root+'/plan.json')['spec'];initial=read(root+'/worlds/small-world/initial.json')['state']
        caps={p:[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)}
        for name in sorted(n for n in names if '/checkpoints/step-' in n and n.endswith('.json')):
            item=read(name)
            if item['kind']!='action':continue
            d=item['decision'];count+=1
            if len(d['legalKeys'])==1:continue
            p={k:d[v] for k,v in {'deep':'finalists','selection':'nomination','short':'shortScores','unassisted':'unassistedTrajectories','rootFaculties':'rootFaculties','rootLocalRunway':'rootLocalRunway','localRunwayKeys':'localRunwayKeys','tradeScreen':'tradeScreen','observationHash':'observationHash'}.items()}
            model=None if spec['mathOnly'] else (None,None,B4,Capture(d))
            new=E.compose_forecast(p,d['legalKeys'],caps[d['actor']//6],spec,model)
            for key in ('trialComposition','neuralStatus','neural','modelCalls','deepAdjustedScores','scores','selectedPlan','eligibleFinalists'):
                assert new[key]==d[key], (name,key)
    assert count==144


def test_no_model_fallback():
    with pytest.raises(ValueError,match='SC13A_MODEL_MODE_MISMATCH'):
        E.compose_forecast({},[],[],{'mathOnly':False},None)


def test_third_polity_uses_its_own_capital(monkeypatch):
    s=state();s['acted']=list(range(12))
    w=SimpleNamespace(actor=12,variant='current',state=s,initial_capitals={0:[0],1:[6],2:[12]},spec={'width':4,'mathOnly':True})
    keys=['wait','other']
    def game(variant,op,**kw):
        assert kw['actor']==12
        if op=='plan':assert kw['capitalIDs']==[12] and kw['width']==4
        return {'keys':keys,'stateHash':'same'}
    def compose(p,k,caps,spec,model):
        assert caps==[12] and k==keys and model is None
        return {'scores':[0.,1.]}
    monkeypatch.setattr(E,'game',game);monkeypatch.setattr(E,'compose_forecast',compose)
    assert E.infer(w,None)[1]['scores']==[0.,1.]
