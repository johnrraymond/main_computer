'use strict';
// Forward adapter: no changes to historical hash-bound planner or native law.
const assert=require('node:assert/strict'),crypto=require('node:crypto'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createRequire}=require('node:module'),{performance}=require('node:perf_hooks');
const G=require('./sc15g_dependency_solver.js'),F=require('./sc15f_dependency_probe.js');
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const copy=x=>JSON.parse(JSON.stringify(x));
const BUDGET=Object.freeze({maxStages:3,maxHops:4,maxEvaluations:256,beamWidth:16,maxPaths:128});
const isRoute=k=>/^route:\d+:\d+:[a-z]+:$/.test(k);
const isCancel=k=>/^cancel-route:\d+:\d+:[a-z]+:$/.test(k);
// Stock is only an informational field of the nominal solver, not a ranking
// input. Preserve route order, node order, legal order order and exact budget.
function signature(s,actor,keys,o,budget=BUDGET){return hash({actor,o,budget,systems:s.systems.map(n=>n.owner===o.polity?[n.id,n.owner,n.kind,n.capacity,n.damage,n.fleet,!!n.project,n.blockadedUntil>s.t]:[n.id,n.owner]),links:s.links,routes:s.routes,actorPolities:s.actors.map(a=>a.p),room:Math.min(budget.maxStages,Math.floor(s.actors[actor].credits/2)),keys:keys.filter(isRoute)});}
function refresh(r,s){const x=copy(r);for(const a of [x.initial,x.selected])if(a)for(const d of a.dependencies)d.stock=s.systems[x.objective.target].stock[d.good];return x;}
function work(r){return r.evaluations+r.energySeedEvaluations;}
function nominal(s,actor,keys,o,prior,L,T,flow,budget=BUDGET){const sig=signature(s,actor,keys,o,budget),start=performance.now();let r,hit=false;if(prior?.signature===sig){r=refresh(prior.result,s);hit=true;}else{r=G.solve(s,actor,keys,o,L,T,flow,budget);delete r.seconds;}return {result:r,cache:{signature:sig,result:r},hit,evaluations:hit?0:work(r),avoided:hit?work(r):0,seconds:(performance.now()-start)/1000};}
// A preview is evidence for nomination, NEVER authority to apply an order.
function nominatePreview(preview){return preview.results.filter(x=>!x.refusal&&x.installed===x.keys.length&&x.outputGain>0&&x.metricsDelta.invalid===0).map(x=>({keys:x.keys,source:'native-preview',outputGain:x.outputGain,regressions:x.regressions,metricsDelta:x.metricsDelta})).sort((a,b)=>b.outputGain-a.outputGain||a.keys.length-b.keys.length||a.keys.join('|').localeCompare(b.keys.join('|')));}
function productive(n,L,T){return Math.max(0,n.capacity-Math.floor(n.damage/2))>0&&Object.keys(L.recipes[n.kind].in).filter(g=>L.recipes[n.kind].in[g]>0).length>0&&Object.keys(L.recipes[n.kind].out).length>0&&Object.keys(L.recipes[n.kind].in).filter(g=>L.recipes[n.kind].in[g]>0).every(g=>T.demand(n,g)>0);}
function targets(s,actor,L,T,flow){const p=s.actors[actor].p;return flow(s,p).network.rows.filter(r=>r.d>0&&r.balance<0&&s.systems[r.id].blockadedUntil<=s.t&&productive(s.systems[r.id],L,T)&&(L.recipes[s.systems[r.id].kind].in[r.g]||0)>0&&Object.keys(L.recipes[s.systems[r.id].kind].out).length>0).map(r=>({polity:p,target:r.id,coverage:Math.max(0,(r.q+r.incoming-r.outgoing-r.fees)/r.d)})).sort((a,b)=>a.coverage-b.coverage||a.target-b.target);}
// Observable material-change guard. A change does not authorize an action;
// it triggers the same strategic pipeline. Includes reserves in demand bands,
// public ownership/diplomacy, own project/capacity/fleet, and domestic routes.
function guard(s,actor,L,T){const v=L.observation(s,actor),p=s.actors[actor].p;return hash({systems:v.systems.map(n=>[n.id,n.owner,n.kind,n.capacity,n.fleet,n.damage,n.population,!!n.project,n.blockaded,n.owner===p?L.goods.map(g=>{const d=T.demand(s.systems[n.id],g);return d>0?Math.min(2,Math.floor(n.stock[g]/d)):Number(n.stock[g]>0);}):null]),links:v.links,routes:v.routes,pacts:v.pacts,offers:v.offers,tradeOffers:v.tradeOffers,orders:v.orders,transportUsed:v.transportUsed});}
// Discover one objective per opportunity. Carry cache with the checkpoint;
// no preview result is cached. A cooldown limits expensive previews, not search.
function review(s,actor,keys,o,prior,deps){const {L,T,flow,B,hypotheses}=deps;const n=nominal(s,actor,keys,o,prior?.cache,L,T,flow);const r=n.result;let candidates=[],preview=null,lastPreview=prior?.lastPreview??null;
 if(r.selected?.keys.length)candidates.push({keys:r.selected.keys,source:'nominal',nominal:r.selected});
 if(!candidates.length&&r.fallbackProposals.length&&(lastPreview===null||s.t-lastPreview>=2)){
  // Preview observation hypotheses, not privileged real opponent state.
  // Nomination requires legal execution and output gain in at least one;
  // the other hypothesis's adverse consequences remain evidence.
  const start=performance.now(),arms=hypotheses(s,actor).map(h=>G.nativePreview(h,actor,o,r.fallbackProposals,B,F,L,T,{ticks:6}));
  const proposals=new Map();for(const arm of arms)for(const x of nominatePreview(arm))proposals.set(x.keys.join('|'),x.keys);
  candidates=[...proposals.values()].map(ks=>({keys:ks,source:'native-preview',hypotheses:arms.map(a=>{const x=a.results.find(r=>r.keys.join('|')===ks.join('|'));return {outputGain:x.outputGain,installed:x.installed,refusal:x.refusal,regressions:x.regressions,metricsDelta:x.metricsDelta};})})).filter(x=>x.hypotheses.every(h=>!h.refusal&&h.installed===x.keys.length&&h.metricsDelta.invalid===0)).sort((a,b)=>Math.min(...b.hypotheses.map(x=>x.outputGain))-Math.min(...a.hypotheses.map(x=>x.outputGain))||a.keys.join('|').localeCompare(b.keys.join('|')));
  preview={seconds:(performance.now()-start)/1000,legalCalls:arms.reduce((a,b)=>a+b.legalCalls,0),applyCalls:arms.reduce((a,b)=>a+b.applyCalls,0),tickCalls:arms.reduce((a,b)=>a+b.tickCalls,0),nominations:copy(candidates)};lastPreview=s.t;
 }
 return {objective:o,nominal:r,cache:{cache:n.cache,lastPreview},candidates,work:{cacheHit:n.hit,evaluations:n.evaluations,avoided:n.avoided,nominalSeconds:n.seconds,preview},scope:'nomination only; bounded observation-based passive previews; no authorization'};
}
// Same SC14B trace, extended reserved commerce slots (max four ticks). Pin
// original bytes; replacing only the root/successor selector preserves policy,
// tick, potential, dominance panels and both response hypotheses.
function instrument(source){const sig='function trace(h,id,key,variant,k,ids){',root='if(t===0&&actor===id)a=legal.find(x=>L.key(x)===key);';assert.equal(source.split(sig).length,2);assert.equal(source.split(root).length,2);const tail='else L.execute(s,actor,a);sample();orders.push({turn:s.t,actor,key:L.key(a),policy});';assert.equal(source.split(tail).length,2);return source.replace(sig,'function trace(h,id,key,variant,k,ids,sequence=null,receipt=[]){').replace(root,`if(t===0&&actor===id){a=legal.find(x=>L.key(x)===key);if(sequence!==null)receipt.push({turn:s.t,wanted:key,legal:!!a,creditBefore:s.actors[id].credits});}\n   else if(actor===id&&sequence!==null&&t<sequence.length){const wanted=sequence[t];a=legal.find(x=>L.key(x)===wanted);receipt.push({turn:s.t,wanted,legal:!!a,creditBefore:s.actors[id].credits});if(!a)a=legal.find(x=>x.k==='wait');policy='authorized-objective-projection';}`).replace(tail,`else L.execute(s,actor,a);if(sequence!==null&&actor===id&&t<sequence.length)receipt[receipt.length-1].creditAfter=s.actors[id].credits;sample();orders.push({turn:s.t,actor,key:L.key(a),policy});`);}
function authority(){const file=path.join(__dirname,'sc14b_network_trade.js'),bytes=fs.readFileSync(file);assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),'a044380e7024fd9f762efe590cf8a0cc7e1c8f2e1b92d47ead47eab07262ce0b','SC14B_SOURCE_DRIFT');const m={exports:{}};vm.compileFunction(instrument(bytes.toString('utf8'))+'\nmodule.exports.h={L,M,T,hash};',['require','module','exports','__dirname','__filename'],{filename:file})(createRequire(file),m,m.exports,__dirname,file);return m.exports;}
function forecast(N,hs,actor,keys,ids,sequences){const {L}=N.h;return sequences.map(c=>{assert(c.keys.length>=1&&c.keys.length<=4&&keys.includes(c.keys[0]));const paths=[],receipts=[];for(const [k,h] of hs.entries()){assert(L.actions(h,actor).some(a=>L.key(a)===c.keys[0]),'ROOT_ILLEGAL');const r=[];paths.push(N.trace(h,actor,c.keys[0],'current',k,ids,c.keys,r));receipts.push(r);}const v=paths.map(x=>x.score);return {...c,paths,receipts,valid:receipts.every(x=>x.length===c.keys.length&&x.every(r=>r.legal)),score:.5*(v[0]+v[1])/2+.5*Math.min(...v)};});}
// New one-order undertakings have exactly the original atomic forecast
// semantics; no retained commitment is needed. Active lifecycle controls
// remain distinct because they modify authorization/memory even if root keys match.
function extendFrontier(N,hs,actor,keys,ids,plan,proposals,maxCandidates){
 assert(Number.isInteger(maxCandidates)&&maxCandidates>=1&&maxCandidates<=3,'OBJECTIVE_BUDGET');
 const baseIndices=plan.deep.map(x=>x.index),base=new Set(baseIndices),seen=new Set(),selected=[],reused=[],deferred=[];
 for(const c of proposals){
  const atomic=c.name==='undertake'&&c.keys.length===1,identity=atomic?'atomic:'+c.keys[0]:c.name+':'+JSON.stringify(c.keys);
  if(seen.has(identity))continue;seen.add(identity);
  if(atomic&&base.has(keys.indexOf(c.keys[0]))){reused.push({...c,atomicIndex:keys.indexOf(c.keys[0])});continue;}
  if(selected.length>=maxCandidates){deferred.push(c);continue;}
  selected.push(atomic?{...c,atomicIndex:keys.indexOf(c.keys[0])}:c);
 }
 const forecasts=forecast(N,hs,actor,keys,ids,selected);
 return {forecasts,branches:forecasts.length*2,baseIndices,reusedAtomic:reused,additionalBudget:maxCandidates,deferredByBudget:deferred,proposalCount:proposals.length};
}
function run(r){const N=authority(),{L,M,T,hash:stateHash}=N.h,B=require('./sc15b_bundle_bridge.js'),s=r.state,actor=r.actor;M.validate(s);
 if(r.op==='apply'){const x=B.run({op:'apply',variant:'current',state:s,actor:r.actor,key:r.key,keys:r.keys,scores:r.scores,stateHash:r.stateHash});return {...x,guardAfter:s.actors[r.actor].role==='commerce'?guard(x.state,r.actor,L,T):null};}
 if(r.op==='replay-actions'){let x=s;const steps=[];for(const d of r.decisions){const v=B.run({op:'legal',variant:'current',state:x,actor:d.actor});assert.deepEqual(v.keys,d.legalKeys);const guardBefore=x.actors[d.actor].role==='commerce'?guard(x,d.actor,L,T):null;const z=B.run({op:'apply',variant:'current',state:x,actor:d.actor,key:d.selected,keys:v.keys,scores:d.scores,stateHash:v.stateHash});assert.deepEqual(z.receipt,d.receipt);assert.equal(z.afterHash,z.receipt.after,'POST_STATE_HASH');x=z.state;steps.push({state:copy(x),guardBefore,guardAfter:x.actors[d.actor].role==='commerce'?guard(x,d.actor,L,T):null});}return {steps};}
 if(r.op==='guard')return {guard:guard(s,actor,L,T)};
 if(r.op==='tick-evidence'){const before=copy(s),x=B.run({op:'tick',variant:'current',state:s});return {...x,evidence:(r.objectives||[]).map(o=>({objective:o,evidence:F.tickEvidence(before,x.state,o.target,L,T),flow:N.flow(x.state,o.polity,'current')}))};}
 if(r.op==='wait-block')return F.waitBlock(B,s,r.count);
 assert.equal(r.op,'review');assert.equal(M.schedule(s)[s.acted.length],actor);const v=B.run({op:'legal',variant:'current',state:s,actor});assert.deepEqual(v.keys,r.keys);assert.equal(v.stateHash,r.stateHash);assert.equal(s.actors[actor].role,'commerce');const p=s.actors[actor].p,flow=(x,p)=>N.flow(x,p,'current'),hypotheses=(x,i)=>[0,1].map(k=>M.hypoth(L.observation(x,i),k,x.acted));const hs=hypotheses(s,actor),g=guard(s,actor,L,T);
 const old=r.active,options=targets(s,actor,L,T,flow),node=old?s.systems[old.objective.target]:null;const oldValid=node&&node.owner===p&&node.blockadedUntil<=s.t&&productive(node,L,T);let o=oldValid?old.objective:options.length?{polity:p,target:options[0].target}:null;if(r.diagnosticObjective){assert(!old&&r.diagnosticObjective.polity===p&&s.systems[r.diagnosticObjective.target]?.owner===p&&productive(s.systems[r.diagnosticObjective.target],L,T)&&s.systems[r.diagnosticObjective.target].blockadedUntil<=s.t,'DIAGNOSTIC_OBJECTIVE_SCOPE');o=r.diagnosticObjective;}let q=null,proposals=[],discovered=[];
 if(oldValid&&old.pending.length&&old.pending.every(k=>v.keys.includes(k)&&k.split(':').slice(1,3).every(i=>s.systems[+i].owner===p))){if(old.status==='active'&&old.guard===g&&s.actors[actor].credits>=2*old.pending.filter(isRoute).length)return {guard:g,deterministic:true,objective:o,key:old.pending[0],review:null,forecasts:[]};proposals.push({name:'continue',keys:old.pending,source:'authorized-reconsideration'});}
 // New candidate or redirect. Cache only exact nominal inputs. If a continuation
 // is pending, prioritize its review over additional discoveries.
 if(o&&(!proposals.length||r.allowRedirect)){q=review(s,actor,v.keys,o,r.cache?.[String(o.target)],{L,T,flow,B,hypotheses});for(const c of q.candidates){if(c.keys.length>3||!c.keys.every(k=>v.keys.includes(k))||[...proposals,...discovered].some(x=>x.keys.join('|')===c.keys.join('|')))continue;discovered.push({...c,name:oldValid?'redirect':'undertake'});}}
 // Bound extra forecasts. Preserve at least one ordinary non-wait finalist.
 // An explicit abandonment reserves future commerce waits; ordinary wait
 // remains a distinct atomic alternative with the original responsive policy.
 if(oldValid&&proposals[0]?.name==='continue'&&proposals[0].keys.length<=3&&proposals.length<r.maxCandidates)proposals.push({name:'defer',keys:[v.keys[0],...proposals[0].keys],source:'delay-one-slot'});
 if(oldValid&&proposals.length<r.maxCandidates){const installed=old.installed||[];const cancel=installed.map(k=>k.replace(/^route:/,'cancel-route:')).find(k=>isCancel(k)&&v.keys.includes(k)&&k.split(':').slice(1,3).every(i=>s.systems[+i].owner===p));if(cancel)proposals.push({name:'reverse',keys:[cancel],source:'explicit-cancellation'});}
 if(oldValid&&proposals.length<r.maxCandidates)proposals.push({name:'abandon',keys:Array(4).fill(v.keys[0]),source:'stop-without-cancellation'});
 assert(Number.isInteger(r.width)&&r.width>=2&&r.width<=12,'ATOMIC_WIDTH');
 const atomicPlan=N.plan(s,actor,'current',r.capitalIDs,r.width);
 assert.deepEqual(atomicPlan.keys,v.keys);assert.equal(atomicPlan.stateHash,v.stateHash);
 const frontier=extendFrontier(N,hs,actor,v.keys,r.capitalIDs,atomicPlan,[...proposals,...discovered],r.maxCandidates);
 return {guard:g,deterministic:false,objective:o,review:q,atomicPlan,...frontier,stateHash:stateHash(s)};
}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(fs.readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={signature,refresh,nominal,nominatePreview,targets,guard,review,instrument,forecast,extendFrontier,run,BUDGET};
