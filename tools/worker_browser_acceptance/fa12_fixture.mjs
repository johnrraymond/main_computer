// Real Chromium fault rehearsal, isolated from production routes and wallets.
import assert from 'node:assert/strict'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {createServer} from 'node:http'
import {observeContext,stage,finish} from './fa12_observer.mjs'
const {chromium}=await import(process.env.MC_FA12_FIXTURE_PLAYWRIGHT_MODULE||'@playwright/test')
const dir=mkdtempSync(join(tmpdir(),'fa12-fixture-'))
let context,observer,ok=false
const server=createServer((req,res)=>{res.writeHead(404);res.end()})
await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)})
const origin='http://127.0.0.1:'+server.address().port
try{
  stage('fixture-launch')
  context=await chromium.launchPersistentContext(join(dir,'profile'),{channel:'chromium',headless:true,
    ...(process.env.MC_FA12_FIXTURE_CHROMIUM?{executablePath:process.env.MC_FA12_FIXTURE_CHROMIUM}:{})})
  observer=await observeContext(context,{expectedAddress:'0x'+'1'.repeat(40),intervalMs:250})
  await context.route('**/*',async route=>{
    const u=new URL(route.request().url());if(u.origin!==origin)return route.abort()
    if(u.pathname==='/applications/worker')return route.fulfill({contentType:'text/html',body:`<button id="worker-connect-wallet">Connect Wallet</button><script>window.__mcelWorker={app:{readState:k=>({'state:worker-view':'requester','state:selected-network':'testnet','state:requester-configuration':{remoteEnabled:true,remoteAskBeforeSpend:true,remoteDailyLimit:'0.05',remoteMode:'ask-when-busy'}}[k])}};document.querySelector('button').onclick=()=>{window.dispatchEvent(new CustomEvent('main-computer-worker-wallet',{detail:{type:'connect.ethers.requestAccounts.start',secret:'FA12-CANARY-SECRET-DO-NOT-RECORD'}}));fetch('/api/applications/worker/settings?secret=FA12-CANARY-SECRET-DO-NOT-RECORD');fetch('/api/applications/worker/runtime-status').catch(()=>{})}</script>`})
    if(u.pathname==='/applications/wallet')return route.fulfill({contentType:'text/html',body:`<input type=password value="FA12-CANARY-SECRET-DO-NOT-RECORD"><button>Save</button><script>window.__mcelWallet={app:{readState:k=>k==='state:portfolio'?[{wallet:'0x${'1'.repeat(40)}',network:'testnet',available:'0.05',held:'0',spent:'0',earned:'0'}]:k==='state:wallet-hub-choice'?'testnet':null}}</script>`})
    if(u.pathname.endsWith('/settings'))return route.fulfill({status:403,body:'FA12-CANARY-SECRET-DO-NOT-RECORD'})
    return route.abort()
  })
  const w=await context.newPage(),wallet=await context.newPage()
  await Promise.all([w.goto(origin+'/applications/worker'),wallet.goto(origin+'/applications/wallet')])
  await observer.sample();observer.requireCoverage('worker','wallet')
  await w.locator('button').click();await w.waitForTimeout(400)
  await w.reload();await observer.sample();observer.requireCoverage('worker','wallet')
  stage('fixture-remount-verified');ok=true
}finally{await observer?.stop();await context?.close();finish(ok);await new Promise(resolve=>server.close(resolve));rmSync(dir,{recursive:true,force:true})}
