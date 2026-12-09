/* B03 small-world adapter. Only initial topology and hypothesis dimensions change.
 * All action enumeration, execution, resource accounting and ticks remain SC07AB. */
'use strict';
const crypto=require('crypto');
const path=require('path');
const lab=path.resolve(process.argv[2]||path.join(__dirname,'../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'));
const L=require(path.join(lab,'lab.js')), S=require(path.join(lab,'planning.js')), B=require(path.join(lab,'foundry/competitive_authority.js'));
const sha=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const need=(x,m)=>{if(!x)throw Error(m);};
function start(seed,fixture={}){
  // Three capital-centred economies. All have energy production; resource
  // specializations force real tradeoffs. Rotate specializations by map seed.
  const s=B.fixture(seed,fixture), groups=[[0,1,2,5],[1,2,3,5],[0,1,4,5]], original=s.systems;
  const shift=((seed%3)+3)%3;
  s.polities=s.polities.slice(0,3);s.actors=s.actors.slice(0,18);s.systems=[];s.links=[];
  for(let p=0;p<3;p++)for(const k of groups[(p+shift)%3]){
    const n=L.copy(original[p*6+k]), j=s.systems.length%4, a=p*2*Math.PI/3+(j-1.5)*.13,rad=j===3?32:45+j*6;
    n.id=s.systems.length;n.x=rad*Math.cos(a);n.y=rad*Math.sin(a);s.systems.push(n);
  }
  function link(a,b){if(!L.adjacent(s,a,b))s.links.push({a:Math.min(a,b),b:Math.max(a,b),capacity:fixture.laneCapacity??8});}
  for(let p=0;p<3;p++){let b=p*4;for(let j=0;j<3;j++)link(b+j,b+3);link(b,b+1);link(b+1,b+2);let c=((p+1)%3)*4;link(b+3,c+3);link(b+2,c);}
  L.seal(s);validate(s);return s;
}
function validate(s){
  need(s.polities.length===3&&s.actors.length===18&&s.systems.length===12,'SMALL_MAP_DIMENSION_DRIFT');
  need(s.polities.every((p,i)=>p.id===i)&&s.actors.every((a,i)=>a.id===i&&a.p===Math.floor(i/6))&&s.systems.every((n,i)=>n.id===i&&Number.isInteger(n.owner)&&n.owner>=0&&n.owner<3),'SMALL_MAP_ID_DRIFT');
  need(s.links.every(l=>l.a>=0&&l.b<12&&l.a<l.b),'SMALL_MAP_LINK_DRIFT');L.invariants(s);
}
function hypothesis(v,variant){
  // The original fixed prior creates 36 systems. Remove the unused entities
  // BEFORE projecting or ticking; neither hidden live state nor extra actors
  // participate. All retained estimates come from SC07CD's observation prior.
  const h=S.hypothesis(v,variant);h.polities=h.polities.slice(0,3);h.actors=h.actors.slice(0,18);h.systems=h.systems.slice(0,12);
  L.seal(h);validate(h);return h;
}
function inspect(s,id){
  validate(s);const observation=L.observation(s,id),legal=L.actions(s,id),candidates=[];
  for(const order of legal){const outcomes=[];for(const variant of [0,1]){
    const h=hypothesis(observation,variant);
    need(L.actions(h,id).some(a=>L.key(a)===L.key(order)),'SMALL_MAP_PROJECTION_UNAVAILABLE '+JSON.stringify({turn:s.t,id,order,variant}));
    L.execute(h,id,order);L.tick(h);validate(h);const x=S.vector(L.observation(h,id));need(x.length===5&&x.every(Number.isFinite),'INVALID_PROJECTION');outcomes.push(x);
  }candidates.push({key:L.key(order),order,outcomes});}
  need(candidates.length>0&&new Set(candidates.map(c=>c.key)).size===candidates.length,'INVALID_CANDIDATE_SET');
  return {observation,observationHash:sha(observation),stateHash:sha(s),weights:S.weights(observation),current:S.vector(observation),candidates};
}
function dispatch(r){if(r.op==='start'){const state=start(r.seed,r.fixture);return {state,summary:B.summary(state)};}validate(r.state);if(r.op==='inspect')return inspect(r.state,r.actor);const x=B.dispatch(r);if(x.state)validate(x.state);return x;}
if(require.main===module){try{const req=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(dispatch(req)));}catch(e){console.error(e.stack);process.exitCode=1;}}
module.exports={start,validate,hypothesis,inspect,dispatch};
