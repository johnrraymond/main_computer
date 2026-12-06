/* SC08A1: replay a short, deterministic smoke timeline. Only verified solver
 * outcomes may authorize an existing legal institutional order. The guest VM
 * and the reference witnesses never execute in the game authority. */
'use strict';
const Lab=require('../lab.js'), Policy=require('../policy.js'), fs=require('fs');
const gates=[['industry','expand'],['commerce','ship'],['ruler','grant'],['industry','repair'],['civic','relief'],['industry','expand'],['intelligence','recon'],['commerce','route'],['commerce','route'],['ruler','research']];
function replay(seed, results, enable){
  const s=Lab.start(seed), events=[];
  for(let idx=0;idx<results.length;idx++){
    const turn=4*(idx+1);
    while(s.t<turn)Policy.round(s,Array(6).fill('institutional'));
    const [role,kind]=gates[idx], actor=Lab.id(0,role);
    const legal=Lab.actions(s,actor), obs=Lab.observation(s,actor);
    const available=legal.filter(a=>a.k===kind).sort((a,b)=>Policy.score(obs,b,'institutional')-Policy.score(obs,a,'institutional')||Lab.key(a).localeCompare(Lab.key(b)));
    const qualified=enable&&results[idx].qualified===true;
    const order=qualified&&available.length?available[0]:{k:'wait'};
    const before=Lab.objective(s,actor);
    Policy.round(s,Array(6).fill('institutional'),[{actor,order}]);
    while(s.t<turn+4)Policy.round(s,Array(6).fill('institutional'));
    Lab.invariants(s);
    events.push({id:results[idx].id,turn,qualified,role,kind,legalOptions:available.length,status:qualified?(available.length?'ORDER_EXECUTED':'BLOCKED_BY_GAME_AUTHORITY'):'NOT_AUTHORIZED',order,before,after:Lab.objective(s,actor),metrics:{...s.metrics}});
  }
  return {turn:s.t,events,metrics:s.metrics};
}
function compare(input){
  if(!Number.isSafeInteger(input.seed)||!Array.isArray(input.results)||input.results.length>10||input.results.some(x=>typeof x.id!=='string'||typeof x.qualified!=='boolean'))throw Error('INVALID_TIMELINE_INPUT');
  return {control:replay(input.seed,input.results,false),qualified:replay(input.seed,input.results,true)};
}
if(require.main===module)console.log(JSON.stringify(compare(JSON.parse(fs.readFileSync(0,'utf8')))));
module.exports={compare};
