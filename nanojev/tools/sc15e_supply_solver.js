'use strict';
// Bounded search over unions of simple domestic producer-to-target paths.
// Reuses SC14B flow; hypothetical route overlays are NEVER executable game states.
const {performance}=require('node:perf_hooks');
function solve(state,actor,keys,objective,flow,{maxStages=5,maxHops=4,maxEvaluations=256}={}){
 const start=performance.now(); const {polity:p,target,good='energy',minimum_coverage:minimum=1}=objective;
 if(good!=='energy'||minimum!==1||!Number.isInteger(target)||!Number.isInteger(maxStages)||maxStages<1||maxStages>6||!Number.isInteger(maxHops)||maxHops<1||maxHops>5||!Number.isInteger(maxEvaluations)||maxEvaluations<1||maxEvaluations>1024)throw Error('OBJECTIVE_OR_BUDGET');
 if(state.actors[actor]?.p!==p||state.actors[actor]?.role!=='commerce')throw Error('COMMERCE_AUTHORITY');
 const ns=new Set(state.systems.filter(n=>n.owner===p&&n.blockadedUntil<=state.t).map(n=>n.id));
 if(!ns.has(target))throw Error('TARGET_OWNERSHIP_OR_BLOCKADE');
 const base=flow(state,p),rows=base.network.rows.filter(r=>r.g===good),r=rows.find(r=>r.id===target);
 if(!r||r.d<=0)throw Error('POSITIVE_DEMAND_REQUIRED');
 const row=f=>f.network.rows.find(x=>x.id===target&&x.g===good);
 const coverage=f=>{const x=row(f);return Math.min(1,Math.max(0,x.q+x.incoming-x.outgoing-x.fees)/x.d);};
 const result={scope:'bounded nominal installed-route greedy witness; not physical or strategic proof',objective,budget:{maxStages,maxHops,maxEvaluations},initialCoverage:coverage(base),evaluations:0,paths:0,consideredNetworks:0,candidates:[]};
 const finish=(status,selected=null)=>({...result,status,selected,seconds:(performance.now()-start)/1000});
 if(result.initialCoverage>=minimum)return finish('ALREADY_NOMINALLY_SATISFIED');
 const key=(i,j)=>`route:${i}:${j}:${good}:`;
 const existing=new Set(state.routes.filter(x=>state.actors[x.actor]?.p===p&&x.g===good).map(x=>key(x.i,x.j)));
 const legal=new Set(keys.filter(k=>/^route:\d+:\d+:energy:$/.test(k)));
 const edges=new Map([...ns].map(i=>[i,[]]));
 for(const l of state.links)for(const [i,j] of [[l.a,l.b],[l.b,l.a]])if(l.capacity>0&&ns.has(i)&&ns.has(j)&&(existing.has(key(i,j))||legal.has(key(i,j))))edges.get(i).push(j);
 const paths=[];let pathLimit=false;const pathBudget=1024;
 function visit(path){if(paths.length>=pathBudget){pathLimit=true;return;}const i=path.at(-1);if(i===target){const missing=path.slice(1).map((j,n)=>key(path[n],j)).filter(k=>!existing.has(k));paths.push({path,missing});return;}if(path.length>maxHops)return;for(const j of edges.get(i))if(!path.includes(j))visit([...path,j]);}
 for(const x of rows)if(x.q>x.d&&ns.has(x.id))visit([x.id]);
 result.paths=paths.length; result.pathLimit=pathLimit;
 // Build unions in ascending number of missing orders. Keep deterministic
 // insertion order upstream-first within each source path; deduplicate the
 // actual order sequence, because installed-route iteration order can matter.
 const queue=[[]],seen=new Set(['']),candidates=[];let truncated=false;
 for(let depth=1;depth<=maxStages;depth++){
  for(const prev of queue.slice())for(const path of paths){const u=[...new Set([...prev,...path.missing])];if(u.length!==depth||u.length===prev.length)continue;const id=u.join('|');if(seen.has(id))continue;if(result.evaluations>=maxEvaluations){truncated=true;break;}seen.add(id);queue.push(u);result.consideredNetworks++;result.evaluations++;
   const clone=JSON.parse(JSON.stringify(state));for(const k of u){const [,i,j,g]=k.split(':');clone.routes.push({actor,i:Number(i),j:Number(j),g});}
   const f=flow(clone,p),c=coverage(f),e={keys:u,coverage:c,target:row(f)};result.candidates.push(e);if(c>=minimum)candidates.push(e);
  }
  if(candidates.length){candidates.sort((a,b)=>a.keys.join('|').localeCompare(b.keys.join('|')));return finish('NOMINAL_WITNESS',candidates[0]);}
  if(truncated)break;
 }
 return finish(truncated||pathLimit?'SEARCH_BUDGET_EXHAUSTED':'NO_WITNESS_IN_BOUNDS');
}
function run(r){const M=require('./sc13a_expanded_game.js'),N=require('./sc14b_network_trade.js');const v=M.run({op:'legal',state:r.state,actor:r.actor,variant:'current'});if(JSON.stringify(v.keys)!==JSON.stringify(r.keys)||v.stateHash!==r.stateHash)throw Error('LEGAL_ROOT_DRIFT');return {...solve(r.state,r.actor,v.keys,r.objective,(s,p)=>N.flow(s,p,'current'),r.budget),stateHash:v.stateHash};}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={solve,run};
