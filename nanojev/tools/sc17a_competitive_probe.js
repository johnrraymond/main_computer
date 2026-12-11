'use strict';
// Experimental opponent policies; native game law and historical planner unchanged.
const path=require('path'),assert=require('node:assert/strict'),crypto=require('crypto'),readline=require('readline');
const base=path.resolve(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');
const L=require(path.join(base,'lab.js')),P=require(path.join(base,'policy.js')),A=require('./sc13a_expanded_game.js'),B=require('./sc14b_network_trade.js'),S=require(path.join(base,'foundry/competitive_authority.js'));
const sha=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const contact=(v,n,p)=>v.links.some(l=>(l.a===n.id&&v.systems[l.b].owner===p)||(l.b===n.id&&v.systems[l.a].owner===p));
const border=(v,n)=>v.systems.some(m=>m.owner!==v.actor.p&&contact(v,n,m.owner));
const est=n=>n.fleet??(n.kind==='capital'?4:2);
function objective(v,legal,mode,target=null){
 const role=v.actor.role;
 const score=a=>{const n=v.systems[a.i],m=v.systems[a.j],x=P.score(v,a,['expansion','deception'].includes(mode)?'mobilization':'institutional');
  if(['expansion','deception'].includes(mode)){
   if(role==='military'){
    if(['attack','raid'].includes(a.k)){
      if(target!==null&&m.owner!==target)return -100;
      const strength=Math.floor(n.fleet/2)*(1+.2*v.polity.technology),enemy=est(m),margin=strength-enemy;
      if(a.k==='attack')return margin>0&&Math.floor(strength/2)>=enemy&&n.fleet>=4?65+margin+8*(m.kind==='capital'):-20+margin;
      return 30+6*Number(['reactor','capital'].includes(m.kind))+3*(m.kind==='fabricator')-2*Number(n.stock.energy<6);
    }
    if(a.k==='recruit')return 15+8*Number(target===null?border(v,n):contact(v,n,target))-Math.max(0,8-n.stock.energy)*3;
    if(a.k==='move')return 10+10*Number(target===null?border(v,m):contact(v,m,target))-8*Number(border(v,n))-Math.max(0,6-m.stock.energy)*3;
   }
   if(role==='ruler'){
    if(['offer','accept'].includes(a.k)&&(target===null||a.j===target))return -12;
    if(a.k==='break'&&(target===null||a.j===target))return mode==='expansion'?8:4;
   }
   if(role==='intelligence'&&mode==='deception'&&a.k==='decoy')return 35;
  }
  if(mode==='defense'){
   if(role==='military'&&['attack','raid'].includes(a.k))return -100;
   if(a.k==='recruit')return 5+12*Number(border(v,n))-Math.max(0,10-n.stock.energy)*2;
   if(a.k==='move')return 2+12*Number(border(v,m))-10*Number(border(v,n));
   if(['offer','accept'].includes(a.k))return 20;
   if(a.k==='break')return -100;
  }
  if(mode==='commerce'){
   if(['attack','raid','break'].includes(a.k))return -100;
   if(['offer','accept'].includes(a.k))return 22;
   if(a.k==='trade'){
     const demand=(L.recipes[m.kind].in[a.g]||0)*m.capacity+(a.g==='food'&&m.kind==='capital'?2:0);
     const surplus=n.stock[a.g]-4-2*(L.recipes[n.kind].in[a.g]||0)-(a.g==='energy'?1:0);
     return demand>0&&surplus>=0?15+demand:-10;
   }
   if(a.k==='accept-trade')return m.stock[a.g]<2*(L.recipes[m.kind].in[a.g]||0)*m.capacity?20:-3;
  }
  return x;
 };
 return legal.map(a=>({a,s:score(a)})).sort((a,b)=>b.s-a.s||L.key(a.a).localeCompare(L.key(b.a)))[0].a;
}
function start(seed){const s=A.start(seed);for(const n of s.systems){if(s.links.some(l=>(l.a===n.id&&s.systems[l.b].owner!==n.owner)||(l.b===n.id&&s.systems[l.a].owner!==n.owner))){n.stock.energy+=8;n.fleet=n.owner===1?(n.kind==='capital'?12:8):(n.kind==='capital'?6:3);}}L.seal(s);A.validate(s);return s;}
function plan(s,id,stress){const caps=s.systems.filter(n=>n.kind==='capital'&&Math.floor(n.id/6)===s.actors[id].p).map(n=>n.id),orig=P.choose;
 // Only replace the existing noncooperative foreign continuation policy.
 if(stress)P.choose=(v,legal,mode)=>mode==='mobilization'?objective(v,legal,'expansion',s.actors[id].p):orig(v,legal,mode);
 try{return B.plan(s,id,'current',caps,4);}finally{P.choose=orig;}}
function dispatch(r){switch(r.op){case 'start':return start(r.seed);case 'plan':return plan(r.state,r.actor,r.stress);case 'opponent':return objective(L.observation(r.state,r.actor),L.actions(r.state,r.actor),r.mode,r.target??null);case 'view':return L.observation(r.state,r.actor);case 'legal':return L.actions(r.state,r.actor);case 'apply':{const s=r.state;A.validate(s);assert.equal(A.schedule(s)[s.acted.length],r.actor);const a=L.actions(s,r.actor).find(a=>L.key(a)===r.key);assert(a,'illegal '+r.key);const before=sha(s);L.execute(s,r.actor,a);A.validate(s);return {state:s,receipt:{before,after:sha(s),actor:r.actor,key:r.key,order:a}};}case 'tick':{const s=r.state;assert.equal(s.acted.length,18);L.tick(s);A.validate(s);return {state:s,hash:sha(s),summary:S.summary(s)};}default:throw Error(r.op);}}
if(require.main===module){const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});rl.on('line',line=>{try{console.log(JSON.stringify({ok:true,result:dispatch(JSON.parse(line))}));}catch(e){console.log(JSON.stringify({ok:false,error:e.stack}));}});}
module.exports={dispatch,objective,start,plan};
