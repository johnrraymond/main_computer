import numpy as np
import pytest
from tools import nanojev_sc08b_screening as N
from tools import nanojev_sc08b_screening_trial as T


def test_same_budget_and_conditional():
    keys=['wait:','offer:','route:','ship:','route:2','raid:']
    f={k:np.array([.1,.2,.3,.4,.5,.6]) for k in ('utility',*N.Q.FEATURES)}
    old=[5,4,1,0]
    for method in N.METHODS:
        a=N.nominate(keys,old,f,method)
        assert len(a)==len(set(a))==len(old) and 0 in a
        if method=='v3' or 'conditional' in method or method.endswith('diverse'):assert 1 in a


def test_wait_only_and_small_budget():
    for method in N.METHODS:
        f={k:np.array([.5]) for k in ('utility',*N.Q.FEATURES)}
        assert N.nominate(['wait:'],[0],f,method)==[0]
        f={k:np.array([.5,.6,.7]) for k in ('utility',*N.Q.FEATURES)}
        assert len(N.nominate(['wait:','offer:','ship:'],[1,0],f,method))==2

@pytest.mark.parametrize('variant',['current','restructured'])
def test_v3_root_and_deep_parity(variant):
    s=T.T.game(variant,'start',seed=62027015)['state'];actor=0;ids=[n['id'] for n in s['systems'] if n['owner']==0 and n['kind']=='capital'];args=dict(state=s,actor=actor,capitalIDs=ids,width=4)
    old=T.R.game(variant,'plan',**args);new=N.rpc(variant,'screen',**args)
    for k in ('keys','short','unassisted','rootFaculties','rootLocalRunway','localRunwayKeys','selection','stateHash','observationHash'):assert old[k]==new[k]
    d=N.rpc(variant,'deepen',**args,indices=new['selection']['indices'])['deep']
    assert [{k:v for k,v in x.items() if k!='nomination'} for x in old['deep']]==d
    f=N.components(new,ids);assert all(len(v)==len(old['keys']) for v in f.values())

@pytest.mark.parametrize('variant',['current','restructured'])
def test_trial_replay(variant,tmp_path):
    import time
    p=T.plan_for(variant,62027015,1,tmp_path,'utility-geo-minimax-conditional');w=T.World(tmp_path,p);view,d=T.infer(w)
    w.action(view,d,'inferred',time.monotonic());assert T.World(tmp_path,p).step==1
    assert T.Store(tmp_path).load(T.RUN)['verifiedSteps']==1
    assert len(d['finalists'])==len(d['nomination']['baseline']['indices']) and d['modelCalls']==0

@pytest.mark.parametrize('variant',['current','restructured'])
def test_trade_root_snapshots_preserve_observation_boundary(variant):
    import json,subprocess
    # Same fixture and hidden-state perturbation as V3's qualified trade test.
    script=r'''const assert=require('node:assert/strict'),M=require('./sc08b_smoke_game.js'),L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'),B=require('./sc08b_transform_screen.js'),V=require('./sc08b_transform_trade.js');
    let s=M.start(62027015);s.pacts['0:1']=20;s.systems[7].stock.food=24;s.systems[7].stock.energy=24;s.systems[3].stock.food=1;L.seal(s);for(let a=0;a<11;a++)L.execute(s,a,{k:'wait'});M.validate(s);
    let req={op:'screen',variant:VARIANT,state:s,actor:11,width:4,capitalIDs:[7]};let p=B.run(req),v=V.plan(s,11,VARIANT,[7],4);assert.deepEqual(p.short,v.short);assert.deepEqual(p.rootFaculties,v.rootFaculties);assert.deepEqual(p.selection,v.selection);
    let i=p.keys.indexOf('trade:7:3:food:');assert(i>=0);assert.equal(p.rootTraces[i].length,4);assert(p.rootTraces[i].every(t=>t.length===5));
    let x=L.copy(s);x.systems[3].stock.food+=100;x.systems[3].stock.energy+=100;x.actors[5].credits+=10;L.seal(x);let q=B.run({...req,state:x});delete p.stateHash;delete q.stateHash;assert.deepEqual(p,q);'''.replace('VARIANT',json.dumps(variant))
    subprocess.run(['node','-e',script],cwd=N.HERE,check=True,capture_output=True,timeout=60)
