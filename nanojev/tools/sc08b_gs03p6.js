/* Independent seeded scenario fixtures; use unchanged game laws and GS03 labels. */
'use strict';
const path=require('path');
const lab=path.resolve(process.argv[2]||path.join(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'));
const L=require(path.join(lab,'lab.js')), M=require('./sc08b_small_campaign.js'), G=require('./sc08b_gs03.js');
function scenario(seed,kind,variant,fixture={}){
 if(!Number.isInteger(seed)||!Number.isInteger(variant)||!['ordinary','crisis'].includes(kind))throw Error('BAD_SCENARIO');
 const s=M.start(seed,fixture),p=seed%3,e=kind==='crisis'&&variant>=24?(p+2)%3:(p+1)%3,q=(p+2)%3,own=s.systems.filter(n=>n.owner===p),cap=own.find(n=>n.kind==='capital'),enemy=s.systems.filter(n=>n.owner===e),threat=enemy[variant%4],friends=own.filter(n=>n.id!==cap.id);
 // Connected, seeded topology: three local spanning trees, plus two foreign lanes.
 s.links=[];const add=(a,b)=>{if(a!==b&&!L.adjacent(s,a,b))s.links.push({a:Math.min(a,b),b:Math.max(a,b),capacity:fixture.laneCapacity??8});};
 for(let k=0;k<3;k++){let ns=s.systems.filter(n=>n.owner===k).map(n=>n.id);if((seed+k+variant)%2)for(let i=1;i<4;i++)add(ns[0],ns[i]);else for(let i=1;i<4;i++)add(ns[i-1],ns[i]);}
 add(cap.id,threat.id);add(enemy[(variant+1)%4].id,q*4+(seed%4));
 // Initial scenario parameters only. No scripted choice at the examined decision.
 let actor=p*6+1;
 if(kind==='ordinary'){
   actor=p*6+[1,3,1,2][variant%4];
   for(const n of own){n.stock.energy=8+(seed+n.id*3)%20;n.stock.food=4+(seed+n.id*7)%20;n.stock.parts=2+(seed+n.id*5)%10;n.fleet=1+(seed+n.id)%2;}
   friends[variant%3].damage=2; s.polities[p].unrest=20+(seed%20);s.polities[p].legitimacy=45+(seed%20);
 }else{
   actor=p*6+(variant>=24?0:2);
   for(const n of s.systems){n.fleet=1;n.stock.energy=25;n.stock.equipment=4;n.stock.food=18;}
   cap.fleet=3+variant%4;threat.fleet=4*cap.fleet;friends[variant%3].fleet=variant%3===0?4:2;for(const n of enemy)n.stock.equipment=0;
   // Explicit scenario knowledge, identical for model and arithmetic forecasts.
   s.reports[e]={[cap.id]:{fleet:cap.fleet,at:s.t,verified:true}};
   s.reports[p]={[threat.id]:{fleet:threat.fleet,at:s.t,verified:true}};
 }
 L.seal(s);M.validate(s);
 // Respect the existing actor schedule. Prefix waits are fixture history only.
 for(let a=0;a<actor;a++){const offer=kind==='crisis'&&variant>=24&&a===e*6?L.actions(s,a).find(o=>o.k==='offer'&&o.j===p):null;L.execute(s,a,offer||{k:'wait'});}
 M.validate(s);
 const view=G.inspect(s,actor,4);
 return {seed,kind,variant,actor,state:s,view};
}
if(require.main===module){try{const r=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(scenario(r.seed,r.kind,r.variant,r.fixture)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={scenario};
