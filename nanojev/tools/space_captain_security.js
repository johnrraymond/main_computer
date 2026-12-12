'use strict';
// SC18: bounded SC17L security integrated with the existing SC14B planner.
const path=require('path'),assert=require('node:assert/strict');
const L=require(path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'));
const M=require('./sc13a_expanded_game.js'),B=require('./sc14b_network_trade.js');
const key=L.key;
function world(v,acted,bound){const h=M.hypoth(v,1,acted),p=v.actor.p,caps=v.systems.filter(n=>n.owner===p&&n.kind==='capital').map(n=>n.id);const frontier=v.systems.filter(n=>caps.some(i=>L.adjacent(v,i,n.id))&&n.owner!==p);for(const n of frontier){let age=n.observedAt===null?null:v.t-n.observedAt;h.systems[n.id].fleet=n.verified&&age===0?n.fleet:n.verified?Math.max(0,n.fleet)+2*age:Math.max(bound,n.fleet??0);h.polities[n.owner].technology=3;}L.seal(h);return {h,caps,p,frontier:frontier.map(n=>n.id)};}
// Independent staging branches and joint direct raid/attack/breach branches; stop at next own military activation.
// Other institutions wait. This is a bounded threat envelope, not a guarantee.
function risk(root,own,q,caps,stats){const p=root.actors[own].p, coalition=Array.isArray(q), qs=coalition?q:[q], rulers=new Set(qs.map(z=>L.id(z,'ruler'))), mils=new Set(qs.map(z=>L.id(z,'military')));let witness=null;
 function walk(s,steps,seq){if(caps.some(i=>s.systems[i].owner!==p)){witness??=seq;return 0;}assert(steps<40);let id=M.schedule(s)[s.acted.length];if(id===undefined){L.tick(s);M.validate(s);stats.ticks++;return walk(s,steps+1,seq);}if(id===own)return 1;
 let legal=L.actions(s,id),as=[legal[0]];const near=i=>caps.some(c=>L.adjacent(s,c,i));
 if(rulers.has(id))as=legal.filter(a=>a.k==='wait'||a.k==='break'&&a.j===p);
 if(mils.has(id))as=legal.filter(a=>a.k==='wait'||a.k==='attack'&&(caps.includes(a.j)||!coalition&&near(a.j))||a.k==='raid'&&caps.includes(a.j)||!coalition&&(a.k==='move'&&near(a.j)||a.k==='recruit'&&near(a.i))); 
 if(!rulers.has(id)&&!mils.has(id)){L.execute(s,id,as[0]);stats.orders++;return walk(s,steps+1,seq);}
 for(const a of as){let x=L.copy(s);L.execute(x,id,a);stats.orders++;if(!walk(x,steps+1,[...seq,{actor:id,key:key(a)}]))return 0;}return 1;
 }const safe=walk(L.copy(root),0,[]);return {q,safe,witness};}
function envelope(v,acted,legal,bound){const {h,caps,frontier,p}=world(v,acted,bound),stats={orders:0,ticks:0};if(!caps.length)return {rows:legal.map((a,i)=>({i,key:key(a),losses:0,risks:[]})),stats};const qs=[...new Set(frontier.map(i=>h.systems[i].owner))];const rows=legal.map((a,i)=>{const x=L.copy(h);assert(L.actions(x,v.actor.id).some(z=>key(z)===key(a)),"SECURITY_ROOT_NOT_LEGAL");L.execute(x,v.actor.id,a);stats.orders++;const risks=qs.map(q=>risk(x,v.actor.id,q,caps,stats));const joint=qs.length>1?risk(x,v.actor.id,qs,caps,stats):null;return {i,key:key(a),losses:risks.filter(r=>!r.safe).length,jointLoss:joint&&!joint.safe?1:0,joint,risks};});return {rows,stats,caps,qs,bound};}

function tier(rows){const joint=Math.min(...rows.map(r=>r.jointLoss??0)),best=rows.filter(r=>(r.jointLoss??0)===joint),loss=Math.min(...best.map(r=>r.losses));return best.filter(r=>r.losses===loss).map(r=>r.i);}
function plan(s,id,variant,capitalIDs,width){
 const p=B.plan(s,id,variant,capitalIDs,width),v=L.observation(s,id);
 p.originalIndices=p.selection.indices.slice();p.security=null;
 if(v.actor.role!=='military'||!v.systems.some(n=>n.owner===v.actor.p&&n.kind==='capital'))return p;
 p.security=envelope(v,s.acted,L.actions(s,id),12);const allowed=tier(p.security.rows);
 // Preserve the ordinary search budget unless the entire best tier was missed.
 if(!p.originalIndices.some(i=>allowed.includes(i)))for(const i of allowed.slice().sort((a,b)=>p.short[b]-p.short[a]||a-b).slice(0,2)){
 const paths=[0,1].map(k=>B.trace(M.hypoth(v,k,s.acted),id,p.keys[i],variant,k,capitalIDs)),scores=paths.map(x=>x.score);
 p.deep.push({index:i,paths,score:.25*(scores[0]+scores[1])+.5*Math.min(...scores),nomination:'security'});p.selection.indices.push(i);p.selection.reason[i]='security';}
 return p;
}
function run(r){assert.equal(r.variant,'current');assert.equal(r.op,'plan');return plan(r.state,r.actor,r.variant,r.capitalIDs,r.width);}
if(require.main===module){try{process.stdout.write(JSON.stringify(run(JSON.parse(require('fs').readFileSync(0,'utf8')))));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={world,risk,envelope,tier,plan,run};
