'use strict';
// Read-only diagnosis. No changes to native law, solver, or executor.
const assert=require('node:assert/strict'), {performance}=require('node:perf_hooks');
const copy=x=>JSON.parse(JSON.stringify(x));
function snapshot(s,id,L,T){
 const n=s.systems[id],r=L.recipes[n.kind],cap=Math.max(0,n.capacity-Math.floor(n.damage/2));
 const inputs=Object.fromEntries(L.goods.map(g=>[g,cap*(r.in[g]||0)]));
 const fleetEnergy=Math.ceil(n.fleet/4),projectEnergy=n.project?1:0;
 assert.equal(T.demand(n,'energy'),inputs.energy+fleetEnergy+projectEnergy,'DEMAND_FORMULA_DRIFT');
 return {turn:s.t,id,owner:n.owner,kind:n.kind,capacity:n.capacity,effectiveCapacity:cap,damage:n.damage,fleet:n.fleet,population:n.population,project:copy(n.project),stock:copy(n.stock),inputs,outputs:Object.fromEntries(L.goods.map(g=>[g,cap*(r.out[g]||0)])),nominalDemand:Object.fromEntries(L.goods.map(g=>[g,T.demand(n,g)])),energyComponents:{production:inputs.energy,fleet:fleetEnergy,project:projectEnergy},routes:copy(s.routes.filter(x=>x.i===id||x.j===id)),blockadedUntil:n.blockadedUntil};
}
function delta(a,b){return Object.fromEntries(Object.keys(a).map(k=>[k,b[k]-a[k]]));}
function tickEvidence(before,after,id,L,T){
 const a=snapshot(before,id,L,T),b=snapshot(after,id,L,T);
 return {before:a,after:b,stockDelta:delta(a.stock,b.stock),energyDemandDelta:delta(a.energyComponents,b.energyComponents),recipeInputShortfallBefore:Object.fromEntries(L.goods.map(g=>[g,Math.max(0,a.inputs[g]-a.stock[g])])),ledgerSourceDelta:delta(before.ledger.source,after.ledger.source),ledgerSinkDelta:delta(before.ledger.sink,after.ledger.sink),metricsDelta:Object.fromEntries(['shortages','production','populationLost','routeShipments','projects'].map(k=>[k,(after.metrics[k]||0)-(before.metrics[k]||0)])),scope:'local stock deltas and nominal recipe; aggregate ledger is not node-level accounting'};
}
function current(s){return (s.acted.length+s.t)%s.actors.length;}
function apply(B,s,actor,key,v){assert.equal(v.orders[0].k,'wait');assert(v.keys.includes(key),'ORDER_NOT_LEGAL');const r=B.run({op:'apply',variant:'current',state:s,actor,key,keys:v.keys,scores:v.keys.map(k=>Number(k===key)),stateHash:v.stateHash});assert(r.receipt.invariants===true&&r.receipt.key===key,'ORDER_RECEIPT');return r;}
function waitBlock(B,state,count){let s=copy(state),receipts=[],legalCalls=0;assert(Number.isInteger(count)&&count>=1&&count<=s.actors.length-s.acted.length,'WAIT_BLOCK_BOUNDS');for(let i=0;i<count;i++){const actor=current(s),v=B.run({op:'legal',variant:'current',state:s,actor});legalCalls++;const r=apply(B,s,actor,v.keys[0],v);s=r.state;receipts.push(r.receipt);}return {state:s,receipts,legalCalls,applyCalls:count};}
function recheck(s,actor,legal,o,remaining,N,S){
 const flow=(x,p)=>N.flow(x,p,'current'),row=f=>f.network.rows.find(x=>x.id===o.target&&x.g===o.good),r=row(flow(s,o.polity));
 const x=S.solve(s,actor,legal.keys,o,flow,{maxStages:5,maxHops:4,maxEvaluations:256});
 const allLegal=remaining.every(k=>legal.keys.includes(k));let proposed=null;
 if(allLegal){const c=copy(s);for(const k of remaining){const [,i,j,g]=k.split(':');c.routes.push({actor,i:Number(i),j:Number(j),g});}const rr=row(flow(c,o.polity));proposed=Math.min(1,Math.max(0,rr.q+rr.incoming-rr.outgoing-rr.fees)/rr.d);}
 const best=Math.max(x.initialCoverage,...x.candidates.map(c=>c.coverage));
 return {turn:s.t,demand:r.d,remaining,remainingCurrentlyLegal:allLegal,remainingNominalCoverage:proposed,solverStatus:x.status,initialCoverage:x.initialCoverage,bestCoverage:best,selected:x.selected,evaluations:x.evaluations,solverSeconds:x.seconds,scope:'read-only re-solve at actual commerce opportunity; no plan replacement or action authorization'};
}
// Controlled stock intervention for causal diagnosis ONLY. It is not a legal
// order, forecast, or gameplay state. Conserve goods within the polity and
// validate the copied state with the native invariant authority.
function provision(s,id,goods,L,T){const c=copy(s),n=c.systems[id],moves=[];for(const g of goods){let need=Math.max(0,T.demand(n,g)-n.stock[g]);for(const d of c.systems){if(d.id===id||d.owner!==n.owner||d.blockadedUntil>c.t)continue;const q=Math.min(need,Math.max(0,d.stock[g]-2*T.demand(d,g)));if(q>0){d.stock[g]-=q;n.stock[g]+=q;need-=q;moves.push({from:d.id,to:id,good:g,qty:q});}if(need===0)break;}if(need>0)return {status:'INSUFFICIENT_DONOR_RESERVE',good:g,unmet:need};}L.invariants(c);return {status:'READY',state:c,moves};}
function probe(before,control,id,L,T,B){const results=[];for(const goods of [['ore'],['energy'],['ore','energy']]){try{const p=provision(before,id,goods,L,T);if(p.status!=='READY'){results.push({goods,...p});continue;}if(!p.moves.length){results.push({goods,status:'NO_STOCK_CHANGE'});continue;}const provisioned=copy(p.state);const r=B.run({op:'tick',variant:'current',state:p.state});assert(r.summary.invariants===true);results.push({goods,status:'OBSERVED',moves:p.moves,evidence:tickEvidence(provisioned,r.state,id,L,T),partsDeltaDifference:(r.state.systems[id].stock.parts-provisioned.systems[id].stock.parts)-(control.systems[id].stock.parts-before.systems[id].stock.parts)});}catch(e){results.push({goods,status:'REFUSED',reason:String(e.message)});}}return {turn:before.t,scope:'isolated conserved-stock intervention, not a legal order; effects can include altered network allocation',results};}
function run(r){
 const path=require('node:path'),lab=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'),L=require(path.join(lab,'lab.js')),T=require('./sc08b_transform_game.js'),B=require('./sc15b_bundle_bridge.js'),N=require('./sc14b_network_trade.js'),S=require('./sc15e_supply_solver.js');
 if(r.op==='wait-block')return waitBlock(B,r.state,r.count);
 assert.equal(r.op,'diagnose');const frames=r.frames,o=r.objective,actor=r.actor,id=o.target,keys=r.realization;assert(frames.length>1&&frames.length<=200);let s=copy(frames[0].state),actions=0,ticks=0,controls=0,legalCalls=0;const observations=[],reviews=[],probes=[];let remaining=keys.slice(),t0=performance.now(),lastStalled=[];
 for(const f of frames.slice(1)){
  const e=f.event;
  if(e.type==='action'){
   const who=e.receipt.actor;assert.equal(current(s),who);const v=B.run({op:'legal',variant:'current',state:s,actor:who});legalCalls++;
   if(who===actor)reviews.push(recheck(s,who,v,o,remaining,N,S));
   const result=apply(B,s,who,e.receipt.key,v);assert.deepEqual(result.receipt,e.receipt,'REPLAY_RECEIPT');s=result.state;actions++;
   if(remaining[0]===e.receipt.key&&who===actor)remaining.shift();
  }else if(e.type==='tick'){
   const before=copy(s),result=B.run({op:'tick',variant:'current',state:s});s=result.state;ticks++;assert.deepEqual(result.summary,e.summary,'REPLAY_TICK');const flow=B.run({op:'flow',variant:'current',state:s,polity:o.polity}).flow;assert.deepEqual(flow,e.flow,'REPLAY_FLOW');const x=tickEvidence(before,s,id,L,T);x.recordedSample=e.sample;observations.push(x);if(x.stockDelta.parts<=0)lastStalled.push([before,copy(s)]);
  }else if(['interrupt','resume'].includes(e.type)){controls++;}else throw Error('EVENT_TYPE '+e.type);
  assert.deepEqual(s,f.state,'REPLAY_STATE '+f.step);
 }
 const replaySeconds=(performance.now()-t0)/1000;
 // Examine the last two stalled ticks only, no speculative gameplay rollout.
 for(const [before,after] of lastStalled.slice(-2))probes.push(probe(before,after,id,L,T,B));
 // At the next real commerce slot, using only legally executed passive waits.
 let next=copy(s),count=0;while(current(next)!==actor&&next.acted.length<next.actors.length){next=waitBlock(B,next,1).state;count++;}
 let finalReview=null;if(next.acted.length<next.actors.length&&current(next)===actor){const v=B.run({op:'legal',variant:'current',state:next,actor});finalReview=recheck(next,actor,v,o,remaining,N,S);}
 return {status:'EXACT_GAME_REPLAY',actions,ticks,controls,legalCalls,replaySeconds,observations,reviews,probes,finalReview,finalReviewWaits:count,remaining,recipe:copy(L.recipes[s.systems[id].kind]),nativeTickSource:L.tick.toString(),nativeInvariantsSource:L.invariants.toString(),demandSource:T.demand.toString()};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('node:fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={snapshot,tickEvidence,provision,waitBlock,recheck,run};
