"""Conditional trade screening, using the existing physical law and replay contracts."""
import json
import subprocess
import time
from types import SimpleNamespace
import pytest
from tools import nanojev_sc08b_transform_trade as R
from tools import nanojev_sc08b_transform_refined as V2
from tools import nanojev_sc08b_transform as T

PRE=r'''const assert=require('node:assert/strict'),M=require('./sc08b_smoke_game.js'),T=require('./sc08b_transform_game.js'),R=require('./sc08b_transform_trade.js'),L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');
function fixture(){let s=M.start(62027015);s.pacts['0:1']=20;s.systems[7].stock.food=24;s.systems[7].stock.energy=24;s.systems[3].stock.food=1;L.seal(s);for(let a=0;a<11;a++)L.execute(s,a,{k:'wait'});M.validate(s);return s;}
'''
def node(script):
    return subprocess.check_output(['node','-e',PRE+script],cwd=R.BRIDGE.parent,encoding='utf-8')

@pytest.mark.parametrize('variant',['current','restructured'])
def test_conditional_offer_all_roots_and_hidden_state(variant):
    node(f'''let s=fixture(),req={{op:'plan',variant:'{variant}',state:s,actor:11,width:4,capitalIDs:[7]}},p=R.run(req);assert.deepEqual(p.keys,L.actions(s,11).map(L.key));assert(p.deep.length<=5);let trade=p.keys.map((k,i)=>[k,i]).filter(([k])=>k.startsWith('trade:'));assert(trade.length>1);let food=p.keys.indexOf('trade:7:3:food:'),ore=p.keys.indexOf('trade:7:3:ore:');assert(food>=0&&ore>=0);assert.notEqual(p.short[food],p.short[ore]);assert(p.tradeScreen[food].every(h=>h.accepted.transaction.executed&&h.accepted.transaction.turn===1&&h.nonaccepted.transaction===null));assert(p.tradeScreen[food].every(h=>h.accepted.transaction.key==='accept-trade:7:3:food:'));assert(p.deep.some(d=>d.index===food));let f=p.deep.find(d=>d.index===food);assert(f.paths[0].transaction?.executed);assert.equal(f.paths[1].transaction,null);let x=L.copy(s);x.systems[3].stock.food+=100;x.systems[3].stock.energy+=100;x.actors[5].credits+=10;L.seal(x);let q=R.run({{...req,state:x}});delete p.stateHash;delete q.stateHash;assert.deepEqual(p,q);''')

def test_transaction_costs_and_blocked_failure():
    node(r'''let s=fixture();L.execute(s,11,{k:'trade',i:7,j:3,g:'food'});T.tick(s,'current');for(const actor of M.schedule(s)){if(actor===5)break;L.execute(s,actor,{k:'wait'});}let a=L.actions(s,5).find(a=>a.k==='accept-trade');assert(a);let c=L.copy(s),before=L.totals(c),sell=c.actors[11].credits,buy=c.actors[5].credits,food=c.systems[3].stock.food,energy=c.systems[7].stock.energy;let tx=R.transaction(c,5,a);assert(tx.executed);assert.equal(c.systems[3].stock.food,food+4);assert.equal(c.systems[7].stock.energy,energy-1);assert.equal(c.actors[11].credits,sell+5);assert.equal(c.actors[5].credits,buy-5);assert.equal(L.totals(c).credits,before.credits);L.invariants(c);s.systems[7].blockadedUntil=s.t+2;let blocked=R.transaction(s,5,a);assert(!blocked.executed);assert.equal(blocked.sellerGain,0);assert.equal(blocked.buyerGain,0);assert.equal(R.tradeAdjustment(blocked,0),0);L.invariants(s);''')

def test_persistent_dependency_is_not_delivered_supply():
    node(r'''let s=fixture(),r=R.dependency(s,0).find(x=>x.g==='food');assert(r.netDeficit>0&&r.runway!==null);assert(r.possibleForeignSources.some(x=>x.foreignComponent.includes(6)));let stock=r.stock;let c=L.copy(s);c.pacts={};let q=R.dependency(c,0).find(x=>x.g==='food');assert.equal(q.stock,stock);assert.equal(q.netDeficit,r.netDeficit);assert.equal(q.coverage,r.coverage);assert.equal(q.possibleForeignSources.length,0);assert.equal(R.tradeAdjustment({executed:false},0),0);assert(R.tradeAdjustment({executed:true,seller:0,buyer:1,sellerGain:.1,buyerGain:-.1},0)<0);''')

@pytest.mark.parametrize('variant',['current','restructured'])
def test_unchanged_tick_and_nontrade_root(variant):
    s=T.game(variant,'start',seed=62027015)['state']; req=dict(state=s,actor=0,capitalIDs=[3],width=4)
    a=R.game(variant,'plan',**req); b=V2.game(variant,'plan',**req)
    assert a['keys']==b['keys'] and a['short']==b['short'] and a['selection']==b['selection']
    assert [x['score'] for x in a['deep']]==[x['score'] for x in b['deep']]
    assert all(x is None for x in a['tradeScreen'])
    node(f'''let s=M.start(62027015);for(const actor of M.schedule(s))L.execute(s,actor,{{k:'wait'}});assert.deepEqual(R.run({{op:'tick',variant:'{variant}',state:L.copy(s)}}),T.run({{op:'tick',variant:'{variant}',state:L.copy(s)}}));''')

@pytest.mark.parametrize('variant',['current','restructured'])
def test_complete_round_and_recovery(variant,tmp_path):
    plan=R.plan_for(variant,62027015,1,'sim',tmp_path,True,2);w=R.World(tmp_path,plan)
    for i in range(12):
        started=time.monotonic();v,d=R.infer(w,None);w.action(v,d,'forced' if len(v['keys'])==1 else 'inferred',started)
        if i==5:w=R.World(tmp_path,plan);assert w.step==6
    w.tick();data=R.Store(tmp_path).load(R.RUN)
    assert data['complete'] and data['verifiedSteps']==13 and w.calls==0 and w.state['metrics']['invalid']==0
    assert data['frames'][-1]['state']==w.state

def test_neural_budget_and_eligibility(monkeypatch):
    import numpy as np
    from tools import nanojev_sc08b_gs04b4 as B4
    class Cap:
        calls=0;context=4096;h=SimpleNamespace(tok=None);N=SimpleNamespace(native_ids=lambda *a,**k:None)
        def score(self,view,policy,rows,anchor):
            self.calls+=len(rows)
            return None,{'wide':np.arange(len(rows),dtype=float).tolist()},len(rows),['substitute']*len(rows)
    state=json.loads(node('console.log(JSON.stringify(fixture()));'))
    w=SimpleNamespace(actor=11,state=state,variant='current',spec={'width':4,'neuralInfluence':5.},initial_capitals={0:[3],1:[7]})
    monkeypatch.setattr(B4.E,'discrimination',lambda *a:{'pass':True})
    v,d=R.infer(w,(None,None,B4,Cap()))
    assert 0<d['modelCalls']<=5
    assert max(abs(a-b) for a,b in zip(d['deepMathScores'],d['deepAdjustedScores']))<=.00625+1e-12
    assert max(range(len(v['keys'])),key=d['scores'].__getitem__) in d['eligibleFinalists']
    assert len(d['tradeScreen'])==len(v['keys'])
