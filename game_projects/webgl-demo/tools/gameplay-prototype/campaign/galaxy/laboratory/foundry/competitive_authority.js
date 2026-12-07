/* SC08B01–02: numerical decisions over the existing laboratory authority.
 * No language model output or generated rules enters this module. */
'use strict';
const L=require('../lab'), S=require('../planning'), crypto=require('crypto');
const sha=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const assert=(v,m)=>{if(!v)throw Error(m);};
function inspect(s,id){
  L.invariants(s);
  const observation=L.observation(s,id), legal=L.actions(s,id), candidates=[];
  for(const order of legal){
    const outcomes=[];
    // Same observation-derived hypotheses for every conditioning mode.
    // Never project from the hidden live state.
    for(const variant of [0,1]){
      const h=S.hypothesis(observation,variant);
      if(!L.actions(h,id).some(a=>L.key(a)===L.key(order)))
        throw Error('PROJECTION_UNAVAILABLE '+JSON.stringify({turn:s.t,id,order,variant}));
      L.execute(h,id,order); L.tick(h); L.invariants(h);
      const vector=S.vector(L.observation(h,id));
      assert(vector.length===5&&vector.every(Number.isFinite),'INVALID_PROJECTION');
      outcomes.push(vector);
    }
    candidates.push({key:L.key(order),order,outcomes});
  }
  assert(new Set(candidates.map(c=>c.key)).size===candidates.length,'DUPLICATE_ACTION_KEYS');
  return {observation,observationHash:sha(observation),stateHash:sha(s),weights:S.weights(observation),current:S.vector(observation),candidates};
}
function apply(s,id,key,scores,expectedHash,keys){
  assert(sha(s)===expectedHash,'STALE_DECISION_STATE');
  const legal=L.actions(s,id), byKey=new Map(legal.map(a=>[L.key(a),a]));
  assert(Array.isArray(keys)&&keys.length===legal.length&&new Set(keys).size===keys.length&&keys.every((k,i)=>k===L.key(legal[i])),'CANDIDATE_SET_MISMATCH');
  assert(Array.isArray(scores)&&scores.length===keys.length&&scores.length>0&&scores.every(Number.isFinite),'INVALID_HEAD_SCORES');
  let best=0;for(let i=1;i<scores.length;i++)if(scores[i]>scores[best])best=i;
  assert(key===keys[best],'ORDER_NOT_HEAD_ARGMAX');
  const before=sha(s),order=byKey.get(key),eventStart=s.events.length;
  L.execute(s,id,order); L.invariants(s);
  return {state:s,receipt:{actor:id,order,key,score:scores[best],before,after:sha(s),events:s.events.slice(eventStart),invariants:true,authority:'SC07AB',decision:'NUMERIC_ARGMAX'}};
}
// Fixture construction only: no change to production recipes, legal orders or ticks.
function fixture(seed,config={}){
  const s=L.start(seed), allowed=['stockAdd','fleetAdd','populationAdd','capacityAdd','creditsAdd','laneCapacity'];
  assert(config && typeof config==='object'&&!Array.isArray(config)&&Object.keys(config).every(k=>allowed.includes(k)),'INVALID_FIXTURE_FIELDS');
  const integer=(v,lo,hi)=>Number.isInteger(v)&&v>=lo&&v<=hi;
  const stock=config.stockAdd??{};
  assert(stock&&typeof stock==='object'&&!Array.isArray(stock)&&Object.keys(stock).every(k=>L.goods.includes(k)&&integer(stock[k],0,100)),'INVALID_FIXTURE_STOCK');
  for(const k of allowed.slice(1))if(config[k]!==undefined)assert(integer(config[k],k==='laneCapacity'?1:0,k==='capacityAdd'?2:100),'INVALID_FIXTURE_'+k);
  for(const n of s.systems){for(const g of L.goods)n.stock[g]+=stock[g]??0;n.fleet+=config.fleetAdd??0;n.population+=config.populationAdd??0;n.capacity+=config.capacityAdd??0;}
  for(const a of s.actors)a.credits+=config.creditsAdd??0;
  if(config.laneCapacity!==undefined)for(const l of s.links)l.capacity=config.laneCapacity;
  L.seal(s);L.invariants(s);return s;
}
function summary(s){
  L.invariants(s);
  const totals=s.polities.map(p=>{
    const ns=L.own(s,p.id),actors=s.actors.filter(a=>a.p===p.id),sum=f=>ns.reduce((a,n)=>a+f(n),0);
    const stocks=Object.fromEntries(L.goods.map(g=>[g,sum(n=>n.stock[g])]));
    return {id:p.id,territory:ns.length,fleet:sum(n=>n.fleet),population:sum(n=>n.population),capacity:sum(n=>n.capacity),effectiveCapacity:sum(n=>Math.max(0,n.capacity-Math.floor(n.damage/2))),legitimacy:p.legitimacy,technology:p.technology,inventory:Object.values(stocks).reduce((a,b)=>a+b,0),stocks,credits:actors.reduce((a,b)=>a+b.credits,0),unrest:p.unrest,damage:sum(n=>n.damage),incumbentChanges:p.leader,tenure:p.tenure,autonomy:p.autonomy,verifiedForeignReports:Object.entries(s.reports[p.id]||{}).filter(([id,r])=>s.systems[Number(id)]?.owner!==p.id&&r.verified).length,pacts:Object.entries(s.pacts).filter(([k,t])=>t>s.t&&k.split(':').map(Number).includes(p.id)).length,loyalty:actors.reduce((a,b)=>a+b.loyalty,0)/actors.length,activeRoutes:s.routes.filter(r=>s.actors[r.actor].p===p.id).length};
  });
  const max=Math.max(...totals.map(x=>x.territory)),leaders=totals.filter(x=>x.territory===max).map(x=>x.id);
  return {totals,leaders,winner:leaders.length===1?leaders[0]:null,stateHash:sha(s),turn:s.t,invariants:true,metrics:s.metrics};
}
function dispatch(r){switch(r.op){case 'start':{const s=fixture(r.seed,r.fixture??{});return {state:s,summary:summary(s)};}case 'inspect':return inspect(r.state,r.actor);case 'apply':return apply(r.state,r.actor,r.key,r.scores,r.stateHash,r.keys);case 'tick':{assert(r.state.acted.length===r.state.actors.length,'INCOMPLETE_ROUND');L.tick(r.state);return {state:r.state,summary:summary(r.state)};}case 'summary':return summary(r.state);default:throw Error('UNKNOWN_OP '+r.op);}}
if(require.main===module){try{const req=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(dispatch(req)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={dispatch,inspect,apply,summary,fixture};
