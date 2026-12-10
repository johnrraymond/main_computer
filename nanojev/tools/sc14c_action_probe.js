/* Diagnostic only: two reserved commerce slots, same SC14B forecast law. */
'use strict';
const fs=require('fs'),path=require('path'),crypto=require('crypto'),vm=require('vm'),assert=require('node:assert/strict');
const {createRequire}=require('module');
const pinned='a044380e7024fd9f762efe590cf8a0cc7e1c8f2e1b92d47ead47eab07262ce0b';
function instrument(source){
 const a='function trace(h,id,key,variant,k,ids){',b="if(t===0&&actor===id)a=legal.find(x=>L.key(x)===key);";
 assert.equal(source.split(a).length,2,'SC14C_TRACE_SIGNATURE_DRIFT');assert.equal(source.split(b).length,2,'SC14C_ROOT_BRANCH_DRIFT');
 return source.replace(a,'function trace(h,id,key,variant,k,ids,second=null,receipt=[]){').replace(b,b+`\n   else if(t===1&&actor===id&&second!==null){a=legal.find(x=>L.key(x)===second);receipt.push({turn:s.t,actor,wanted:second,legal:!!a});if(!a)a=legal.find(x=>x.k==='wait');policy='diagnostic-reserved-second';}`);
}
function authority(){const file=path.join(__dirname,'sc14b_network_trade.js'),bytes=fs.readFileSync(file);assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),pinned,'SC14C_NETWORK_SOURCE_DRIFT');const mod={exports:{}};vm.compileFunction(instrument(bytes.toString('utf8'))+'\nmodule.exports.diagnostic={L,M,T,hash,C};',['require','module','exports','__dirname','__filename'],{filename:file})(createRequire(file),mod,mod.exports,__dirname,file);return mod.exports;}
function schedules(a,b,w){assert(a!==b&&a!==w&&b!==w);return {WW:[w,w],AW:[a,w],WB:[w,b],AB:[a,b],BW:[b,w],WA:[w,a],BA:[b,a]};}
function run(r){const N=authority(),{L,M,T,hash}=N.diagnostic,s=r.state,id=r.actor,p=s.actors[id].p;
 M.validate(s);assert.equal(M.schedule(s)[s.acted.length],id);assert.equal(s.actors[id].role,'commerce');const keys=L.actions(s,id).map(L.key);assert.deepEqual(keys,r.keys);assert.equal(hash(L.observation(s,id)),r.observationHash);
 const w=keys[0];assert.equal(L.actions(s,id)[0].k,'wait');const hs=[0,1].map(k=>M.hypoth(L.observation(s,id),k,s.acted));
 const baseline=require('./sc14b_network_trade.js');const autoKeys=[...new Set([w,r.a,r.b,r.target,r.winner])];
 function forecast(first,second=null){return hs.map((h,k)=>{const receipt=[];const rootLegal=L.actions(h,id).some(x=>L.key(x)===first);if(!rootLegal)return {rootLegal:false,receipt};const trace=N.trace(h,id,first,r.variant,k,r.capitalIDs,second,receipt);if(second===null)assert.deepEqual(trace,baseline.trace(h,id,first,r.variant,k,r.capitalIDs),'UNFORCED_TRACE_DRIFT');else assert.equal(receipt.length,1,'SECOND_SLOT_MISSING');return {rootLegal:true,receipt,trace};});}
 const clone=x=>JSON.parse(JSON.stringify(x));
 const snap=c=>({turn:c.t,metrics:clone(c.metrics),ledger:clone(c.ledger),credits:c.actors[id].credits,population:L.own(c,p).reduce((v,n)=>v+n.population,0),nodes:L.own(c,p).map(n=>({id:n.id,kind:n.kind,stock:clone(n.stock),capacity:n.capacity,fleet:n.fleet,energyDemand:T.demand(n,'energy')})),routes:clone(c.routes.filter(x=>c.actors[x.actor].p===p)),flow:N.flow(c,p,r.variant)});
 function physical(pair){const c=L.copy(s),frames=[snap(c)],receipts=[],orders=[];for(let t=0;t<r.ticks;t++){for(const actor of M.schedule(c)){if(c.acted.includes(actor))continue;const legal=L.actions(c,actor);let a=legal.find(x=>x.k==='wait');if(actor===id&&t<2){const wanted=pair[t],found=legal.find(x=>L.key(x)===wanted);receipts.push({turn:c.t,actor,wanted,legal:!!found});if(found)a=found;}assert(a);L.execute(c,actor,a);orders.push({turn:c.t,actor,key:L.key(a)});}T.tick(c,r.variant);M.validate(c);assert.equal(c.metrics.invalid,0);frames.push(snap(c));}assert.equal(receipts.length,2);return {frames,receipts,orders};}
 const arms={};for(const [name,pair] of Object.entries(schedules(r.a,r.b,w)))arms[name]={pair,physical:physical(pair),forecast:forecast(...pair)};
 return {arms,autonomous:Object.fromEntries(autoKeys.map(key=>[key,forecast(key)])),scope:'physical: full state, other orders wait; forecast: observation hypotheses, SC14B responsive policy except reserved root and next commerce slot; no neural inference'};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(fs.readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run,instrument,schedules};
