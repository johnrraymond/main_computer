/* GS04B: observation-only advisor inputs and separate conditional replay labels.
 * No game law changes. No advisor output is executed. */
'use strict';
const path=require('path');
const base=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(base,'lab.js')), P=require(path.join(base,'policy.js')), S=require(path.join(base,'planning.js'));
const policies={0:'institutional',1:'institutional',2:'mobilization'};
function describe(s,actor){
  L.invariants(s); const v=L.observation(s,actor);
  // Explicitly derived from the existing actor observation, never from private systems.
  const systems=v.systems.map(n=>[n.id,n.owner,n.kind,n.capacity,...L.goods.map(g=>n.stock===null?null:n.stock[g]),n.fleet,n.damage,n.population,n.project,n.blockaded,n.observedAt,n.verified]);
  return {keys:L.actions(s,actor).map(L.key),orders:L.actions(s,actor),role:v.actor.role,
    context:{turn:v.t,actor:v.actor,polity:v.polity,systems,systemColumns:['id','owner','kind','capacity',...L.goods,'fleet','damage','population','project','blockaded','observedAt','verified'],actors:v.actors,pacts:v.pacts,offers:v.offers,orders:v.orders,tradeOffers:v.tradeOffers,links:v.links.map(l=>[l.a,l.b,l.capacity]),routes:v.routes,transportUsed:v.transportUsed,recipes:L.recipes}};
}
function replay(s,actor,horizon){
  if(horizon!==4)throw Error('HORIZON_DRIFT');
  L.invariants(s);const p=s.actors[actor].p;
  const ownership=x=>{const own=L.own(x,p);return [own.filter(n=>n.kind==='capital').length,own.length];};
  const out=[];
  for(const order of L.actions(s,actor)){
    const x=L.copy(s);let [minCapitals,minTerritory]=ownership(x);
    const sample=()=>{const [c,t]=ownership(x);minCapitals=Math.min(minCapitals,c);minTerritory=Math.min(minTerritory,t);};
    L.execute(x,actor,order);L.invariants(x);sample();
    for(let k=0;k<horizon;k++){P.round(x,policies,[],sample);L.invariants(x);sample();}
    const v=L.observation(x,actor),vec=S.vector(v),utility=S.value(v,[]);
    if(vec.length!==5||!vec.every(Number.isFinite)||!Number.isFinite(utility))throw Error('INVALID_TARGET');
    out.push({key:L.key(order),military:vec[1],economic:vec[3],utility,minCapitals,minTerritory,terminal:vec});
  }
  return out;
}
function dispatch(r){
  if(r.op==='describe')return describe(r.state,r.actor);
  if(r.op==='truth')return replay(r.state,r.actor,r.horizon);
  if(r.op==='prefix'){const s=L.copy(r.state);if(s.acted.length)throw Error('PREFIX_NOT_ROUND_BOUNDARY');for(let i=0;i<s.actors.length;i++){const a=s.actors[(i+s.t)%s.actors.length];if(a.id===r.actor){L.invariants(s);return s;}const legal=L.actions(s,a.id);L.execute(s,a.id,P.choose(L.observation(s,a.id),legal,policies[a.p]||'institutional'));L.invariants(s);}throw Error('MISSING_ACTOR');}
  if(r.op==='advance'){const s=L.copy(r.state);P.round(s,policies);L.invariants(s);return s;}
  throw Error('UNKNOWN_OP');
}
if(require.main===module){try{const r=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(dispatch(r)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={describe,replay,dispatch};
