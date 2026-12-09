/* Small-world adapter for the existing strategic laboratory. No new transition law. */
'use strict';
const path=require('path'),crypto=require('crypto'),assert=require('node:assert/strict');
const lab=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(lab,'lab.js')),S=require(path.join(lab,'planning.js')),P=require(path.join(lab,'policy.js')),B=require(path.join(lab,'foundry/competitive_authority.js'));
const C=require('./sc08b_gs04b3c.js');
const sha=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const schedule=s=>Array.from({length:s.actors.length},(_,j)=>(j+s.t)%s.actors.length);
function validate(s){
 assert(s.polities.length===2&&s.actors.length===12&&s.systems.length===8,'SMOKE_DIMENSION_DRIFT');
 assert(s.polities.every((p,i)=>p.id===i)&&s.actors.every((a,i)=>a.id===i&&a.p===Math.floor(i/6))&&s.systems.every((n,i)=>n.id===i&&[0,1].includes(n.owner)),'SMOKE_ID_DRIFT');
 assert(s.links.every(l=>l.a>=0&&l.b<8&&l.a<l.b),'SMOKE_LINK_DRIFT');
 assert.deepEqual(s.acted,schedule(s).slice(0,s.acted.length),'SMOKE_SCHEDULE_DRIFT');L.invariants(s);
}
function start(seed){
 const s=L.start(seed),original=s.systems; s.polities=s.polities.slice(0,2);s.actors=s.actors.slice(0,12);s.systems=[];s.links=[];
 // Complementary economies, both have a capital and reactor. Rotate the asymmetric resource mix by seed.
 const groups=[[0,1,2,5],[1,3,4,5]],shift=((seed%2)+2)%2;
 for(let p=0;p<2;p++)for(const k of groups[(p+shift)%2]){
  const n=L.copy(original[p*6+k]),j=s.systems.length%4,a=p*Math.PI+(j-1.5)*.22,rad=j===3?28:44+j*7;
  n.id=s.systems.length;n.x=rad*Math.cos(a);n.y=rad*Math.sin(a);s.systems.push(n);
 }
 function link(a,b){if(!L.adjacent(s,a,b))s.links.push({a:Math.min(a,b),b:Math.max(a,b),capacity:8});}
 for(let p=0;p<2;p++){const b=p*4;for(let j=0;j<3;j++)link(b+j,b+3);link(b,b+1);link(b+1,b+2);}
 link(3,7);link(2,4);L.seal(s);validate(s);return s;
}
function hypothesis(v,k,acted){const h=S.hypothesis(v,k);h.polities.length=2;h.actors.length=12;h.systems.length=8;h.acted=acted.slice();L.seal(h);validate(h);return h;}
function metrics(s,id){
 const p=s.actors[id].p,ns=L.own(s,p),caps=ns.filter(n=>n.kind==='capital'),sum=(a,f)=>a.reduce((v,n)=>v+f(n),0);
 return {territory:ns.length,capitals:caps.length,population:sum(ns,n=>n.population),fleet:sum(ns,n=>n.fleet),capacity:sum(ns,n=>n.capacity),effectiveCapacity:sum(ns,n=>Math.max(0,n.capacity-Math.floor(n.damage/2))),technology:s.polities[p].technology,legitimacy:s.polities[p].legitimacy,unrest:s.polities[p].unrest,capitalFood:sum(caps,n=>n.stock.food),capitalEnergy:sum(caps,n=>n.stock.energy),food:sum(ns,n=>n.stock.food),energy:sum(ns,n=>n.stock.energy),credits:sum(s.actors.filter(a=>a.p===p),a=>a.credits),verifiedReports:Object.keys(s.reports[p]||{}).filter(i=>s.systems[i].owner!==p&&s.reports[p][i].verified).length};
}
// GS04 forecast semantics, parameterized for the 12-actor topology. Single-order
// projections intentionally tick after that order, just as GS04 did.
function finish(s,id,order,horizon,single){const p=s.actors[id].p,root=L.key(order),trail=[];
 for(let t=0;t<horizon;t++){
  if(single){L.execute(s,id,order);}else for(const a of schedule(s)){
   if(s.acted.includes(a))continue;const legal=L.actions(s,a);
   const chosen=t===0&&a===id?legal.find(x=>L.key(x)===root):a!==id?P.choose(L.observation(s,a),legal,s.actors[a].p===p?'institutional':'mobilization'):legal.find(x=>x.k==='wait');
   assert(chosen,'ROOT_UNAVAILABLE');L.execute(s,a,chosen);
  }
  L.tick(s);validate(s);trail.push(metrics(s,id));
 }
 return {vector:S.vector(L.observation(s,id)),metrics:{...trail.at(-1),minCapitalFood:Math.min(...trail.map(x=>x.capitalFood)),minCapitalEnergy:Math.min(...trail.map(x=>x.capitalEnergy)),minTerritory:Math.min(...trail.map(x=>x.territory)),minCapitals:Math.min(...trail.map(x=>x.capitals))}};
}
function inspect(s,id,capitalIDs,composition){
 validate(s);assert.equal(schedule(s)[s.acted.length],id,'NOT_CURRENT_ACTOR');const v=L.observation(s,id),legal=L.actions(s,id),own=v.systems.filter(n=>n.owner===v.actor.p);
 const result={observation:v,weights:S.weights(v),current:S.vector(v),initial:{capitals:own.filter(n=>n.kind==='capital').length,territory:own.length},horizon:4,stateHash:sha(s),observationHash:sha(v)};
 result.candidates=legal.map(order=>({key:L.key(order),order,...(legal.length===1?{}:{forecasts:Object.fromEntries([['one',1,true],['responsive',4,false]].map(([name,h,single])=>[name,[0,1].map(k=>{
  const x=hypothesis(v,k,single?[]:s.acted);return L.actions(x,id).some(a=>L.key(a)===L.key(order))?finish(x,id,order,h,single):null;
 })]))})}));
 if(composition&&legal.length>1){assert(capitalIDs.length,'MISSING_INITIAL_CAPITAL');result.composition=legal.map(order=>[0,1].map(k=>C.trajectory(hypothesis(v,k,s.acted),id,L.key(order),capitalIDs)));}
 return result;
}
function dispatch(r){if(r.op==='start'){const state=start(r.seed);return {state,summary:B.summary(state)};}
 const s=r.state;validate(s);if(r.op==='inspect')return inspect(s,r.actor,r.capitalIDs,r.composition);
 if(r.op==='legal'||r.op==='control'){assert.equal(schedule(s)[s.acted.length],r.actor,'NOT_CURRENT_ACTOR');const legal=L.actions(s,r.actor),keys=legal.map(L.key);return {keys,orders:legal,stateHash:sha(s),...(r.op==='control'?{selected:L.key(P.choose(L.observation(s,r.actor),legal,'institutional'))}:{})};}
 if(r.op==='apply')assert.equal(schedule(s)[s.acted.length],r.actor,'NOT_CURRENT_ACTOR');
 const result=B.dispatch(r);if(result.state)validate(result.state);return result;
}
if(require.main===module){try{process.stdout.write(JSON.stringify(dispatch(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={start,validate,inspect,dispatch,schedule};
