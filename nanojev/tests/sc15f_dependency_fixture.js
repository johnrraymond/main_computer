'use strict';
const assert=require('node:assert/strict'), P=require('../tools/sc15f_dependency_probe.js');
const goods=['ore','energy','food','parts','equipment'];
const L={goods,recipes:{fabricator:{in:{ore:2,energy:2},out:{parts:3}},mine:{in:{energy:1},out:{ore:4}}},invariants(s){assert(s.systems.every(n=>Object.values(n.stock).every(v=>v>=0)));}};
const T={demand(n,g){return Math.max(0,n.capacity-Math.floor(n.damage/2))*(L.recipes[n.kind].in[g]||0)+(g==='energy'?Math.ceil(n.fleet/4)+(n.project?1:0):0);}};
const stock=(ore,energy,parts)=>({ore,energy,food:0,parts,equipment:0});
const state={t:8,systems:[{id:0,kind:'fabricator',owner:0,capacity:1,damage:0,fleet:0,population:10,project:{remaining:1},stock:stock(0,2,5),blockadedUntil:0},{id:1,kind:'mine',owner:0,capacity:2,damage:0,fleet:0,population:10,project:null,stock:stock(20,30,0),blockadedUntil:0}],routes:[],actors:[{id:0,p:0,role:'commerce'},{id:1,p:0,role:'industry'}],acted:[],ledger:{source:stock(0,0,0),sink:stock(0,0,0)},metrics:{}};
const a=P.snapshot(state,0,L,T);assert.deepEqual(a.energyComponents,{production:2,fleet:0,project:1});assert.equal(a.nominalDemand.energy,3);
const after=structuredClone(state);after.t++;after.systems[0].capacity++;after.systems[0].project=null;after.systems[0].stock.energy=5;
const x=P.tickEvidence(state,after,0,L,T);assert.deepEqual(x.energyDemandDelta,{production:2,fleet:0,project:-1});assert.equal(x.after.nominalDemand.energy,4);assert.equal(x.recipeInputShortfallBefore.ore,2);assert.equal(x.stockDelta.parts,0);
const original=JSON.stringify(state);const p=P.provision(state,0,['ore','energy'],L,T);assert.equal(p.status,'READY');assert.equal(p.state.systems[0].stock.ore,2);assert.equal(p.state.systems[0].stock.energy,3);for(const g of goods)assert.equal(p.state.systems.reduce((v,n)=>v+n.stock[g],0),state.systems.reduce((v,n)=>v+n.stock[g],0));assert.equal(JSON.stringify(state),original);
const bad=structuredClone(state);bad.systems[1].stock.ore=0;assert.equal(P.provision(bad,0,['ore'],L,T).status,'INSUFFICIENT_DONOR_RESERVE');
let calls=[];const B={run(r){calls.push(r.op);if(r.op==='legal')return {keys:['wait','other'],orders:[{k:'wait'},{k:'other'}],stateHash:String(r.state.acted.length)};assert.equal(r.key,'wait');assert.equal(r.stateHash,String(r.state.acted.length));assert.deepEqual(r.scores,[1,0]);const s=structuredClone(r.state);s.acted.push(r.actor);return {state:s,receipt:{actor:r.actor,key:r.key,invariants:true}};}};
const w=P.waitBlock(B,state,2);assert.deepEqual(w.state.acted,[0,1]);assert.deepEqual(calls,['legal','apply','legal','apply']);assert.equal(JSON.stringify(state),original);assert.throws(()=>P.waitBlock(B,state,3));
// Existing solver is called, not replaced; stale remaining actions refuse overlay.
const flow=()=>({network:{rows:[{id:0,g:'energy',q:0,d:4,incoming:1,outgoing:0,fees:0}]}});
const review=P.recheck(state,0,{keys:['wait']},{polity:0,target:0,good:'energy'},['route:1:0:energy:'],{flow},{solve(){return {status:'NO_WITNESS_IN_BOUNDS',initialCoverage:.25,candidates:[],selected:null,evaluations:0,seconds:0};}});assert.equal(review.remainingCurrentlyLegal,false);assert.equal(review.remainingNominalCoverage,null);assert.equal(review.bestCoverage,.25);
console.log('SC15F_FIXTURE_PASS');
