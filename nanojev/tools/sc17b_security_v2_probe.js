'use strict';
// SC17B experimental wrapper. Never pass private live state into threat estimates.
const path=require('path'), assert=require('node:assert/strict'),readline=require('readline');
const base=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(base,'lab.js')),P=require(path.join(base,'policy.js'));
const D=require('./sc17a_competitive_probe.js'),M=require('./sc13a_expanded_game.js'),B=require('./sc14b_network_trade.js');
function threats(v,bound=12){const p=v.actor.p, rows=[];for(const c of v.systems.filter(n=>n.owner===p&&n.kind==='capital'))for(const n of v.systems){if(n.owner===p||!L.adjacent(v,c.id,n.id)||v.pacts[L.pair(p,n.owner)]>v.t)continue;
 const age=n.observedAt===null?null:v.t-n.observedAt, fresh=n.verified&&age===0;
 const fleet=fresh?n.fleet:n.verified?Math.max(0,n.fleet)+2*age:Math.max(bound,n.fleet??0);
 const strength=Math.floor(fleet/2)*1.6,loss=Math.max(1,Math.floor(strength/2));
 rows.push({capital:c.id,source:n.id,rival:n.owner,fleet,age,verified:n.verified,fresh,strength,loss,capitalFleet:c.fleet,possibleCapture:fleet>=4&&strength>c.fleet*(1+.2*v.polity.technology)&&loss>=c.fleet&&fleet-Math.floor(Math.min(Math.floor(fleet/2),Math.max(1,Math.ceil(c.fleet*(1+.2*v.polity.technology)/2))))>=2});}
 return rows;}
function envelope(v,acted,legal,bound){const rows=threats(v,bound),p=v.actor.p,cap=v.systems.filter(n=>n.owner===p&&n.kind==='capital').map(n=>n.id),h=M.hypoth(v,1,acted);
 // Unverified strength is an explicit sensitivity prior, not a physical bound.
 for(const r of rows){h.systems[r.source].fleet=r.fleet;h.polities[r.rival].technology=3;}
 L.seal(h);const rivals=[...new Set(rows.map(r=>r.rival))].map(p=>L.id(p,'military')).filter(id=>!acted.includes(id)).sort((a,b)=>M.schedule(h).indexOf(a)-M.schedule(h).indexOf(b));
 function worst(s,k,actors){if(k===actors.length)return cap.filter(i=>s.systems[i].owner===p).length;const id=actors[k];const aa=L.actions(s,id).filter(a=>a.k==='wait'||a.k==='attack'&&cap.includes(a.j)&&s.systems[a.j].owner===p);let min=cap.length;for(const a of aa){const x=L.copy(s);L.execute(x,id,a);L.invariants(x);min=Math.min(min,worst(x,k+1,actors));}return min;}
 const results=legal.map((a,index)=>{const x=L.copy(h);assert(L.actions(x,v.actor.id).some(z=>L.key(z)===L.key(a)));L.execute(x,v.actor.id,a);L.invariants(x);const single=rivals.map(id=>worst(x,0,[id]));return {index,key:L.key(a),held:worst(x,0,rivals),singleWorst:Math.min(cap.length,...single),singleLosses:single.filter(y=>y<cap.length).length};});
 return {scope:'same-turn separate and combined direct attacks, no intervening nonmilitary orders, observation-only prior; not full minimax',bound,capitals:cap,threats:rows,rivals,results};}
function plan(s,id,flags,bound){const v=L.observation(s,id),legal=L.actions(s,id),keys=legal.map(L.key),caps=v.systems.filter(n=>n.kind==='capital'&&Math.floor(n.id/6)===v.actor.p).map(n=>n.id);
 const p=D.plan(s,id,flags.includes('B'));let security=null,eligible=null,forcedRecon=null;
 if(flags.includes('A')&&v.actor.role==='intelligence'){
 const candidates=threats(v,bound).filter(r=>!r.fresh).map(r=>({...r,index:keys.indexOf(L.key({k:'recon',i:r.source})),priority:(r.age===null||!r.verified?4:Math.min(4,r.age))*(r.loss/Math.max(1,r.capitalFleet))})).filter(r=>r.index>=0&&r.priority>0).sort((a,b)=>b.priority-a.priority||a.source-b.source);
 if(candidates.length)forcedRecon=candidates[0];}
 if(flags.includes('C')&&v.actor.role==='military'&&v.systems.some(n=>n.owner===v.actor.p&&n.kind==='capital')){
 security=envelope(v,s.acted,legal,bound);const risk=r=>[r.held,r.singleWorst,-r.singleLosses]; const cmp=(a,b)=>a[0]-b[0]||a[1]-b[1]||a[2]-b[2]; const best=security.results.map(risk).sort((a,b)=>cmp(b,a))[0];
 if(security.results.some(r=>cmp(risk(r),best)<0)){eligible=security.results.filter(r=>cmp(risk(r),best)===0).map(r=>r.index);}
 }
 // Preserve ordinary finalists. Nominate up to two safe actions if none are represented;
 // also nominate the threat-sensitive recon for a scored comparison.
 const extra=[];if(eligible&&!p.selection.indices.some(i=>eligible.includes(i)))extra.push(...eligible.slice().sort((a,b)=>p.short[b]-p.short[a]||a-b).slice(0,2));
 if(forcedRecon&&!p.selection.indices.includes(forcedRecon.index))extra.push(forcedRecon.index);
 const orig=P.choose;if(flags.includes('B'))P.choose=(view,a,mode)=>mode==='mobilization'?D.objective(view,a,'expansion',v.actor.p):orig(view,a,mode);
 try{for(const i of [...new Set(extra)]){const paths=[0,1].map(k=>B.trace(M.hypoth(v,k,s.acted),id,keys[i],'current',k,caps)),scores=paths.map(x=>x.score);p.deep.push({index:i,paths,score:.25*(scores[0]+scores[1])+.5*Math.min(...scores),nomination:'security-opportunity'});p.selection.indices.push(i);p.selection.reason[i]='security-opportunity';}}finally{P.choose=orig;}
 return {...p,security,securityEligible:eligible,forcedRecon};}
function dispatch(r){if(r.op==='plan')return plan(r.state,r.actor,r.flags||'',r.bound??12);if(r.op==='envelope'){const v=L.observation(r.state,r.actor);return envelope(v,r.state.acted,L.actions(r.state,r.actor),r.bound??12);}return D.dispatch(r);}
if(require.main===module){const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});rl.on('line',line=>{try{console.log(JSON.stringify({ok:true,result:dispatch(JSON.parse(line))}));}catch(e){console.log(JSON.stringify({ok:false,error:e.stack}));}});}
module.exports={dispatch,threats,envelope,plan};
