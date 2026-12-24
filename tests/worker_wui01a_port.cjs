"use strict";
const assert=require("node:assert/strict");
require(process.argv[2]);
const deferred=()=>{let resolve; const promise=new Promise(r=>resolve=r);return {resolve,promise};};
const lifecycle=(phase,revision)=>({phase,revision,canStart:!["RUNNING","CANCELLING"].includes(phase),
  canCancel:phase==="RUNNING",progressSummary:phase});
let life=lifecycle("IDLE",1), delayedRead=null, startReply=deferred(), startEntered=deferred();
const reply=data=>({ok:true,status:200,json:async()=>data});
const observation=()=>({ok:true,schema:"mcel.worker.observation.v1",hubChoice:"none",
  destinations:[{network:"none",label:"None"},{network:"testnet",label:"Testnet"}],
  destination:{selectedNetwork:"none",connectionStatus:"disconnected",hub:"",chainId:"",
    requestedRing:"3",assignedRing:"",entitledRing:"",availableRings:"",ringEntitlementState:"NO_MSK",workerId:"",
    explanation:"",slhEnrollment:"NOT_APPLICABLE"},
  slhTarget:{hubUrl:"",authenticationState:"NOT_VERIFIED"},
  runtime:{state:"READY",phase:"not_accepting",reason:"",activeJobs:0,allowedToAccept:false},
  policy:{sellerEnabled:false,availabilityMode:"totally_idle",remoteEnabled:false,remoteMode:"never"},
  calibrationLifecycle:{...life},calibrationDial:{}});
const requests=[];
const fetcher=async (url,opts)=>{
  if(url.endsWith("/mcel-observation")){
    const data=observation();
    if(delayedRead){const hold=delayedRead;delayedRead=null;await hold.promise;}
    return reply(data);
  }
  assert(url.endsWith("/calibration"));
  const body=JSON.parse(opts.body); requests.push(body);
  if(body.expectedRevision!==life.revision)return reply({ok:true,started:false,cancelled:false,state:"STALE_OBSERVATION",calibrationLifecycle:life});
  if(body.action==="calibrate" && life.canStart){
    life=lifecycle("RUNNING",2);
    const captured={...life};startEntered.resolve();
    await startReply.promise;
    return reply({ok:true,started:true,state:"RUNNING",calibrationLifecycle:captured});
  }
  if(body.action==="cancel" && life.canCancel){
    life=lifecycle("CANCELLING",3);
    return reply({ok:true,cancelled:true,state:"CANCELLING",calibrationLifecycle:life});
  }
  throw Error("unexpected operation");
};
const port=McelSemanticWorkerPorts.create({appId:"worker",fetcher});
const request=(name,cap,operation,method,risk,args={})=>({appId:"worker",
  intentId:"intent:"+name,effectId:"effect:"+name+".request",capabilityId:"capability:"+cap,
  operation,runtimeMethod:method,risk,arguments:args});
const progress=request("refresh-calibration-progress","worker-observer","calibration-progress","observeWorkerCalibrationProgress","external-read");
const command=(cancel,row)=>request(cancel?"cancel-calibration":"calibrate-worker","worker-calibration-control",
  cancel?"cancel":"calibrate",cancel?"cancelWorkerCalibration":"runWorkerCalibration","consequential",{lifecycle:row});
(async()=>{
  const idle=await port.invoke(progress);
  assert(port.authorize(command(false,idle)));
  assert(!port.authorize(command(true,idle)));
  const hold=deferred(); delayedRead=hold;
  const older=port.invoke(progress);
  const stale=assert.rejects(older,/calibration-observation-stale/);
  const start=port.invoke(command(false,idle));
  await startEntered.promise;
  const running=await port.invoke(progress);
  assert.equal(running.phase,"RUNNING");
  // Cancel while the original POST is still unresolved, not merely after it
  // returns. The backend's admitted revision, not optimistic UI, authorizes it.
  assert.equal(await port.invoke(command(true,running)),true);
  assert.deepEqual(requests,[{action:"calibrate",expectedRevision:1},{action:"cancel",expectedRevision:2}]);
  const cancelling=await port.invoke(progress);
  assert.equal(cancelling.phase,"CANCELLING");
  assert(!port.authorize(command(false,cancelling)));
  assert(!port.authorize(command(true,cancelling)));
  hold.resolve();await stale;
  startReply.resolve();assert.equal(await start,true);
  assert.equal((await port.invoke(progress)).phase,"CANCELLING");
  await assert.rejects(port.invoke(command(true,running)),/calibration-command-refused/);
  // Also exercise stale rejection at the runtime's actual stageCommit boundary:
  // an old reply was validated before a fresher observation settled.
  let commit;
  await port.invoke(progress,{stageCommit:fn=>{commit=fn;}});
  life=lifecycle("CANCELED",4);
  assert.equal((await port.invoke(progress)).phase,"CANCELED");
  assert.throws(commit,/calibration-observation-stale/);
  assert(port.authorize(command(false,life)));
  console.log("PASS: concurrent cancel, revision-bound commands, stale response rejection");
})().catch(e=>{console.error(e);process.exitCode=1;});
