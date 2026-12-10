/* Read-only SC14A diagnostic. Execute exact SC13A functions; no live policy changes. */
'use strict';
const fs=require('fs'),path=require('path'),crypto=require('crypto'),vm=require('vm'),assert=require('node:assert/strict');
const {createRequire}=require('module');
const pinned='a0d7081d00c90655942966dcc671870c289f5f7d97019651546ecb0151e12372';
function authority(){
 const file=path.join(__dirname,'sc13a_expanded_trade.js'),source=fs.readFileSync(file,'utf8');
 assert.equal(crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'),pinned,'SC14A_FORECAST_SOURCE_DRIFT');
 // Expose existing private trace without changing the sealed SC13A module or copying its implementation.
 const mod={exports:{}};
 vm.compileFunction(source+'\nmodule.exports.diagnostic={L,M,T,trace,hash};', ['require','module','exports','__dirname','__filename'],{filename:file})(createRequire(file),mod,mod.exports,__dirname,file);
 return mod.exports;
}
function run(r){
 const A=authority(),{L,M,T,trace,hash}=A.diagnostic, s=r.state,id=r.actor,p=s.actors[id].p;
 M.validate(s);assert.equal(M.schedule(s)[s.acted.length],id);assert.equal(s.actors[id].role,'commerce');
 const legal=L.actions(s,id),keys=legal.map(L.key);assert.deepEqual(keys,r.keys);assert.equal(hash(L.observation(s,id)),r.observationHash);
 const hs=[0,1].map(k=>M.hypoth(L.observation(s,id),k,s.acted));
 const deep=r.indices.map(index=>{const paths=hs.map((h,k)=>trace(h,id,keys[index],r.variant,k,r.capitalIDs)),v=paths.map(x=>x.score);return {index,paths,score:.5*(v[0]+v[1])/2+.5*Math.min(...v)};});
 const [kind,src,dst]=r.route.split(':'),i=Number(src),j=Number(dst);assert.equal(kind,'route');
 const own=L.own(s,p),get=k=>own.find(n=>n.kind===k).id,reactor=get('reactor'),farm=get('farm'),capital=get('capital'),fab=get('fabricator'),yard=get('shipyard');
 const route=(a,b)=>`route:${a}:${b}:energy:`;
 const chain=[route(reactor,farm),route(farm,fab),route(reactor,capital),route(capital,yard)];
 const clone=x=>JSON.parse(JSON.stringify(x));
 const snap=c=>({turn:c.t,metrics:clone(c.metrics),ledger:clone(c.ledger),credits:c.actors[id].credits,routes:c.routes.filter(x=>c.actors[x.actor].p===p),flow:A.flow(c,p,r.variant),nodes:L.own(c,p).map(n=>({id:n.id,kind:n.kind,stock:clone(n.stock),capacity:n.capacity,fleet:n.fleet,energyDemand:T.demand(n,'energy')}))});
 function physical(mode){const c=L.copy(s),frames=[snap(c)],orders=[];
  for(let t=0;t<r.ticks;t++){
   for(const actor of M.schedule(c)){if(c.acted.includes(actor))continue;
    let wanted=null;const a=L.actions(c,actor);if(actor===id){
     if(t===0&&mode==='shipment')wanted=`ship:${i}:${j}:energy:`;
     if(t===0&&mode==='route')wanted=r.route;
     if(mode==='network')wanted=chain.find(k=>!c.routes.some(x=>L.key({k:'route',i:x.i,j:x.j,g:x.g})===k&&c.actors[x.actor].p===p));
    }
    const order=a.find(x=>L.key(x)===wanted)||a.find(x=>x.k==='wait');assert(order);orders.push({turn:c.t,actor,wanted,selected:L.key(order),requestedLegal:wanted==null||L.key(order)===wanted});L.execute(c,actor,order);
   }
   T.tick(c,r.variant);M.validate(c);assert.equal(c.metrics.invalid,0);frames.push(snap(c));
  }return {mode,orders,frames};
 }
 return {deep,physical:['wait','shipment','route','network'].map(physical),chain,scope:'full recorded state; all other future orders wait; no neural inference; not autonomous gameplay'};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(fs.readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run};
