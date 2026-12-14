'use strict';
// Rendering adapter only: native IDs/XYZ and lanes remain authoritative.
const path=require('node:path');
const scripts=path.resolve(__dirname,'../../game_projects/webgl-demo/web/scripts');
const U=require(path.join(scripts,'space-universe-runtime.js'));
const A=require(path.join(scripts,'space-astrometrics-runtime.js'));
function project(state){
  const systems=state.systems;
  if(!systems.length||systems.some(n=>![n.x,n.y,n.z].every(Number.isFinite)))throw Error('SC28A_MISSING_NATIVE_COORDINATES');
  const scale=Math.max(1,...systems.map(n=>Math.hypot(n.x,n.y,n.z)))*1.25;
  const ids=new Set(systems.map(n=>n.id));
  if(ids.size!==systems.length||state.links.some(l=>!ids.has(l.a)||!ids.has(l.b)))throw Error('SC28A_INVALID_TOPOLOGY');
  const id=n=>`sc-system-${n.id}`;
  const definition={schema:U.SCHEMA,definitionVersion:U.DEFINITION_VERSION,stateVersion:U.STATE_VERSION,model:U.MODEL,
    lightYearsPerHyperbolicUnit:1,secondsPerWorldTimeUnit:1,realtimeTimeScale:1,observerBodyId:'sc28a-observer',
    systemAnchors:systems.map(n=>({id:id(n),poincare:[n.x/scale,n.y/scale,n.z/scale]}))};
  const navigationDefinition={systems:systems.map(n=>({id:id(n),label:n.name,stars:[{id:`${id(n)}-marker`,label:n.name}]}))};
  const universe=U.create(definition,{projectId:'sc28a-smoke',navigationDefinition});
  const astro=A.create({projectId:'sc28a-smoke',universeRuntime:universe});
  const catalog=universe.snapshot().catalog;
  const observations=systems.filter(n=>n.kind==='capital').map(n=>{
    const v=astro.observe({navigationSnapshot:{currentSystemId:id(n)}});
    return {observerSystemId:n.id,stars:v.visibleObjects.map(o=>({catalogId:o.systemId,direction:o.direction,hyperbolicDistance:o.hyperbolicDistance}))};
  });
  return {schema:'sc28a.astrometric-projection.v1',coordinateStatus:'NORMALIZED_NATIVE_XYZ_VISUAL_ONLY',nativeScale:scale,
    physicalScaleQualified:false,travelLawChanged:false,systems:systems.map((n,i)=>({systemId:n.id,catalogId:id(n),nativeXYZ:[n.x,n.y,n.z],anchor:catalog[i].poincare,label:n.name})),links:state.links,observations};
}
module.exports={project};
if(require.main===module){let s='';process.stdin.setEncoding('utf8');process.stdin.on('data',x=>s+=x);process.stdin.on('end',()=>{try{process.stdout.write(JSON.stringify(project(JSON.parse(s))));}catch(e){console.error(e);process.exitCode=1;}});}
