/* SC15D: reuse exact second-slot prefix in the pinned SC14B trace authority.
 * Request-local only; no cross-state, cross-hypothesis or cross-law cache. */
'use strict';
const fs=require('fs'),path=require('path'),crypto=require('crypto'),vm=require('vm'),assert=require('node:assert/strict');
const {createRequire}=require('module');
const {instrument}=require('./sc14c_action_probe.js');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const clone=x=>JSON.parse(JSON.stringify(x));
function replaceOne(s,a,b){assert.equal(s.split(a).length,2,'SC15D_SOURCE_ANCHOR '+a);return s.replace(a,b);}
function sharedSource(source){
 let s=instrument(source);
 s=replaceOne(s,'function trace(h,id,key,variant,k,ids,second=null,receipt=[]){',`const prefixCache=new Map();let reuseEnabled=true;
const reuseStats={hits:0,misses:0,captured:0,reusedOrders:0,reusedTicks:0,executedOrders:0,executedTicks:0};
function trace(h,id,key,variant,k,ids,second=null,receipt=[]){
 const cacheKey=reuseEnabled?hash([h,id,key,variant,k,ids]):null;`);
 s=replaceOne(s,'const s=L.copy(h),p=s.actors[id].p,ref=L.copy(h),trace=[C.snapshot(s,id,ids)],orders=[],values=[],vectors=[],flows=[];',
 'let s=L.copy(h),trace=[C.snapshot(s,id,ids)],orders=[],values=[],vectors=[],flows=[];const p=s.actors[id].p,ref=L.copy(h);');
 s=replaceOne(s,'let tradeReceipt=null,tradeAttempted=false;\n const sample=',`let tradeReceipt=null,tradeAttempted=false,start=0;
 const cached=prefixCache.get(cacheKey);
 if(cached){const c=JSON.parse(cached);({s,trace,orders,values,vectors,flows,minCapitalHeld,minTerritory,tradeReceipt,tradeAttempted}=c);start=1;reuseStats.hits++;reuseStats.reusedOrders+=orders.length;reuseStats.reusedTicks+=values.length;}else reuseStats.misses++;
 const sample=`);
 s=replaceOne(s,'for(let t=0;t<4;t++){\n  for(const actor of M.schedule(s)){if(s.acted.includes(actor))continue;let legal=L.actions(s,actor),a,policy=\'root\';',`for(let t=start;t<4;t++){
  for(const actor of M.schedule(s)){if(s.acted.includes(actor))continue;
   if(reuseEnabled&&t===1&&actor===id&&!prefixCache.has(cacheKey)&&prefixCache.size<32){prefixCache.set(cacheKey,JSON.stringify({s,trace,orders,values,vectors,flows,minCapitalHeld,minTerritory,tradeReceipt,tradeAttempted}));reuseStats.captured++;}
   let legal=L.actions(s,actor),a,policy='root';`);
 s=replaceOne(s,"sample();orders.push({turn:s.t,actor,key:L.key(a),policy});", "sample();orders.push({turn:s.t,actor,key:L.key(a),policy});reuseStats.executedOrders++;");
 s=replaceOne(s,'T.tick(s,variant);M.validate(s);sample();trace.push(', 'T.tick(s,variant);reuseStats.executedTicks++;M.validate(s);sample();trace.push(');
 return s+'\nmodule.exports.diagnostic={L,M,hash,reuseStats,setReuse:v=>{reuseEnabled=v;}};';
}
function authority(){const file=path.join(__dirname,'sc14b_network_trade.js'),bytes=fs.readFileSync(file);assert.equal(sha(bytes),'a044380e7024fd9f762efe590cf8a0cc7e1c8f2e1b92d47ead47eab07262ce0b','NETWORK_DRIFT');const mod={exports:{}};vm.compileFunction(sharedSource(bytes.toString('utf8')),['require','module','exports','__dirname','__filename'],{filename:file})(createRequire(file),mod,mod.exports,__dirname,file);return mod.exports;}
function run(r){
 assert.equal(r.variant,'current');const N=authority(),{L,M,hash,reuseStats}=N.diagnostic,s=r.state,id=r.actor;N.diagnostic.setReuse(r.reuse!==false);
 M.validate(s);assert.equal(M.schedule(s)[s.acted.length],id);assert.equal(s.actors[id].role,'commerce');assert.equal(hash(s),r.stateHash);
 const keys=L.actions(s,id).map(L.key);assert.deepEqual(keys,r.keys);assert(keys[0].startsWith('wait:'));assert(r.pairs.length<=3);
 const clock=()=>Number(process.hrtime.bigint())/1e9;let t=clock();
 const atomic=r.atomic?N.plan(s,id,r.variant,r.capitalIDs,r.width):null;const atomicSeconds=clock()-t,atomicStats=clone(reuseStats);
 const obs=L.observation(s,id),hs=[0,1].map(k=>M.hypoth(obs,k,s.acted));t=clock();
 const candidates=r.pairs.map(([name,first,second])=>{assert(keys.includes(first));const paths=[],receipts=[];
  for(const [k,h] of hs.entries()){const receipt=[];assert(L.actions(h,id).some(a=>L.key(a)===first),'ROOT_ILLEGAL');paths.push(N.trace(h,id,first,r.variant,k,r.capitalIDs,second,receipt));assert.equal(receipt.length,1,'SECOND_SLOT_MISSING');receipts.push(receipt[0]);}
  const scores=paths.map(x=>x.score);return {name,first,second,paths,receipts,valid:receipts.every(x=>x.legal),score:.5*(scores[0]+scores[1])/2+.5*Math.min(...scores)};
 });
 return {atomic,candidates,stateHash:hash(s),observationHash:hash(obs),branches:2*candidates.length,seconds:{atomic:atomicSeconds,pairs:clock()-t},atomicStats,stats:clone(reuseStats)};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(fs.readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run,sharedSource};
