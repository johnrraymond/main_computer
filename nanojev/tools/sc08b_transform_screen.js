/* SC08 screening trial: isolated V3 planner derivative. Root snapshots and split screen/deepen interface only. Historical V3 stays sealed. */
'use strict';
const path=require('path'),assert=require('node:assert/strict'),crypto=require('crypto');
const base=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(base,'lab.js')),P=require(path.join(base,'policy.js'));
const M=require('./sc08b_smoke_game.js'),C=require('./sc08b_gs04b3c.js'),T=require('./sc08b_transform_game.js');
const sum=a=>a.reduce((x,y)=>x+y,0),mean=a=>sum(a)/Math.max(1,a.length),clamp=x=>Math.max(0,Math.min(1,x)),ratio=(x,y)=>y>0?clamp(x/y):1;
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const cap=n=>Math.max(0,n.capacity-Math.floor(n.damage/2));
const production=(n,g)=>cap(n)*(L.recipes[n.kind].out[g]||0);
// Nominal full-operation flow, not guaranteed production. Count each donor's
// recurring surplus and each lane's capacity at most once; no foreign promise
// counts as a domestic recurring supply. Explicit routes have priority.
function flow(s,p,variant){
 const ns=L.own(s,p), rows=[], by=new Map(), lane=new Map();
 for(const l of s.links)lane.set(L.pair(l.a,l.b),l.capacity);
 for(const n of ns)for(const g of L.goods){const d=T.demand(n,g),q=production(n,g),r={id:n.id,g,d,q,stock:n.stock[g],incoming:0,surplus:Math.max(0,q-d)};rows.push(r);by.set(n.id+':'+g,r);}
 function allocate(i,j,g,limit){const a=by.get(i+':'+g),b=by.get(j+':'+g),e=by.get(i+':energy'),k=L.pair(i,j);if(!a||!b||!e||!lane.has(k)||s.systems[i].blockadedUntil>s.t||s.systems[j].blockadedUntil>s.t)return;
  // A nominal unit of recurring energy per active delivery. Domestic service
  // has a stricter paid reserve law; these are coverage proxies, not orders.
  const need=Math.max(0,b.d-b.q-b.incoming),available=a.surplus-(g==='energy'?1:0);
  const qty=Math.min(limit,lane.get(k),available,need);if(qty<=0||e.surplus<1)return;
  a.surplus-=qty;e.surplus-=1;b.incoming+=qty;lane.set(k,lane.get(k)-qty);
 }
 for(const r of s.routes)if(s.actors[r.actor].p===p)allocate(r.i,r.j,r.g,4);
 if(variant==='restructured'&&s.actors[L.id(p,'commerce')].credits>0){let count=0;for(const l of s.links)for(const [i,j] of [[l.a,l.b],[l.b,l.a]])for(const g of L.goods){if(count>=Math.min(4,s.actors[L.id(p,'commerce')].credits))break;const b=by.get(j+':'+g),before=b?.incoming;allocate(i,j,g,2);if(b&&b.incoming>before)count++;}}
 const active=rows.filter(r=>r.d>0),coverage=active.map(r=>ratio(r.q+r.incoming,r.d)),runway=active.map(r=>ratio(r.stock,4*Math.max(0,r.d-r.q-r.incoming)));
 const balances=L.goods.map(g=>{const a=rows.filter(r=>r.g===g),d=sum(a.map(r=>r.d)),q=sum(a.map(r=>r.q));return {good:g,production:q,demand:d,net:q-d,coverage:ratio(q,d)};});
 // Keep individual capability extrema visible alongside the overall mean.
 const relevant=balances.filter(r=>r.demand>0).map(r=>r.coverage);
 const values=[mean(coverage),coverage.length?Math.min(...coverage):0,mean(runway),runway.length?Math.min(...runway):0,mean(relevant),relevant.length?Math.min(...relevant):0];
 return {values,balances,systems:active.map(r=>({...r,coverage:ratio(r.q+r.incoming,r.d),runway:ratio(r.stock,4*Math.max(0,r.d-r.q-r.incoming))}))};
}
function potential(s,id,ref,variant){const old=T.potential(s,id,ref),f=flow(s,s.actors[id].p,variant);return {value:.85*old.value+.15*mean(f.values),faculties:[...old.faculties,old.roleProgress,...f.values],flow:f};}
const evaluate=(s,id,a,variant,ref)=>{const c=L.copy(s);L.execute(c,id,a);T.tick(c,variant);return potential(c,id,ref,variant).value;};
function choose(s,id,variant,ref,legal=L.actions(s,id)){const observed=T.hypoth(L.observation(s,id),0,s.acted);const keys=new Set(L.actions(observed,id).map(L.key));let best=legal[0],score=-Infinity;for(const a of legal){assert(keys.has(L.key(a)),'CONTINUATION_LEGAL_DRIFT');const x=evaluate(observed,id,a,variant,ref);if(x>score+1e-12){best=a;score=x;}}return best;}

const RESERVE_TICKS=12,TRADE_WEIGHT=.08;
const tradeAction=a=>['trade','accept-trade'].includes(a.k);
// Reserve value is dimensionless and saturates above a target; surplus is
// therefore cheaper to sell than scarce stock. Components use physical links
// but do not pretend that potential domestic transport has actually occurred.
function dependency(s,p){
 const ns=L.own(s,p),goods=L.goods;
 const unseen=new Set(ns.map(n=>n.id)),components=[];
 while(unseen.size){const first=unseen.values().next().value,ids=[first];unseen.delete(first);
  for(let i=0;i<ids.length;i++)for(const j of [...unseen])if(L.adjacent(s,ids[i],j)&&s.systems[ids[i]].blockadedUntil<=s.t&&s.systems[j].blockadedUntil<=s.t){ids.push(j);unseen.delete(j);}
  components.push(ids);
 }
 const rows=[];
 for(const ids of components)for(const g of goods){const nodes=ids.map(i=>s.systems[i]),d=sum(nodes.map(n=>T.demand(n,g))),q=sum(nodes.map(n=>production(n,g))),stock=sum(nodes.map(n=>n.stock[g])),netDeficit=Math.max(0,d-q),target=Math.max(2*nodes.length,RESERVE_TICKS*netDeficit+2*d);
  const suppliers=[];
  for(const l of s.links)for(const [i,j] of [[l.a,l.b],[l.b,l.a]]){const a=s.systems[i],b=s.systems[j];if(!ids.includes(j)||a.owner===p||!L.pact(s,p,a.owner)||a.blockadedUntil>s.t||b.blockadedUntil>s.t||l.capacity<4)continue;
   const seen=new Set([i]),reachable=[i];for(let k=0;k<reachable.length;k++)for(const n of L.own(s,a.owner)){if(!seen.has(n.id)&&n.blockadedUntil<=s.t&&L.adjacent(s,reachable[k],n.id)){seen.add(n.id);reachable.push(n.id);}}
   const surplus=Math.max(0,sum(reachable.map(k=>production(s.systems[k],g)-T.demand(s.systems[k],g))));if(surplus>0)suppliers.push({i,j,nominalSurplus:surplus,foreignComponent:reachable});
  }
  rows.push({ids,g,demand:d,production:q,stock,netDeficit,target,runway:netDeficit>0?stock/netDeficit:null,coverage:ratio(stock,target),possibleForeignSources:suppliers});
 }
 return rows;
}
function resourceValue(s,p){const ns=L.own(s,p),rows=dependency(s,p);if(!ns.length)return 0;
 // Aggregate stock value is distinct from local operational coverage; a sale
 // cannot be treated as a free recurring supply or an established route.
 const local=sum(ns.flatMap(n=>L.goods.map(g=>ratio(n.stock[g],Math.max(2,2*T.demand(n,g))))))/ns.length;
 const regional=sum(rows.map(r=>r.coverage*r.ids.length))/ns.length;
 const credits=s.actors[L.id(p,'commerce')].credits;
 return .5*local+.5*regional+.5*credits/(credits+20);
}
function matchingAccept(s,actor,a){return L.actions(s,actor).find(x=>x.k==='accept-trade'&&x.i===a.i&&x.j===a.j&&x.g===a.g);}
function transaction(s,id,a){const buyer=s.systems[a.j].owner,seller=s.systems[a.i].owner,before=[resourceValue(s,seller),resourceValue(s,buyer)],n=s.metrics.trade;
 L.execute(s,id,a);const executed=s.metrics.trade===n+1,after=[resourceValue(s,seller),resourceValue(s,buyer)];
 return {executed,seller,buyer,sellerGain:after[0]-before[0],buyerGain:after[1]-before[1],key:L.key(a),turn:s.t};
}
// Bilateral surplus, in reserve-value units, not credits or predicted utility.
// No bonus for infeasible or one-sided cooperation. Actual loss remains visible.
function tradeAdjustment(tx,p){if(!tx?.executed)return 0;const own=tx.seller===p?tx.sellerGain:tx.buyerGain,other=tx.seller===p?tx.buyerGain:tx.sellerGain;
 return TRADE_WEIGHT*Math.max(-1,Math.min(1,own<0?own:other>0?own+.5*Math.min(own,other):Math.min(0,other)));
}
function branch(h,id,a,variant,accept,localKeys,ids){const c=L.copy(h),p=c.actors[id].p,values=[],vectors=[],local=[];let tx=null,attempted=false;const trace=[C.snapshot(c,id,ids)];let minCapitalHeld=trace[0].capitalHeld,minTerritory=trace[0].territory;const sample=()=>{const own=L.own(c,p);minCapitalHeld=Math.min(minCapitalHeld,own.filter(n=>ids.includes(n.id)).length);minTerritory=Math.min(minTerritory,own.length);};
 for(let t=0;t<4;t++){
  for(const actor of M.schedule(c)){if(c.acted.includes(actor))continue;let order={k:'wait'};
   if(t===0&&actor===id){order=a.k==='accept-trade'&&!accept?{k:'wait'}:a;if(order.k==='accept-trade'){tx=transaction(c,actor,order);attempted=true;sample();continue;}}
   else if(accept&&a.k==='trade'&&!attempted&&actor===L.id(c.systems[a.j].owner,'commerce')){const match=matchingAccept(c,actor,a);if(match){tx=transaction(c,actor,match);attempted=true;sample();continue;}}
   L.execute(c,actor,order);sample();
  }
  T.tick(c,variant);M.validate(c);sample();trace.push({...C.snapshot(c,id,ids),minCapitalHeld,minTerritory});const x=potential(c,id,h,variant);values.push(x.value);vectors.push(x.faculties);local.push(localKeys.map(({id,g})=>c.systems[id].owner!==p?0:x.flow.systems.find(r=>r.id===id&&r.g===g)?.runway??1));
 }
 const score=.5*values[0]+.25*mean(values)+.25*values.at(-1)+tradeAdjustment(tx,p);
 return {values,vectors,local,score,transaction:tx,dependency:dependency(c,p),trace};
}

const conditional=a=>['offer','accept','trade','accept-trade'].includes(a.k);
// A deliberately cooperative response hypothesis, not a live order rule.
// Select only legal responses; surplus proposals use the acting institution's
// own stocks. A foreign buyer's needs are not inspected by the seller.
function cooperative(s,id,legal){const v=L.observation(s,id);const accept=legal.find(a=>a.k==='accept');if(accept)return accept;
 const trade=legal.filter(a=>a.k==='accept-trade').map(a=>{const n=v.systems[a.j];return {a,need:Math.max(0,4*T.demand(n,a.g)-n.stock[a.g])};}).filter(x=>x.need>0).sort((a,b)=>b.need-a.need);if(trade.length)return trade[0].a;
 const exports=legal.filter(a=>a.k==='trade').map(a=>{const n=v.systems[a.i];const m=v.systems[a.j],publicDemand=(L.recipes[m.kind].in[a.g]||0)*m.capacity+(a.g==='food'&&m.kind==='capital'?2:0);return {a,margin:n.stock[a.g]-4-2*T.demand(n,a.g)-(a.g==='energy'?1:0),publicDemand};}).filter(x=>x.margin>=0&&x.publicDemand>0).sort((a,b)=>b.publicDemand-a.publicDemand||b.margin-a.margin);return exports[0]?.a;
}
function trace(h,id,key,variant,k,ids){const s=L.copy(h),p=s.actors[id].p,ref=L.copy(h),trace=[C.snapshot(s,id,ids)],orders=[],values=[],vectors=[],flows=[];let minCapitalHeld=trace[0].capitalHeld,minTerritory=trace[0].territory;const rootOrder=L.actions(s,id).find(a=>L.key(a)===key);let tradeReceipt=null,tradeAttempted=false;
 const sample=()=>{const own=L.own(s,p);minCapitalHeld=Math.min(minCapitalHeld,own.filter(n=>ids.includes(n.id)).length);minTerritory=Math.min(minTerritory,own.length);};
 for(let t=0;t<4;t++){
  for(const actor of M.schedule(s)){if(s.acted.includes(actor))continue;let legal=L.actions(s,actor),a,policy='root';
   if(t===0&&actor===id)a=legal.find(x=>L.key(x)===key);
   else {const friendly=s.actors[actor].p===p;
    if(k===0){if(rootOrder.k==='trade'&&!tradeAttempted&&actor===L.id(s.systems[rootOrder.j].owner,'commerce')){a=matchingAccept(s,actor,rootOrder);if(a)policy='conditional-root-acceptance';}if(!a){a=cooperative(s,actor,legal);if(a)policy='conditional-cooperation';}}
    // In the noncooperative branch, foreign acceptance is not assumed.
    if(!a){if(k===1&&!friendly)legal=legal.filter(x=>!['accept','accept-trade'].includes(x.k));a=friendly?choose(s,actor,variant,ref,legal):P.choose(L.observation(s,actor),legal,k===0?'institutional':'mobilization');policy=friendly?'mathematical':'foreign-reference';}
   }
   assert(a,'MISSING_ROOT_ORDER');if(a.k==='accept-trade'&&!tradeAttempted&&((t===0&&actor===id&&rootOrder.k==='accept-trade')||(rootOrder.k==='trade'&&a.i===rootOrder.i&&a.j===rootOrder.j&&a.g===rootOrder.g))){tradeReceipt=transaction(s,actor,a);tradeAttempted=true;}else L.execute(s,actor,a);sample();orders.push({turn:s.t,actor,key:L.key(a),policy});
  }
  T.tick(s,variant);M.validate(s);sample();trace.push({...C.snapshot(s,id,ids),minCapitalHeld,minTerritory});const x=potential(s,id,ref,variant);values.push(x.value);vectors.push(x.faculties);flows.push(x.flow);
 }
 return {trace,orders,values,vectors,flows,responseHypothesis:k===0?'conditional-cooperation':'foreign-nonacceptance',transaction:tradeReceipt,tradeAdjustment:tradeAdjustment(tradeReceipt,p),score:.5*values.at(-1)+.5*mean(values)+tradeAdjustment(tradeReceipt,p)};
}
function nominate(legal,short,panels,width,localPanels=null,localKeys=[],tradeScreen=null){const rank=legal.map((_,i)=>i).sort((a,b)=>short[b]-short[a]||a-b),out=[],reason={};const add=(i,r)=>{if(i!==undefined&&!out.includes(i)&&out.length<width){out.push(i);reason[i]=r;}};
 add(rank[0],'overall-utility');
 const weak=panels[0][0][0].map((_,j)=>({j,value:Math.min(...panels[0].flatMap(h=>h.map(v=>v[j])))})).sort((a,b)=>a.value-b.value||a.j-b.j);
 const robust=(i,j)=>Math.min(...panels[i].flatMap(h=>h.map(v=>v[j])));const attainable=weak.filter(({j,value})=>rank.some(i=>robust(i,j)>value+1e-10));const w=(attainable[0]||weak[0]).j;const sustained=i=>mean(panels[i].flatMap(h=>h.map(v=>mean(v))));
 const best=(f,filter=()=>true)=>rank.filter(i=>!out.includes(i)&&filter(i)).sort((a,b)=>f(b)-f(a)||short[b]-short[a]||a-b)[0];
 // Local runway is a separate opportunity axis: a civilization-wide mean
 // must not hide a depleted individual system. Use worst scenario mean
 // rather than a terminal zero that erases useful temporary improvements.
 const localRobust=(i,j)=>Math.min(...localPanels[i].map(h=>mean(h.map(v=>v[j]))));
 const localWeak=localPanels?localKeys.map((key,j)=>({key,j,value:localRobust(0,j)})).sort((a,b)=>a.value-b.value||a.j-b.j).find(({j,value})=>rank.some(i=>!out.includes(i)&&localRobust(i,j)>value+1e-10)):null;
 if(localWeak)add(best(i=>localRobust(i,localWeak.j)),'weakest-improvable-local-runway');
 else add(best(i=>robust(i,w)),'weakest-improvable-wait-capability');
 add(best(sustained),'sustained-capabilities');
 // Conditional offers have delayed value that a no-continuation root cannot
 // measure. Reserve one deep examination slot when such an opportunity exists.
 const bilateral=i=>{const rows=tradeScreen?.[i];if(!rows)return -Infinity;return mean(rows.map(x=>{const tx=x.accepted.transaction;return tx?.executed?Math.min(tx.sellerGain,tx.buyerGain):-1;}));};
 const trade=best(bilateral,i=>tradeAction(legal[i])&&bilateral(i)>0);
 if(trade!==undefined)add(trade,'bilateral-trade-opportunity');else add(best(i=>short[i],i=>conditional(legal[i])),'conditional-opportunity');
 add(best(i=>short[i],i=>!out.some(j=>legal[j].k===legal[i].k)),'distinct-activity');
 for(const i of rank)add(i,'remaining-utility');
 if(!out.includes(0)){out.push(0);reason[0]='wait-reference';}return {indices:out,reason,weakestDimension:w,localOpportunity:localWeak||null};
}
function screen(s,id,variant,ids,width){M.validate(s);assert.equal(M.schedule(s)[s.acted.length],id);const v=L.observation(s,id),legal=L.actions(s,id),keys=legal.map(L.key),hs=[0,1].map(k=>T.hypoth(v,k,s.acted));assert.equal(legal[0].k,'wait');
 const localKeys=flow(hs[0],v.actor.p,variant).systems.map(r=>({id:r.id,g:r.g}));
 const tradeScreen=legal.map(a=>tradeAction(a)?hs.map(h=>({accepted:branch(h,id,a,variant,true,localKeys,ids),nonaccepted:branch(h,id,a,variant,false,localKeys,ids)})):null);
 const root=legal.map((a,i)=>hs.map((h,k)=>{if(tradeScreen[i])return tradeScreen[i][k].accepted;assert(L.actions(h,id).some(x=>L.key(x)===L.key(a)),'HYPOTHESIS_MISSING_ROOT');const c=L.copy(h),trace=[C.snapshot(c,id,ids)];let minCapitalHeld=trace[0].capitalHeld,minTerritory=trace[0].territory;const sample=()=>{const own=L.own(c,v.actor.p);minCapitalHeld=Math.min(minCapitalHeld,own.filter(n=>ids.includes(n.id)).length);minTerritory=Math.min(minTerritory,own.length);};L.execute(c,id,a);sample();const values=[],vectors=[],local=[];for(let t=0;t<4;t++){T.tick(c,variant);sample();trace.push({...C.snapshot(c,id,ids),minCapitalHeld,minTerritory});const x=potential(c,id,h,variant);values.push(x.value);vectors.push(x.faculties);local.push(localKeys.map(({id,g})=>c.systems[id].owner!==v.actor.p?0:x.flow.systems.find(r=>r.id===id&&r.g===g)?.runway??1));}return {values,vectors,local,trace};}));
 const unassisted=root.map(h=>h.map(x=>x.values)),panels=root.map((h,i)=>tradeScreen[i]&&legal[i].k==='trade'?tradeScreen[i].flatMap(x=>[x.accepted.vectors,x.nonaccepted.vectors]):h.map(x=>x.vectors));
 const short=unassisted.map((h,i)=>{let scores=h.map(v=>.5*v[0]+.25*mean(v)+.25*v.at(-1));if(tradeScreen[i])scores=tradeScreen[i].flatMap(x=>legal[i].k==='trade'?[x.accepted.score,x.nonaccepted.score]:[x.accepted.score]);return .5*mean(scores)+.5*Math.min(...scores);});
 const localPanels=root.map((h,i)=>tradeScreen[i]&&legal[i].k==='trade'?tradeScreen[i].flatMap(x=>[x.accepted.local,x.nonaccepted.local]):h.map(x=>x.local));
 const selection=nominate(legal,short,panels,width,localPanels,localKeys,tradeScreen);
 const rootTraces=root.map((h,i)=>tradeScreen[i]&&legal[i].k==='trade'?tradeScreen[i].flatMap(x=>[x.accepted.trace,x.nonaccepted.trace]):h.map(x=>x.trace));
 return {keys,short,unassisted,tradeScreen,rootFaculties:panels,rootLocalRunway:localPanels,localRunwayKeys:localKeys,rootTraces,selection,stateHash:hash(s),observationHash:hash(v),width};
}
function deepen(s,id,variant,ids,width,indices){M.validate(s);assert.equal(M.schedule(s)[s.acted.length],id);const v=L.observation(s,id),keys=L.actions(s,id).map(L.key),hs=[0,1].map(k=>T.hypoth(v,k,s.acted));assert(indices.length<=width+1&&indices.includes(0)&&new Set(indices).size===indices.length&&indices.every(i=>Number.isInteger(i)&&i>=0&&i<keys.length),'INVALID_FINALIST_BUDGET');
 const deep=indices.map(i=>{const paths=hs.map((h,k)=>trace(h,id,keys[i],variant,k,ids)),scores=paths.map(x=>x.score);return {index:i,paths,score:.5*mean(scores)+.5*Math.min(...scores)};});
 return {keys,stateHash:hash(s),observationHash:hash(v),deep};
}
function run(r){assert(['current','restructured'].includes(r.variant));if(r.op==='screen')return screen(r.state,r.actor,r.variant,r.capitalIDs,r.width);if(r.op==='deepen')return deepen(r.state,r.actor,r.variant,r.capitalIDs,r.width,r.indices);return T.run(r);}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run,screen,deepen};
