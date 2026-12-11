'use strict';
// One additional deep forecast, using the same observation hypotheses and native laws.
const path=require('path'),assert=require('node:assert/strict'),crypto=require('crypto');
const L=require(path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'));
const S=require(path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/planning.js'));
const M=require('./sc13a_expanded_game.js'),B=require('./sc14b_network_trade.js'),T=require('./sc08b_transform_game.js'),F=require('./sc17f_relative_probe.js');
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const mean=x=>x.reduce((a,b)=>a+b,0)/x.length;
function relative(v,acted,id,h,k,qs){if(!qs.length)return 0;let s=M.hypoth(v,k,acted),ref=L.copy(s),series=[F.metrics(s,v.actor.p,qs,ref).relative],j=0;for(let t=0;t<4;t++){for(const actor of M.schedule(s)){if(s.acted.includes(actor))continue;const o=h.orders[j++];assert.equal(o.actor,actor);const a=L.actions(s,actor).find(a=>L.key(a)===o.key);assert(a);L.execute(s,actor,a);}T.tick(s,'current');M.validate(s);series.push(F.metrics(s,v.actor.p,qs,ref).relative);}assert.equal(j,h.orders.length);assert(Math.abs(B.potential(s,id,ref,'current').value-h.values.at(-1))<1e-10);return .5*(series.at(-1)+mean(series.slice(1)))-series[0];}
function run(r){const s=r.state,id=r.actor,v=L.observation(s,id),keys=L.actions(s,id).map(L.key);M.validate(s);assert.equal(M.schedule(s)[s.acted.length],id);assert.equal(hash(s),r.stateHash);assert.equal(hash(v),r.observationHash);assert.deepEqual(keys,r.keys);
 if(r.op==='isolated'){assert(Array.isArray(r.indices)&&new Set(r.indices).size===r.indices.length);const rows=r.indices.map(i=>{assert(Number.isInteger(i)&&i>=0&&i<keys.length);return {index:i,vectors:[0,1].map(k=>{const h=M.hypoth(v,k,s.acted),a=L.actions(h,id).find(a=>L.key(a)===keys[i]);assert(a);L.execute(h,id,a);T.tick(h,'current');return S.vector(L.observation(h,id));})};});return {stateHash:hash(s),observationHash:hash(v),weights:S.weights(v),rows};}
 assert.equal(keys[r.index],r.key);const paths=[0,1].map(k=>B.trace(M.hypoth(v,k,s.acted),id,r.key,'current',k,r.caps));const scores=paths.map(x=>x.score),reduce=x=>.25*(x[0]+x[1])+.5*Math.min(...x);let rel=null;if(r.relative){const qs=F.rivals(v);rel=reduce(paths.map((h,k)=>relative(v,s.acted,id,h,k,qs)));}return {stateHash:hash(s),observationHash:hash(v),candidate:{index:r.index,paths,score:reduce(scores),nomination:'sc21-extra'},relative:rel};}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={run};
