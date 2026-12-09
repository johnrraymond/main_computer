/* GS04B1: hypothetical forecast only; no real-state counterfactuals are supplied to heads. */
'use strict';
const path=require('path');
const base=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(base,'lab.js')),P=require(path.join(base,'policy.js')),S=require(path.join(base,'planning.js'));
const policies={0:'institutional',1:'institutional',2:'mobilization'};
function forecasts(s,actor){
  const v=L.observation(s,actor), keys=L.actions(s,actor).map(L.key);
  // Public scheduler prefix, reconstructed from turn and actor order, not private action contents.
  const acted=[];for(let i=0;i<s.actors.length;i++){const id=(i+v.t)%s.actors.length;if(id===actor)break;acted.push(id);}
  if(JSON.stringify(acted)!==JSON.stringify(s.acted))throw Error('SCHEDULE_PREFIX_DRIFT');
  const out=L.actions(s,actor).map(a=>({key:L.key(a),hypotheses:[]}));
  for(const variant of [0,1]){
    const h=S.hypothesis(v,variant);
    // The retained hypothesis helper starts from a 36-system prior. Restrict it to the public small-campaign dimensions, then reseal the hypothetical ledger.
    h.systems.length=v.systems.length;h.actors.length=s.actors.length;h.polities.length=s.polities.length;
    h.acted=acted.slice();L.seal(h);L.invariants(h);
    const legal=L.actions(h,actor).map(L.key);
    for(let i=0;i<keys.length;i++){
      if(!legal.includes(keys[i]))throw Error('HYPOTHESIS_MISSING_LEGAL_ACTION '+keys[i]);
      const x=L.copy(h),a=L.actions(x,actor).find(a=>L.key(a)===keys[i]);L.execute(x,actor,a);
      const trajectory=[];
      for(let t=1;t<=4;t++){P.round(x,policies);L.invariants(x);if(t===1||t===4){const q=S.vector(L.observation(x,actor));if(!q.every(Number.isFinite))throw Error('BAD_VECTOR');trajectory.push([q[1],q[3]]);}}
      out[i].hypotheses.push(trajectory);
    }
  }
  return out;
}
if(require.main===module){try{const r=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(forecasts(r.state,r.actor)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={forecasts};
