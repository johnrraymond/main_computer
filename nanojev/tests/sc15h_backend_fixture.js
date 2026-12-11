'use strict';
// Offline native economic-law regression. The archived law is an explicit
// fixture, not a replacement for the production game bridge or hypotheses.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const H=require('../tools/sc15h_integration.js'),G=require('../tools/sc15g_dependency_solver.js'),{networkFlow}=require('../tools/sc14b_network_flow.js');
const L=require(path.resolve(process.argv[2])),root=process.argv[3],hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex'),copy=x=>JSON.parse(JSON.stringify(x));
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(process.argv[2])).digest('hex'),'8394a8db1bc76c2fac4a9b2bbdc0fd140f96d1cbe0b391a012545ee52881c741');
const T={demand:(n,g)=>Math.max(0,n.capacity-Math.floor(n.damage/2))*(L.recipes[n.kind].in[g]||0)+(g==='energy'?Math.ceil(n.fleet/4)+(n.project?1:0):g==='food'&&n.kind==='capital'?2:0)},flow=(s,p)=>networkFlow(s,p,'current',L,T);
const actor=17,o={polity:2,target:15};
const B={run(r){const s=copy(r.state);L.invariants(s);if(r.op==='tick'){assert.equal(s.acted.length,s.actors.length);L.tick(s);L.invariants(s);return {state:s,summary:{invariants:true}};}assert.equal(r.actor,(s.t+s.acted.length)%s.actors.length);const orders=L.actions(s,r.actor),keys=orders.map(L.key);if(r.op==='legal')return {orders,keys,stateHash:hash(s)};assert.equal(r.op,'apply');assert.deepEqual(keys,r.keys);assert.equal(r.stateHash,hash(s));assert.equal(keys[r.scores.indexOf(Math.max(...r.scores))],r.key);L.execute(s,r.actor,orders[keys.indexOf(r.key)]);L.invariants(s);return {state:s,receipt:{key:r.key,invariants:true}};}};
let hits=0,parity=0,avoided=0,evaluations=0,previewNominations=0;const cases=[];
for(const label of ['pre-expansion','post-expansion']){
 const dir=path.join(root,label,'execution');let prior=null;
 for(const f of fs.readdirSync(dir).sort()){
  const p=JSON.parse(fs.readFileSync(path.join(dir,f))).payload;if(p.event.type!=='review')continue;
  const s=p.state,v=B.run({op:'legal',state:s,actor}),r=H.nominal(s,actor,v.keys,o,prior,L,T,flow);const fresh=G.solve(s,actor,v.keys,o,L,T,flow,H.BUDGET);delete fresh.seconds;assert.deepEqual(r.result,fresh);prior=r.cache;hits+=+r.hit;avoided+=r.avoided;evaluations+=r.evaluations;parity++;
  const changed=copy(s);changed.systems[15].stock.ore+=1;const cached=H.nominal(changed,actor,v.keys,o,prior,L,T,flow);assert(cached.hit);assert.equal(cached.result.initial.dependencies.find(x=>x.good==='ore').stock,changed.systems[15].stock.ore);changed.systems[15].capacity++;assert.notEqual(H.signature(changed,actor,v.keys,o),prior.signature);
  if((label==='pre-expansion'&&s.t===10)||(label==='post-expansion'&&s.t===15)){
   // Use recorded actual native law, identical copies in place of unavailable
   // live observation hypotheses. Tests nomination wiring, not strategic value.
   const q=H.review(s,actor,v.keys,o,null,{L,T,flow,B,hypotheses:x=>[copy(x),copy(x)]});assert(q.work.preview);assert(q.candidates.length);assert(q.candidates.every(x=>x.source==='native-preview'));previewNominations+=q.candidates.length;cases.push({label,turn:s.t,keys:q.candidates.map(x=>x.keys),gains:q.candidates.map(x=>x.hypotheses[0].outputGain)});const again=H.review(s,actor,v.keys,o,q.cache,{L,T,flow,B,hypotheses:()=>{throw Error('COOLDOWN_REFUSED');}});assert.equal(again.work.preview,null);assert(again.work.cacheHit);
  }
 }
}
assert(hits>0&&avoided>0&&previewNominations>0);console.log(JSON.stringify({status:'PASS_ARCHIVED_NATIVE_LAW',parity,hits,avoided,evaluations,previewNominations,cases}));
