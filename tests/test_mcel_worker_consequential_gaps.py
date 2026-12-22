"""Consequential-gap Worker intent proofs: process control, market profile,
market-values activation, and wallet control delegation.

Node runs the actual production MCEL Worker port with in-memory transport.
Chromium runs the generated application with mocked HTTP only. These tests
NEVER kill/restart a real process, use a real Hub/wallet, or write production
settings. Refresh is exercised through activation on Worker view entry;
refresh buttons were removed by design (v155) and must stay absent.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from main_computer.mcel_worker_application import render_worker_page

ROOT = Path(__file__).resolve().parents[1]
PORT = ROOT / 'main_computer/web/applications/scripts/mcel-semantic-worker-ports.js'

NODE_BOUNDARY = r'''
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
vm.runInThisContext(fs.readFileSync(process.argv[1],'utf8'),{filename:process.argv[1]});
const action=process.argv[2];
const state={hubChoice:'mainnet',active:'mainnet',ring:3,
 settings:{discountDial:0.75,basePrice:10,sellerEnabled:true},
 processOk:true,ignoreSettings:false,requests:[],walletCalls:[]};
const clone=value=>structuredClone(value);
const reply=(data,status=200)=>({ok:status<400,status,json:async()=>clone(data)});
const marketValues=()=>({ring:'3',reliabilitySource:'hub',reliabilityOverall:'0.61',
 reliabilityWorst:'0.55',discountDial:String(state.settings.discountDial),
 basePrice:String(state.settings.basePrice),effectivePrice:'7.5',
 slotsHeld:2,openAdvertisementSlot:1,freeSlotCapacity:47,slotsSource:'local-scheduler',
 walletCategory:'medium',creditsEarned:'12',diagnosisReason:'no_blocker_found',
 diagnosisLever:'none',selectionLikelihood:'likely',demandBucket:'5-19',
 ownPriceBucket:'5-10',profileSource:'hub-published-profile',
 diagnosisSource:'hub-diagnosis'});
const fetcher=async(path,opts={})=>{
 const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
 state.requests.push({path,method,body});
 if(path.endsWith('/mcel-observation')){
  const destinations=[['none','None'],['mainnet','Mainnet'],['testnet','Testnet'],
    ['test','Local Test'],['dev','Local Dev'],['slh','SLH/SEH']]
    .map(([network,label])=>({network,label}));
  return reply({ok:true,schema:'mcel.worker.observation.v1',hubChoice:state.hubChoice,
    destinations,destination:{selectedNetwork:state.active,connectionStatus:'connected',
      hub:'hub',chainId:'42424240',requestedRing:String(state.ring),assignedRing:'3',
      entitledRing:'3',availableRings:'3',ringEntitlementState:'ENTITLED',workerId:'w1',
      explanation:'',slhEnrollment:'NOT_APPLICABLE'},
    slhTarget:{hubUrl:'',authenticationState:'NOT_VERIFIED'},
    runtime:{state:'READY',phase:'not_accepting',reason:'',activeJobs:0,allowedToAccept:false},
    policy:{sellerEnabled:true,availabilityMode:'totally_idle',remoteEnabled:false,
      remoteMode:'ask-when-busy'},
    marketValues:marketValues()});
 }
 if(path.endsWith('/settings')){
  if(method==='POST' && !state.ignoreSettings){
   const settings=body.settings||body;
   for(const key of body.changed_fields||[])state.settings[key]=settings[key];
  }
  return reply({ok:true,settings:clone(state.settings)});
 }
 if(path.endsWith('/process-control')){
  if(!state.processOk)return reply({ok:false,error:'supervisor refused'});
  return reply({ok:true,receipt:{outcome:body.action==='kill'?'killed':'restarted'},
    status:{running:body.action!=='kill',action:body.action}});
 }
 throw Error('unexpected '+method+' '+path);
};
globalThis.McelWorkerWalletAuthority={
 observe:()=>({sessionReady:true,connected:false,connectReady:true,disconnectReady:false,
   faucetReady:false,recoveryConfirmReady:false,keyRequestReady:false,keyRevokeReady:false,
   balanceCheckReady:true,fundingReady:false}),
 execute:async(op,args)=>{
   state.walletCalls.push({op,args:clone(args)});
   return {sessionReady:true,connected:op==='connect',connectReady:op!=='connect',
     disconnectReady:op==='connect',faucetReady:false,recoveryConfirmReady:false,
     keyRequestReady:false,keyRevokeReady:false,balanceCheckReady:true,
     fundingReady:op==='fund',internalNote:'must-not-project'};
 }};
const port=McelSemanticWorkerPorts.create({appId:'worker',fetcher});
const request=(name,cap,op,method,risk,args={})=>({appId:'worker',
 intentId:'intent:'+name,effectId:'effect:'+name+'.request',capabilityId:'capability:'+cap,
 operation:op,runtimeMethod:method,risk,arguments:args});
const observe=()=>port.invoke(request('refresh-destinations','worker-observer','destinations',
 'observeWorkerDestinations','external-read'));
const writes=()=>state.requests.filter(r=>r.method==='POST');
(async()=>{
 if(action==='process'){
  const kill=request('kill-worker','worker-marketplace-actions','kill-worker',
    'killWorkerProcess','consequential');
  const restart=request('restart-worker','worker-marketplace-actions','restart-worker',
    'restartWorkerProcess','consequential');
  assert.equal(port.authorize(kill),false,'no process control before observation');
  await assert.rejects(()=>port.invoke(kill),/observation-required-before-mutation/);
  assert.equal(writes().length,0);
  await observe();
  assert(port.authorize(kill));assert(port.authorize(restart));
  const killed=await port.invoke(kill);
  assert.equal(killed.status,'KILLED');
  assert.match(killed.detail,/Supervisor kill/);
  const restarted=await port.invoke(restart);
  assert.equal(restarted.status,'RESTARTED');
  assert.deepEqual(writes().map(r=>[r.path,r.body]),[
    ['/api/applications/worker/process-control',{action:'kill'}],
    ['/api/applications/worker/process-control',{action:'restart'}]]);
  state.processOk=false;
  // The json() helper throws on ok:false before the result.ok branch, so the
  // supervisor's refusal reason is what surfaces to the caller.
  await assert.rejects(()=>port.invoke(kill),/supervisor refused/);
 }else if(action==='profile'){
  const refresh=request('refresh-market-values','worker-observer','market-values',
    'observeWorkerMarketValues','external-read');
  const values=await port.invoke(refresh);
  assert.equal(values.discountDial,'0.75');assert.equal(values.basePrice,'10');
  assert.equal(values.diagnosisReason,'no_blocker_found');
  assert.equal(writes().length,0,'market-values refresh must not write');
  const save=request('save-market-profile','worker-marketplace-settings','profile',
    'saveWorkerMarketProfile','consequential',{discountDial:'1.25',basePrice:'12.5'});
  assert(port.authorize(save));
  const saved=await port.invoke(save);
  assert.equal(saved.discountDial,'1.25');assert.equal(saved.basePrice,'12.5');
  assert.equal(writes().length,1);
  assert.deepEqual(writes()[0].body,{settings:{discountDial:1.25,basePrice:12.5},
    changed_fields:['discountDial','basePrice']});
  assert.equal(state.settings.sellerEnabled,true,'unrelated settings untouched');
  for(const bad of [{discountDial:'2.5',basePrice:'1'},{discountDial:'0.5',basePrice:'-1'}]){
   await assert.rejects(()=>port.invoke(request('save-market-profile',
     'worker-marketplace-settings','profile','saveWorkerMarketProfile',
     'consequential',bad)),/market-profile-out-of-range/);
  }
  assert.equal(writes().length,1,'out-of-range profile must not write');
  // A silently unpersisted write must refuse, not return stale values as
  // saved. Verification reads local settings, not observed market values,
  // because the Hub-published profile legitimately lags republish.
  state.ignoreSettings=true;
  await assert.rejects(()=>port.invoke(request('save-market-profile',
    'worker-marketplace-settings','profile','saveWorkerMarketProfile',
    'consequential',{discountDial:'0.5',basePrice:'99'})),
    /market-profile-postcondition-unverified/);
  assert.equal(state.settings.discountDial,1.25);
  assert.equal(state.settings.basePrice,12.5);
 }else if(action==='wallet'){
  const connect=request('wallet-connect','worker-wallet-control','connect',
    'executeWalletConnect','consequential');
  const disconnect=request('wallet-disconnect','worker-wallet-control','disconnect',
    'executeWalletDisconnect','consequential');
  const fund=request('wallet-fund','worker-wallet-control','fund',
    'executeWalletFund','consequential',{amountCredits:'5'});
  await assert.rejects(()=>port.invoke(connect),/destination-not-observed/);
  assert.equal(state.walletCalls.length,0,'authority untouched before observation');
  await observe();
  const guards=await port.invoke(connect);
  assert.equal(guards.connected,true);assert.equal(guards.disconnectReady,true);
  assert.equal('internalNote' in guards,false,'only guard fields project');
  await port.invoke(disconnect);
  const funded=await port.invoke(fund);
  assert.equal(funded.fundingReady,true);
  assert.deepEqual(state.walletCalls,[
    {op:'connect',args:{}},{op:'disconnect',args:{}},
    {op:'fund',args:{amountCredits:'5'}}]);
  assert.equal(writes().length,0,'wallet delegation makes no settings/session writes');
 }else throw Error('unknown case '+action);
 console.log(JSON.stringify({result:'PASS',case:action,writes:writes().length}));
})().catch(error=>{console.error(error);process.exitCode=1});
'''


def _node_boundary(kind: str) -> None:
    executable = shutil.which('node')
    if not executable:
        pytest.skip('Node.js unavailable')
    run = subprocess.run([executable, '-e', NODE_BOUNDARY, str(PORT), kind],
                         capture_output=True, text=True, timeout=25, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    assert json.loads(run.stdout)['result'] == 'PASS'


def test_process_control_adapter_scopes_kill_restart_and_refuses_unacknowledged():
    _node_boundary('process')


def test_market_profile_adapter_scopes_save_and_refresh_reads_without_writing():
    _node_boundary('profile')


def test_wallet_control_adapter_delegates_connect_disconnect_fund_after_observation():
    _node_boundary('wallet')


BROWSER_BACKEND = r'''
() => {
 const state={hubChoice:'mainnet',active:'mainnet',settings:{
  mcelHubChoice:'mainnet',sellerEnabled:true,rentalEnabled:true,
  sellerAvailabilityMode:'totally_idle',remoteEnabled:false,remoteMode:'ask-when-busy',
  sellerTargetTokens:1024,sellerCreditsPerToken:'0.001',maxConcurrency:1,
  models:'gemma4:26b-a4b-it-q4_K_M',capability:'chat.completions',
  executionMode:'worker_pull_v0',remoteCreditsPerToken:'0.001',
  remoteMaxOutputTokens:1024,remoteDailyLimit:100000,remoteAskBeforeSpend:true,
  remoteOnlyWhenBusy:true,discountDial:0.75,basePrice:10},
  reliabilityOverall:'0.61',processLog:[]};
 window.mock=state;window.requestLog=[];
 const reply=(data,status=200)=>({ok:status<400,status,json:async()=>data});
 const marketValues=()=>({ring:'3',reliabilitySource:'hub',
  reliabilityOverall:state.reliabilityOverall,reliabilityWorst:'0.55',
  discountDial:String(state.settings.discountDial),
  basePrice:String(state.settings.basePrice),effectivePrice:'7.5',
  slotsHeld:2,openAdvertisementSlot:1,freeSlotCapacity:47,slotsSource:'local-scheduler',
  walletCategory:'medium',creditsEarned:'12',diagnosisReason:'no_blocker_found',
  diagnosisLever:'none',selectionLikelihood:'likely',demandBucket:'5-19',
  ownPriceBucket:'5-10',profileSource:'hub-published-profile',
  diagnosisSource:'hub-diagnosis'});
 window.fetch=async(url,options={})=>{
 const path=String(url),method=options.method||'GET';
 const body=options.body?JSON.parse(options.body):null;
 window.requestLog.push({path,method,...(body?{body}:{})});
 if(path.endsWith('/api/applications/slh/identities'))return reply({schema:'mcel.slh.identities.v4b',state:'AVAILABLE',defaultDeviceId:'primary',explanation:'',identities:[{deviceId:'primary',label:'Default identity',fingerprint:'a'.repeat(64),defaultStatus:'DEFAULT'}]});
 if(path.endsWith('/api/applications/worker/settings')){
  if(method==='POST'){
   const items=body.settings||body;
   for(const key of (body.changed_fields||Object.keys(items))) state.settings[key]=items[key];
  }
  return reply({ok:true,settings:{...state.settings}});
 }
 if(path.endsWith('/api/applications/worker/process-control')){
  state.processLog.push(body.action);
  return reply({ok:true,receipt:{outcome:body.action==='kill'?'killed':'restarted'},
   status:{running:body.action!=='kill',action:body.action}});
 }
 if(path.endsWith('/api/applications/worker/network-session')){
  if(method==='POST'){state.active=body.network;}
  return reply({ok:true,session:{selected_network:state.active,connection_status:'connected',requested_ring:'3',assigned_ring:'3',worker_id:'w1',hub_registration:{status:'accepted'},profile:{hub_url:'http://127.0.0.1:3001'},signed_connection:{}},networks:[]});
 }
 if(path.endsWith('/api/applications/worker/runtime-status'))return reply({ok:true,runtime:{phase:'not_accepting',active_jobs:0,last_heartbeat_at:'yesterday'},workNowOverride:{}});
 if(path.endsWith('/api/applications/worker/mcel-observation'))return reply({
  ok:true,schema:'mcel.worker.observation.v1',hubChoice:state.hubChoice,
  destinations:[{network:'none',label:'None'},{network:'mainnet',label:'Mainnet'},
    {network:'testnet',label:'Testnet'},{network:'test',label:'Local Test'},
    {network:'dev',label:'Local Dev'},{network:'slh',label:'SLH/SEH'}],
  destination:{selectedNetwork:state.active,connectionStatus:'connected',hub:'http://127.0.0.1:3001',chainId:'42424240',requestedRing:'3',assignedRing:'3',entitledRing:'3',availableRings:'3',ringEntitlementState:'ENTITLED',workerId:'w1',explanation:'',slhEnrollment:'NOT_APPLICABLE'},
  slhTarget:{hubUrl:'https://localhost:8898',authenticationState:'NOT_VERIFIED'},
  runtime:{state:'READY',phase:'not_accepting',reason:'',activeJobs:0,allowedToAccept:false},
  policy:{sellerEnabled:state.settings.sellerEnabled,availabilityMode:state.settings.sellerAvailabilityMode,remoteEnabled:state.settings.remoteEnabled,remoteMode:state.settings.remoteMode},
  marketValues:marketValues()
 });
 return reply({ok:false,error:'Unexpected '+method+' '+path},404);
 };
}
'''

NAV = '[data-mcel-purpose="navigation"] [data-value="{}"]'


def _mount_worker(page):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.evaluate(BROWSER_BACKEND)
    page.set_content(render_worker_page(ROOT), wait_until='domcontentloaded', timeout=30000)
    page.wait_for_function(
        "() => window.__mcelWorker?.app.readState('state:destinations')?.length===6")
    page.locator(NAV.format('worker')).click()
    page.wait_for_function(
        "() => window.__mcelWorker.app.readState('state:market-values')?.discountDial==='0.75'")
    return errors


def _browser_page(driver):
    executable = shutil.which('chromium') or shutil.which('chromium-browser')
    browser = driver.chromium.launch(
        headless=True, **({'executable_path': executable} if executable else {}))
    page = browser.new_page(viewport={'width': 1120, 'height': 760})
    page.set_default_timeout(9000)
    return browser, page


def test_kill_restart_ui_requires_confirmation_and_posts_process_control():
    pw = pytest.importorskip('playwright.sync_api')
    with pw.sync_playwright() as driver:
        browser, page = _browser_page(driver)
        try:
            approve = [False]
            prompts = []

            def confirm(dialog):
                prompts.append(dialog.message)
                (dialog.accept if approve[0] else dialog.dismiss)()

            page.on('dialog', confirm)
            errors = _mount_worker(page)
            kill = page.locator('button[data-intent="intent:kill-worker"]')
            restart = page.locator('button[data-intent="intent:restart-worker"]')
            assert kill.is_visible() and restart.is_visible()
            kill.click()
            page.wait_for_timeout(400)
            assert page.evaluate('window.mock.processLog') == [], \
                'dismissed confirmation must not reach process control'
            approve[0] = True
            kill.click()
            page.wait_for_function(
                "() => window.__mcelWorker.app.readState('state:marketplace-operation')?.status==='KILLED'")
            restart.click()
            page.wait_for_function(
                "() => window.__mcelWorker.app.readState('state:marketplace-operation')?.status==='RESTARTED'")
            assert page.evaluate('window.mock.processLog') == ['kill', 'restart']
            writes = page.evaluate(
                'window.requestLog.filter(r=>r.method==="POST" && r.path.endsWith("/process-control"))')
            assert [w['body'] for w in writes] == [{'action': 'kill'}, {'action': 'restart'}]
            assert len(prompts) == 3
            assert errors == [], errors
        finally:
            browser.close()


def test_save_market_profile_ui_scopes_settings_and_publishes_observed_values():
    pw = pytest.importorskip('playwright.sync_api')
    with pw.sync_playwright() as driver:
        browser, page = _browser_page(driver)
        try:
            page.on('dialog', lambda dialog: dialog.accept())
            errors = _mount_worker(page)
            page.locator('input[name="discountDial"]').fill('1.25')
            page.locator('input[name="basePrice"]').fill('12.5')
            page.get_by_role('button', name='Save Market Preferences').click()
            page.wait_for_function(
                "() => window.mock.settings.discountDial===1.25 && window.mock.settings.basePrice===12.5")
            page.wait_for_function(
                "() => {const v=window.__mcelWorker.app.readState('state:market-values');"
                " return v?.discountDial==='1.25' && v?.basePrice==='12.5';}")
            writes = page.evaluate(
                'window.requestLog.filter(r=>r.method==="POST" && r.path.endsWith("/settings"))')
            assert len(writes) == 1, writes
            assert writes[0]['body']['changed_fields'] == ['discountDial', 'basePrice']
            assert writes[0]['body']['settings'] == {'discountDial': 1.25, 'basePrice': 12.5}
            assert page.evaluate('window.mock.settings.sellerEnabled') is True
            assert page.evaluate('window.mock.settings.mcelHubChoice') == 'mainnet'
            assert errors == [], errors
        finally:
            browser.close()


def test_refresh_market_values_ui_activation_populates_without_writing():
    pw = pytest.importorskip('playwright.sync_api')
    with pw.sync_playwright() as driver:
        browser, page = _browser_page(driver)
        try:
            page.on('dialog', lambda dialog: dialog.accept())
            errors = _mount_worker(page)
            assert page.locator(
                'button[data-intent="intent:refresh-market-values"]').count() == 0
            page.evaluate('''() => {
              window.mock.settings.discountDial = 0.5;
              window.mock.settings.basePrice = 20;
              window.mock.reliabilityOverall = '0.83';
              window.requestLog = [];
            }''')
            page.locator(NAV.format('hub-choice')).click()
            page.locator(NAV.format('worker')).click()
            page.wait_for_function(
                "() => {const v=window.__mcelWorker.app.readState('state:market-values');"
                " return v?.discountDial==='0.5' && v?.basePrice==='20'"
                " && v?.reliabilityOverall==='0.83';}")
            requests = page.evaluate('window.requestLog')
            assert any(r['path'].endswith('/mcel-observation') for r in requests)
            assert not any(r['method'] == 'POST' for r in requests)
            assert errors == [], errors
        finally:
            browser.close()
