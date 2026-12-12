'use strict';
// Trace only observation-derived hypothetical worlds, not hidden rival state.
const path=require('path'),assert=require('node:assert/strict'),crypto=require('crypto');
const L=require(path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'));
const M=require('./sc13a_expanded_game.js'),B=require('./sc14b_network_trade.js'),F=require('./sc17f_relative_probe.js'),T=require('./sc08b_transform_game.js');
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
function run(r){const s=r.state,id=r.actor,v=L.observation(s,id),p=v.actor.p,qs=F.rivals(v);
 M.validate(s);assert.equal(v.actor.role,'military');assert.equal(M.schedule(s)[s.acted.length],id);assert.equal(hash(s),r.stateHash);assert.equal(hash(v),r.observationHash);assert.deepEqual(L.actions(s,id).map(L.key),r.keys);
 function trace(h,k){let x=M.hypoth(v,k,s.acted),ref=L.copy(x),j=0;const point=()=>({own:F.capability(x,p),rivals:qs.map(q=>F.capability(x,q))}),series=[point()];for(let t=0;t<4;t++){for(const a of M.schedule(x)){if(x.acted.includes(a))continue;let o=h.orders[j++];assert.equal(o.actor,a);assert.equal(o.turn,x.t);const action=L.actions(x,a).find(z=>L.key(z)===o.key);assert(action);L.execute(x,a,action);}T.tick(x,'current');M.validate(x);series.push(point());}assert.equal(j,h.orders.length);assert(Math.abs(B.potential(x,id,ref,'current').value-h.values.at(-1))<1e-10);return series;}
 return {stateHash:hash(s),observationHash:hash(v),rivals:qs,rows:r.rows.map(c=>({index:c.index,paths:qs.length?c.paths.map(trace):[]}))};}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run};
