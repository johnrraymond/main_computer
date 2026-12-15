'use strict';
// SC29I: Conditional native economic forecasts. No hidden rival state is
// admitted to the local economy hypothesis. No new game-state mutations.
const assert=require('node:assert/strict'),path=require('node:path');
const L=require(path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'));
const copy=L.copy;
const own=(s,p)=>s.systems.filter(n=>n.owner===p);
const local=(s,p)=>{const ids=new Set(own(s,p).map(n=>n.id));return {polity:copy(s.polities[p]),actors:copy(s.actors.filter(a=>a.p===p)),systems:copy(own(s,p)),links:copy(s.links.filter(l=>ids.has(l.a)&&ids.has(l.b))),routes:copy(s.routes.filter(r=>ids.has(r.i)&&ids.has(r.j)&&s.actors[r.actor].p===p)),transportUsed:Object.fromEntries(Object.entries(s.transportUsed).filter(([k])=>k.split(':').map(Number).every(i=>ids.has(i)))),recipes:copy(L.recipes),reports:copy(s.reports[p]||{}),clock:s.origins.clock,turn:s.t};};
const admitted=new Set(['wait','expand','repair','escort','recruit','relief','route','ship','cancel-route','grant','reform','research','honor','refuse','mandate','move']);
function hypothesis(s,p){
 const v=local(s,p),h=copy(s),ids=new Set(v.systems.map(n=>n.id)),stocks=()=>Object.fromEntries(L.goods.map(g=>[g,0]));
 h.systems=h.systems.map(n=>ids.has(n.id)?n:{id:n.id,name:'Unknown',owner:-1,kind:'capital',stock:stocks(),capacity:0,damage:0,fleet:0,population:0,project:null,blockadedUntil:0,x:0,y:0,z:0});
 h.polities=h.polities.map(q=>q.id===p?q:{id:q.id,name:'Unknown',legitimacy:65,unrest:15,leader:0,tenure:0,technology:0,doctrine:'standard',decoyUntil:0,autonomy:0});
 h.actors=h.actors.map(a=>a.p===p?a:{id:a.id,p:a.p,role:a.role,credits:0,loyalty:60,completed:0,refused:0});
 h.links=v.links;h.routes=v.routes;h.transportUsed=v.transportUsed;h.pacts={};h.offers={};h.tradeOffers=[];h.orders=h.orders.filter(o=>s.actors[o.from]?.p===p&&s.actors[o.to]?.p===p);h.reports={[p]:v.reports};h.events=[];
 h.origins.captains=h.origins.captains.map(c=>c.polity===p?c:{polity:c.polity,fuel:0,expedition:null});h.origins.knowledge=h.origins.knowledge.map((k,i)=>i===p?k:{systems:{},lanes:{},contacts:[]});
 h.ledger={source:stocks(),sink:stocks(),creditsSource:0,creditsSink:0};h.metrics=Object.fromEntries(Object.keys(h.metrics).map(k=>[k,0]));L.seal(h);return h;
}
function snapshot(h,p){const v=local(h,p);return {systems:v.systems.map(n=>({id:n.id,kind:n.kind,stock:n.stock,capacity:n.capacity,damage:n.damage,population:n.population,fleet:n.fleet,project:n.project})),actors:v.actors.map(a=>({id:a.id,role:a.role,credits:a.credits,loyalty:a.loyalty})),polity:v.polity,routes:v.routes,metrics:copy(h.metrics)};}
function forecast(s,actor,legal,horizon){assert(Number.isInteger(horizon)&&horizon>=1&&horizon<=8,'ORIGINS_FORECAST_HORIZON');const p=s.actors[actor].p,h=hypothesis(s,p),keys=new Set(L.actions(h,actor).map(L.key));const rows=[];
 for(const a of legal.orders){const key=L.key(a);if(!admitted.has(a.k)||!keys.has(key))continue;const w=copy(h);L.execute(w,actor,a);const path=[snapshot(w,p)];for(let i=0;i<horizon;i++){L.tick(w);path.push(snapshot(w,p));}rows.push({key,path});}
 return {stateHash:legal.stateHash,actor,horizon,assumption:'own economy; no subsequent orders, captain movements or foreign responses',economy:local(s,p),rows};
}
module.exports={local,forecast};
