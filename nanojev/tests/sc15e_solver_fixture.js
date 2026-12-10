'use strict';
const assert=require('node:assert/strict');
const {solve}=require('../tools/sc15e_supply_solver.js');
const {networkFlow}=require('../tools/sc14b_network_flow.js');
const goods=['ore','energy','food','parts','equipment'];
const L={own:(s,p)=>s.systems.filter(n=>n.owner===p),goods,pair:(i,j)=>[Math.min(i,j),Math.max(i,j)].join(':'),recipes:{reactor:{out:{energy:20}},relay:{out:{}},fabricator:{out:{parts:3}}}};
const T={demand:(n,g)=>g==='energy'?n.demand:0};
const f=(s,p)=>networkFlow(s,p,'current',L,T);
const state={t:0,actors:[{p:0,role:'commerce'}],systems:[['reactor',1],['relay',1],['relay',1],['fabricator',4]].map(([kind,demand],id)=>({id,kind,owner:0,demand,capacity:1,damage:0,blockadedUntil:0,stock:Object.fromEntries(goods.map(g=>[g,0]))})),links:[[0,1],[0,2],[1,3],[2,3]].map(([a,b])=>({a,b,capacity:8})),routes:[]};
const keys=state.links.flatMap(({a,b})=>[`route:${a}:${b}:energy:`,`route:${b}:${a}:energy:`]);const o={polity:0,target:3,good:'energy',minimum_coverage:1};
const orig=JSON.stringify(state);let r=solve(state,0,keys,o,f);assert.equal(r.status,'NOMINAL_WITNESS');assert.equal(r.selected.keys.length,4);assert.equal(r.selected.coverage,1);assert.equal(JSON.stringify(state),orig);
r=solve(state,0,keys,o,f,{maxStages:2});assert.equal(r.status,'NO_WITNESS_IN_BOUNDS');assert.equal(Math.max(...r.candidates.map(c=>c.coverage)),.5);
r=solve(state,0,keys,o,f,{maxEvaluations:1});assert.equal(r.status,'SEARCH_BUDGET_EXHAUSTED');assert.equal(r.evaluations,1);
r=solve(state,0,keys.filter(k=>!k.startsWith('route:2:3:')),o,f);assert.equal(r.status,'NO_WITNESS_IN_BOUNDS');
console.log('SOLVER_FIXTURE_PASS');
// Optional recorded SC15C case. The inputs are the exact archived rows at the
// final tick, not a substitute implementation of the native game recipes.
if(process.argv[2]){
 const c=JSON.parse(require('node:fs').readFileSync(process.argv[2],'utf8')),s=c.state,rows=c.flow.network.rows;
 const R={...L,recipes:{}};
 for(const n of s.systems.filter(n=>n.owner===2)){const cap=Math.max(0,n.capacity-Math.floor(n.damage/2));R.recipes[n.kind]={out:Object.fromEntries(goods.map(g=>[g,cap?rows.find(r=>r.id===n.id&&r.g===g).q/cap:0]))};}
 const F=(s,p)=>networkFlow(s,p,'current',R,{demand:(n,g)=>rows.find(r=>r.id===n.id&&r.g===g).d});
 assert.deepEqual(F(s,2).network.rows,rows);
 const x=solve(s,17,c.keys,{polity:2,target:15,good:'energy',minimum_coverage:1},F);
 assert.equal(x.status,'NOMINAL_WITNESS');assert.equal(x.selected.keys.length,3);assert.equal(x.selected.coverage,1);console.log('RECORDED_FLOW_WITNESS',JSON.stringify({keys:x.selected.keys,evaluations:x.evaluations}));
}
