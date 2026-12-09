/* Live projection ONLY. No privileged continuation, no modification of law. */
'use strict';
const path=require('path'),assert=require('node:assert/strict');
const L=require(path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'));
const A=require('./sc08b_gs04b3a.js'),C=require('./sc08b_gs04b3c.js');
function run({state,actor,keys,capitalIDs}){
 assert.equal(actor,5,'UNQUALIFIED_ROLE');assert(capitalIDs.length>0,'MISSING_INITIAL_CAPITAL');
 assert.deepEqual(L.actions(state,actor).map(L.key),keys,'LEGAL_SET_DRIFT');
 const hs=A.hypotheses(state,actor);assert(hs.length===2&&hs.every(h=>h.state),'HYPOTHESIS_CONSTRUCTION_ERROR');
 return {candidates:keys.map(key=>({key,forecast:hs.map(h=>C.trajectory(h.state,actor,key,capitalIDs))}))};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run};
