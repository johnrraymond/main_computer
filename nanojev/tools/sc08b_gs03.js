/* GS03 offline counterfactual diagnostics. Never a live decision authority.
 * All orders and ticks use unchanged SC07AB; truth trajectories are labels only. */
'use strict';
const path=require('path');
const lab=path.resolve(process.argv[2]||path.join(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'));
const L=require(path.join(lab,'lab.js')), S=require(path.join(lab,'planning.js')), P=require(path.join(lab,'policy.js'));
const M=require('./sc08b_small_campaign.js');
const need=(v,m)=>{if(!v)throw Error(m);};
const schedule=t=>Array.from({length:18},(_,j)=>(j+t)%18);
function metrics(s,id){
 const p=s.actors[id].p,ns=s.systems.filter(n=>n.owner===p),caps=ns.filter(n=>n.kind==='capital'),sum=(a,f)=>a.reduce((v,n)=>v+f(n),0);
 return {territory:ns.length,capitals:caps.length,population:sum(ns,n=>n.population),fleet:sum(ns,n=>n.fleet),capacity:sum(ns,n=>n.capacity),effectiveCapacity:sum(ns,n=>Math.max(0,n.capacity-Math.floor(n.damage/2))),technology:s.polities[p].technology,legitimacy:s.polities[p].legitimacy,unrest:s.polities[p].unrest,capitalFood:sum(caps,n=>n.stock.food),capitalEnergy:sum(caps,n=>n.stock.energy),food:sum(ns,n=>n.stock.food),energy:sum(ns,n=>n.stock.energy),credits:sum(s.actors.filter(a=>a.p===p),a=>a.credits),verifiedReports:Object.keys(s.reports[p]||{}).filter(i=>s.systems[i].owner!==p&&s.reports[p][i].verified).length};
}
function finish(s,id,order,horizon,policy,single=false){
 const p=s.actors[id].p,root=L.key(order),trail=[];
 for(let t=0;t<horizon;t++){
  if(single){L.execute(s,id,order);}else{
   for(const a of schedule(s.t)){
    if(s.acted.includes(a))continue;
    const legal=L.actions(s,a);need(legal.length,'EMPTY_LEGAL');
    const chosen=t===0&&a===id?legal.find(x=>L.key(x)===root):policy==='responsive'&&a!==id?P.choose(L.observation(s,a),legal,s.actors[a].p===p?'institutional':'mobilization'):legal.find(x=>x.k==='wait');
    need(chosen,'ROOT_UNAVAILABLE');L.execute(s,a,chosen);
   }
  }
  L.tick(s);M.validate(s);trail.push(metrics(s,id));
 }
 const m=trail.at(-1),v=S.vector(L.observation(s,id));
 return {vector:v,metrics:{...m,minCapitalFood:Math.min(...trail.map(x=>x.capitalFood)),minCapitalEnergy:Math.min(...trail.map(x=>x.capitalEnergy)),minTerritory:Math.min(...trail.map(x=>x.territory)),minCapitals:Math.min(...trail.map(x=>x.capitals))}};
}
function inspect(s,id,horizon){
 M.validate(s);need(Number.isInteger(horizon)&&horizon>=2&&horizon<=8,'INVALID_HORIZON');
 const v=L.observation(s,id),prefix=schedule(s.t).slice(0,schedule(s.t).indexOf(id));need(JSON.stringify(s.acted)===JSON.stringify(prefix),'SCHEDULE_DRIFT');
 const initial=metrics(s,id),legal=L.actions(s,id),weights=S.weights(v),current=S.vector(v),candidates=[];
 function projection(order,variant,h,policy,single){
  const x=M.hypothesis(v,variant);x.acted=single?[]:prefix.slice();
  if(!L.actions(x,id).some(a=>L.key(a)===L.key(order)))return null;
  return finish(x,id,order,h,policy,single);
 }
 for(const order of legal){
  const key=L.key(order),forecasts={},truth={};
  for(const [name,h,policy,single] of [['one',1,'wait',true],['wait',horizon,'wait',false],['responsive',horizon,'responsive',false]]){
   forecasts[name]=[0,1].map(k=>projection(order,k,h,policy,single));
   truth[name]=finish(L.copy(s),id,order,h,policy,single);
  }
  candidates.push({key,order,forecasts,truth});
 }
 need(candidates.length&&new Set(candidates.map(c=>c.key)).size===candidates.length,'LEGAL_COVERAGE');
 return {observation:v,weights,current,initial,candidates,horizon,qualification:'OFFLINE_CONDITIONAL_COUNTERFACTUAL_NOT_OBSERVED_FUTURE'};
}
if(require.main===module){try{const r=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(inspect(r.state,r.actor,r.horizon)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={inspect};
