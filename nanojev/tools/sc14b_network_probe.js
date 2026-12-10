/* SC14B controlled historical comparison: unchanged physical laws and fixed finalist set. */
'use strict';
const path=require('path'),fs=require('fs'),assert=require('node:assert/strict');
const M=require('./sc13a_expanded_game.js'),A=require('./sc14a_industrial_probe.js'),N=require('./sc14b_network_trade.js');
const L=require(path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'));
function run(r){
 const old=A.run(r),s=r.state,id=r.actor,p=s.actors[id].p;
 const hs=[0,1].map(k=>M.hypoth(L.observation(s,id),k,s.acted));
 const deep=r.indices.map(index=>{const paths=hs.map((h,k)=>N.trace(h,id,r.keys[index],r.variant,k,r.capitalIDs)),v=paths.map(x=>x.score);return {index,paths,score:.5*(v[0]+v[1])/2+.5*Math.min(...v)};});
 const plan=N.plan(s,id,r.variant,r.capitalIDs,r.width);
 // Reconstruct the physical states along the identical recorded fixed orders.
 const T=require('./sc08b_transform_game.js');
 const physical=old.physical.map(probe=>{const c=L.copy(s),frames=[];
  const sample=()=>frames.push({turn:c.t,flow:N.flow(c,p,r.variant),metrics:JSON.parse(JSON.stringify(c.metrics))});sample();
  for(let t=0;t<r.ticks;t++){for(const order of probe.orders.filter(x=>x.turn===c.t)){const a=L.actions(c,order.actor).find(a=>L.key(a)===order.selected);assert(a,'SC14B_PHYSICAL_ORDER_DRIFT');L.execute(c,order.actor,a);}T.tick(c,r.variant);M.validate(c);sample();}
  assert.equal(frames.length,probe.frames.length);for(let j=0;j<frames.length;j++)assert.deepEqual(frames[j].metrics,probe.frames[j].metrics,'SC14B_PHYSICAL_DRIFT');
  return {mode:probe.mode,frames};});
 return {old,deep,plan,physical};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(fs.readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run};
