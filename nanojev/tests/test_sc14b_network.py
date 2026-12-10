"""SC14B network conservation and unchanged planner authority tests."""
from pathlib import Path
import subprocess
import json
import os
import pytest

HERE=Path(__file__).resolve().parents[1]/'tools'

JS=r'''
const assert=require('node:assert/strict'),{networkFlow}=require(process.argv[1]);
const L={goods:['energy','parts'],recipes:{reactor:{out:{energy:20}},relay:{out:{}},factory:{out:{}},supplier:{out:{parts:20,energy:20}}},own:(s,p)=>s.systems.filter(n=>n.owner===p),pair:(a,b)=>[Math.min(a,b),Math.max(a,b)].join(':')};
const T={demand:(n,g)=>n.d[g]||0};
const node=(id,kind,energy=0,parts=0)=>({id,kind,owner:0,capacity:1,damage:0,blockadedUntil:0,stock:{energy:0,parts:0},d:{energy,parts}});
const route=(i,j,g='energy')=>({actor:0,i,j,g});
const link=(a,b,capacity=8)=>({a,b,capacity});
const state=(systems,links,routes)=>({systems,links,routes,t:0,actors:[{p:0},{p:1}]});
const row=(f,id,g='energy')=>f.network.rows.find(r=>r.id===id&&r.g===g);
const run=s=>{const before=JSON.stringify(s),f=networkFlow(s,0,'current',L,T);assert.equal(JSON.stringify(s),before);assert(f.values.every(x=>x>=0&&x<=1));
 for(const r of f.network.rows){assert.equal(r.balance,r.q-r.d+r.incoming-r.outgoing-r.fees);assert(r.fees>=0);assert(r.outgoing===0||r.balance>=0);}
 for(const g of L.goods){const a=f.network.rows.filter(r=>r.g===g);assert.equal(a.reduce((v,r)=>v+r.incoming-r.outgoing,0),0);}
 for(const e of f.network.edges)assert(e.used>=0&&e.used<=4);
 for(const [k,c] of f.network.lanes){const l=s.links.find(l=>L.pair(l.a,l.b)===k);assert(c>=0);assert.equal(l.capacity-c,f.network.edges.filter(e=>e.k===k).reduce((v,e)=>v+e.used,0));}
 assert.equal(f.network.rows.filter(r=>r.g==='energy').reduce((v,r)=>v+r.fees,0),f.network.edges.filter(e=>e.used>0).length);return f;};
const base=()=>state([node(0,'reactor',1),node(1,'relay',1),node(2,'factory',2)],[link(0,1),link(1,2)],[route(0,1),route(1,2)]);
const tests={
 relay(){const s=base(),f=run(s);assert.equal(row(f,2).incoming,2);assert.equal(row(f,1).incoming,4);assert.equal(row(f,1).outgoing,2);assert.equal(row(f,1).fees,1);assert.equal(row(f,0).outgoing,4);},
 missing(){const s=base();s.routes.pop();const f=run(s);assert.equal(row(f,2).incoming,0);},
 constrained(){const s=base();s.systems[1].d.energy=3;const f=run(s);assert.equal(row(f,2).incoming,0);assert.equal(row(f,1).incoming,3);},
 blocked(){const s=base();s.systems[1].blockadedUntil=1;assert.equal(row(run(s),2).incoming,0);},
 foreign(){const s=base();s.systems[1].owner=1;assert.equal(row(run(s),2).incoming,0);},
 noProduction(){const s=state([node(0,'relay',1),node(1,'relay',1)],[link(0,1)],[route(0,1),route(1,0)]);s.systems[0].stock.energy=1000;assert.equal(row(run(s),1).incoming,0);},
 shared(){const s=state([node(0,'supplier'),node(1,'factory',2,4)],[link(0,1,4)],[route(0,1),route(0,1,'parts')]);const f=run(s);assert.equal(row(f,1).incoming,2);assert.equal(row(f,1,'parts').incoming,2);},
 fees(){const s=state([node(0,'supplier'),node(1,'relay',1),node(2,'factory',0,2)],[link(0,1),link(1,2)],[route(0,1),route(0,1,'parts'),route(1,2,'parts')]);const f=run(s);assert.equal(row(f,2,'parts').incoming,2);assert.equal(row(f,1).incoming,2);assert.equal(row(f,1).fees,1);},
 rollback(){const s=state([node(0,'supplier'),node(1,'relay',1),node(2,'factory',0,2)],[link(0,1,3),link(1,2)],[route(0,1),route(0,1,'parts'),route(1,2,'parts')]);const f=run(s);assert.equal(row(f,2,'parts').incoming,1);assert.equal(row(f,0).fees,2);},
 noFee(){const s=state([node(0,'supplier',20),node(1,'factory',0,2)],[link(0,1)],[route(0,1,'parts')]);const f=run(s);assert.equal(row(f,1,'parts').incoming,0);assert.equal(row(f,0).fees,0);},
 duplicate(){const s=base();s.routes.push(route(0,1),route(1,2));const f=run(s);assert.equal(f.network.edges.length,2);assert.equal(row(f,2).incoming,2);},
 variant(){assert.throws(()=>networkFlow(base(),0,'restructured',L,T),/CURRENT_ONLY/);},
};tests[process.argv[2]]();
'''

@pytest.mark.parametrize('case',['relay','missing','constrained','blocked','foreign','noProduction','shared','fees','rollback','noFee','duplicate','variant'])
def test_network(case):
    r=subprocess.run(['node','-e',JS,str(HERE/'sc14b_network_flow.js'),case],capture_output=True,text=True)
    assert r.returncode==0,r.stderr

def test_forecast_source_diff():
    old=(HERE/'sc13a_expanded_trade.js').read_text();new=(HERE/'sc14b_network_trade.js').read_text()
    start=old.index('function flow(');end=old.index('function potential(',start)
    expected=old[:start]+"const {networkFlow}=require('./sc14b_network_flow.js');\nfunction flow(s,p,variant){return networkFlow(s,p,variant,L,T);}\n"+old[end:]
    expected=expected.replace('module.exports={run,plan,flow,','module.exports={run,plan,trace,flow,').replace("assert(['current','restructured'].includes(r.variant));", "assert.equal(r.variant,'current','SC14B_CURRENT_ONLY');")
    assert new==expected

def test_runner_source_diff():
    old=(HERE/'nanojev_sc13a_experiment.py').read_text();new=(HERE/'nanojev_sc14b_experiment.py').read_text()
    expected=old.replace('SC13A','SC14B').replace('sc13a.space-captain.expanded.v1','sc14b.space-captain.network.v1').replace("BRIDGE = HERE / 'sc13a_expanded_trade.js'", "BRIDGE = HERE / 'sc14b_network_trade.js'").replace("('nanojev_sc13a_experiment.py','sc13a_expanded_game.js','sc13a_expanded_trade.js')", "('nanojev_sc14b_experiment.py','sc13a_expanded_game.js','sc14b_network_trade.js','sc14b_network_flow.js')").replace("spec['mode']=='sim'", "spec['variant']=='current' and spec['mode']=='sim'",1).replace("choices=('current','restructured')", "choices=('current',)").replace('SC14B expanded-universe probe, using the SC11B hybrid intelligence unchanged.', 'SC14B forward expanded-universe challenger; installed-route network valuation.')
    assert new==expected

@pytest.mark.parametrize('filename',['sc14b_network_trade.js','sc14b_network_probe.js'])
def test_syntax(filename):
    p=subprocess.run(['node','--check',str(HERE/filename)],capture_output=True,text=True)
    assert p.returncode==0,p.stderr
