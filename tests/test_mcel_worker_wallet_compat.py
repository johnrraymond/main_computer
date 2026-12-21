"""Native wallet acceptance. No private key, chain or SLH writes on view selection."""
from pathlib import Path
import shutil

import pytest
from main_computer.mcel_worker_application import compile_worker_application, render_worker_page

ROOT = Path(__file__).resolve().parents[1]
WALLET = '0x'+'ab'*20

BACKEND = r'''() => {
  window.requests=[];
  const state={hubChoice:'testnet', session:'testnet', connection:'connected', ring:3,
    keys:[], wallet:'0xabababababababababababababababababababab'};
  window.workerState=state;
  const reply=data=>({ok:true,status:200,json:async()=>({ok:true,...data})});
  window.fetch=async (url,opts={}) => {
    const address=String(url), method=opts.method||'GET';
    const body=opts.body?JSON.parse(opts.body):null;
    window.requests.push({address,method,body});
    if(address.endsWith('/mcel-observation'))return reply({schema:'mcel.worker.observation.v1',
      destinations:[['none','None'],['mainnet','Mainnet'],['testnet','Testnet'],
        ['test','Local Test'],['dev','Local Dev'],['slh','SLH/SEH']]
        .map(([network,label])=>({network,label})),
      hubChoice:state.hubChoice,
      destination:{selectedNetwork:state.session,connectionStatus:state.connection,hub:'',chainId:'',
        requestedRing:String(state.ring),assignedRing:'',entitledRing:'3',availableRings:'3',ringEntitlementState:'ENTITLED',workerId:'',explanation:'',slhEnrollment:'NOT_APPLICABLE'},
      slhTarget:{hubUrl:'',authenticationState:'NOT_VERIFIED'},
      runtime:{state:'READY',phase:'not_accepting',reason:'',activeJobs:0,allowedToAccept:false},
      policy:{sellerEnabled:false,availabilityMode:'totally_idle',remoteEnabled:false,remoteMode:'never'}});
    if(address.endsWith('/network-session')) {
      if(method==='POST') {state.session=body.network;state.ring=Number(body.requested_ring);}
      return reply({session:{selected_network:state.session,connection_status:state.connection,requested_ring:state.ring,
        profile:{network:'testnet',chain_id:'42424241',hub_url:'https://test-hub.example',
        chain_rpc_url:'http://127.0.0.1:18545',display_name:'Testnet'}},
        networks:[{network:'testnet',chain_id:'42424241',hub_url:'https://test-hub.example',
          chain_rpc_url:'http://127.0.0.1:18545',display_name:'Testnet'}]});
    }
    if(address.endsWith('/settings')) {
      if(method==='POST'){if(body.mcelHubChoice)state.hubChoice=body.mcelHubChoice;return reply({});}
      return reply({settings:{}});
    }
    if(address.endsWith('/wallet-funding/config'))return reply({hub_credit_bridge_escrow_address:''});
    if(address.endsWith('/xlag/dev/faucet') && method==='GET')return reply({runtime_ready:false});
    if(address.endsWith('/multisession-key/request') && method==='POST') {
      state.keys=[{id:'msk-0001',status:'active',wallet_address:state.wallet,
        hub_url:'https://test-hub.example',cluster_id:'greatlibrary-testnet',created_at:'2026-11-20T00:00:00Z'}];
      return reply({key:state.keys[0],verification:{recovered_address:state.wallet}});
    }
    if(address.endsWith('/multisession-key/revoke') && method==='POST') {
      if(body.key_id!=='msk-0001' || body.signed_request?.message?.action!=='revoke_multisession_key' ||
          body.signed_request?.message?.key_id!=='msk-0001' ||
          body.signed_request?.message?.request_id!=='revoke:msk-0001' ||
          body.signed_request?.message?.cluster_id!=='greatlibrary-testnet')
        throw new Error('Unsigned or mismatched revocation must not be accepted');
      state.keys=[];return reply({revoked:true,keys:[],hub_revoke:{ok:true}});
    }
    if(address.endsWith('/multisession-keys/load') && method==='POST')return reply({keys:state.keys});
    if(address.endsWith('/wallet-funding/balance') && method==='POST')return reply({balance:{}});
    if(address.endsWith('/wallet-balance') && method==='POST')return reply({balance_base_units:'0'});
    throw new Error('Unexpected network request: '+method+' '+address);
  };
}'''


def node(name):
    return '[data-mcel-node="surface-node:worker.'+name+'"]'


@pytest.fixture
def native_page():
    pw=pytest.importorskip('playwright.sync_api')
    executable=shutil.which('chromium') or shutil.which('chromium-browser')
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(headless=True,**({'executable_path':executable} if executable else {}))
        try:
            page=browser.new_page(viewport={'width':1280,'height':800})
            page.set_default_timeout(10000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda d:d.accept())
            page.evaluate(BACKEND)
            page.set_content(render_worker_page(ROOT), wait_until='domcontentloaded', timeout=30000)
            page.wait_for_function("() => window.__mcelWorker?.app.readState('state:wallet-guards')?.connectReady === true")
            yield page
            assert not errors, errors
        finally:
            browser.close()


def test_native_wallet_cutover_contract():
    ir,_=compile_worker_application(ROOT)
    nodes={n['id'] for n in ir['surfaces'][0]['nodes']}
    for name in ('wallet-connect','wallet-disconnect','wallet-faucet-request','wallet-add-email','wallet-add-wallet','wallet-confirm-recovery','wallet-request-key','wallet-revoke-key','wallet-check-balances','wallet-fund'):
        assert 'surface-node:worker.'+name in nodes
    assert 'surface-node:worker.wallet-compat-anchor' not in nodes
    html=render_worker_page(ROOT)
    assert 'id="worker-connect-wallet"' not in html
    assert 'id="mcel-wallet-staging"' not in html
    assert 'function initWorkerWalletAuthority(' in html
    for path in ('apps/worker-wallet-compat.html','scripts/dom-bindings/mcel-worker-wallet-bindings.js','styles/mcel-worker-wallet.css'):
        assert not (ROOT/'main_computer/web/applications'/path).exists()


def test_native_wallet_readiness_order_and_no_implicit_writes(native_page):
    p=native_page
    for first,last in [('wallet-connect','wallet-readiness-result'),('wallet-faucet-reason','wallet-faucet-request'),('wallet-faucet-request','wallet-faucet-result'),('wallet-key-reason','wallet-request-key'),('wallet-request-key','wallet-key-result'),('wallet-check-balances','wallet-balances'),('wallet-balances','wallet-fund'),('wallet-fund','wallet-funding-result')]:
        assert p.evaluate('([a,b])=>Boolean(document.querySelector(a).compareDocumentPosition(document.querySelector(b)) & Node.DOCUMENT_POSITION_FOLLOWING)',[node(first),node(last)]),(first,last)
    assert p.locator(node('wallet-connect')+' button').is_enabled()
    for name in ('wallet-faucet-request','wallet-request-key','wallet-fund'):
        assert p.locator(node(name)+' button').is_disabled(),name
    assert p.evaluate('window.requests.every(r=>r.method==="GET")')
    p.evaluate('''() => {workerBridgeState.wallet={connected:true,address:window.workerState.wallet,chainId:'0x28757b1'};renderWorkerBridgeReadiness();}''')
    p.wait_for_function("() => window.__mcelWorker.app.readState('state:wallet-guards').keyRequestReady")
    assert p.locator(node('wallet-request-key')+' button').is_enabled()
    p.evaluate("window.workerState.session='mainnet'")
    p.evaluate("() => window.McelWorkerLegacyMarketplace.refresh().catch(()=>{})")
    p.wait_for_function("() => !window.__mcelWorker.app.readState('state:wallet-guards').sessionReady")
    assert p.locator(node('wallet-request-key')+' button').is_disabled()
    assert p.locator(node('wallet-fund')+' button').is_disabled()


def test_native_recovery_form(native_page):
    p=native_page
    p.locator(node('wallet-add-email')+' input').fill('example@example.com')
    p.locator(node('wallet-add-email')+' button').click()
    p.wait_for_function("() => window.__mcelWorker.app.readState('state:wallet-emails').some(x=>x.value==='example@example.com')")
    assert 'example@example.com' in p.locator(node('wallet-recovery-emails')).inner_text()
    p.locator(node('wallet-confirm-recovery')+' button').click()
    p.wait_for_function("() => window.__mcelWorker.app.readState('state:wallet-recovery-result').recoveryConfirmed")


def test_native_signed_key_commands(native_page):
    p=native_page
    p.evaluate('''() => {
      workerBridgeState.wallet={connected:true,address:window.workerState.wallet,chainId:'0x28757b1',connectedAt:new Date().toISOString()};
      window.MainComputerWalletLibrary.requestMultiSessionKeySignature=async () => ({signature:'0xmocked',wallet_address:window.workerState.wallet,chain_id:'0x28757b1',message:{request_id:'test'},kind:'main_computer_multisession_key_request'});
      window.MainComputerWalletLibrary.revokeMultiSessionKeySignature=async ({requestContext,keyId}) => ({signature:'0xmocked',wallet_address:requestContext.wallet_address,chain_id:requestContext.chain_id,message:{action:'revoke_multisession_key',key_id:keyId,cluster_id:requestContext.cluster_id,request_id:`revoke:${keyId}`},kind:'main_computer_multisession_key_request'});
      renderWorkerBridgeReadiness();
    }''')
    p.wait_for_function("() => window.__mcelWorker.app.readState('state:wallet-guards').keyRequestReady")
    p.locator(node('wallet-request-key')+' button').click()
    p.wait_for_function("() => window.__mcelWorker.app.readState('state:wallet-key-result').keyId==='msk-0001'")
    p.locator(node('wallet-revoke-key')+' button').click()
    p.wait_for_function("() => window.requests.some(r=>r.address.endsWith('/multisession-key/revoke') && r.method==='POST')")
    p.wait_for_function("() => window.__mcelWorker.app.readState('state:wallet-key-result').keyState==='No active key'")


def test_promoted_wallet_clicks_connect_disconnect_and_guard_mismatched_hub():
    """Use the actual canonical click bindings and wallet state machine.

    The provider and chain preflight are isolated substitutes. No real wallet,
    signing, permission revocation or financial action is performed.
    """
    pw = pytest.importorskip('playwright.sync_api')
    executable = shutil.which('chromium') or shutil.which('chromium-browser')
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, **({'executable_path': executable} if executable else {}))
        try:
            page = browser.new_page(viewport={'width': 1100, 'height': 700})
            errors = []
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.evaluate(BACKEND)
            page.set_content(render_worker_page(ROOT, canonical=True), wait_until='domcontentloaded', timeout=30000)
            page.wait_for_function("() => window.__mcelWorker?.app.readState('state:selected-network')==='testnet' && workerWalletOnlyContextVerified() && workerWalletHookState==='idle'")
            page.evaluate('''() => {
              window.walletRpc=[];
              const provider={
                async send(method,params){
                  window.walletRpc.push({method,params});
                  if(method==='eth_requestAccounts')return [window.workerState.wallet];
                  if(method==='wallet_revokePermissions')return null;
                  throw Error('Unexpected wallet RPC '+method);
                },
                async getSigner(){return {getAddress:async()=>window.workerState.wallet}},
                async getNetwork(){return {chainId:42424241n}}
              };
              workerGetWalletProviderContext=async()=>{
                workerWalletBrowserProvider=provider;
                return {browserProvider:provider,injectedProvider:{},providerInfo:{name:'isolated provider'}};
              };
              workerEnsureDevWalletChain=async(browserProvider)=>({browserProvider});
              workerFinalizeWalletNetworkAfterAccount=async(browserProvider)=>({browserProvider});
              // The production click handlers, operation tokens, provider RPC
              // calls and UI state transitions remain untouched. Balance/MSK
              // reads use the fake backend defined above.
            }''')
            connect = page.locator(node('wallet-connect')+' button')
            disconnect = page.locator(node('wallet-disconnect')+' button')
            assert connect.is_enabled()
            assert page.evaluate('window.walletRpc') == []
            assert page.evaluate('window.requests.every(r=>r.method==="GET")')
            for cycle in range(2):
                connect.click()
                page.wait_for_function("() => workerBridgeState.wallet.connected && workerWalletHookState==='idle' && !workerWalletCreditBalanceInFlight && document.querySelector('[data-mcel-node=\"surface-node:worker.wallet-connect\"] button').disabled")
                assert page.evaluate('workerBridgeState.wallet.address') == WALLET
                assert page.evaluate('workerBridgeState.wallet.chainId') == '0x28757b1'
                assert connect.is_disabled()
                disconnect.click()
                page.wait_for_function("() => !workerBridgeState.wallet.connected && workerWalletHookState==='idle' && !document.querySelector('[data-mcel-node=\"surface-node:worker.wallet-connect\"] button').disabled")
                assert page.evaluate('workerWalletBrowserProvider===null')
                assert page.evaluate('window.walletRpc.map(r=>r.method)') == ['eth_requestAccounts','wallet_revokePermissions'] * (cycle+1)
            page.evaluate("window.workerState.session='mainnet'")
            assert page.evaluate("() => window.McelWorkerLegacyMarketplace.refresh().then(()=>'accepted',()=> 'rejected')") == 'rejected'
            page.wait_for_function("() => !window.__mcelWorker.app.readState('state:wallet-guards').sessionReady")
            # Wallet connect/disconnect stay independent of Hub session match,
            # while Hub-dependent controls remain disabled.
            assert connect.is_enabled()
            assert disconnect.is_disabled()
            for name in ('wallet-faucet-request','wallet-request-key','wallet-fund'):
                assert page.locator(node(name)+' button').is_disabled(), name
            connect.click()
            page.wait_for_function("() => workerBridgeState.wallet.connected && workerWalletHookState==='idle' && document.querySelector('[data-mcel-node=\"surface-node:worker.wallet-disconnect\"] button').disabled===false")
            assert connect.is_disabled()
            assert disconnect.is_enabled()
            assert page.evaluate('window.walletRpc.map(r=>r.method)') == ['eth_requestAccounts','wallet_revokePermissions'] * 2 + ['eth_requestAccounts']
            for name in ('wallet-faucet-request','wallet-request-key','wallet-fund'):
                assert page.locator(node(name)+' button').is_disabled(), name
            disconnect.click()
            page.wait_for_function("() => !workerBridgeState.wallet.connected && workerWalletHookState==='idle' && !document.querySelector('[data-mcel-node=\"surface-node:worker.wallet-connect\"] button').disabled")
            assert disconnect.is_disabled()
            assert not any(r['method']=='POST' and r['address'].endswith(('/network-session','/settings','/multisession-key/request','/multisession-key/revoke','/wallet-funding/complete')) for r in page.evaluate('window.requests'))
            assert errors == [], errors
        finally:
            browser.close()


