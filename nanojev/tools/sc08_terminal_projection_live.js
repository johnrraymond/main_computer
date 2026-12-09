'use strict';
// Forward arithmetic controls, strictly from an admitted first-round prefix.
const fs=require('fs'),path=require('path'),lab=process.argv[2];
const B=require(path.join(lab,'foundry/competitive_authority.js')),L=require(path.join(lab,'lab.js')),D=require(path.resolve(lab,'../../decision.js'));
const r=JSON.parse(fs.readFileSync(0,'utf8'));
if(!Number.isInteger(r.turns)||r.turns<1||r.state.t!==0||r.state.acted.length!==r.cut||r.cut<0||r.cut>r.state.actors.length)throw Error('INVALID_PREFIX');
const results=[];
for(const method of r.methods){
 if(!['wait','expected-utility'].includes(method))throw Error('INVALID_METHOD');
 let s=L.copy(r.state),calls=0,actions=0;const start=performance.now(),n=s.actors.length;
 for(let turn=0;turn<r.turns;turn++){
  for(let i=turn===0?r.cut:0;i<n;i++){
   const actor=(i+turn)%n;
   if(method==='wait'){const a=L.actions(s,actor).find(a=>a.k==='wait');if(!a)throw Error('NO_WAIT');L.execute(s,actor,a);L.invariants(s);}
   else{const v=B.inspect(s,actor),scores=D.utilities({weights:v.weights,belief:65,likelihoods:[100,100],rule:'expected',outcomes:v.candidates.map(c=>c.outcomes)});calls+=scores.length;s=B.apply(s,actor,v.candidates[D.argmax(scores)].key,scores,v.stateHash,v.candidates.map(c=>c.key)).state;}
   actions++;
  }
  s=B.dispatch({op:'tick',state:s}).state;
 }
 results.push({method,cut:r.cut,final:B.summary(s),arithmeticCandidateEvaluations:calls,arithmeticActions:actions,modelEvaluations:0,elapsedSeconds:(performance.now()-start)/1000});
}
process.stdout.write(JSON.stringify(results));
