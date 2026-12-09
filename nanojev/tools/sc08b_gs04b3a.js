/* Read-only logistics diagnosis. All transitions use the unchanged laboratory law. */
'use strict';
const path=require('path'), assert=require('node:assert/strict');
const base=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(base,'lab.js')),P=require(path.join(base,'policy.js')),S=require(path.join(base,'planning.js'));
const policies={0:'institutional',1:'institutional',2:'mobilization'};
const sum=a=>a.reduce((x,y)=>x+y,0);
function metrics(s,actor,capIDs){
  const v=L.observation(s,actor), own=L.own(s,v.actor.p), caps=own.filter(n=>capIDs.includes(n.id)), vector=S.vector(v,[]),utility=S.value(v,[]);
  assert(vector.length===5&&[...vector,utility].every(Number.isFinite),'NONFINITE_OBJECTIVE');
  return {turn:s.t,capitalHeld:caps.length,territory:own.length,capitalFood:sum(caps.map(n=>n.stock.food)),capitalEnergy:sum(caps.map(n=>n.stock.energy)),capitalPopulation:sum(caps.map(n=>n.population)),capitalFleet:sum(caps.map(n=>n.fleet)),population:sum(own.map(n=>n.population)),fleet:sum(own.map(n=>n.fleet)),food:sum(own.map(n=>n.stock.food)),energy:sum(own.map(n=>n.stock.energy)),capacity:sum(own.map(n=>Math.max(0,n.capacity-Math.floor(n.damage/2)))),utility,vector};
}
function local(s,capIDs){
  return {turn:s.t,systems:L.own(s,0).map(n=>({id:n.id,kind:n.kind,stock:L.copy(n.stock),fleet:n.fleet,population:n.population,capacity:n.capacity,damage:n.damage,project:L.copy(n.project),blockaded:n.blockadedUntil>s.t})),capitalIDs:capIDs,credits:s.actors.filter(a=>a.p===0).map(a=>({actor:a.id,role:a.role,credits:a.credits})),routes:s.routes.filter(r=>s.actors[r.actor].p===0).map(r=>L.copy(r)),transportUsed:L.copy(s.transportUsed)};
}
function apply(s,actor,key){const a=L.actions(s,actor).find(x=>L.key(x)===key);if(!a)return false;L.execute(s,actor,a);L.invariants(s);return true;}
function suffix(s,actor,key,later,capIDs){
  const x=L.copy(s);assert(apply(x,actor,key),'ROOT_LEGAL_DRIFT');
  for(const d of later)if(!apply(x,d.actor,d.selected))return {status:'SUFFIX_ILLEGAL',blockedActor:d.actor,blockedKey:d.selected};
  const before=metrics(x,actor,capIDs);L.tick(x);L.invariants(x);const after=metrics(x,actor,capIDs);
  return {status:'OK',beforeTick:before,afterTick:after,capitalTickPopulationLoss:before.capitalHeld===capIDs.length&&after.capitalHeld===capIDs.length?before.capitalPopulation-after.capitalPopulation:null,capitalTickFleetLoss:before.capitalHeld===capIDs.length&&after.capitalHeld===capIDs.length?before.capitalFleet-after.capitalFleet:null};
}
function authored(s,actor,key,capIDs){
  const x=L.copy(s);if(!apply(x,actor,key))return {status:'HYPOTHESIS_MISSING_LEGAL_ACTION'};
  const checkpoints=[];let minCapitalHeld=metrics(x,actor,capIDs).capitalHeld,minTerritory=L.own(x,s.actors[actor].p).length;
  const sample=()=>{const ns=L.own(x,s.actors[actor].p);minCapitalHeld=Math.min(minCapitalHeld,ns.filter(n=>capIDs.includes(n.id)).length);minTerritory=Math.min(minTerritory,ns.length);};
  for(let t=1;t<=4;t++){P.round(x,policies,[],sample);L.invariants(x);sample();if(t===1||t===4)checkpoints.push({...metrics(x,actor,capIDs),minCapitalHeld,minTerritory});}
  return {status:'OK',checkpoints};
}
function hypotheses(s,actor){
  const v=L.observation(s,actor),acted=[];for(let i=0;i<s.actors.length;i++){const id=(i+v.t)%s.actors.length;if(id===actor)break;acted.push(id);}
  assert.deepEqual(acted,s.acted,'SCHEDULE_PREFIX_DRIFT');
  return [0,1].map(variant=>{try{const h=S.hypothesis(v,variant);h.systems.length=v.systems.length;h.actors.length=s.actors.length;h.polities.length=s.polities.length;h.acted=acted.slice();L.seal(h);L.invariants(h);return {state:h};}catch(e){return {error:String(e.message)};}});
}
function forecastSafe(h,actor,key,capIDs){if(h.error)return {status:'HYPOTHESIS_CONSTRUCTION_ERROR',error:h.error};try{return authored(h.state,actor,key,capIDs);}catch(e){return {status:'HYPOTHESIS_REPLAY_ERROR',error:String(e.message)};}}
function decision(s,d,later,capIDs){
  const keys=L.actions(s,d.actor).map(L.key);assert.deepEqual(keys,d.legalKeys,'LEGAL_SET_DRIFT');
  const hs=hypotheses(s,d.actor);
  return {actor:d.actor,role:s.actors[d.actor].role,selected:d.selected,observation:L.observation(s,d.actor),before:metrics(s,d.actor,capIDs),candidates:keys.map(key=>({key,suffix:suffix(s,d.actor,key,later,capIDs),truth:authored(s,d.actor,key,capIDs),forecast:hs.map(h=>forecastSafe(h,d.actor,key,capIDs))}))};
}
function audit(r){
  let s=L.copy(r.state);L.invariants(s);assert(s.acted.length===0,'NOT_ROUND_BOUNDARY');assert(r.actions.length===s.actors.length,'INCOMPLETE_ROUND');
  const capIDs=r.capitalIDs;assert(capIDs.length>0,'MISSING_INITIAL_CAPITAL');const start=local(s,capIDs),positions=[],actualActions=[];
  for(let i=0;i<r.actions.length;i++){
    const d=r.actions[i];assert(d.actor===(i+s.t)%s.actors.length,'SCHEDULER_DRIFT');
    if(s.actors[d.actor].p===0)positions.push(decision(s,d,r.actions.slice(i+1),capIDs));
    const before=local(s,capIDs);assert(apply(s,d.actor,d.selected),'RECORDED_ACTION_ILLEGAL');assert.deepEqual(s,d.after,'RECORDED_ACTION_STATE_DRIFT');
    actualActions.push({actor:d.actor,key:d.selected,before,after:local(s,capIDs)});
  }
  const preTick=local(s,capIDs);L.tick(s);L.invariants(s);assert.deepEqual(s,r.afterTick,'RECORDED_TICK_STATE_DRIFT');
  for(const p of positions){const q=p.candidates.find(c=>c.key===p.selected);assert.equal(q.suffix.status,'OK');assert.deepEqual(q.suffix.afterTick,metrics(s,p.actor,capIDs),'SELECTED_SUFFIX_REPLAY_DRIFT');}
  return {turn:s.t,start,actualActions,preTick,postTick:local(s,capIDs),positions};
}
if(require.main===module){try{const r=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(audit(r)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={metrics,local,suffix,authored,hypotheses,decision,audit};
