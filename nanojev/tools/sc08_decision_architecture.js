/* Read-only counterfactual execution using sealed historical game law. */
'use strict';
const fs=require('fs'),assert=require('assert'),crypto=require('crypto'),path=require('path');
const root=path.resolve(process.argv[2]);
const L=require(path.join(root,'lab.js')),P=require(path.join(root,'planning.js'));
const input=JSON.parse(fs.readFileSync(0,'utf8'));
for(const name of ['lab.js','planning.js','policy.js','../../decision.js']) assert.strictEqual(crypto.createHash('sha256').update(fs.readFileSync(path.join(root,name))).digest('hex'),input.law[name],`LAW_HASH ${name}`);
const {initial,steps}=input;
let state=L.copy(initial);const positions=[];
const sum=xs=>xs.reduce((a,b)=>a+b,0);
function metrics(s,actor){const p=s.actors[actor].p,ns=L.own(s,p),caps=ns.filter(n=>n.kind==='capital'),q=s.polities[p];return {utility:P.value(L.observation(s,actor),[]),population:sum(ns.map(n=>n.population)),capitalPopulation:sum(caps.map(n=>n.population)),capitalFood:sum(caps.map(n=>n.stock.food)),capitalEnergy:sum(caps.map(n=>n.stock.energy)),capitalFleet:sum(caps.map(n=>n.fleet)),capitals:caps.length,territory:ns.length,fleet:sum(ns.map(n=>n.fleet)),capacity:sum(ns.map(n=>n.capacity)),technology:q.technology,legitimacy:q.legitimacy,credits:sum(s.actors.filter(a=>a.p===p).map(a=>a.credits)),shortages:s.metrics.shortages,populationLost:s.metrics.populationLost};}
function delta(s,b,actor){const a=metrics(s,actor),r=metrics(b,actor);return Object.fromEntries(Object.keys(a).map(k=>[k,a[k]-r[k]]));}
for(let i=0;i<steps.length;i++){
 const x=steps[i]; if(x.kind==='tick'){L.tick(state);L.invariants(state);assert.deepStrictEqual(state,x.state);continue;}
 const d=x.decision,a=d.actor,legal=L.actions(state,a);assert.deepStrictEqual(legal.map(L.key),d.legalKeys);
 assert.strictEqual(L.key(d.receipt.order),d.selected);
 const outcomes=legal.map(order=>{const s=L.copy(state);L.execute(s,a,order);L.invariants(s);let round=null,final=null,blocked=null,lastTick=null;
  for(let j=i+1;j<steps.length;j++){const y=steps[j];if(y.kind==='action'){const b=y.decision.actor,k=y.decision.selected,alt=L.actions(s,b).find(o=>L.key(o)===k);if(!alt){blocked=y.step;break;}L.execute(s,b,alt);}else{L.tick(s);L.invariants(s);const r=delta(s,y.state,a);if(round===null)round=r;lastTick=r;if(j===steps.length-1)final=r;}}
  return {key:L.key(order),round,final,blocked,lastTick};});
 const selected=outcomes.find(o=>o.key===d.selected);assert(selected.final && Object.values(selected.final).every(v=>Math.abs(v)<1e-10));
 positions.push({step:x.step,actor:a,role:state.actors[a].role,polity:state.actors[a].p,turn:state.t+1,outcomes});
 L.execute(state,a,d.receipt.order);L.invariants(state);assert.deepStrictEqual(state,x.state);
}
process.stdout.write(JSON.stringify(positions));
