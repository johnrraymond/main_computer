'use strict';
const fs=require('fs'),path=require('path'),lab=process.argv[2];
const B=require(path.join(lab,'foundry/competitive_authority.js')),L=require(path.join(lab,'lab.js')),D=require(path.resolve(lab,'../../decision.js'));
const r=JSON.parse(fs.readFileSync(0,'utf8')),init=B.dispatch({op:'start',seed:r.seed,fixture:r.fixture}),results=[];
for(const method of (r.methods??['wait','expected-utility'])){
 if(!['wait','expected-utility'].includes(method))throw Error('INVALID_METHOD');
 let s=L.copy(r.state??init.state),calls=0;const start=performance.now();
 if(s.t!==0||s.acted.length!==r.cut)throw Error('INVALID_PREFIX');
 for(let i=r.cut;i<s.actors.length;i++){
  if(method==='wait'){const a=L.actions(s,i).find(a=>a.k==='wait');if(!a)throw Error('NO_WAIT');L.execute(s,i,a);L.invariants(s);}
  else{const v=B.inspect(s,i),scores=D.utilities({weights:v.weights,belief:65,likelihoods:[100,100],rule:'expected',outcomes:v.candidates.map(c=>c.outcomes)});const best=D.argmax(scores);calls+=scores.length;s=B.apply(s,i,v.candidates[best].key,scores,v.stateHash,v.candidates.map(c=>c.key)).state;}
 }
 results.push({cut:r.cut,method,final:B.dispatch({op:'tick',state:s}).summary,arithmeticCandidateEvaluations:calls,modelEvaluations:0,elapsedSeconds:(performance.now()-start)/1000});
}
process.stdout.write(JSON.stringify({initialHash:init.summary.stateHash,results}));
