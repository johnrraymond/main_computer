import test from 'node:test'
import assert from 'node:assert/strict'
import {shutdownStep,shutdownBrowser} from './fa12_shutdown.mjs'
function evidence(){const rows=[];return {rows,options:{timeoutMs:25,mark:code=>rows.push(['stage',code]),record:(...r)=>rows.push(r)}}}
test('successful shutdown acknowledges browser only after close resolves',async()=>{
  const {rows,options}=evidence();let release
  const p=shutdownStep('browser',()=>new Promise(r=>release=r),{...options,timeoutMs:1000})
  await Promise.resolve();assert.deepEqual(rows,[['stage','shutdown-browser']]);release();await p
  assert.deepEqual(rows[1],['checkpoint','harness','shutdown-confirmed',{operation:'browser'}])
})
test('hung browser close produces a specific timeout and no success witness',async()=>{
  const {rows,options}=evidence();await assert.rejects(shutdownStep('browser',()=>new Promise(()=>{}),options),/FA12_SHUTDOWN_BROWSER_TIMEOUT/)
  assert.deepEqual(rows[1],['fault','harness','shutdown-step-failed',{operation:'browser',reason:'timeout'}]);assert.equal(rows.length,2)
})
test('shutdown still closes owned browser if observer fails and refuses success',async()=>{
  const {rows,options}=evidence();let closed=false
  await assert.rejects(shutdownBrowser({stop:()=>{throw Error('secret-error')}},{close:async()=>{closed=true}},options),/FA12_SHUTDOWN_OBSERVER_FAILED/)
  assert.ok(closed);assert.ok(!JSON.stringify(rows).includes('secret-error'));assert.deepEqual(rows.at(-1),['checkpoint','harness','shutdown-confirmed',{operation:'browser'}])
})
