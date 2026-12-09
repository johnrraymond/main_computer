// Native port contract: the UI must only read the submitted operation after approval.
'use strict';
const assert=require('node:assert/strict');
require('../main_computer/web/applications/scripts/mcel-revision-control-ports.js');
const pid='1'.repeat(32),other='2'.repeat(32),planId='3'.repeat(32),opId='4'.repeat(32),oid='5'.repeat(40),digest='6'.repeat(64);
const project={id:pid,name:'main_computer',path:'checkout',version:12,locked:false};
const head={head_oid:oid,branch:'main',head_state:'attached'};
const targets={origin:'github.com/example/main_computer','local-gitea':'localhost:3000/local/main_computer'};
let phase='queued',requests=[],confirm=true;
const receipts={origin:{state:'succeeded',receipt:{verified:true,already_synchronized:true,new_oid:oid,outgoing_count:0}},'local-gitea':{state:'succeeded',receipt:{verified:true,new_oid:oid,outgoing_count:179}}};
const operation=()=>({id:opId,plan_id:planId,project_id:pid,state:phase,...(phase==='queued'?{}:phase==='running'?{destinations:{origin:receipts.origin,'local-gitea':{state:'running'}}}:{destinations:receipts,receipt:{kind:'publish_all',verified:true,destinations:receipts}})});
function response(value){return {ok:true,status:200,json:async()=>({ok:true,...value})};}
async function fetcher(path,options){
 requests.push({path,method:options.method,body:options.body&&JSON.parse(options.body)});
 if(path.endsWith('/workspace'))return response({project:path.includes(other)?{...project,id:other}:project,head,repository:{supported:true},production_write_scope:true});
 if(path.endsWith('/remotes'))return response({project,head,remotes:Object.entries(targets).map(([name,destination])=>({name,preflight_supported:true,push:[{destination}]}))});
 if(path.endsWith('/intents')){
  const b=JSON.parse(options.body);assert.deepEqual(b,{kind:'publish_all',project_id:pid,expected_version:12,branch:'main',revision:oid,destinations:targets});
  return response({plan:{...b,id:planId,digest,expires_at:Date.now()/1000+900,evidence:{destinations:{}},effects:{remote_mutation:true}}});
 }
 if(path.endsWith('/execute')){assert.equal(JSON.parse(options.body).digest,digest);return response({operation:operation()});}
 if(path.includes('/operation-list'))return response({project_id:path.includes(other)?other:pid,operations:path.includes(other)?[]:[{id:opId,kind:'publish_all',state:phase}]});
 if(path.endsWith('/operations/'+opId))return response({operation:operation()});
 throw Error('Unexpected route '+path);
}
const port=global.McelRevisionControlPorts.create({fetcher,confirm:()=>confirm,randomKey:()=> 'idempotency-test-key'});
function invoke(name,projectId=pid,risk='external-read'){
 return port.invoke({appId:'revision-control',intentId:'intent:'+name,effectId:'effect:'+name+'.request',capabilityId:'capability:revision-'+(risk==='consequential'?'executor':'observer'),operation:name,runtimeMethod:name.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),risk,arguments:{project:projectId}});
}
(async()=>{
 assert(port.beforeCollectionSelection('intent:choose-project',pid,''));await invoke('read-context');
 const review=await invoke('publish-all');assert.equal(review.status,'REVIEWED');assert.equal(requests.filter(x=>x.path.endsWith('/execute')).length,0);
 confirm=false;await assert.rejects(invoke('approve-plan',pid,'consequential'),/Approval declined/);assert.equal(requests.filter(x=>x.path.endsWith('/execute')).length,0);
 confirm=true;const submission=await invoke('approve-plan',pid,'consequential');assert.equal(submission.operation,opId);assert.equal(submission.status,"SUBMITTED");assert.equal(submission.scope,"remote-publish");assert(port.needsOperationRefresh());
 let text=await invoke('refresh-operation-result');assert.equal(text.phase,'queued');assert(text.observation.includes('Automatically refreshing'));
 phase='running';text=await invoke('refresh-operation-result');assert.equal(text.phase,'running');assert(text.origin.includes('Already synchronized'));assert.equal(text.gitea,'Running');
 phase='succeeded';text=await invoke('refresh-operation-result');assert.equal(text.gitea,'Succeeded · verified · 179 commits');assert.equal(text.revision,oid);assert.equal(text.phase,'succeeded');assert(!port.needsOperationRefresh());
 assert.equal(requests.filter(x=>x.method==='POST').length,2);assert.equal(requests.filter(x=>x.path.endsWith('/execute')).length,1);
 assert(port.beforeCollectionSelection('intent:choose-project',other,pid));await invoke('read-context',other);text=await invoke('refresh-operation-result',other);assert.equal(text.phase,'none');assert.equal(text.operation,'');assert(!port.needsOperationRefresh());
 assert(port.beforeCollectionSelection('intent:choose-project',pid,other));await invoke('read-context');text=await invoke('refresh-operation-result');assert.equal(text.phase,'succeeded');assert.equal(text.operation,opId);assert(text.observation.includes('not a live synchronization check'));assert(!port.needsOperationRefresh());
 port.dispose();assert.equal(requests.filter(x=>x.method==='POST').length,2);
 console.log('MAIN02D native port progress and reopen PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
