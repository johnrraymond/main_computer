'use strict';
const assert=require('node:assert/strict'),G=require('../tools/sc15g_dependency_solver.js'),{networkFlow}=require('../tools/sc14b_network_flow.js');
const goods=['ore','energy','food','parts','equipment'];
const L={goods,own:(s,p)=>s.systems.filter(n=>n.owner===p),pair:(i,j)=>[Math.min(i,j),Math.max(i,j)].join(':'),recipes:{reactor:{in:{},out:{energy:20}},mine:{in:{energy:1},out:{ore:4}},fabricator:{in:{ore:2,energy:2},out:{parts:3}}}};
const T={demand:(n,g)=>Math.max(0,n.capacity-Math.floor(n.damage/2))*(L.recipes[n.kind].in[g]||0)+(g==='energy'?(n.project?1:0):0)};
const state={t:0,actors:[{p:0,role:'commerce',credits:20}],systems:['reactor','mine','fabricator'].map((kind,id)=>({id,kind,owner:0,capacity:1,damage:0,blockadedUntil:0,stock:Object.fromEntries(goods.map(g=>[g,0]))})),links:[[0,1],[0,2],[1,2]].map(([a,b])=>({a,b,capacity:8})),routes:[]};
const legal=s=>s.links.flatMap(({a,b})=>goods.flatMap(g=>[`route:${a}:${b}:${g}:`,`route:${b}:${a}:${g}:`])).filter(k=>!s.routes.some(r=>k===`route:${r.i}:${r.j}:${r.g}:`));
const flow=(s,p)=>networkFlow(s,p,'current',L,T),o={polity:0,target:2},original=JSON.stringify(state);
let r=G.solve(state,0,legal(state),o,L,T,flow);assert.equal(r.status,'JOINT_NOMINAL_WITNESS');assert.equal(r.selected.keys.length,3);assert.equal(r.selected.min,1);assert.equal(r.selected.otherCoverageLoss.length,0);assert(r.energySeedEvaluations>0);assert(r.evaluations+r.energySeedEvaluations<=256);assert.equal(JSON.stringify(state),original);
const installed=structuredClone(state);for(const k of r.selected.keys){const [,i,j,g]=k.split(':');installed.routes.push({actor:0,i:+i,j:+j,g});}assert.equal(G.solve(installed,0,legal(installed),o,L,T,flow).status,'ALREADY_NOMINALLY_SATISFIED');
installed.systems[2].capacity=3;r=G.solve(installed,0,legal(installed),o,L,T,flow);assert.deepEqual(r.initial.dependencies.map(x=>x.demand),[6,6]);assert(r.initial.min<1);assert(!r.selected||r.selected.keys.every(k=>legal(installed).includes(k)));
const limited=G.solve(state,0,legal(state),o,L,T,flow,{maxStages:2});assert.notEqual(limited.status,'JOINT_NOMINAL_WITNESS');assert(limited.evaluations+limited.energySeedEvaluations<=256);
const noOre=G.solve(state,0,legal(state).filter(k=>!k.includes(':ore:')),o,L,T,flow);assert.notEqual(noOre.status,'JOINT_NOMINAL_WITNESS');
const poor=structuredClone(state);poor.actors[0].credits=1;assert.equal(G.solve(poor,0,legal(poor),o,L,T,flow).status,'NO_LEGAL_ROUTE_BUDGET');
// Shared fee/lane budget: individually possible energy and ore are not a
// jointly adequate candidate when the only route lane lacks capacity.
const tight=structuredClone(state);tight.links=[{a:0,b:1,capacity:8},{a:1,b:2,capacity:3}];r=G.solve(tight,0,legal(tight),o,L,T,flow);assert.notEqual(r.status,'JOINT_NOMINAL_WITNESS');
assert.throws(()=>G.solve(state,0,legal(state),{polity:1,target:2},L,T,flow));
console.log('SC15G_JOINT_FIXTURE_PASS');
