/* SC08 Set1: capability extension of SC07AB. No generated JS is executed. */
'use strict';
const L=require('../lab'), P=require('../policy');
const crypto=require('crypto');
const D=require('../../../decision'), S=require('../planning');
const goods=L.goods, kinds=L.kinds, roles=L.roles;
const outputs=[...goods,'fleet','technology','capacity','loyalty','legitimacy'];
const guards=['always','pact','frontier','damaged','shortage'];
const objectives=['territory','fleet','capacity','credits','population','legitimacy','technology','inventory'];
const assert=(x,m)=>{if(!x)throw Error(m);};
const exact=(o,keys)=>o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).sort().join('|')===keys.slice().sort().join('|');
const bounded=(x,a,b)=>Number.isInteger(x)&&x>=a&&x<=b;
const sum=a=>a.reduce((x,y)=>x+y,0);
const sha=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
function validate(r){
 assert(exact(r,['description','objective','rules']),'REALIZATION_FIELDS');
 assert(typeof r.description==='string'&&r.description.trim()&&r.description.length<=3000,'DESCRIPTION');
 assert(objectives.includes(r.objective),'OBJECTIVE');
 assert(Array.isArray(r.rules)&&r.rules.length>=1&&r.rules.length<=2,'RULE_COUNT');
 for(const x of r.rules){
  assert(exact(x,['name','role','kind','guard','cost','amount','output','yield','share','words']),'RULE_FIELDS '+JSON.stringify(x));
  assert(typeof x.name==='string'&&x.name.length>0&&x.name.length<=80,'NAME');
  assert(roles.includes(x.role)&&[...kinds,'any'].includes(x.kind)&&guards.includes(x.guard),'RULE_SELECTOR');
  assert(goods.includes(x.cost)&&outputs.includes(x.output)&&x.cost!==x.output,'CONVERSION_TYPE');
  assert(bounded(x.amount,1,8)&&bounded(x.yield,1,4),'CONVERSION_RANGE');
  assert(typeof x.share==='boolean','SHARE');
  assert(Array.isArray(x.words)&&x.words.length>0&&x.words.length<=8&&new Set(x.words).size===x.words.length&&x.words.every(i=>bounded(i,1,88)),'WORD_CLAIMS');
 }
 return r;
}
function start(seed,assigned={}){let s=L.start(seed);let slots={};for(const [p,r] of Object.entries(assigned)){assert(bounded(+p,0,5),'POLITY');slots[p]=validate(L.copy(r));}return {s,slots,uses:[],decisions:[],coupling:[],probes:[]};}
function publicRules(w,p){let out=[];for(const [owner,r] of Object.entries(w.slots)){let q=+owner;for(let i=0;i<r.rules.length;i++){let rule=r.rules[i];if(!rule)continue;if(q===p||(rule.share&&L.pact(w.s,p,q)))out.push({owner:q,index:i,borrowed:q!==p,rule:L.copy(rule)});}}return out;}
function observe(w,id){let v=L.observation(w.s,id);return {...v,affix:{objective:w.slots[v.actor.p]?.objective??null,capabilities:publicRules(w,v.actor.p),description:w.slots[v.actor.p]?.description??null}};}
function allowed(v,n,r){if(n.owner!==v.actor.p||!n.stock||r.role!==v.actor.role||!(r.kind==='any'||n.kind===r.kind)||n.stock[r.cost]<r.amount)return false;
 if(r.guard==='pact'&&!Object.entries(v.pacts).some(([k,t])=>t>v.t&&k.split(':').map(Number).includes(v.actor.p)))return false;
 if(r.guard==='frontier'&&!v.links.some(l=>(l.a===n.id&&v.systems[l.b].owner!==n.owner)||(l.b===n.id&&v.systems[l.a].owner!==n.owner)))return false;
 if(r.guard==='damaged'&&!n.damage)return false;
 if(r.guard==='shortage'&&n.stock.energy>=8&&n.stock.food>=8)return false;
 if(r.output==='fleet'&&n.fleet+r.yield>14)return false;
 if(r.output==='capacity'&&(n.project||n.capacity+r.yield>3))return false;
 if(r.output==='technology'&&v.polity.technology+r.yield>3)return false;
 if(r.output==='loyalty'&&v.actor.loyalty+r.yield>100)return false;
 if(r.output==='legitimacy'&&v.polity.legitimacy+r.yield>100)return false;
 return true;}
function legal(w,id){let a=L.actions(w.s,id);if(!a.length)return [];let v=observe(w,id);for(const c of v.affix.capabilities)for(const n of v.systems)if(allowed(v,n,c.rule))a.push({k:'affix',i:n.id,owner:c.owner,index:c.index});return a;}
function key(a){return a.k==='affix'?`affix:${a.i}:${a.owner}:${a.index}`:L.key(a);}
function execute(w,id,a){let found=legal(w,id).find(z=>key(z)===key(a));assert(found,'ILLEGAL_ORDER '+JSON.stringify({turn:w.s.t,id,a}));a=found;
 if(a.k!=='affix'){L.execute(w.s,id,a);return;}
 let s=w.s,n=s.systems[a.i],actor=s.actors[id],q=s.polities[actor.p],r=w.slots[a.owner].rules[a.index];let before={stock:L.copy(n.stock),fleet:n.fleet,capacity:n.capacity,technology:q.technology,loyalty:actor.loyalty,legitimacy:q.legitimacy};
 // Authoritative turn slot is consumed by base engine. Every resource source/sink is accounted for.
 L.execute(s,id,{k:'wait'});n.stock[r.cost]-=r.amount;s.ledger.sink[r.cost]+=r.amount;
 if(goods.includes(r.output)){n.stock[r.output]+=r.yield;s.ledger.source[r.output]+=r.yield;}else if(r.output==='fleet')n.fleet+=r.yield;else if(r.output==='capacity')n.capacity+=r.yield;else if(r.output==='technology')q.technology+=r.yield;else if(r.output==='loyalty')actor.loyalty+=r.yield;else if(r.output==='legitimacy')q.legitimacy+=r.yield;
 actor.completed++;let after={stock:L.copy(n.stock),fleet:n.fleet,capacity:n.capacity,technology:q.technology,loyalty:actor.loyalty,legitimacy:q.legitimacy};
 const ev={t:s.t,type:'affix-use',actor:id,polity:actor.p,source:a.owner,index:a.index,borrowed:a.owner!==actor.p,wordPositions:r.words,before,after,action:a};s.events.push(ev);w.uses.push(ev);L.invariants(s);
}
// Same transparent policy for all actors. Scores are policy heuristics, not learned intelligence.
function choose(w,id,actions){let v=observe(w,id);if(!actions.length)throw Error('NO_ACTION');let best=P.choose(v,actions.filter(a=>a.k!=='affix'),'institutional');let score=P.score(v,best,'institutional');
 for(let a of actions.filter(a=>a.k==='affix')){let r=w.slots[a.owner].rules[a.index],n=v.systems[a.i];let val=2*r.yield-r.amount;let objective=v.affix.objective;let relevant={territory:'fleet',fleet:'fleet',capacity:'capacity',population:'food',legitimacy:'legitimacy',technology:'technology',inventory:goods.includes(r.output)?r.output:null};if(relevant[objective]===r.output)val+=3;if(n.stock[r.cost]-r.amount<4)val-=8;if(val>score){best=a;score=val;}}
 return best;}
// The public command surface is the same for a human and an autonomous controller.
function expose(w,id){return {schema:'sc08.set1.actor-interface.v1',observation:observe(w,id),actions:legal(w,id)};}
function projectObservation(w,id,a,variant=0){let v=observe(w,id);assert([0,1].includes(variant),'INVALID_HYPOTHESIS');assert(legal(w,id).some(x=>key(x)===key(a)),'ILLEGAL_PROJECTED_ORDER');let slots={};for(let c of v.affix.capabilities){slots[c.owner]??={rules:[],description:c.owner===v.actor.p?v.affix.description:null,objective:c.owner===v.actor.p?v.affix.objective:null};slots[c.owner].rules[c.index]=L.copy(c.rule);}let h={s:S.hypothesis(v,variant),slots,uses:[],decisions:[],coupling:[],probes:[]};execute(h,id,a);return observe(h,id);}
// Reuse the retained AI17 evidence contract and SC07CD observation-derived hypotheses.
// This is a shadow decision probe, not a learned campaign policy or evidence of training.
function decisionProbe(w,id,aa,infer){let v=observe(w,id),own=w.slots[v.actor.p];if(!own)return null;
 let special=aa.filter(a=>a.k==='affix'&&a.owner===v.actor.p).slice(0,2);if(!special.length)return null;
 let ordinary=aa.filter(a=>a.k!=='affix').map(a=>({a,z:P.score(v,a,'institutional')})).sort((a,b)=>b.z-a.z).slice(0,3).map(z=>z.a);
 let candidates=[],outcomes=[],rejected=[];for(const a of [...ordinary,...special]){try{let rows=[];for(let variant of [0,1]){rows.push(S.vector(projectObservation(w,id,a,variant)));}candidates.push(a);outcomes.push(rows);}catch(e){rejected.push({action:a,error:String(e)});}}
 if(candidates.length<2||!candidates.some(a=>a.k==='affix')||!candidates.some(a=>a.k!=='affix'))return {status:'UNINFORMATIVE',turn:v.t,actor:id,rejected,candidates};
 let projection={weights:S.weights(v),belief:65,rule:'expected',likelihoods:[100,100],outcomes};let utilities=D.utilities(projection),scores=infer(projection);assert(scores.length===candidates.length&&scores.every(Number.isFinite),'AI17_NONFINITE');let best=D.argmax(utilities),learned=D.argmax(scores);
 return {status:new Set(outcomes.map(x=>JSON.stringify(x))).size>1?'MEASURED':'UNINFORMATIVE',turn:v.t,actor:id,candidates,projection,utilities,scores,exact:best,learned,regret:Math.max(...utilities)-utilities[learned],agreement:best===learned,rejected};}
function round(w,manual={},infer=null){let s=w.s,start=s.t;for(const k of Object.keys(manual)){assert(Number.isInteger(+k)&&+k>=0&&+k<s.actors.length&&!s.acted.includes(+k),'INVALID_MANUAL_ACTOR '+k);}for(let i=0;i<s.actors.length;i++){let id=(i+start)%s.actors.length,aa=legal(w,id);if(!aa.length)continue;if(infer&&w.probes.length<2&&aa.some(a=>a.k==='affix'&&a.owner===s.actors[id].p)){let probe=decisionProbe(w,id,aa,infer);if(probe)w.probes.push(probe);}let order=Object.hasOwn(manual,id)?manual[id]:choose(w,id,aa);execute(w,id,order);w.decisions.push({turn:start,id,order,manual:Object.hasOwn(manual,id)});}L.tick(s);for(let p=0;p<6;p++){const live=publicRules(w,p).filter(c=>c.borrowed).map(c=>`${c.owner}:${c.index}`).sort();const prior=w.coupling.filter(c=>c.p===p).at(-1)?.available||[];if(JSON.stringify(live)!==JSON.stringify(prior))w.coupling.push({t:s.t,p,available:live});}return w;}
function simulate(w,id,order){let h=L.copy(w);execute(h,id,order);return h;}
function snapshot(w){return w.s.polities.map(q=>{let ns=L.own(w.s,q.id);return {id:q.id,territory:ns.length,fleet:sum(ns.map(n=>n.fleet)),capacity:sum(ns.map(n=>n.capacity)),credits:sum(w.s.actors.filter(a=>a.p===q.id).map(a=>a.credits)),population:sum(ns.map(n=>n.population)),legitimacy:q.legitimacy,technology:q.technology,inventory:sum(ns.flatMap(n=>goods.map(g=>n.stock[g]))),leader:q.leader};});}
function play(seed,turns,assigned,infer=null){let w=start(seed,assigned),initial=snapshot(w),history=[initial],ownership=[w.s.systems.map(n=>n.owner)];for(let t=0;t<turns;t++){round(w,{},infer);history.push(snapshot(w));ownership.push(w.s.systems.map(n=>n.owner));}let final=history.at(-1),max=Math.max(...final.map(p=>p.territory)),leaders=final.filter(p=>p.territory===max).map(p=>p.id);return {seed,turns,initial,final,leaders,winner:leaders.length===1?leaders[0]:null,history,ownership,uses:w.uses,coupling:w.coupling,probes:w.probes,decisions:w.decisions,metrics:w.s.metrics,finalHash:sha(w.s),invariants:L.invariants(w.s)};}
// Paired common-random-number games, rotating treatment polity. Identical baseline games reused.
function acquisitionRetention(g,seat){let initial=g.ownership[0],final=g.ownership.at(-1),acquired=new Set();let captures=0,losses=0;for(let t=1;t<g.ownership.length;t++)for(let i=0;i<initial.length;i++){if(g.ownership[t][i]===seat&&g.ownership[t-1][i]!==seat){captures++;if(initial[i]!==seat)acquired.add(i);}if(g.ownership[t][i]!==seat&&g.ownership[t-1][i]===seat)losses++;}return {acquisitions:captures,losses,initialHeld:initial.filter((p,i)=>p===seat&&final[i]===seat).length,acquiredHeld:[...acquired].filter(i=>final[i]===seat).length};}
function experiment(req){assert(bounded(req.turns,4,24),'TURN_LIMIT');assert(Array.isArray(req.seeds)&&req.seeds.length>=1&&req.seeds.length<=3&&req.seeds.every(Number.isSafeInteger),'SEED_LIMIT');assert(Array.isArray(req.variants)&&req.variants.length<=4,'VARIANT_LIMIT');let infer=null,model=null;if(req.model){assert(req.model.kind==='qualified'&&sha(req.model)===req.modelHash&&req.model.checkpoint_sha256===req.checkpoint,'AI17_LINEAGE_MISMATCH');infer=D.model(req.model);model={hash:req.modelHash,checkpoint:req.checkpoint,kind:req.model.kind};}let baselines=req.seeds.map(seed=>play(seed,req.turns,{}));let results=[];for(let v of req.variants){validate(v.realization);let games=[];for(let b of baselines){for(let seat=0;seat<6;seat++){let g=play(b.seed,req.turns,{[seat]:v.realization},infer),f=g.final[seat],c=b.final[seat],d=Object.fromEntries(objectives.map(k=>[k,f[k]-c[k]]));if(require.main===module)console.error(`SC08 SET1 GAME ${v.id} seed=${b.seed} seat=${seat} winner=${g.winner===null?"DRAW":g.winner} territory_delta=${d.territory} objective_delta=${d[v.realization.objective]} uses=${g.uses.length} borrowed=${g.uses.filter(e=>e.borrowed).length}`);games.push({seat,baselineWinner:b.winner,outcome:g.winner===seat?'WIN':g.winner===null?'DRAW':'LOSS',baselineOutcome:b.winner===seat?'WIN':b.winner===null?'DRAW':'LOSS',delta:d,objective:v.realization.objective,objectiveDelta:d[v.realization.objective],acquisitionRetention:acquisitionRetention(g,seat),baselineAcquisitionRetention:acquisitionRetention(b,seat),uses:g.uses.filter(e=>e.polity===seat).length,borrowedUses:g.uses.filter(e=>e.borrowed).length,game:g});}}results.push({id:v.id,games});}return {schema:'sc08.set1.lab.v1',policy:'SC07AB_INSTITUTIONAL_PLUS_FIXED_CAPABILITY_HEURISTIC_NOT_NANOJEV',adjudication:'Unique most territory at fixed turn; equal leaders draw; emergent objective recorded separately',model,baselines,results};}
if(require.main===module){try{let req=JSON.parse(require('fs').readFileSync(0,'utf8'));if(req.validateOnly===true){validate(req.realization);const w=start(1,{0:req.realization});L.invariants(w.s);process.stdout.write(JSON.stringify({valid:true}));}else process.stdout.write(JSON.stringify(experiment(req)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={validate,start,observe,legal,execute,round,simulate,snapshot,play,experiment,key,decisionProbe,acquisitionRetention,expose,projectObservation};
