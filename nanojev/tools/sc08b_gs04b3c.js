/* Read-only trajectory instrumentation. All transitions remain in the existing lab. */
'use strict';
const path=require('path'),assert=require('node:assert/strict');
const base=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(base,'lab.js')),P=require(path.join(base,'policy.js')),A=require('./sc08b_gs04b3a.js');
const policies={0:'institutional',1:'institutional',2:'mobilization'};
function snapshot(s,actor,capIDs){
 const p=s.actors[actor].p;
 return {...A.metrics(s,actor,capIDs),systems:L.own(s,p).map(n=>{
  const scale=Math.max(0,n.capacity-Math.floor(n.damage/2)),r=L.recipes[n.kind];
  // Nominal full-operation demand, not a claim of actual consumption or realized output.
  const demand={food:scale*(r.in.food||0)+(n.kind==='capital'?2:0),energy:scale*(r.in.energy||0)+Math.ceil(n.fleet/4)+(n.project?1:0)};
  const production={food:scale*(r.out.food||0),energy:scale*(r.out.energy||0)};
  return {id:n.id,stock:{food:n.stock.food,energy:n.stock.energy},demand,production,population:n.population,fleet:n.fleet};
 })};
}
function trajectory(s,actor,key,capIDs){
 const x=L.copy(s),a=L.actions(x,actor).find(z=>L.key(z)===key);
 assert(a,'HYPOTHESIS_MISSING_LEGAL_ACTION '+key);const trace=[snapshot(x,actor,capIDs)];
 L.execute(x,actor,a);L.invariants(x);const postAction=snapshot(x,actor,capIDs);
 let minCapitalHeld=postAction.capitalHeld,minTerritory=postAction.territory;
 const sample=()=>{const own=L.own(x,x.actors[actor].p);minCapitalHeld=Math.min(minCapitalHeld,own.filter(n=>capIDs.includes(n.id)).length);minTerritory=Math.min(minTerritory,own.length);};
 for(let t=1;t<=4;t++){P.round(x,policies,[],sample);L.invariants(x);sample();trace.push({...snapshot(x,actor,capIDs),minCapitalHeld,minTerritory});}
 return {postAction,trace};
}
function run(r){
 const {state,actor,keys,capitalIDs}=r;assert.deepEqual(L.actions(state,actor).map(L.key),keys,'LEGAL_SET_DRIFT');
 const hs=A.hypotheses(state,actor);assert(hs.every(h=>h.state),'HYPOTHESIS_CONSTRUCTION_ERROR');
 return {initial:snapshot(state,actor,capitalIDs),candidates:keys.map(key=>({key,forecast:hs.map(h=>trajectory(h.state,actor,key,capitalIDs)),truth:trajectory(state,actor,key,capitalIDs)}))};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={snapshot,trajectory,run};
