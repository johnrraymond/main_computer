"""Focused real-law checks for both experimental branches; no trained model loaded."""
import json
import math
import subprocess
import time
from types import SimpleNamespace
import pytest
from tools import nanojev_sc08b_transform as T


def node(script):
    subprocess.run(['node','-e',script],cwd=T.BRIDGE.parent,check=True)


PRE=r'''const assert=require('node:assert/strict'),M=require('./sc08b_smoke_game.js'),T=require('./sc08b_transform_game.js'),L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');'''


def test_current_law_exact_round_parity():
    node(PRE+r'''let s=M.start(62027015);for(const a of M.schedule(s)){const v=M.dispatch({op:'control',state:s,actor:a});const req={op:'apply',state:s,actor:a,key:v.selected,keys:v.keys,scores:v.keys.map(k=>+(k===v.selected)),stateHash:v.stateHash};assert.deepEqual(T.run({...L.copy(req),variant:'current'}),M.dispatch(L.copy(req)));s=M.dispatch(req).state;}assert.deepEqual(T.run({op:'tick',variant:'current',state:L.copy(s)}),M.dispatch({op:'tick',state:s}));''')


def test_domestic_delivery_conserves_respects_lanes_and_credits():
    node(PRE+r'''let s=M.start(62027015);for(const n of s.systems){for(const g of L.goods)n.stock[g]=0;n.stock.energy=30;}const cap=s.systems[3];cap.stock.energy=0;L.seal(s);const initial=L.totals(s);const credits=s.actors[5].credits;T.domestic(s);L.invariants(s);assert(cap.stock.energy>0);assert(s.actors[5].credits<credits);assert(initial.credits-s.ledger.creditsSink===L.totals(s).credits);assert(s.metrics.domesticShipments<=8);assert(s.events.filter(e=>e.type==='domestic-delivery').every(e=>L.adjacent(s,e.i,e.j)&&s.systems[e.i].owner===s.systems[e.j].owner));''')


def test_domestic_does_not_bypass_blockade_or_free_transport():
    node(PRE+r'''let s=M.start(62027015);const cap=s.systems[3];cap.stock.energy=0;cap.blockadedUntil=3;for(const n of s.systems.filter(n=>n.id!==3))n.stock.energy=100;L.seal(s);T.domestic(s);assert.equal(cap.stock.energy,0);L.invariants(s);let x=M.start(62027015);x.actors[5].credits=0;x.actors[11].credits=0;L.seal(x);const before=L.copy(x);T.domestic(x);assert.deepEqual(x,before);''')


def test_population_growth_costs_resources_and_respects_capacity():
    node(PRE+r'''let s=M.start(62027015);for(const n of s.systems){for(const g of L.goods)n.stock[g]=50;}s.systems[3].capacity=2;s.systems[7].capacity=2;s.systems[7].blockadedUntil=3;L.seal(s);const current=L.copy(s),newer=L.copy(s);T.tick(current,'current');T.tick(newer,'restructured');assert.equal(current.systems[3].population,30);assert.equal(newer.systems[3].population,31);assert.equal(newer.systems[7].population,30);assert.equal(newer.metrics.populationBorn,1);assert(newer.ledger.sink.food>=current.ledger.sink.food+2);assert(newer.ledger.sink.energy>=current.ledger.sink.energy+2);L.invariants(newer);''')


@pytest.mark.parametrize('variant',['current','restructured'])
def test_complete_legal_set_and_hidden_state_isolation(variant):
    node(PRE+f'''let s=M.start(62027015);let req={{op:'plan',variant:'{variant}',state:s,actor:0,width:2,capitalIDs:[3]}};let a=T.run(req);assert.deepEqual(a.keys,L.actions(s,0).map(L.key));assert.equal(a.short.length,a.keys.length);assert.equal(a.unassisted.length,a.keys.length);assert(a.unassisted.every(x=>x.length===2&&x.every(y=>y.length===4)));assert(a.deep.every(x=>x.paths.length===2&&x.paths.every(y=>y.trace.length===5)));assert(a.deep.some(x=>x.index===0));let z=L.copy(s);z.systems[4].stock.energy+=200;z.systems[4].fleet+=10;z.actors[8].credits+=100;L.seal(z);let b=T.run({{...req,state:z}});delete a.stateHash;delete b.stateHash;assert.deepEqual(a,b);''')


def test_neural_integration_bounded_and_gate(tmp_path):
    import numpy as np
    from tools import nanojev_sc08b_gs04b4 as B4
    class Cap:
        def __init__(self):
            self.calls=0;self.context=4096;self.h=SimpleNamespace(tok=None);self.N=SimpleNamespace(native_ids=lambda *a,**k:None)
        def score(self,view,policy,rows,anchor):
            assert policy=='A' and anchor is None;self.calls+=len(rows)
            return None,{'wide':np.arange(len(rows),dtype=float).tolist()},len(rows),['substitute']*len(rows)
    # Initial ruler trajectories genuinely tie on the D1 geometry panel.
    initial=T.World(tmp_path,T.plan_for('current',62027015,1,'sim',tmp_path,True,4));c=Cap()
    view,d=T.infer(initial,(None,None,B4,c))
    assert d['modelCalls']==0 and d['neuralStatus']=='NONDISCRIMINATING'
    # Use a real-law stressed fixture with distinguishable projected trajectories.
    state=json.loads(subprocess.check_output(['node','-e',PRE+r'''let s=M.start(62027015);s.systems[3].stock.food=1;s.systems[3].stock.energy=0;s.systems[3].capacity=2;L.seal(s);for(let a=0;a<5;a++)L.execute(s,a,{k:'wait'});console.log(JSON.stringify(s));'''],cwd=T.BRIDGE.parent))
    w=SimpleNamespace(actor=5,state=state,variant='current',spec={'width':4},initial_capitals={0:[3],1:[7]})
    view,d=T.infer(w,(None,None,B4,c))
    assert d['modelCalls']>0 and d['modelCalls']<=5
    assert len(d['scores'])==len(view['keys'])
    assert max(abs(a-b) for a,b in zip(d['deepMathScores'],d['deepAdjustedScores']))<=.0125+1e-12
    assert d['neural']['status']=='APPLIED'


@pytest.mark.parametrize('variant',['current','restructured'])
def test_full_round_replay_resume(variant,tmp_path):
    p=T.plan_for(variant,62027015,1,'sim',tmp_path,True,2);w=T.World(tmp_path,p)
    for i in range(12):
        started=time.monotonic();view,d=T.infer(w,None);w.action(view,d,'forced' if len(view['keys'])==1 else 'inferred',started)
        if i==5:w=T.World(tmp_path,p);assert w.step==6
    w.tick();r=T.Store(tmp_path).load(T.RUN)
    assert r['complete'] and r['verifiedSteps']==13 and w.calls==0
    assert len(r['frames'])==14 and r['frames'][-1]['state']==w.state
    assert all(f['decision']['selectedPlan'] is not None for f in r['frames'] if f['kind']=='action' and f['decision']['legalCount']>1)
    assert w.state['metrics']['invalid']==0
    f=w.folder/'step-00000002.json';z=T.RP.read(f);z['payload']['state']['t']=99;T.S.write(f,z)
    with pytest.raises(ValueError,match='Payload hash mismatch'):T.Store(tmp_path).load(T.RUN)
