'use strict';
// SC15G: bounded composition of SC15E energy proposals and domestic resource
// paths. Every candidate is evaluated by ONE existing SC14B joint flow call.
// Overlays are estimates only; never passed to native execute or tick.
const assert=require('node:assert/strict'), {performance}=require('node:perf_hooks');
const S=require('./sc15e_supply_solver.js');
const copy=x=>JSON.parse(JSON.stringify(x));
function solve(state,actor,keys,objective,L,T,flow,budget={}){
 const start=performance.now(),{polity:p,target}=objective;
 const {maxStages=5,maxHops=4,maxEvaluations=256,beamWidth=16,maxPaths=128}=budget;
 assert([maxStages,maxHops,maxEvaluations,beamWidth,maxPaths].every(Number.isInteger)&&maxStages>=1&&maxStages<=6&&maxHops>=1&&maxHops<=5&&maxEvaluations>=1&&maxEvaluations<=1024&&beamWidth>=1&&beamWidth<=64&&maxPaths>=1&&maxPaths<=512,'BUDGET');
 const a=state.actors[actor],n=state.systems[target];assert(a?.p===p&&a.role==='commerce'&&n?.owner===p&&n.blockadedUntil<=state.t,'OBJECTIVE_AUTHORITY');
 const recipe=L.recipes[n.kind],goods=Object.keys(recipe.in).filter(g=>recipe.in[g]>0);assert(goods.length&&Object.keys(recipe.out).length,'PRODUCTIVE_RECIPE_REQUIRED');
 const base=flow(state,p),row=(f,i,g)=>f.network.rows.find(r=>r.id===i&&r.g===g),cover=r=>r.d>0?Math.max(0,Math.min(1,(r.q+r.incoming-r.outgoing-r.fees)/r.d)):1;
 const score=f=>{const dependencies=goods.map(g=>{const r=row(f,target,g);assert(r&&r.d>0,'DEPENDENCY_DEMAND');return {good:g,demand:r.d,coverage:cover(r),stock:r.stock};});const damage=[];for(const r of base.network.rows){if(r.id===target||r.d<=0)continue;const after=row(f,r.id,r.g);if(cover(after)+1e-12<cover(r))damage.push({id:r.id,good:r.g,before:cover(r),after:cover(after)});}return {dependencies,min:Math.min(...dependencies.map(x=>x.coverage)),mean:dependencies.reduce((v,x)=>v+x.coverage,0)/dependencies.length,otherCoverageLoss:damage};};
 const initial=score(base),legal=new Set(keys.filter(k=>/^route:\d+:\d+:[a-z]+:$/.test(k))),own=new Set(state.systems.filter(x=>x.owner===p&&x.blockadedUntil<=state.t).map(x=>x.id));
 const key=(i,j,g)=>`route:${i}:${j}:${g}:`,existing=new Set(state.routes.filter(r=>state.actors[r.actor]?.p===p).map(r=>key(r.i,r.j,r.g)));
 const room=Math.max(0,Math.min(maxStages,12-state.routes.filter(r=>r.actor===actor).length,Math.floor(a.credits/2)));
 const result={scope:'bounded joint nominal greedy flow; no physical or strategic proof; no new deficits admitted in other domestic rows',objective,recipe,initial,routeBudget:room,evaluations:0,energySeedEvaluations:0,paths:0,truncated:false,selected:null,fallbackProposals:[]};
 const finish=(status)=>({...result,status,seconds:(performance.now()-start)/1000});
 if(initial.min>=1)return finish('ALREADY_NOMINALLY_SATISFIED');if(!room||!legal.size)return finish('NO_LEGAL_ROUTE_BUDGET');
 // Retain the qualified SC15E energy solver as a proposal source, not a
 // separate acceptance authority. Charge its nominal evaluations to budget.
 const templates=[],templateSeen=new Set();function add(ks){if(!ks.length||ks.length>room||!ks.every(k=>legal.has(k)))return;if(templates.length>=maxPaths){result.truncated=true;return;}const id=ks.join('|');if(!templateSeen.has(id)){templateSeen.add(id);templates.push(ks);}}
 if(goods.includes('energy')&&initial.dependencies.find(x=>x.good==='energy').coverage<1){const x=S.solve(state,actor,keys,{polity:p,target,good:'energy',minimum_coverage:1},flow,{maxStages:room,maxHops,maxEvaluations:Math.max(1,Math.floor(maxEvaluations/4))});result.energySeedEvaluations=x.evaluations;for(const c of x.candidates.sort((a,b)=>b.coverage-a.coverage||a.keys.length-b.keys.length).slice(0,beamWidth))add(c.keys);}
 // Generalize path proposals to every recipe input. Also propose energy to
 // upstream producers/relays; joint flow pays their actual shared nominal fees.
 const energyTargets=new Set([target]);
 function paths(g,dest){const edges=new Map([...own].map(i=>[i,[]]));for(const l of state.links)for(const [i,j] of [[l.a,l.b],[l.b,l.a]])if(l.capacity>0&&own.has(i)&&own.has(j)&&(existing.has(key(i,j,g))||legal.has(key(i,j,g))))edges.get(i).push(j);
  function visit(path){if(templates.length>=maxPaths){result.truncated=true;return;}const i=path.at(-1);if(i===dest){add(path.slice(1).map((j,k)=>key(path[k],j,g)).filter(k=>!existing.has(k)));if(g!=='energy')for(const id of path.slice(0,-1))energyTargets.add(id);return;}if(path.length>maxHops)return;for(const j of edges.get(i)||[])if(!path.includes(j))visit([...path,j]);}
  for(const r of base.network.rows)if(r.g===g&&r.q>r.d&&own.has(r.id))visit([r.id]);
 }
 for(const g of goods.filter(g=>g!=='energy'))paths(g,target);for(const i of energyTargets)paths('energy',i);
 result.paths=templates.length;templates.sort((a,b)=>a.length-b.length||a.join('|').localeCompare(b.join('|')));
 // Reserve a small, structurally relevant shortlist for the native physical
 // diagnostic when the nominal model cannot establish any improvement.
 const unmet=initial.dependencies.filter(x=>x.coverage<1).sort((a,b)=>a.coverage-b.coverage||a.good.localeCompare(b.good));
 for(const dep of unmet){for(const ks of templates.filter(ks=>ks.some(k=>{const [,i,j,g]=k.split(':');return g===dep.good&&(+j===target||existing.has(key(+j,target,g)));})).slice(0,2))if(!result.fallbackProposals.some(x=>x.join('|')===ks.join('|')))result.fallbackProposals.push(ks);}
 result.fallbackProposals=result.fallbackProposals.slice(0,2);
 const better=(a,b)=>a.min>b.min+1e-12||(Math.abs(a.min-b.min)<=1e-12&&a.mean>b.mean+1e-12);
 const compare=(a,b)=>b.min-a.min||b.mean-a.mean||a.keys.length-b.keys.length||a.keys.join('|').localeCompare(b.keys.join('|'));
 const seen=new Set(['']),layers=Array.from({length:room+1},()=>[]);layers[0].push({...initial,keys:[]});let best=null,full=null;
 outer:for(let depth=0;depth<room;depth++){
  const layer=layers[depth].sort(compare);if(layer.length>beamWidth)result.truncated=true;
  for(const prev of layer.slice(0,beamWidth))for(const template of templates){const ks=[...new Set([...prev.keys,...template])];if(ks.length<=depth||ks.length>room)continue;const id=ks.join('|');if(seen.has(id))continue;if(result.evaluations+result.energySeedEvaluations>=maxEvaluations){result.truncated=true;break outer;}seen.add(id);const clone=copy(state);for(const k of ks){const [,i,j,g]=k.split(':');clone.routes.push({actor,i:+i,j:+j,g});}const v={...score(flow(clone,p)),keys:ks};result.evaluations++;layers[ks.length].push(v);
   // A candidate may sacrifice some target coverage to enable a later union,
   // but no final selection may cause a new deficit elsewhere in the polity.
   if(!v.otherCoverageLoss.length&&better(v,initial)){if(!best||compare(v,best)<0)best=v;if(v.min>=1&&(!full||v.keys.length<full.keys.length||(v.keys.length===full.keys.length&&compare(v,full)<0)))full=v;}
  }
 }
 result.selected=full||best;return finish(full?'JOINT_NOMINAL_WITNESS':best?'PARTIAL_JOINT_IMPROVEMENT':result.truncated?'NO_WITNESS_WITHIN_SEARCH_BUDGET':'NO_IMPROVEMENT_IN_BOUNDS');
}
// Native preview is a bounded diagnostic of the nominal proxy, not a strategic
// forecast. All orders pass the same game authority, one commerce slot per tick.
function nativePreview(state,actor,o,proposals,B,F,L,T,{ticks=6}={}){
 assert(Number.isInteger(ticks)&&ticks>=3&&ticks<=8&&proposals.length<=2,'PREVIEW_BUDGET');
 const initial=copy(state),target=o.target,p=o.polity;
 function rollout(keys){let s=copy(initial),cursor=0,actions=0,frames=[],refusal=null;
  for(let turn=0;turn<ticks;turn++){
   while(s.acted.length<s.actors.length){const who=(s.t+s.acted.length)%s.actors.length;const legal=B.run({op:'legal',variant:'current',state:s,actor:who});let k=legal.keys[0];assert.equal(legal.orders[0].k,'wait');if(who===actor&&cursor<keys.length&&!refusal){if(legal.keys.includes(keys[cursor]))k=keys[cursor++];else refusal=keys[cursor];}
    const r=B.run({op:'apply',variant:'current',state:s,actor:who,key:k,keys:legal.keys,scores:legal.keys.map(x=>Number(x===k)),stateHash:legal.stateHash});assert(r.receipt.invariants===true&&r.receipt.key===k);s=r.state;actions++;}
   const before=copy(s),v=B.run({op:'tick',variant:'current',state:s});assert(v.summary.invariants===true);s=v.state;
   const ev=F.tickEvidence(before,s,target,L,T),outs=Object.keys(ev.before.outputs).filter(g=>ev.before.outputs[g]>0);const clean=!before.routes.some(r=>r.j===target&&outs.includes(r.g));const output=clean?Object.fromEntries(outs.map(g=>[g,ev.stockDelta[g]])):null;
   const deficits={};for(const n of s.systems.filter(n=>n.owner===p&&n.id!==target))for(const g of L.goods){const d=T.demand(n,g);if(d>0)deficits[n.id+':'+g]=Math.max(0,d-n.stock[g]);}
   frames.push({turn:s.t,output,expected:Object.fromEntries(outs.map(g=>[g,ev.before.outputs[g]])),targetStock:copy(s.systems[target].stock),otherStockDeficits:deficits,metrics:copy(s.metrics)});
  }
  return {keys,installed:cursor,refusal,actions,frames,metrics:s.metrics};
 }
 const control=rollout([]),results=[];for(const keys of proposals){const x=rollout(keys);let outputGain=0,regressions=[];for(let j=0;j<ticks;j++){const a=x.frames[j],b=control.frames[j];if(a.output&&b.output)for(const g of Object.keys(a.output))outputGain+=a.output[g]-(b.output[g]||0);for(const [k,v] of Object.entries(a.otherStockDeficits))if(v>(b.otherStockDeficits[k]||0))regressions.push({turn:a.turn,row:k,execution:v,control:b.otherStockDeficits[k]||0});}
  const metricsDelta=Object.fromEntries(['shortages','production','populationLost','attrition','invalid'].map(k=>[k,x.metrics[k]-control.metrics[k]]));results.push({...x,outputGain,regressions,metricsDelta,admitted:false,scope:'diagnostic preview only; no authorization or physical completion proof'});}
 return {scope:'native passive preview of otherwise rejected nominal paths; never authorizes execution',ticks,control,results,legalCalls:control.actions+results.reduce((n,x)=>n+x.actions,0),applyCalls:control.actions+results.reduce((n,x)=>n+x.actions,0),tickCalls:ticks*(1+results.length)};
}
function run(r){const path=require('node:path'),L=require(path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js')),T=require('./sc08b_transform_game.js'),N=require('./sc14b_network_trade.js'),B=require('./sc15b_bundle_bridge.js'),F=require('./sc15f_dependency_probe.js');
 if(r.op==='wait-block')return F.waitBlock(B,r.state,r.count);
 if(r.op==='tick'){const before=copy(r.state),v=B.run({op:'tick',variant:'current',state:r.state});return {...v,evidence:F.tickEvidence(before,v.state,r.objective.target,L,T),flow:N.flow(v.state,r.objective.polity,'current')};}
 assert.equal(r.op,'review');const v=B.run({op:'legal',variant:'current',state:r.state,actor:r.actor});const review=solve(r.state,r.actor,v.keys,r.objective,L,T,(s,p)=>N.flow(s,p,'current'),r.budget);if(r.preview&&!review.selected&&review.fallbackProposals.length)review.nativePreview=nativePreview(r.state,r.actor,r.objective,review.fallbackProposals,B,F,L,T);return {legal:v,review};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('node:fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={solve,run,nativePreview};
