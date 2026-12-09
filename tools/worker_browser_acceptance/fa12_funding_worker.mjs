import {parentPort,workerData} from 'node:worker_threads'
import {ensureCaptainWorkCycleFunding} from './worker_work_cycle.mjs'
// Existing authority; only move the blocking subprocess waits off the browser
// observer's event loop. No retries or additional financial permission.
try{
  const result=ensureCaptainWorkCycleFunding({...workerData,onEvidence:row=>parentPort.postMessage({type:'progress',row})})
  parentPort.postMessage({type:'result',row:result})
}catch{parentPort.postMessage({type:'error'})}
