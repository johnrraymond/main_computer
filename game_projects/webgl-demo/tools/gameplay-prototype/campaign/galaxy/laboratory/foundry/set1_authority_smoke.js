'use strict';
const assert=require('node:assert/strict'),L=require('../lab'),A=require('./set1_authority'),D=require('../../../decision'),crypto=require('node:crypto');
const r={description:'authored calibration',objective:'capacity',rules:[{name:'calibration',role:'industry',kind:'any',guard:'always',cost:'energy',amount:2,output:'capacity',yield:1,share:true,words:[1]}]};
const w=A.start(17,{0:r}),id=L.id(0,'industry'),a=A.legal(w,id).find(a=>a.k==='affix');assert(a);const start=JSON.stringify(w),n=w.s.systems[a.i],before=n.capacity,energy=n.stock.energy;
assert.equal(A.expose(w,id).schema,'sc08.set1.actor-interface.v1');assert(A.expose(w,id).actions.some(x=>A.key(x)===A.key(a)));
const forecast=A.projectObservation(w,id,a);assert.equal(forecast.systems[a.i].capacity,before+1);assert.equal(JSON.stringify(w),start);
assert.throws(()=>A.execute(w,id,{k:'affix',i:35,owner:0,index:0}),/ILLEGAL_ORDER/);assert.equal(JSON.stringify(w),start);
const replay=A.simulate(w,id,a);assert.equal(replay.s.systems[a.i].capacity,before+1);assert.equal(JSON.stringify(w),start);
A.execute(w,id,a);assert.equal(n.capacity,before+1);assert.equal(n.stock.energy,energy-2);assert.equal(w.uses.length,1);assert.equal(A.legal(w,id).length,0);assert(L.invariants(w.s));
// Pact makes the exact same declared capability available to a different polity.
const borrower=L.id(1,'industry');assert(!A.legal(w,borrower).some(x=>x.k==='affix'));w.s.pacts[L.pair(0,1)]=3;let borrowed=A.legal(w,borrower).find(x=>x.k==='affix');assert(borrowed);A.execute(w,borrower,borrowed);assert(w.uses.at(-1).borrowed);assert(L.invariants(w.s));
L.tick(w.s);delete w.s.pacts[L.pair(0,1)];assert(!A.legal(w,borrower).some(x=>x.k==='affix'));
// Human takeover and release use the same action authority, with continuous state.
const human=A.legal(w,id).find(x=>x.k==='wait');const t=w.s.t;A.round(w,{[id]:human});assert.equal(w.s.t,t+1);assert(w.decisions.some(x=>x.manual&&x.id===id));A.round(w);assert.equal(w.s.t,t+2);assert(L.invariants(w.s));
assert.throws(()=>A.validate({...r,rules:[{...r.rules[0],amount:0}]}),/CONVERSION_RANGE/);assert.throws(()=>A.validate({...r,rules:[{...r.rules[0],output:'victory'}]}),/CONVERSION_TYPE/);
// Synthetic head tests decision contract only, not actual learned model qualification.
const fixture={schema:'sc03.ai17.head.v1',kind:'fixture',checkpoint_sha256:'TEST_ONLY',layers:[[96,19],[48,96],[1,48]].map(([n,m])=>({w:Array.from({length:n},()=>Array(m).fill(.01)),b:Array(n).fill(0)}))};
const z=A.start(17,{0:r}),p=A.decisionProbe(z,id,A.legal(z,id),D.model(fixture));assert(p);assert(p.candidates.some(x=>x.k==='affix'));assert(p.candidates.some(x=>x.k!=='affix'));assert(p.scores.every(Number.isFinite));assert.equal(z.s.t,0);assert.equal(z.uses.length,0);
assert.throws(()=>A.experiment({turns:4,seeds:[1],variants:[],model:{...fixture,kind:'qualified'},modelHash:'incorrect',checkpoint:'TEST_ONLY'}),/AI17_LINEAGE_MISMATCH/);
console.log('SC08 SET1 AUTHORITY PASS: legal/illegal, projection isolation, resource conservation, sharing/revocation, command continuity, synthetic head interface, lineage rejection');
