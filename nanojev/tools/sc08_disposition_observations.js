/* Reconstruct actor-visible observations, never hidden-state prompt inputs. */
'use strict';
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict'),crypto=require('crypto');
const lab=path.resolve(process.argv[2]),L=require(path.join(lab,'lab.js'));
const r=JSON.parse(fs.readFileSync(0,'utf8'));
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(path.join(lab,'lab.js'))).digest('hex'),r.law['lab.js']);
let s=L.copy(r.initial),out=[];
for(const x of r.steps){
 if(x.kind==='action'){
  const d=x.decision,legal=L.actions(s,d.actor);assert.deepEqual(legal.map(L.key),d.legalKeys);
  out.push({step:x.step,observation:L.observation(s,d.actor)});
  L.execute(s,d.actor,d.receipt.order);
 }else L.tick(s);
 L.invariants(s);assert.deepEqual(s,x.state);
}
process.stdout.write(JSON.stringify(out));
