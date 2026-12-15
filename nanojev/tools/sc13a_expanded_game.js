/* SC13A: three polities, eighteen native systems. No change to laboratory law. */
'use strict';
const path=require('path'),assert=require('node:assert/strict'),crypto=require('crypto');
const lab=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(lab,'lab.js')),S=require(path.join(lab,'planning.js')),B=require(path.join(lab,'foundry/competitive_authority.js'));
const T=require('./sc08b_transform_game.js');
const POLITIES=3,ACTORS=18,SYSTEMS=18;
const KINDS=['capital','farm','reactor','mine','fabricator','shipyard'];
const sha=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const schedule=s=>Array.from({length:ACTORS},(_,j)=>(j+s.t)%ACTORS);
function validate(s){
 assert.equal(s.polities.length,POLITIES,'SC13A_POLITIES');assert.equal(s.actors.length,ACTORS,'SC13A_ACTORS');assert.equal(s.systems.length,SYSTEMS,'SC13A_SYSTEMS');
 assert(s.polities.every((p,i)=>p.id===i)&&s.actors.every((a,i)=>a.id===i&&a.p===Math.floor(i/6))&&s.systems.every((n,i)=>n.id===i&&Number.isInteger(n.owner)&&n.owner>=(s.origins?-1:0)&&n.owner<POLITIES),'SC13A_ID_DRIFT');
 assert(KINDS.every(k=>s.systems.filter(n=>n.kind===k).length===3),'SC13A_RESOURCE_DRIFT');
 assert(s.links.every(l=>Number.isInteger(l.a)&&Number.isInteger(l.b)&&l.a>=0&&l.b<SYSTEMS&&l.a<l.b&&l.capacity>0),'SC13A_LINK_DRIFT');
 assert.equal(new Set(s.links.map(l=>L.pair(l.a,l.b))).size,s.links.length,'SC13A_DUPLICATE_LANE');
 assert.deepEqual(s.acted,schedule(s).slice(0,s.acted.length),'SC13A_SCHEDULE_DRIFT');L.invariants(s);
}
function start(seed){
 const s=L.start(seed);assert(s.polities.length>=3&&s.actors.length>=18&&s.systems.length>=18,'SC13A_NATIVE_TOPOLOGY_UNAVAILABLE');
 s.polities=s.polities.slice(0,POLITIES);s.actors=s.actors.slice(0,ACTORS);s.systems=s.systems.slice(0,SYSTEMS);s.links=[];
 // Preserve all six native production types and their seed-generated stocks per polity.
 const groups=[];
 for(let p=0;p<POLITIES;p++){
  const ns=s.systems.filter(n=>n.owner===p);assert.equal(ns.length,6);assert(KINDS.every(k=>ns.filter(n=>n.kind===k).length===1),'SC13A_NATIVE_RESOURCE_LAYOUT');
  const capital=ns.find(n=>n.kind==='capital'),outer=ns.filter(n=>n!==capital),angle=p*2*Math.PI/3;
  capital.x=28*Math.cos(angle);capital.y=28*Math.sin(angle);
  outer.forEach((n,j)=>{const a=angle+(j-2)*.20,rad=44+j*5;n.x=rad*Math.cos(a);n.y=rad*Math.sin(a);});
  groups.push({capital,outer});
 }
 function link(a,b){if(!L.adjacent(s,a,b))s.links.push({a:Math.min(a,b),b:Math.max(a,b),capacity:8});}
 const edge=((seed%5)+5)%5;
 for(let p=0;p<POLITIES;p++){
  const g=groups[p],next=groups[(p+1)%POLITIES];
  for(const n of g.outer)link(n.id,g.capital.id);
  for(let j=0;j<g.outer.length-1;j++)link(g.outer[j].id,g.outer[j+1].id);
  link(g.capital.id,next.capital.id);link(g.outer[edge].id,next.outer[(edge+2)%5].id);
 }
 L.seal(s);validate(s);return s;
}
function hypoth(v,k,acted){
 // Same observation-only prior used by SC08. Trim the native 36-system prior
 // before any forecast is evaluated; never copy hidden live stocks.
 const h=S.hypothesis(v,k);h.polities=h.polities.slice(0,POLITIES);h.actors=h.actors.slice(0,ACTORS);h.systems=h.systems.slice(0,SYSTEMS);h.acted=acted.slice();L.seal(h);validate(h);return h;
}
function current(s,id){assert.equal(schedule(s)[s.acted.length],id,'SC13A_NOT_CURRENT_ACTOR');}
function preflight(seed,variant){
 let s=start(seed);const checks=[],initial=L.copy(s);
 for(const actor of schedule(s)){
  current(s,actor);const v=L.observation(s,actor),legal=L.actions(s,actor),keys=legal.map(L.key);
  assert.equal(legal[0].k,'wait');assert.equal(new Set(keys).size,keys.length);
  for(const k of [0,1]){
   const h=hypoth(v,k,s.acted);const hk=new Set(L.actions(h,actor).map(L.key));
   assert(keys.every(key=>hk.has(key)),'SC13A_HYPOTHESIS_LEGAL_DRIFT actor='+actor+' branch='+k);
   assert.deepEqual(h.systems.map(n=>[n.id,n.owner,n.kind]),s.systems.map(n=>[n.id,n.owner,n.kind]),'SC13A_PUBLIC_TOPOLOGY_DRIFT');
   const lanes=x=>x.links.map(l=>[l.a,l.b,l.capacity].join(':')).sort();assert.deepEqual(lanes(h),lanes(s),'SC13A_HYPOTHESIS_LANES_DRIFT');
  }
  const scores=keys.map((_,i)=>i===0?1:0),r=dispatch({op:'apply',variant,state:s,actor,key:keys[0],keys,scores,stateHash:sha(s)});
  assert(r.receipt.invariants===true&&r.receipt.authority==='SC07AB'&&r.receipt.actor===actor&&r.receipt.key===keys[0],'SC13A_TRANSITION_RECEIPT');
  s=r.state;checks.push({actor,polity:s.actors[actor].p,legal:keys.length,hypotheses:2});
 }
 const r=dispatch({op:'tick',variant,state:s});assert.equal(r.state.t,1);assert.equal(r.state.acted.length,0);assert(r.summary.invariants===true);
 return {status:'PASS',polities:POLITIES,actors:ACTORS,systems:SYSTEMS,resourceCounts:Object.fromEntries(KINDS.map(k=>[k,initial.systems.filter(n=>n.kind===k).length])),lanes:initial.links.length,checks,tick:1,initialHash:sha(initial)};
}
function dispatch(r){
 assert(['current','restructured'].includes(r.variant),'SC13A_VARIANT');
 if(r.op==='start'){const state=start(r.seed);return {state,summary:B.summary(state),stateHash:sha(state)};}
 if(r.op==='preflight')return preflight(r.seed,r.variant);
 const s=r.state;validate(s);
 if(r.op==='legal'){current(s,r.actor);const orders=L.actions(s,r.actor);return {keys:orders.map(L.key),orders,stateHash:sha(s)};}
 if(r.op==='apply')current(s,r.actor);
 if(r.op==='tick'){assert.equal(s.acted.length,ACTORS);T.tick(s,r.variant);validate(s);return {state:s,summary:B.summary(s)};}
 const out=B.dispatch(r);if(out.state)validate(out.state);return out;
}
module.exports={start,validate,schedule,hypoth,run:dispatch};
