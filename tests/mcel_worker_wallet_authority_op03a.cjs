const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const store=new Map();
const ctx=vm.createContext({console,localStorage:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v)},window:null,document:{getElementById:()=>null},Date,setTimeout,clearTimeout,CustomEvent:class CustomEvent{constructor(type,init){this.type=type;this.detail=init?.detail;}},dispatchEvent:()=>true});ctx.window=ctx;ctx.__mcelWorker={app:{readState:()=>"testnet"}};
vm.runInContext(fs.readFileSync('main_computer/web/applications/scripts/mcel-marketplace-worker.js','utf8'),ctx);
(async()=>{
 const authority=ctx.McelWorkerWalletAuthority;
 const ADDR='0x'+'ab'.repeat(20);
 const CHAIN='0x28757b2';
 // Matrix row 1: Hub=No, Wallet=No -> connectReady=true, disconnectReady=false
 let row=authority.observe();assert.equal(row.connected,false);assert.equal(row.sessionReady,false);
 assert.equal(row.connectReady,true);assert.equal(row.disconnectReady,false);
 assert.equal(row.faucetReady,false);assert.equal(row.keyRequestReady,false);assert.equal(row.keyRevokeReady,false);
 assert.equal(row.balanceCheckReady,false);assert.equal(row.fundingReady,false);
 assert.match(row.sessionReason,/independently of Hub/i);
 assert.equal(row.recoveryConfirmed,false);
 row=await authority.execute('add-email',{value:'user@example.test'});assert.equal(row.recoveryEmails.length,1);assert.equal(row.recoveryEmails[0].value,'user@example.test');assert.match(row.walletStatus,/added locally/);
 row=await authority.execute('confirm-recovery');assert.equal(row.recoveryConfirmed,true);
 row=await authority.execute('remove-email',{id:row.recoveryEmails[0].id});assert.equal(row.recoveryConfirmed,false);assert.equal(row.recoveryEmails.length,0);
 row=await authority.execute('add-wallet',{value:ADDR});assert.equal(row.recoveryWallets.length,1);
 await assert.rejects(authority.execute('add-wallet',{value:'bad'}),/invalid-recovery-wallet/);
 await assert.rejects(authority.execute('fund',{amountCredits:'0'}),/invalid-funding-amount/);
 await assert.rejects(authority.execute('faucet',{ignored:'x'}),/invalid-command-or-arguments/);
 // Hub-dependent commands stay strictly gated when Hub is disconnected
 vm.runInContext('workerLoadNetworkSessionFromBackend=async()=>{};',ctx);
 await assert.rejects(authority.execute('faucet'),/matching-connected-marketplace-session-required/);
 await assert.rejects(authority.execute('fund',{amountCredits:'1'}),/matching-connected-marketplace-session-required/);
 await assert.rejects(authority.execute('check-balances'),/matching-connected-marketplace-session-required/);
 await assert.rejects(authority.execute('request-key'),/matching-connected-marketplace-session-required/);
 await assert.rejects(authority.execute('revoke-key'),/matching-connected-marketplace-session-required/);
 // Rejected MetaMask authorization (4001) keeps wallet disconnected
 vm.runInContext(`
   workerNetworkProfiles.testnet={chain_id:42424242,display_name:'Testnet',chain_rpc_url:'http://127.0.0.1:18545'};
   assertUiFallback=workerSelectedWalletProfile()?.chain_id===42424242 && workerNetworkSession.selected_network==='none';
   let rpcCalls=0, providerError=null, deferredResolve=null;
   const fakeProvider={
     async send(method){
       if(method==='eth_requestAccounts'){
         rpcCalls++;
         if(providerError)throw providerError;
         if(deferredResolve)await new Promise(r=>{deferredResolve=r;});
         return ['${ADDR}'];
       }
       if(method==='wallet_revokePermissions')return null;
       throw Error('unexpected '+method);
     },
     async getSigner(){return {getAddress:async()=>'${ADDR}'};},
     async getNetwork(){return {chainId:42424242n};}
   };
   workerGetWalletProviderContext=async()=>{
     workerWalletBrowserProvider=fakeProvider;
     return {browserProvider:fakeProvider,injectedProvider:{},providerInfo:{name:'isolated'}};
   };
   workerEnsureDevWalletChain=async(bp)=>({browserProvider:bp});
   workerFinalizeWalletNetworkAfterAccount=async(bp)=>({browserProvider:bp});
   checkWorkerWalletCreditBalance=async()=>null;
   workerLoadMultisessionKeysForWallet=async()=>{throw Error('must not load hub MSK while disconnected');};
 `,ctx);
 assert.equal(vm.runInContext('assertUiFallback',ctx),true);
 vm.runInContext('providerError=Object.assign(new Error("User rejected the request."),{code:4001});',ctx);
 row=await authority.execute('connect');
 assert.equal(row.connected,false);assert.equal(row.sessionReady,false);
 assert.equal(row.connectReady,true);assert.equal(row.disconnectReady,false);
 assert.match(row.walletStatus,/User rejected/);
 // Pending permission request (-32002) keeps wallet disconnected
 vm.runInContext('providerError=Object.assign(new Error("Request of type wallet_requestPermissions already pending"),{code:-32002});',ctx);
 row=await authority.execute('connect');
 assert.equal(row.connected,false);assert.equal(row.connectReady,true);assert.equal(row.disconnectReady,false);
 assert.match(row.walletStatus,/already pending/);
 // Repeated clicks while connect is in flight do not generate duplicate requests
 vm.runInContext('providerError=null; deferredResolve=true; rpcCalls=0;',ctx);
 const firstConnect=authority.execute('connect');
 await new Promise(r=>setTimeout(r,20));
 assert.equal(authority.observe().connectReady,false);
 assert.equal(authority.observe().disconnectReady,false);
 await assert.rejects(authority.execute('connect'),/operation-in-flight/);
 vm.runInContext('deferredResolve();',ctx);
 // Matrix row 2: Hub=No, Wallet=Yes -> connectReady=false, disconnectReady=true, Hub guards remain false
 row=await firstConnect;
 assert.equal(vm.runInContext('rpcCalls',ctx),1);
 assert.equal(row.sessionReady,false);assert.equal(row.connected,true);
 assert.equal(row.connectReady,false);assert.equal(row.disconnectReady,true);
 assert.equal(row.walletAddress,ADDR);assert.equal(row.chainId,CHAIN);
 assert.equal(row.faucetReady,false);assert.equal(row.keyRequestReady,false);assert.equal(row.keyRevokeReady,false);
 assert.equal(row.balanceCheckReady,false);assert.equal(row.fundingReady,false);
 assert.equal(vm.runInContext('workerNetworkSession.connection_status',ctx),'disconnected');
 // Disconnect while Hub=No returns to row 1
 row=await authority.execute('disconnect');
 assert.equal(row.sessionReady,false);assert.equal(row.connected,false);
 assert.equal(row.connectReady,true);assert.equal(row.disconnectReady,false);
 // Matrix row 3: Hub=Yes, Wallet=No -> connectReady=true, disconnectReady=false
 vm.runInContext('workerNetworkSession.selected_network="testnet";workerNetworkSession.connection_status="connected";workerLoadMultisessionKeysForWallet=async()=>null;',ctx);
 row=authority.observe();
 assert.equal(row.sessionReady,true);assert.equal(row.connected,false);
 assert.equal(row.connectReady,true);assert.equal(row.disconnectReady,false);
 // Matrix row 4: Hub=Yes, Wallet=Yes -> connectReady=false, disconnectReady=true, Hub guards unlock
 vm.runInContext('deferredResolve=null;',ctx);
 row=await authority.execute('connect');
 assert.equal(row.sessionReady,true);assert.equal(row.connected,true);
 assert.equal(row.connectReady,false);assert.equal(row.disconnectReady,true);
 assert.equal(row.keyRequestReady,true);assert.equal(row.balanceCheckReady,true);
 assert.equal(row.ring0KeyRequestReady,false);
 assert.match(row.keyReason,/requires updating/);
 // Disconnect while Hub=Yes keeps Hub connected
 row=await authority.execute('disconnect');
 assert.equal(row.sessionReady,true);assert.equal(row.connected,false);
 assert.equal(row.connectReady,true);assert.equal(row.disconnectReady,false);
 assert.equal(vm.runInContext('workerNetworkSession.connection_status',ctx),'connected');
 vm.runInContext('fundWorkerHubCredit=async(event,amount)=>{if(event!==undefined)throw Error("DOM event leaked");workerSaveHubCreditInputs(amount)};',ctx);
 row=await authority.execute('fund',{amountCredits:'2.50'});assert.equal(row.fundingAmount,'2.50');
 console.log('OP03A authority smoke PASS: no DOM bindings, recovery state, validation, wallet/Hub independence matrix, mismatch denial, explicit funding amount');
})().catch(e=>{console.error(e);process.exitCode=1;});
