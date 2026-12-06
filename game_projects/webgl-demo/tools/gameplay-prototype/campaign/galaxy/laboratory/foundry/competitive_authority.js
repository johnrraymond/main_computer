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
function summary(s){L.invariants(s);const totals=s.polities.map(p=>{const ns=L.own(s,p.id);return {id:p.id,territory:ns.length,fleet:ns.reduce((a,n)=>a+n.fleet,0),population:ns.reduce((a,n)=>a+n.population,0),capacity:ns.reduce((a,n)=>a+n.capacity,0),legitimacy:p.legitimacy,technology:p.technology,inventory:ns.reduce((a,n)=>a+L.goods.reduce((b,g)=>b+n.stock[g],0),0)};});const max=Math.max(...totals.map(x=>x.territory));const leaders=totals.filter(x=>x.territory===max).map(x=>x.id);return {totals,leaders,winner:leaders.length===1?leaders[0]:null,stateHash:sha(s),turn:s.t,invariants:true,metrics:s.metrics};}
function dispatch(r){switch(r.op){case 'start':{const s=L.start(r.seed);return {state:s,summary:summary(s)};}case 'inspect':return inspect(r.state,r.actor);case 'apply':return apply(r.state,r.actor,r.key,r.scores,r.stateHash,r.keys);case 'tick':{assert(r.state.acted.length===r.state.actors.length,'INCOMPLETE_ROUND');L.tick(r.state);return {state:r.state,summary:summary(r.state)};}case 'summary':return summary(r.state);default:throw Error('UNKNOWN_OP '+r.op);}}
if(require.main===module){try{const req=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(dispatch(req)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={dispatch,inspect,apply,summary};
