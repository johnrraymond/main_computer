/* Experimental strategic-state planner. Current law is not modified. */
'use strict';
const path=require('path'),assert=require('node:assert/strict'),crypto=require('crypto');
const base=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(base,'lab.js')),P=require(path.join(base,'policy.js')),S=require(path.join(base,'planning.js')),B=require(path.join(base,'foundry/competitive_authority.js'));
const M=require('./sc08b_smoke_game.js'),C=require('./sc08b_gs04b3c.js');
const sum=a=>a.reduce((x,y)=>x+y,0),mean=a=>sum(a)/Math.max(1,a.length),clamp=x=>Math.max(0,Math.min(1,x)),ratio=(x,y)=>y>0?clamp(x/y):1, sat=(x,y)=>x/(x+Math.max(1,y));
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const cap=n=>Math.max(0,n.capacity-Math.floor(n.damage/2));
function demand(n,g){return cap(n)*(L.recipes[n.kind].in[g]||0)+(g==='energy'?Math.ceil(n.fleet/4)+(n.project?1:0):g==='food'&&n.kind==='capital'?2:0);}
function supply(n,g){return cap(n)*(L.recipes[n.kind].out[g]||0);}
// General domestic delivery service: physical adjacent lanes, no foreign transfer,
// no free stock/credits, no blockade bypass. Bounded throughput and donor reserves.
function domestic(s){
 for(const p of s.polities){const a=s.actors[L.id(p.id,'commerce')];let count=0;
  while(count<4&&a.credits>=1){let opts=[];
   for(const l of s.links){const k=L.pair(l.a,l.b);if((s.transportUsed[k]||0)>=l.capacity)continue;
    for(const [i,j] of [[l.a,l.b],[l.b,l.a]]){const n=s.systems[i],m=s.systems[j];if(n.owner!==p.id||m.owner!==p.id||n.blockadedUntil>s.t||m.blockadedUntil>s.t)continue;
     for(const g of L.goods){const reserve=2*demand(n,g),need=Math.max(0,2*demand(m,g)-m.stock[g]),energyReserve=2*demand(n,'energy');
      if(n.stock.energy<energyReserve+1)continue;
      const qty=Math.min(2,need,n.stock[g]-reserve-(g==='energy'?1:0),l.capacity-(s.transportUsed[k]||0));if(qty<=0)continue;
      opts.push({i,j,g,qty,k,priority:(need/Math.max(1,2*demand(m,g)))*qty});
     }
    }
   }
   if(!opts.length)break;
   opts.sort((x,y)=>y.priority-x.priority||x.i-y.i||x.j-y.j||x.g.localeCompare(y.g));const {i,j,g,qty,k}=opts[0],n=s.systems[i],m=s.systems[j];
   n.stock[g]-=qty;m.stock[g]+=qty;n.stock.energy--;s.ledger.sink.energy++;a.credits--;s.ledger.creditsSink++;s.transportUsed[k]=(s.transportUsed[k]||0)+qty;s.metrics.shipments++;
   s.metrics.domesticShipments=(s.metrics.domesticShipments||0)+1;s.events.push({t:s.t,type:'domestic-delivery',p:p.id,i,j,g,qty});count++;
  }
 }
 L.invariants(s);
}
function tick(s,variant){
 if(variant==='restructured')domestic(s);
 const pop=s.systems.map(n=>n.population);L.tick(s);
 if(variant==='restructured'){
  for(const n of s.systems){const limit=(n.kind==='capital'?30:10)*cap(n);
   // Growth is an optional physical consequence of surplus, not an AI order.
   if(n.population>0&&n.population>=pop[n.id]&&n.population<limit&&n.blockadedUntil<s.t&&n.stock.food>=2*demand(n,'food')+2&&n.stock.energy>=2*demand(n,'energy')+2){
    n.stock.food-=2;n.stock.energy-=2;s.ledger.sink.food+=2;s.ledger.sink.energy+=2;n.population++;s.metrics.populationBorn=(s.metrics.populationBorn||0)+1;s.events.push({t:s.t,type:'population-growth',system:n.id});
   }
  }
 }
 L.invariants(s);return s;
}
function hypoth(v,k,acted){const h=S.hypothesis(v,k);h.polities.length=2;h.actors.length=12;h.systems.length=8;h.acted=acted.slice();L.seal(h);M.validate(h);return h;}
// A common capability potential, computed on the hypothetical state only.
// Normalization is absolute or relative to the same initial reference per scenario.
function potential(s,id,ref){const a=s.actors[id],p=a.p,q=s.polities[p],ns=L.own(s,p),initial=ref.systems.filter(n=>n.owner===p),caps=ns.filter(n=>n.kind==='capital'),initCaps=initial.filter(n=>n.kind==='capital');
 const suff=ns.flatMap(n=>L.goods.filter(g=>demand(n,g)>0).map(g=>ratio(n.stock[g],2*demand(n,g))));
 const local=mean(suff),weak=suff.length?Math.min(...suff):0;
 const borders=ns.filter(n=>s.links.some(l=>(l.a===n.id||l.b===n.id)&&s.systems[l.a===n.id?l.b:l.a].owner!==p));
 const defense=borders.length?mean(borders.map(n=>{const threat=Math.max(0,...s.links.filter(l=>l.a===n.id||l.b===n.id).map(l=>s.systems[l.a===n.id?l.b:l.a]).filter(m=>m.owner!==p&&!L.pact(s,p,m.owner)).map(m=>m.fleet*(1+.2*s.polities[m.owner].technology)/2));return ratio(n.fleet*(1+.2*q.technology),threat);})):1;
 const v=[ratio(caps.length,initCaps.length),ratio(sum(ns.map(n=>n.population)),sum(initial.map(n=>n.population))),local,weak,defense,sat(sum(ns.map(cap)),sum(initial.map(cap))),sat(q.technology,2),q.legitimacy/100,1-q.unrest/100,sat(sum(s.actors.filter(x=>x.p===p).map(x=>x.credits)),100),sat(sum(ns.map(n=>n.fleet)),7),ratio(Object.entries(s.reports[p]||{}).filter(([i,r])=>r.verified&&s.systems[i]?.owner!==p&&s.t-r.at<=3).length,s.systems.filter(n=>n.owner!==p).length),sat(ns.length,initial.length),mean(s.actors.filter(x=>x.p===p).map(x=>x.loyalty/100)),sat(sum(ns.map(n=>n.population)),sum(initial.map(n=>n.population)))];
 // Bounded tradeoffs: population/retention and supply dominate the weakest-first component.
 const weights=[2,2,2,1,2,1,1,1,1,.5,1,.5,1,.5,.75];const avg=sum(v.map((x,i)=>x*weights[i]))/sum(weights),geo=Math.exp(mean(v.slice(0,6).map(x=>Math.log(x+.05))))-.05;
 const roleProgress=clamp(S.vector(L.observation(s,id))[0]/100);
 return {value:.9*(.65*avg+.35*geo)+.1*roleProgress,faculties:v,roleProgress};
}
function evaluate(s,id,a,variant,ref){const c=L.copy(s);L.execute(c,id,a);tick(c,variant);return potential(c,id,ref).value;}
function choose(s,id,variant,ref){const legal=L.actions(s,id);assert(legal.length,'NO_LEGAL_CONTINUATION');const observed=hypoth(L.observation(s,id),0,s.acted);let best=legal[0],score=-Infinity;for(const a of legal){assert(L.actions(observed,id).some(x=>L.key(x)===L.key(a)),'CONTINUATION_LEGAL_DRIFT');const x=evaluate(observed,id,a,variant,ref);if(x>score+1e-12){best=a;score=x;}}return best;}
function trace(h,id,key,variant,k,ids){const s=L.copy(h),p=s.actors[id].p,ref=L.copy(h),trace=[C.snapshot(s,id,ids)],orders=[],values=[];let minCapitalHeld=trace[0].capitalHeld,minTerritory=trace[0].territory;
 const sample=()=>{const own=L.own(s,p);minCapitalHeld=Math.min(minCapitalHeld,own.filter(n=>ids.includes(n.id)).length);minTerritory=Math.min(minTerritory,own.length);};
 for(let t=0;t<4;t++){
  for(const actor of M.schedule(s)){if(s.acted.includes(actor))continue;const legal=L.actions(s,actor);let a;
   if(t===0&&actor===id)a=legal.find(x=>L.key(x)===key);
   else if(s.actors[actor].p===p)a=choose(s,actor,variant,ref);
   else a=P.choose(L.observation(s,actor),legal,k===0?'institutional':'mobilization');
   assert(a,'MISSING_ROOT_ORDER');L.execute(s,actor,a);sample();orders.push({turn:s.t,actor,key:L.key(a)});
  }
  tick(s,variant);M.validate(s);sample();trace.push({...C.snapshot(s,id,ids),minCapitalHeld,minTerritory});values.push(potential(s,id,ref).value);
 }
 return {trace,orders,values,score:.5*values.at(-1)+.5*mean(values)};
}
function plan(s,id,variant,ids,width){M.validate(s);assert.equal(M.schedule(s)[s.acted.length],id);const v=L.observation(s,id),legal=L.actions(s,id),keys=legal.map(L.key),hs=[0,1].map(k=>hypoth(v,k,s.acted));
 // Every legal root receives a two-scenario evaluation. Only bounded finalists
 // receive the longer coordinated projection; no claim of exhaustive tree search.
 const unassisted=legal.map(a=>hs.map(h=>{assert(L.actions(h,id).some(x=>L.key(x)===L.key(a)),'HYPOTHESIS_MISSING_ROOT');const c=L.copy(h);L.execute(c,id,a);const values=[];for(let t=0;t<4;t++){tick(c,variant);values.push(potential(c,id,h).value);}return values;}));
 const short=unassisted.map(hs=>{const scores=hs.map(v=>.5*v[0]+.25*mean(v)+.25*v.at(-1));return .5*mean(scores)+.5*Math.min(...scores);});
 const rank=keys.map((_,i)=>i).sort((a,b)=>short[b]-short[a]||a-b),finalists=rank.slice(0,Math.min(2,width));
 for(const i of rank){if(finalists.length>=width)break;if(!finalists.some(j=>legal[j].k===legal[i].k))finalists.push(i);}
 for(const i of rank){if(finalists.length>=width)break;if(!finalists.includes(i))finalists.push(i);}
 if(!finalists.includes(0))finalists.push(0);
 const deep=finalists.map(i=>{const paths=hs.map((h,k)=>trace(h,id,keys[i],variant,k,ids)),scores=paths.map(x=>x.score);return {index:i,paths,score:.5*mean(scores)+.5*Math.min(...scores)};});
 return {keys,short,unassisted,deep,stateHash:hash(s),observationHash:hash(v),observation:v,width};
}
function run(r){const variant=r.variant;assert(['current','restructured'].includes(variant),'BAD_VARIANT');if(r.op==='start')return M.dispatch(r);if(r.op==='plan')return plan(r.state,r.actor,variant,r.capitalIDs,r.width);if(r.op==='tick'){M.validate(r.state);assert.equal(r.state.acted.length,12);tick(r.state,variant);M.validate(r.state);return {state:r.state,summary:B.summary(r.state)};}return M.dispatch(r);}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run,plan,tick,domestic,potential,demand,hypoth};
