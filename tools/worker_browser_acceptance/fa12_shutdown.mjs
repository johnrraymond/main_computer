// Each shutdown operation has its own deadline and durable before/after witness.
// Never treat page-close events (or a requested browser close) as confirmation.
import {event,stage} from './fa12_observer.mjs'

const operations = new Set(['observer','browser','http-server','profile'])
export async function shutdownStep(operation, action, {timeoutMs=12000, mark=stage, record=event}={}) {
  if(!operations.has(operation))throw Error('FA12_UNKNOWN_SHUTDOWN_OPERATION')
  mark('shutdown-'+operation)
  let timer, expired=false
  try {
    await Promise.race([
      Promise.resolve().then(action),
      new Promise((_,reject)=>{timer=setTimeout(()=>{expired=true;reject(Error('FA12_SHUTDOWN_DEADLINE'))},timeoutMs)})
    ])
    record('checkpoint','harness','shutdown-confirmed',{operation})
  } catch {
    record('fault','harness','shutdown-step-failed',{operation,reason:expired?'timeout':'operation-failed'})
    throw Error('FA12_SHUTDOWN_'+operation.toUpperCase().replaceAll('-','_')+(expired?'_TIMEOUT':'_FAILED'))
  } finally {clearTimeout(timer)}
}

export async function shutdownBrowser(observer, context, options={}) {
  let firstError=null
  // If observer shutdown fails, still attempt to close this owned context.
  // A later successful browser close never erases the earlier failure.
  for(const [operation,action] of [
    ['observer',()=>observer?.stop()],
    ['browser',()=>context?.close({reason:'FA12 controlled shutdown'})]
  ]) {
    try {await shutdownStep(operation,action,options)} catch(error) {firstError??=error}
  }
  if(firstError)throw firstError
}
