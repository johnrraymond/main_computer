/* GS04A: project archived states through the focal actor's existing observation law. */
'use strict';
const path=require('path');
const L=require(path.join(path.resolve(process.argv[2]),'lab.js'));
const fields=['owner','capacity','stock','fleet','damage','population','project','blockaded','observedAt','verified'];
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function delta(a,b){
 const out={systems:[],polity:{},self:{},relations:{}};
 for(const n of b.systems){const old=a.systems.find(x=>x.id===n.id);if(!old)throw Error('SYSTEM_ID_DRIFT');const changes={};for(const k of fields)if(!same(old[k],n[k]))changes[k]=[old[k],n[k]];if(Object.keys(changes).length)out.systems.push({id:n.id,changes});}
 for(const k of Object.keys(b.polity).sort())if(!same(a.polity[k],b.polity[k]))out.polity[k]=[a.polity[k],b.polity[k]];
 for(const k of ['credits','loyalty','objective'])if(!same(a.actor[k],b.actor[k]))out.self[k]=[a.actor[k],b.actor[k]];
 for(const k of ['pacts','offers','tradeOffers','orders','routes','transportUsed'])if(!same(a[k],b[k]))out.relations[k]=[a[k],b[k]];
 return out;
}
function history(actor,frames){
 return frames.map(f=>({role:['ruler','industry','military','civic','intelligence','commerce'][f.actor%6],changes:delta(L.observation(f.before,actor),L.observation(f.after,actor))}));
}
if(require.main===module){const r=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(history(r.actor,r.frames)));}
module.exports={delta,history};
