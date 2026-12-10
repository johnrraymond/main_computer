"""Policy-only refinement: real-law tests and substitute-neural orchestration."""
import copy
import json
import subprocess
import time
from types import SimpleNamespace
import pytest
from tools import nanojev_sc08b_transform_refined as R
from tools import nanojev_sc08b_transform as T

PRE=r'''const assert=require('node:assert/strict'),M=require('./sc08b_smoke_game.js'),T=require('./sc08b_transform_game.js'),R=require('./sc08b_transform_refined.js'),L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');'''

def node(script):
    return subprocess.check_output(['node','-e',PRE+script],cwd=R.BRIDGE.parent,encoding='utf-8')

@pytest.mark.parametrize('variant',['current','restructured'])
def test_same_laws_and_root_coverage(variant):
    node(f'''let s=M.start(62027015);const req={{op:'plan',variant:'{variant}',state:s,actor:0,width:4,capitalIDs:[3]}};let p=R.run(req);assert.deepEqual(p.keys,L.actions(s,0).map(L.key));assert(p.deep.length<=5);assert(p.deep.some(d=>p.keys[d.index].startsWith('offer:')));assert(p.deep.some(d=>d.index===0));assert.equal(p.rootLocalRunway.length,p.keys.length);const offer=p.deep.find(d=>p.keys[d.index].startsWith('offer:'));assert(offer.paths[0].orders.some(o=>o.actor===6&&o.key.startsWith('accept:')));assert(!offer.paths[1].orders.some(o=>o.actor===6&&o.key.startsWith('accept:')));let x=L.copy(s);x.systems[4].stock.energy+=100;x.systems[4].fleet+=10;x.actors[8].credits+=100;L.seal(x);let q=R.run({{...req,state:x}});delete p.stateHash;delete q.stateHash;assert.deepEqual(p,q);for(const actor of M.schedule(s))L.execute(s,actor,{{k:'wait'}});assert.deepEqual(R.run({{op:'tick',variant:'{variant}',state:L.copy(s)}}),T.run({{op:'tick',variant:'{variant}',state:L.copy(s)}}));''')

def test_recurring_flow_and_blockades():
    node(r'''let s=M.start(62027015),p=0;let reactor=L.own(s,p).find(n=>n.kind==='reactor'),capital=L.own(s,p).find(n=>n.kind==='capital');capital.stock.energy=0;L.seal(s);let before=R.flow(s,p,'current');const row=f=>f.systems.find(r=>r.id===capital.id&&r.g==='energy');assert.equal(row(before).coverage,0);const key=L.actions(s,5).find(a=>a.k==='route'&&a.i===reactor.id&&a.j===capital.id&&a.g==='energy');assert(key);L.execute(s,5,key);let after=R.flow(s,p,'current');assert(row(after).coverage>row(before).coverage);assert(row(after).runway>row(before).runway);assert(after.balances.find(r=>r.good==='food').net<0);capital.blockadedUntil=s.t+2;assert.equal(row(R.flow(s,p,'current')).coverage,0);L.invariants(s);''')

def test_nomination_keeps_local_opportunity_and_offer():
    node(r'''const legal=[{k:'wait'},{k:'research'},{k:'grant'},{k:'route'},{k:'offer'},{k:'reform'}],short=[.1,.9,.8,.2,.01,.7],panel=legal.map((_,i)=>[[[i===5?.8:.4]],[[i===5?.8:.4]]]),local=legal.map((_,i)=>[[[i===3?.9:.1]],[[i===3?.9:.1]]]);const r=R.nominate(legal,short,panel,4,local,[{id:3,g:'food'}]);assert(r.indices.includes(1)&&r.indices.includes(3)&&r.indices.includes(4)&&r.indices.includes(0));assert.equal(r.reason[3],'weakest-improvable-local-runway');assert(r.indices.length<=5);''')

def candidate(v):
    metric={k:v for k in ('minCapitalHeld','minTerritory','capitalPopulation','population','capitalFood','capitalEnergy','capitalFleet','fleet','capacity')}
    return {'paths':[{'vectors':[[v,v]]*4,'trace':[{}]+[metric.copy() for _ in range(4)]} for _ in range(2)]}

def test_dominance_is_not_scalar_or_terminal_only():
    better=candidate(.8);worse=candidate(.7);tradeoff=copy.deepcopy(worse);tradeoff['paths'][1]['trace'][2]['capitalFood']=.9
    assert R.eligible_finalists([better,worse,tradeoff])==[0,2]
    assert R.eligible_finalists([better,copy.deepcopy(better)])==[0,1]

@pytest.mark.parametrize('variant',['current','restructured'])
def test_committed_round_and_replay(variant,tmp_path):
    p=R.plan_for(variant,62027015,1,'sim',tmp_path,True,2);w=R.World(tmp_path,p)
    for i in range(12):
        start=time.monotonic();v,d=R.infer(w,None);w.action(v,d,'forced' if len(v['keys'])==1 else 'inferred',start)
        if i==5:w=R.World(tmp_path,p);assert w.step==6
    w.tick();r=R.Store(tmp_path).load(R.RUN)
    assert r['complete'] and r['verifiedSteps']==13 and w.calls==0 and w.state['metrics']['invalid']==0
    assert r['frames'][-1]['state']==w.state
    assert R.RP.envelope(w.folder/'step-00000001.json')['payload']['decision']['nomination']

def test_neural_bound_and_dominated_selection(monkeypatch):
    import numpy as np
    from tools import nanojev_sc08b_gs04b4 as B4
    class Cap:
        calls=0;context=4096;h=SimpleNamespace(tok=None);N=SimpleNamespace(native_ids=lambda *a,**k:None)
        def score(self,view,policy,rows,anchor):
            self.calls+=len(rows)
            return None,{'wide':np.arange(len(rows),dtype=float).tolist()},len(rows),['substitute']*len(rows)
    # Real-law position; mock only the neural readout and the discrimination gate.
    state=json.loads(node(r'''let s=M.start(62027015);s.systems[3].stock.food=1;s.systems[3].stock.energy=0;s.systems[3].capacity=2;L.seal(s);for(let a=0;a<5;a++)L.execute(s,a,{k:'wait'});console.log(JSON.stringify(s));'''))
    w=SimpleNamespace(actor=5,state=state,variant='current',spec={'width':4,'neuralInfluence':5.},initial_capitals={0:[3],1:[7]})
    monkeypatch.setattr(B4.E,'discrimination',lambda *a:{'pass':True})
    v,d=R.infer(w,(None,None,B4,Cap()))
    assert d['modelCalls']>0 and d['modelCalls']<=5
    assert max(abs(a-b) for a,b in zip(d['deepMathScores'],d['deepAdjustedScores']))<=.00625+1e-12
    assert max(range(len(v['keys'])),key=d['scores'].__getitem__) in d['eligibleFinalists']
    w.spec['neuralInfluence']=0
    _,off=R.infer(w,(None,None,B4,Cap()));assert off['modelCalls']==0
