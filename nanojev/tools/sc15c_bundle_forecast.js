/* SC15C: thin two-slot forecast adapter. The pinned SC14C instrumentation and
 * SC14B network forecast remain the only trajectory authorities. */
'use strict';
const fs=require('fs'),path=require('path'),crypto=require('crypto'),vm=require('vm'),assert=require('node:assert/strict');
const {createRequire}=require('module');
const {instrument}=require('./sc14c_action_probe.js');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
function authority(){
 const file=path.join(__dirname,'sc14b_network_trade.js'),bytes=fs.readFileSync(file);
 assert.equal(sha(bytes),'a044380e7024fd9f762efe590cf8a0cc7e1c8f2e1b92d47ead47eab07262ce0b','NETWORK_DRIFT');
 const mod={exports:{}};
 vm.compileFunction(instrument(bytes.toString('utf8'))+'\nmodule.exports.diagnostic={L,M,hash};',['require','module','exports','__dirname','__filename'],{filename:file})(createRequire(file),mod,mod.exports,__dirname,file);
 return mod.exports;
}
function run(r){
 assert.equal(r.variant,'current');const N=authority(),{L,M,hash}=N.diagnostic,s=r.state,id=r.actor;
 M.validate(s);assert.equal(M.schedule(s)[s.acted.length],id);assert.equal(s.actors[id].role,'commerce');
 const obs=L.observation(s,id),keys=L.actions(s,id).map(L.key),hs=[0,1].map(k=>M.hypoth(obs,k,s.acted));
 assert.equal(hash(s),r.stateHash);assert.deepEqual(keys,r.keys);assert(keys[0].startsWith('wait:'));
 assert(r.pairs.length<=3 && r.pairs.length>=1);
 const candidates=r.pairs.map(([name,first,second])=>{
  assert(keys.includes(first));let paths=[],receipts=[];
  for(const [k,h] of hs.entries()){
   const receipt=[];assert(L.actions(h,id).some(a=>L.key(a)===first),'ROOT_ILLEGAL');
   const trace=N.trace(h,id,first,r.variant,k,r.capitalIDs,second,receipt);
   assert.equal(receipt.length,1,'SECOND_SLOT_MISSING');paths.push(trace);receipts.push(receipt[0]);
  }
  const scores=paths.map(x=>x.score);return {name,first,second,paths,receipts,valid:receipts.every(x=>x.legal),score:.5*(scores[0]+scores[1])/2+.5*Math.min(...scores)};
 });
 return {candidates,stateHash:hash(s),observationHash:hash(obs),branches:2*candidates.length};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(fs.readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run};
