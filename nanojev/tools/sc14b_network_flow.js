'use strict';
// Nominal, sustainable installed-route flow. This is not the game tick law.
// Local demand has priority; no stocks, foreign supply or uninstalled routes
// are counted as recurring production. One nominal energy fee per used route.
const sum=a=>a.reduce((x,y)=>x+y,0),mean=a=>sum(a)/Math.max(1,a.length),ratio=(a,b)=>b>0?Math.max(0,Math.min(1,a/b)):1;
function networkFlow(s,p,variant,L,T){
 if(variant!=='current')throw Error('SC14B_CURRENT_ONLY');
 const ns=L.own(s,p),by=new Map(),rows=[],edges=[],lanes=new Map();
 for(const n of ns)for(const g of L.goods){const d=T.demand(n,g),q=Math.max(0,n.capacity-Math.floor(n.damage/2))*(L.recipes[n.kind].out[g]||0);const r={id:n.id,g,d,q,stock:n.stock[g],incoming:0,outgoing:0,fees:0,balance:q-d};by.set(n.id+':'+g,rows.length);rows.push(r);}
 const ix=(i,g)=>by.get(i+':'+g),row=(i,g)=>rows[ix(i,g)];
 for(const l of s.links)lanes.set(L.pair(l.a,l.b),l.capacity);
 const seen=new Set();
 for(const r of s.routes){const k=L.pair(r.i,r.j),key=r.i+':'+r.j+':'+r.g;if(s.actors[r.actor]?.p!==p||r.i===r.j||!row(r.i,r.g)||!row(r.j,r.g)||!lanes.has(k)||s.systems[r.i].blockadedUntil>s.t||s.systems[r.j].blockadedUntil>s.t||seen.has(key))continue;seen.add(key);edges.push({i:r.i,j:r.j,g:r.g,k,used:0});}
 // Search simple installed paths backwards from the unmet demand. Only
 // intermediates with local demand covered may forward. No circulation.
 function* paths(g,target){const queue=[{node:target,chain:[],seen:new Set([target])}];for(let pos=0;pos<queue.length;pos++){const x=queue[pos];if(x.chain.length&&row(x.node,g).balance>0)yield x.chain;
  for(const e of edges){if(e.g!==g||e.j!==x.node||x.seen.has(e.i)||e.used>=4||lanes.get(e.k)<=0||row(e.i,g).balance<0)continue;queue.push({node:e.i,chain:[e,...x.chain],seen:new Set([...x.seen,e.i])});}}}
 const snapshot=()=>[rows.map(r=>[r.incoming,r.outgoing,r.fees,r.balance]),edges.map(e=>e.used),new Map(lanes)];
 function restore([rs,es,ls]){rows.forEach((r,i)=>[r.incoming,r.outgoing,r.fees,r.balance]=rs[i]);edges.forEach((e,i)=>e.used=es[i]);lanes.clear();for(const [k,v] of ls)lanes.set(k,v);}
 function pay(i){const r=row(i,'energy');r.fees++;r.balance--;}
 function send(e,qty){const a=row(e.i,e.g),b=row(e.j,e.g);a.outgoing+=qty;a.balance-=qty;b.incoming+=qty;b.balance+=qty;e.used+=qty;lanes.set(e.k,lanes.get(e.k)-qty);}
 function fits(chain,qty){const used=new Map();for(let j=0;j<chain.length;j++){const e=chain[j],v=qty[j];if(e.used+v>4)return false;used.set(e.k,(used.get(e.k)||0)+v);}return [...used].every(([k,v])=>v<=lanes.get(k));}
 function deliver(g,target){for(const chain of paths(g,target)){
  if(g==='energy'){
   // Backward requirements include fees at each newly active downstream edge.
   // A relay may pay its fee with incoming energy, but never with unmet local demand.
   const qty=Array(chain.length);let need=1;for(let j=chain.length-1;j>=0;j--){qty[j]=need;need+=chain[j].used===0?1:0;}
   if(row(chain[0].i,g).balance<need||!fits(chain,qty))continue;
   chain.forEach((e,j)=>{if(e.used===0)pay(e.i);send(e,qty[j]);});return true;
  }
  // Other goods require energy at each forwarding node. Reserve those fees
  // transactionally, using installed energy routes if necessary. Roll back
  // if the shared lane budget or any fee cannot be met.
  const saved=snapshot();let ok=true;
  for(const e of chain)if(e.used===0){while(row(e.i,'energy').balance<1){if(!deliver('energy',e.i)){ok=false;break;}}if(!ok)break;pay(e.i);}
  if(ok&&fits(chain,chain.map(()=>1))){chain.forEach(e=>send(e,1));return true;}restore(saved);
 }return false;}
 // Energy first, then other goods, in stable resource/node order. Greedy
 // feasible lower bound, not an optimal network solution or a tick simulator.
 const goods=['energy',...L.goods.filter(g=>g!=='energy')].filter(g=>L.goods.includes(g));
 for(const g of goods){let progress;do{progress=false;for(const n of ns){const r=row(n.id,g);if(r.balance<0&&deliver(g,n.id))progress=true;}}while(progress);}
 const active=rows.filter(r=>r.d>0),available=r=>Math.max(0,r.q+r.incoming-r.outgoing-r.fees),coverage=r=>ratio(available(r),r.d),runway=r=>ratio(r.stock,4*Math.max(0,r.d-available(r)));
 const balances=L.goods.map(g=>{const a=rows.filter(r=>r.g===g),d=sum(a.map(r=>r.d)),q=sum(a.map(r=>r.q));return {good:g,production:q,demand:d,net:q-d,coverage:ratio(q,d)};});
 const c=active.map(coverage),w=active.map(runway),relevant=balances.filter(r=>r.demand>0).map(r=>r.coverage);
 const values=[mean(c),c.length?Math.min(...c):0,mean(w),w.length?Math.min(...w):0,mean(relevant),relevant.length?Math.min(...relevant):0];
 return {values,balances,systems:active.map(r=>({...r,surplus:Math.max(0,r.balance),coverage:coverage(r),runway:runway(r)})),network:{rows,edges,lanes:[...lanes],method:'installed-route-greedy-nominal-v1'}};
}
module.exports={networkFlow};
