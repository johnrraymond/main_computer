import test from 'node:test'
import assert from 'node:assert/strict'
import {classifyUrl,endpoint} from './fa12_observer.mjs'
import {declineMetrics} from './metamask_onboarding.mjs'

test('URL categories cannot disclose tokens or address fragments',()=>{
  assert.equal(classifyUrl('chrome-extension://'+ 'a'.repeat(32)+'/notification.html#secret'),'metamask-notification')
  assert.equal(endpoint('https://dev.main-computer.localhost:8875/api/applications/worker/settings?token=secret'),'worker-settings')
  assert.equal(endpoint('https://testnet-hub.greatlibrary.io/api/hub/v1/requests/secret'),'hub-testnet')
})
function consentPage({heading=true,enabled=true,known=false}={}){
  let clicks=0
  const visible=(isVisible)=>({first(){return this},isVisible:async()=>isVisible,isEnabled:async()=>enabled,click:async()=>{clicks++}})
  return {url:()=>`chrome-extension://${'a'.repeat(32)}/home.html`,locator:s=>visible(known&&s.includes('metametrics-no-thanks')),getByText:r=>visible(heading&&r.test('Help improve MetaMask')),getByRole:(role,{name})=>visible(role==='button'&&name.test("No, don't send data")),clicks:()=>clicks}
}
test('new consent wording is explicitly opted out',async()=>{const p=consentPage();assert.equal(await declineMetrics(p),true);assert.equal(p.clicks(),1)})
test('generic decline without consent context never clicked',async()=>{const p=consentPage({heading:false});assert.equal(await declineMetrics(p),false);assert.equal(p.clicks(),0)})
test('disabled consent does not get force clicked',async()=>{const p=consentPage({enabled:false});assert.equal(await declineMetrics(p),false);assert.equal(p.clicks(),0)})

// Replay the actual failed preflight's timing (ms), including navigation
// away from home.html and three unavailable samples. The old counter killed
// this run at 22704ms; this state machine requires elapsed loss instead.
import {CoverageWatch,routeCategory,observationError} from './fa12_observer.mjs'
test('FA12B recorded startup navigation gap does not kill onboarding',()=>{
  const w=new CoverageWatch();w.expect('metamask')
  assert.deepEqual(w.update(new Set(['metamask']),18627),[])
  const first=w.update(new Set(),19453)
  assert.deepEqual(first,[{code:'coverage-interrupted',surface:'metamask',elapsed:0}])
  for(const ms of [20439,22703,23464,35000])assert.deepEqual(w.update(new Set(),ms),[])
  assert.deepEqual(w.update(new Set(['metamask']),36000),[{code:'coverage-restored',surface:'metamask',elapsed:16547}])
})
test('persistent startup loss is terminal exactly once, independent of sample frequency',()=>{
  const w=new CoverageWatch();w.expect('metamask');w.update(new Set(),100)
  for(let i=0;i<100;i++)assert.deepEqual(w.update(new Set(),200+i),[])
  assert.deepEqual(w.update(new Set(),25100),[{code:'coverage-lost',surface:'metamask',elapsed:25000}])
  assert.deepEqual(w.update(new Set(),26000),[])
})
test('required app coverage is independent of other successful renderers and uses stricter deadline',()=>{
  const w=new CoverageWatch();w.require('wallet');w.require('worker');w.require('metamask')
  w.update(new Set(['wallet','worker','metamask']),100)
  w.update(new Set(['worker','metamask']),200)
  assert.deepEqual(w.update(new Set(['worker','metamask']),12199),[])
  assert.deepEqual(w.update(new Set(['worker','metamask']),12200),[{code:'coverage-lost',surface:'wallet',elapsed:12000}])
  w.release();assert.deepEqual(w.update(new Set(),99999),[])
})
test('route and renderer failure categories reveal no raw credentials or fragments',()=>{
  const base='chrome-extension://'+ 'a'.repeat(32)+'/home.html'
  assert.equal(routeCategory(base+'#/onboarding/welcome?token=secret'),'onboarding-welcome')
  assert.equal(routeCategory('chrome-error://chromewebdata/?password=secret'),'browser-error-page')
  assert.equal(routeCategory(base+'#/secret-value'),'extension-other-route')
  assert.equal(observationError(Error('Execution context was destroyed, token=secret')),'navigation-context-replaced')
  assert.equal(observationError(Error('locator failed with secret phrase')),'unclassified-probe-error')
})

import {probeIsolatedRenderer,probeExtensionRenderer} from './fa12_observer.mjs'
const extensionUrl='chrome-extension://'+ 'a'.repeat(32)+'/home.html#/onboarding/welcome'
const safeSnapshot={ready:'complete',visible:true,controls:{finish:{enabled:1}},anchors:[],passwordFields:0,phraseFields:0}
function isolatedFixture({result={result:{value:{status:'observed',snapshot:safeSnapshot}}},fail='',url=extensionUrl}={}){
  const calls=[];let detach=0,main=0
  const session={async send(method,params){calls.push({method,params});if(method===fail)throw Error('private failure CANARY');if(method==='Page.getFrameTree')return {frameTree:{frame:{id:'frame-1'}}};if(method==='Page.createIsolatedWorld')return {executionContextId:7};if(method==='Runtime.evaluate')return result;throw Error('unexpected command')},async detach(){detach++}}
  const page={url:()=>url},frame={url:()=>url,evaluate:async()=>{main++;return safeSnapshot}}
  return {context:{newCDPSession:async()=>session},page,frame,calls,detached:()=>detach,mainCalls:()=>main}
}
test('CDP renderer uses a fresh isolated world with no universal access and no input commands',async()=>{
  const x=isolatedFixture(),r=await probeExtensionRenderer(x.context,x.page,x.frame,extensionUrl)
  assert.equal(r.transport,'cdp-isolated');assert.deepEqual(r.snapshot,safeSnapshot);assert.equal(x.mainCalls(),0);assert.equal(x.detached(),1)
  assert.deepEqual(x.calls.map(c=>c.method),['Page.getFrameTree','Page.createIsolatedWorld','Runtime.evaluate'])
  assert.equal(x.calls[1].params.grantUniveralAccess,undefined)
  assert.equal(x.calls[2].params.contextId,7);assert.equal(x.calls[2].params.returnByValue,true)
  assert.match(x.calls[2].params.expression,/location\.href!==/)
})
test('isolated world failure reports exact failed operation and bounded main-world fallback',async()=>{
  const x=isolatedFixture({fail:'Page.createIsolatedWorld'}),faults=[]
  const r=await probeExtensionRenderer(x.context,x.page,x.frame,extensionUrl,(...f)=>faults.push(f))
  assert.equal(r.transport,'playwright-main');assert.equal(x.mainCalls(),1);assert.equal(x.detached(),1)
  assert.deepEqual(faults,[['cdp-isolated','unclassified-probe-error','cdp-create-world']]);assert(!JSON.stringify(faults).includes('CANARY'))
})
test('wrong route cannot be rescued by stale main-world snapshot',async()=>{
  const x=isolatedFixture({url:extensionUrl+'-other'}),faults=[]
  await assert.rejects(probeExtensionRenderer(x.context,x.page,x.frame,extensionUrl,(...f)=>faults.push(f)))
  assert.equal(x.mainCalls(),0);assert.equal(x.detached(),1)
  assert.equal(faults[0][1],'navigation-context-replaced')
})
test('isolated exception and malformed response are not valid DOM coverage',async()=>{
  for(const result of [{exceptionDetails:{text:'CANARY'}},{result:{value:{status:'observed',snapshot:{ready:'complete'}}}}]){
    const x=isolatedFixture({result})
    await assert.rejects(probeIsolatedRenderer(x.context,x.page,extensionUrl),error=>!error.message.includes('CANARY'))
    assert.equal(x.detached(),1)
  }
})
test('both renderer transports failing never invents a snapshot',async()=>{
  const x=isolatedFixture({fail:'Runtime.evaluate'}),faults=[];x.frame.evaluate=async()=>{throw Error('TypeError: CANARY')}
  await assert.rejects(probeExtensionRenderer(x.context,x.page,x.frame,extensionUrl,(...f)=>faults.push(f)))
  assert.deepEqual(faults,[['cdp-isolated','unclassified-probe-error','cdp-evaluate'],['playwright-main','renderer-type-error','main-evaluate']]);assert.equal(x.detached(),1)
})
