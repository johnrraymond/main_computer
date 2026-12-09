/* GS01 experimental decision representations. The live game remains SC07AB.
 * Forecasts take only observations, legal first orders and the public actor schedule.
 * Proposal ranking is authored and is NOT a live action authority. */
'use strict';
const path=require('path'),crypto=require('crypto');
const lab=path.resolve(process.argv[2]||path.join(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'));
const L=require(path.join(lab,'lab.js')), S=require(path.join(lab,'planning.js')), P=require(path.join(lab,'policy.js')), B=require(path.join(lab,'foundry/competitive_authority.js')), M=require('./sc08b_small_campaign.js');
const sha=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const need=(v,m)=>{if(!v)throw Error(m);};
const methods=['A','B','C','D','E','F'],controls=['passive','random','exact','institutional','mobilization'];
function start(seed,fixture,scenario){
 const s=M.start(seed,fixture), own=s.systems.filter(n=>n.owner===0), cap=own.find(n=>n.kind==='capital'), other=s.systems.filter(n=>n.owner!==0), front=own.find(n=>s.links.some(l=>[l.a,l.b].includes(n.id)&&s.systems[l.a===n.id?l.b:l.a].owner!==0));
 // Scenario fixtures only. No edits to actions, recipes, combat or ticks.
 if(scenario==='supply'){cap.stock.food=7;own.filter(n=>n.id!==cap.id).forEach(n=>n.stock.food+=8);}
 else if(scenario==='industry'){own.forEach(n=>{n.stock.parts=Math.max(2,n.stock.parts-5);});own.find(n=>n.kind!=='capital').damage=2;}
 else if(scenario==='threat'){cap.stock.food=9;front.blockadedUntil=3;front.damage=2;}
 else if(scenario==='military'){own.forEach(n=>{n.fleet=2;n.stock.equipment+=4;});other.filter(n=>L.adjacent(s,n.id,front.id)).forEach(n=>{n.fleet=8;});}
 else if(scenario==='competition'||scenario==='heldout'){
   if(scenario==='heldout'){
     // Distinct connected topology, not merely rotated production types.
     // Preserve each system and every role. The chain plus two cross links
     // makes this a different strategic graph from the original triangle.
     s.links=[];const add=(a,b)=>s.links.push({a:Math.min(a,b),b:Math.max(a,b),capacity:fixture.laneCapacity??8});
     for(let p=0;p<3;p++){let b=p*4;add(b,b+1);add(b+1,b+2);add(b+2,b+3);}add(3,4);add(7,8);add(0,11);add(2,6);
   }
 }else if(scenario==='coordination'){cap.stock.food=7;cap.stock.energy=5;own.filter(n=>n.id!==cap.id).forEach(n=>{n.stock.food+=8;n.stock.energy+=8;});own.find(n=>n.kind!=='capital').damage=2;}
 else throw Error('UNKNOWN_SCENARIO '+scenario);
 L.seal(s);M.validate(s);return {state:s,summary:B.summary(s)};
}
function schedule(t){return Array.from({length:18},(_,j)=>(j+t)%18);}
function goals(v){const ns=v.systems.filter(n=>n.owner===v.actor.p), cap=ns.find(n=>n.kind==='capital');return [
 {name:'supply',goals:cap?[{type:'stock',i:cap.id,good:'food',target:12},{type:'stock',i:cap.id,good:'energy',target:12}]:[]},
 {name:'industry',goals:[{type:'capacity',target:Math.max(1,ns.length*2)}]},
 {name:'security',goals:[{type:'totalFleet',target:Math.max(1,ns.length*3)}]},
 {name:'diplomacy',goals:[{type:'pacts',target:1}]}
 ];}
function rank(v,legal,gs){const c=S.config('dependency');return legal.map(a=>({a,value:S.priority(v,a,c,gs)})).sort((x,y)=>y.value-x.value||L.key(x.a).localeCompare(L.key(y.a))).map(x=>x.a);}
// For generation, choose an explicit suffix in hypothesis 0. For scoring,
// replay precisely that same sequence in both hypotheses; never assume that
// a failed projected action actually succeeded. Other actors wait.
function simulate(v,root,horizon,variant,{generate=false,branch=0,gs=[],joint=false,plan=[]}={}){
 const h=M.hypothesis(v,variant),id=v.actor.id,p=v.actor.p,seq=[],failed=[],targets=new Map(plan.map(x=>[`${x.offset}:${x.actor}`,x.key]));
 const first=schedule(v.t),pos=first.indexOf(id);h.acted=first.slice(0,pos);let transitions=0;
 for(let offset=0;offset<horizon;offset++){
   for(const a of schedule(v.t+offset)){
     if(h.acted.includes(a))continue;
     const legal=L.actions(h,a);need(legal.length,'EMPTY_FORECAST_LEGAL');let key,requested=false;
     if(offset===0&&a===id){key=L.key(root);requested=true;}
     else if(generate&&(a===id||(joint&&offset===0&&h.actors[a].p===p))){const choices=rank(L.observation(h,a),legal,gs);key=L.key(choices[Math.min(branch,choices.length-1)]);requested=true;}
     else if(targets.has(`${offset}:${a}`)){key=targets.get(`${offset}:${a}`);requested=true;}
     let order=key===undefined?legal.find(x=>x.k==='wait'):legal.find(x=>L.key(x)===key);
     if(!order){need(!(offset===0&&a===id),'ROOT_PROJECTION_UNAVAILABLE');failed.push({offset,actor:a,key});order=legal.find(x=>x.k==='wait');}
     if(requested)seq.push({offset,actor:a,key});
     L.execute(h,a,order);
   }
   L.tick(h);M.validate(h);transitions++;
 }
 const outcome=S.vector(L.observation(h,id));need(outcome.length===5&&outcome.every(Number.isFinite),'INVALID_FORECAST_VECTOR');return {seq,outcome,failed,transitions};
}
function projected(v,root,horizon,plan){const results=[0,1].map(variant=>simulate(v,root,horizon,variant,{plan}));return {outcomes:results.map(x=>x.outcome),projectedRefusals:results.map(x=>x.failed),transitions:2*horizon};}
function proposal(v,root,horizon,branch,gs,joint){return simulate(v,root,horizon,0,{generate:true,branch,gs,joint}).seq;}
function base(s,id){M.validate(s);const observation=L.observation(s,id),legal=L.actions(s,id);need(legal.length>0,'EMPTY_LIVE_LEGAL');const expected=schedule(s.t).slice(0,schedule(s.t).indexOf(id));need(JSON.stringify(s.acted)===JSON.stringify(expected),'GS01_SCHEDULE_DRIFT');return {observation,legal,rootKeys:legal.map(L.key),observationHash:sha(observation),stateHash:sha(s),weights:S.weights(observation),current:S.vector(observation)};}
function planCandidate(v,root,horizon,plan,label,goal){return {key:L.key(root)+'|'+label,rootKey:L.key(root),order:{...root,plan:plan.map(x=>[x.offset,x.actor,x.key]),...(goal?{objective:goal}: {})},plan,label,...projected(v,root,horizon,plan)};}
function inspect(s,id,method,horizon,goal,prior){
 if(method==='A'){const v=M.inspect(s,id);return {...v,rootKeys:v.candidates.map(c=>c.key),method};}
 need(methods.includes(method)&&horizon>=2&&horizon<=8&&Number.isInteger(horizon),'INVALID_METHOD_OR_HORIZON');
 const b=base(s,id),v=b.observation,candidates=[];
 if(method==='D'&&!goal){
   // Select a strategic objective numerically from four representative plans;
   // the subsequent plan selection still includes all legal first actions.
   for(const g of goals(v)){const root=rank(v,b.legal,g.goals)[0],plan=proposal(v,root,horizon,0,g.goals,false);candidates.push({...planCandidate(v,root,horizon,plan,'goal-'+g.name,g.name),key:g.name});}
   return {...b,candidates,method,stage:'objective'};
 }
 const selected=method==='D'?goals(v).find(g=>g.name===goal):null;need(method!=='D'||selected,'UNKNOWN_OBJECTIVE');
 for(const root of b.legal){
   if(method==='B'){candidates.push({key:L.key(root),rootKey:L.key(root),order:root,plan:[],...projected(v,root,horizon,[])});continue;}
   const seen=new Set();for(const branch of [0,1]){const plan=proposal(v,root,horizon,branch,selected?.goals||[],method==='F'),sig=JSON.stringify(plan);if(seen.has(sig))continue;seen.add(sig);candidates.push(planCandidate(v,root,horizon,plan,'branch-'+branch,goal));}
   if(method==='E'&&prior?.length&&prior.some(x=>x.offset===0&&x.actor===id&&x.key===L.key(root))){
     const tail=prior.filter(x=>x.actor===id&&x.offset>=0&&x.offset<horizon);candidates.push(planCandidate(v,root,horizon,tail,'retained',null));
   }
 }
 need(new Set(candidates.map(c=>c.key)).size===candidates.length&&b.rootKeys.every(k=>candidates.some(c=>c.rootKey===k)),'GS01_FIRST_ACTION_COVERAGE');
 return {...b,candidates,method,stage:'plan'};
}
function control(s,id,policy){const b=base(s,id);let scores;if(policy==='exact'){const v=M.inspect(s,id),w=v.weights; scores=v.candidates.map(c=>w.reduce((sum,x,i)=>sum+x*(.65*c.outcomes[0][i]+.35*c.outcomes[1][i]),0)/w.reduce((a,b)=>a+b,0));}else if(policy==='random'){return b;}else{const key=L.key(P.choose(b.observation,b.legal,policy));scores=b.rootKeys.map(k=>+(k===key));}return {...b,scores};}
function dispatch(r){if(r.op==='start')return start(r.seed,r.fixture,r.scenario);if(r.op==='gs-inspect')return inspect(r.state,r.actor,r.method,r.horizon,r.goal,r.prior);if(r.op==='gs-control')return control(r.state,r.actor,r.policy);if(r.op==='gs-legal')return base(r.state,r.actor);return M.dispatch(r);}
if(require.main===module){try{const r=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(dispatch(r)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={start,inspect,dispatch,simulate,methods,controls};
