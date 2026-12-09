// Real Chromium fault rehearsal, isolated from production routes and wallets.
import assert from 'node:assert/strict'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {createServer} from 'node:http'
import {observeContext,stage,finish,event,observationError,probeIsolatedRenderer,probeExtensionRenderer,rendererSnapshot} from './fa12_observer.mjs'
import {shutdownBrowser,shutdownStep} from './fa12_shutdown.mjs'
const {chromium}=await import(process.env.MC_FA12_FIXTURE_PLAYWRIGHT_MODULE||'@playwright/test')
const dir=mkdtempSync(join(tmpdir(),'fa12-fixture-'))
let context,observer,ok=false,phase='fixture-launch'
function step(code){phase=code;stage(code)}
// Serve real loopback HTTP, rather than keeping a global Playwright route
// interceptor alive across persistent-context shutdown. No public routes.
const server=createServer((req,res)=>{
  const path=new URL(req.url,'http://127.0.0.1').pathname
  if(path==='/applications/worker'){res.writeHead(200,{'Content-Type':'text/html'});return res.end(`<button id="worker-connect-wallet">Connect Wallet</button><script>window.__mcelWorker={app:{readState:k=>({'state:worker-view':'requester','state:selected-network':'testnet','state:requester-configuration':{remoteEnabled:true,remoteAskBeforeSpend:true,remoteDailyLimit:'0.05',remoteMode:'ask-when-busy'}}[k])}};document.querySelector('button').onclick=()=>{window.dispatchEvent(new CustomEvent('main-computer-worker-wallet',{detail:{type:'connect.ethers.requestAccounts.start',secret:'FA12-CANARY-SECRET-DO-NOT-RECORD'}}));fetch('/api/applications/worker/settings?secret=FA12-CANARY-SECRET-DO-NOT-RECORD');fetch('/api/applications/worker/runtime-status').catch(()=>{})}</script>`)}
  if(path==='/applications/wallet'){res.writeHead(200,{'Content-Type':'text/html'});return res.end(`<input type=password value="FA12-CANARY-SECRET-DO-NOT-RECORD"><button>Save</button><script>window.__mcelWallet={app:{readState:k=>k==='state:portfolio'?[{wallet:'0x${'1'.repeat(40)}',network:'testnet',available:'0.05',held:'0',spent:'0',earned:'0'}]:k==='state:wallet-hub-choice'?'testnet':null}}</script>`)}
  if(path==='/api/applications/worker/settings'){res.writeHead(403);return res.end('FA12-CANARY-SECRET-DO-NOT-RECORD')}
  if(path==='/api/applications/worker/runtime-status'){req.socket.destroy();return}
  res.writeHead(404);res.end()
})
await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)})
const origin='http://127.0.0.1:'+server.address().port
try{
  step('fixture-launch')
  context=await chromium.launchPersistentContext(join(dir,'profile'),{channel:'chromium',headless:true,
    ...(process.env.MC_FA12_FIXTURE_CHROMIUM?{executablePath:process.env.MC_FA12_FIXTURE_CHROMIUM}:{})})
  step('fixture-observer-start')
  observer=await observeContext(context,{expectedAddress:'0x'+'1'.repeat(40),intervalMs:250})
  step('fixture-navigation')
  const w=await context.newPage(),wallet=await context.newPage()
  await Promise.all([w.goto(origin+'/applications/worker'),wallet.goto(origin+'/applications/wallet')])
  step('fixture-initial-observation')
  await observer.sample();observer.requireCoverage('worker','wallet')
  // Prove the actual network failure and application hook both before and
  // after a real navigation. Do not rely on a fixed sleep or an old snapshot.
  async function exercise(){
    const response=w.waitForResponse(r=>new URL(r.url()).pathname==='/api/applications/worker/settings',{timeout:8000})
    const failure=w.waitForEvent('requestfailed',{predicate:r=>new URL(r.url()).pathname==='/api/applications/worker/runtime-status',timeout:8000})
    const [result]=await Promise.all([response,failure,w.locator('button').click()])
    assert.equal(result.status(),403)
  }
  step('fixture-initial-exercise');await exercise()
  step('fixture-remount');await w.reload();await observer.sample();observer.requireCoverage('worker','wallet')
  step('fixture-remount-exercise');await exercise();await observer.sample();observer.requireCoverage('worker','wallet')
  step('fixture-remount-verified')
  // Real renderer fault injection, independent of the HTTP fixture. The
  // primary page realm deliberately cannot run our snapshot. The exact CDP
  // probe used for MetaMask must still see the DOM and preserve redaction.
  step('fixture-isolated-renderer')
  const isolated=await context.newPage()
  await isolated.setContent('<h1>Help improve MetaMask</h1><button>No thanks</button><input type=password value="FA12-CANARY-SECRET-DO-NOT-RECORD">')
  await isolated.evaluate(()=>{window.getComputedStyle=()=>{throw Error('FA12-CANARY-SECRET-DO-NOT-RECORD')}})
  await assert.rejects(isolated.evaluate(rendererSnapshot,''))
  const sample=await probeExtensionRenderer(context,isolated,isolated.mainFrame(),isolated.url())
  assert.equal(sample.transport,'cdp-isolated')
  assert.equal(sample.snapshot.controls['decline-analytics']?.enabled,1)
  assert.equal(sample.snapshot.passwordFields,1)
  assert.equal(sample.snapshot.consent,true)
  event('snapshot','fixture','isolated-renderer',{category:sample.transport,...sample.snapshot})
  const previous=isolated.url()
  await isolated.goto('about:blank#fa12-remount');await isolated.reload();await isolated.setContent('<button>Done</button>')
  await assert.rejects(probeIsolatedRenderer(context,isolated,previous),/navigation-context-replaced/)
  const remount=await probeIsolatedRenderer(context,isolated,isolated.url())
  assert.equal(remount.controls.finish?.enabled,1)
  event('snapshot','fixture','isolated-remount',{category:'cdp-isolated',...remount})
  event('checkpoint','fixture','isolated-renderer-verified',{verified:true})
  await isolated.close()
  await observer.sample();observer.requireCoverage('worker','wallet');ok=true
}catch(error){
  const category=/net::ERR_BLOCKED_BY_ADMINISTRATOR/.test(String(error?.message||''))?'browser-policy-blocked':observationError(error)
  event('fault','harness','fixture-step-failed',{operation:phase,reason:category})
}finally{
  let clean=true
  try{await shutdownBrowser(observer,context)}catch{clean=false}
  try{await shutdownStep('http-server',()=>new Promise((resolve,reject)=>{
    server.close(error=>error?reject(error):resolve())
    server.closeAllConnections()
  }))}catch{clean=false}
  // Only remove the disposable profile after Chromium has acknowledged close.
  if(clean){try{await shutdownStep('profile',()=>rmSync(dir,{recursive:true,force:true,maxRetries:5,retryDelay:200}))}catch{clean=false}}
  if(ok&&clean)stage('fixture-cleanup-verified')
  finish(ok&&clean)
  if(!ok||!clean)process.exitCode=1
}
