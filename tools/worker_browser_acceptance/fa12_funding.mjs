import {Worker} from 'node:worker_threads'
import {event} from './fa12_observer.mjs'
export function observedFunding({onEvidence=()=>{},...options}){
  return new Promise((resolve,reject)=>{
    const worker=new Worker(new URL('./fa12_funding_worker.mjs',import.meta.url),{workerData:options})
    let done=false
    const fail=()=>{if(!done){done=true;reject(Error('FA12_FUNDING_WORKER_UNVERIFIED'))}}
    worker.on('message',message=>{
      if(done)return
      if(message.type==='error')return fail()
      if(message.type==='progress'||message.type==='result'){
        const row=message.row
        event('ledger','hub','captain-funding',{verified:row.funding?.verified===true,available:row.funding?.availableCreditWei??null,required:row.funding?.requiredCreditWei??null,status:row.replenishment?.status??'unknown'})
        onEvidence(row)
        if(message.type==='result'){done=true;resolve(row)}
      }
    })
    worker.on('error',fail);worker.on('exit',()=>{if(!done)fail()})
  })
}
