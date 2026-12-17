'use strict';
// Opt-in native encounter law. A sovereign settlement is not a fourth legacy
// institution schedule entry. Both live commands and rehearsal use transition().
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const origins=require('../../../nanojev/tools/sc29a_origins.js');
const copy=x=>JSON.parse(JSON.stringify(x));
const sha=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const LAW='sc29j7.contested-alliance.v1', HORIZON=3;
const kinds=['encounter-aid','encounter-alliance','encounter-trade','encounter-refuel','encounter-wait'];
const labels={'encounter-aid':'Deliver one unit of food','encounter-alliance':'Offer alliance and one unit of food','encounter-trade':'Exchange food for one fuel','encounter-refuel':'Draw one fuel under treaty','encounter-wait':'Wait and observe','withdraw':'Withdraw to known supply'};
const E=s=>s.origins.arrivalEncounter;
const cost=(s,a,b)=>Math.max(1,Math.ceil(Math.hypot(...['x','y','z'].map(k=>s.systems[a][k]-s.systems[b][k]))/25));
function seedEncounter(s){
 const homes=s.origins.captains.map(c=>c.systemId);
 const options=s.systems.filter(n=>n.owner===-1).map(n=>({id:n.id,a:cost(s,homes[0],n.id),b:cost(s,homes[1],n.id)})).filter(x=>x.a<=6&&x.b<=6&&x.a<=x.b);
 assert(options.length,'No safely reachable contested settlement');
 options.sort((a,b)=>Math.abs(a.a-a.b)-Math.abs(b.a-b.b)||a.a+a.b-b.a-b.b||a.id-b.id);
 const target=options[0].id, cargo=[3,3,3];
 // Move real home food into the extension's separately reconciled cargo ledger.
 for(let p=0;p<3;p++){s.systems[homes[p]].stock.food-=cargo[p];s.ledger.sink.food+=cargo[p];}
 s.origins.arrivalEncounter={schema:LAW,target,id:`independent-${target}`,name:`Independent settlement ${target}`,rival:1,
   bulletin:{food:2,fuelStock:6,population:5,threshold:3},
   local:{cargo,food:2,fuelStock:6,population:5,threshold:3,trust:[0,0,0],alignment:null,consumed:0,produced:0,exportedFuel:0,last:[-1,-1,-1],activeAt:null},
   events:[]};
 validate(s);return s;
}
function validateLocal(l){
 for(const x of [...l.cargo,l.food,l.fuelStock,l.population,l.consumed,l.produced,l.exportedFuel,...l.trust])assert(Number.isInteger(x)&&x>=0,'ENCOUNTER_NONNEGATIVE');
 assert(l.alignment===null||[0,1,2].includes(l.alignment),'ENCOUNTER_ALIGNMENT');
 assert.equal(l.cargo.reduce((a,b)=>a+b,0)+l.food+l.consumed-l.produced,11,'ENCOUNTER_FOOD_LEDGER');
 assert.equal(l.fuelStock+l.exportedFuel,6,'ENCOUNTER_FUEL_LEDGER');
}
function validate(s){origins.validate(s);const e=E(s);assert(e.schema===LAW&&s.systems[e.target].owner===-1,'INDEPENDENT_SOVEREIGNTY');validateLocal(e.local);}
function localLegal(l,p,clock,fuel){
 if(!l.population||l.last[p]===clock)return [];
 const a=['encounter-wait'];
 if(l.cargo[p]>0){a.push('encounter-aid');if(l.alignment===null)a.push('encounter-alliance');if(l.fuelStock&&fuel<24&&(l.alignment===null||l.alignment===p))a.push('encounter-trade');}
 if(l.alignment===p&&l.fuelStock&&fuel<24)a.push('encounter-refuel');return a;
}
function transition(local,p,action,clock,fuel){
 const l=copy(local);assert(localLegal(l,p,clock,fuel).includes(action),'ILLEGAL_ENCOUNTER_ORDER');l.last[p]=clock;
 let fuelGain=0, event='observed';
 if(action==='encounter-aid'){l.cargo[p]--;l.food++;l.trust[p]+=2;event='aid-delivered';}
 if(action==='encounter-alliance'){
   if(l.trust[p]+1>=l.threshold&&l.trust[p]+1>Math.max(...l.trust.filter((_,i)=>i!==p))){l.cargo[p]--;l.food++;l.trust[p]++;l.alignment=p;event='alliance-accepted';}
   else event='alliance-declined';
 }
 if(action==='encounter-trade'){l.cargo[p]--;l.food++;l.trust[p]++;event='trade-completed';fuelGain=1;}
 if(action==='encounter-refuel'){event='treaty-resupply';fuelGain=1;}
 l.fuelStock-=fuelGain;l.exportedFuel+=fuelGain;validateLocal(l);return {local:l,fuelGain,event};
}
function tick(local,clock){const l=copy(local);if(l.activeAt===null||!l.population)return l;
 // One locally produced food per clock; crisis adds one demand for its first three ticks.
 l.food++;l.produced++;const need=clock-l.activeAt<=HORIZON?2:1, eaten=Math.min(need,l.food);l.food-=eaten;l.consumed+=eaten;l.population=Math.max(0,l.population-(need-eaten));if(!l.population)l.alignment=null;validateLocal(l);return l;}
function rivalChoice(l,p,clock,fuel){const a=localLegal(l,p,clock,fuel);if(a.includes('encounter-alliance')&&l.trust[p]+1>=l.threshold&&l.trust[p]+1>Math.max(...l.trust.filter((_,i)=>i!==p)))return 'encounter-alliance';if(a.includes('encounter-aid')&&(l.alignment===null||l.food<2))return 'encounter-aid';if(a.includes('encounter-refuel')&&fuel<8)return 'encounter-refuel';return a.includes('encounter-wait')?'encounter-wait':null;}
function legal(s,p){const e=E(s), c=s.origins.captains[p], l=e.local;
 let orders=origins.dispatch({op:'captain-legal',state:s,polity:p}).orders.filter(a=>!(a.target===e.target&&['claim','colonize'].includes(a.kind)));
 if(s.origins.phase==='captains'&&c.systemId===e.target&&!c.activity&&!c.ship?.pending&&!s.origins.captains.some(c=>c.ship?.lost)){
   if(l.last[p]===s.origins.clock)return [];
   orders=orders.concat(localLegal(l,p,s.origins.clock,c.fuel).map(kind=>({kind,target:e.target,...(kind==='encounter-trade'||kind==='encounter-refuel'?{amount:1}:{})})));
 }return orders;}
function observation(s,p){const v=origins.observation(s,p), e=E(s), l=e.local, present=v.captain.systemId===e.target;
 v.legal=legal(s,p);v.arrivalEncounter={schema:LAW,id:e.id,name:e.name,target:e.target,rival:e.rival,bulletin:copy(e.bulletin),cargo:l.cargo[p],
   local:present?{food:l.food,fuelStock:l.fuelStock,population:l.population,threshold:l.threshold,trust:copy(l.trust),alignment:l.alignment,rivalPresent:s.origins.captains[e.rival].systemId===e.target}:null};
 for(const n of v.systems)if(n.id===e.target){n.independent=e.id;n.settled=true;if(present){n.population=l.population;n.name=e.name;}}
 return v;}
function forecast(v,generation){
 const e=v.arrivalEncounter,c=v.captain,p=c.polity,r=e.rival;if(p!==0)return null;
 const flight=c.activity||{}, travel=flight.kind==='travel', current=c.systemId===e.target;
 const route=v.legal.find(a=>a.kind==='travel'&&a.target===e.target);
 if((travel&&flight.to!==e.target)||(!travel&&!current&&!route))return null;
 const arrival=travel?flight.endsAt:current?v.clock:v.clock+route.ticks;
 const fuel=travel||current?c.fuel:c.fuel-route.fuel;
 const supply=v.systems.filter(n=>n.owner===p&&n.stock?.energy>0).map(n=>n.id);
 const reserve=Math.min(...v.navigation.filter(a=>[a.a,a.b].includes(e.target)&&supply.includes(a.a===e.target?a.b:a.a)).map(a=>a.fuel));
 if(!Number.isFinite(reserve))return null;
 // Project a public-bulletin hypothesis. Never read the hidden live rival path,
 // trust, stock or alignment; already observed facts are included in the premise.
 // Fixed initial ledger for the hypothetical world; reconcile observed cargo.
 const delay=current&&e.local?.rivalPresent?0:(generation-1)%3, threshold=e.bulletin.threshold;
 const start={cargo:[e.cargo,3,3],food:e.bulletin.food+(3-e.cargo),fuelStock:e.bulletin.fuelStock,population:e.bulletin.population,threshold,trust:[0,0,0],alignment:null,consumed:0,produced:0,exportedFuel:0,last:[-1,-1,-1],activeAt:arrival};
 // At a visited settlement start from actual observed conditions, not a reset alliance.
 if(current&&e.local){Object.assign(start,{food:e.local.food,fuelStock:e.local.fuelStock,population:e.local.population,trust:e.local.trust,alignment:e.local.alignment,exportedFuel:6-e.local.fuelStock});
   // Rival/third cargo is unobserved; explicitly reconstruct a hypothetical ledger.
   const net=start.cargo.reduce((a,b)=>a+b,0)+start.food-11;start.produced=Math.max(0,net);start.consumed=Math.max(0,-net);
 }
 validateLocal(start);
 const rehearsalHorizon=5;
 const nodes=[];function walk(l,f,t,left=false,history=''){
   const i=nodes.length,row={system:e.target,fuel:f,ticks:rehearsalHorizon-t,choices:[],departed:left,rivalPresent:!left&&(t>=delay),diplomacy:{food:l.food,population:l.population,cargo:l.cargo[p],stock:l.fuelStock,trust:l.trust[p],rivalTrust:l.trust[r],alignment:l.alignment},message:history||'Choose how to approach the local authority.'};nodes.push(row);
   if(t===rehearsalHorizon){row.end=l.alignment===p&&l.population>0&&(left||f>=reserve)?'complete':'failed';row.message=`${l.alignment===p?'Your alliance':l.alignment===r?'Rival alliance':'No player alliance'} · ${l.population} survivors · ${f} fuel`;return i;}
   const clock=arrival+t, options=left?['absent']:localLegal(l,p,clock,f);if(!left&&f>=reserve)options.push('withdraw');if(!options.length)options.push('absent');
   for(const a of options){let next=copy(l),nf=f,departed=left,events=[];
     if(a==='withdraw'){nf-=reserve;departed=true;events.push('Departed for supply');}else if(a!=='absent'){const x=transition(next,p,a,clock,nf);next=x.local;nf+=x.fuelGain;events.push(x.event);}
     if(t>=delay&&next.alignment===null){const choice=rivalChoice(next,r,clock,12);if(choice){const x=transition(next,r,choice,clock,12);next=x.local;events.push('Rival: '+x.event);}}
     next=tick(next,clock+1);row.choices.push({action:a,label:labels[a]||'Remain away',next:walk(next,nf,t+1,departed,events.join(' · '))});
   }return i;
 }
 walk(start,fuel,0);function good(i){const n=nodes[i];return n.end?n.end==='complete':n.choices.some(c=>good(c.next));}
 const viable=nodes[0].choices.filter(c=>good(c.next)).length;
 if(!viable)return null;
 const facts={captain:c.id,origin:travel?flight.from:c.systemId,target:e.target,arrival,fuel,supply,generation,context:travel?'committed-arrival':current?'local-emergency':'hypothetical-departure',sourceObservation:sha(v)};
 const id=sha([facts,nodes]);const scenario={id:id.slice(0,24),kind:'contested-alliance',title:'Contested alliance · '+e.name,assumption:`Hypothesis: a rival may arrive during negotiations. Local authority needs food; trade and treaty refueling compete for supplies and time. Rehearsal only.`,nodes,deadline:rehearsalHorizon,minimumFuel:reserve,margin:fuel-reserve,viableFirstMoves:viable,firstMoves:nodes[0].choices.length,mode:'diplomacy'};
 return {schema:'sc.preparation.v1',id,facts,clock:v.clock,eta:arrival-v.clock,directFuel:reserve,queue:[scenario],selected:scenario.id,priority:'Contested alliance rehearsal'};
}
function dispatch(req){
 if(req.op==='start')return seedEncounter(origins.dispatch(req));
 const s=copy(req.state);validate(s);const e=E(s),before=origins.sha(s),p=req.polity;
 if(req.op==='captain-view')return observation(s,p);
 if(req.op==='captain-legal')return {orders:legal(s,p),stateHash:before};
 if(req.op==='encounter-rehearse'){assert.equal(req.stateHash,before,'STALE_ORIGINS_STATE');assert(Number.isInteger(req.generation)&&req.generation>0,'INVALID_GENERATION');return forecast(observation(s,p),req.generation);}
 if(req.op==='encounter-policy'){
   const v=observation(s,p), c=v.captain;let selected=null;
   if(p===e.rival){if(c.systemId===e.target&&!c.activity&&v.arrivalEncounter.local.alignment===null){const k=rivalChoice(e.local,p,s.origins.clock,c.fuel);selected=v.legal.find(a=>a.kind===k);}else if(c.systemId!==e.target&&!c.activity&&!v.systems.some(n=>n.id===e.target&&['visited','surveyed'].includes(n.level)))selected=v.legal.find(a=>a.kind==='travel'&&a.target===e.target);}
   return selected||null;
 }
 if(req.op==='captain-command'){
   assert.equal(req.stateHash,before,'STALE_ORIGINS_STATE');const a=legal(s,p).find(x=>x.kind===req.action.kind&&x.target===req.action.target);assert(a,'CAPTAIN_ILLEGAL_COMMAND');
   if(kinds.includes(a.kind)){const c=s.origins.captains[p],x=transition(e.local,p,a.kind,s.origins.clock,c.fuel);e.local=x.local;c.fuel+=x.fuelGain;s.ledger.source.energy+=x.fuelGain;e.events.push({clock:s.origins.clock,polity:p,action:a.kind,event:x.event});validate(s);const after=origins.sha(s);return {state:s,stateHash:after,receipt:{op:req.op,before,after,polity:p,action:a,encounter:x.event}};}
 }
 const result=origins.dispatch(req);
 if(!result?.receipt)return result;
 const next=result.state,ne=E(next);
 if(req.op==='origins-clock'){
   if(ne.local.activeAt!==null)ne.local=tick(ne.local,next.origins.clock);
   if(ne.local.activeAt===null&&next.origins.captains.some(c=>c.systemId===ne.target)){ne.local.activeAt=next.origins.clock;ne.events.push({clock:next.origins.clock,event:'first-arrival'});}
 }
 validate(next);result.stateHash=origins.sha(next);result.receipt.after=result.stateHash;return result;
}
module.exports={dispatch,transition,tick,forecast,validate,LAW};
