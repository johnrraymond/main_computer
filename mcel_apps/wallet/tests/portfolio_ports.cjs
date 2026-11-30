const assert=require('node:assert/strict');
const {webcrypto,createHash}=require('node:crypto');globalThis.crypto=webcrypto;
require('../../../main_computer/web/applications/scripts/mcel-semantic-wallet-ports.js');
const user='0x'+'11'.repeat(20),org='0x'+'22'.repeat(20);const networkNames=['dev','test','testnet','mainnet'];
const profiles=networkNames.map((network,i)=>({network,chain_id:String(i===1||i===2?42424241:42424240+i),hub:`https://${network}.example`,currency:'MCXLAG',wallets:[user]}));
let balance=5n*10n**18n,transfers=0,simulateLost=false;const memory=new Map(),storage={getItem:k=>memory.get(k),setItem:(k,v)=>memory.set(k,v)};
function view(wallet,cluster,chain,b=balance){return {ok:true,wallet_address:wallet,cluster_id:cluster,chain_id:chain,account_id:'account',observed_at:Math.floor(Date.now()/1000),balance:{available_credit_wei:String(b),held_credit_wei:'0',spent_credit_wei:'0',earned_credit_wei:'0',bridge_completed_credit_wei:'1000000000000000000'},transactions:[],bridge_deposits:[],next_cursor:''};}
let pendingReceipt=null;let archive=[];let durablePending=null;let identityUnavailable=true,orgCalls=0,hubOffline=false;
const binding={wallet_address:org,hub_url:profiles[0].hub,cluster_id:"dev",chain_id:profiles[0].chain_id,revision:1};
const fetcher=async(path,opt={})=>{
 const body=opt.body?JSON.parse(opt.body):{};const result=()=>{
 if(path.endsWith('/backend')){
  if(body.operation==='inventory')return {networks:profiles,orgTargets:[],localOrg:{state:'BOUND',binding},watches:[]};
  if(body.operation==='summary')return {snapshots:[],credit_totals:[],native_totals:[],pending:durablePending,coverage:'OBSERVED_ONLY',observed_at:Math.floor(Date.now()/1000)};
  if(body.operation==='review'){const src=body.source;const network=src.network||'dev';return {scope:{network,wallet:src.wallet,cluster_id:src.cluster_id,chain_id:src.chain_id,target:src.kind==='org'?'local-org':'user'},recipient:body.recipient,asset:body.asset,amount_wei:body.amount_wei,available_wei:String(balance),fee_wei:'0',fee_state:'HUB_INTERNAL_NO_NATIVE_FEE',total_debit_wei:body.amount_wei,max_estimate_wei:String(balance),managed_signer_available:src.kind==='org',blockers:[],reviewable:true,currency:'Compute Credits'};}
  if(body.operation==='pending')return {pending:durablePending};
  if(body.operation==='history')return {records:archive,total:archive.length,counts:{},next_cursor:'',coverage:'OBSERVED_ONLY',native_history:'SUBMITTED_RECEIPTS_ONLY'};
  if(body.operation==='credit-status'){durablePending=null;return {pending:null,status:'confirmed'};}
 }
 if(path.endsWith('/identities')&&identityUnavailable)throw Error('LMS offline');
 if(path.endsWith('/identities'))return {schema:'mcel.slh.identities.v4b',state:'AVAILABLE',identities:[{deviceId:'admin',label:'Admin'}]};
 if(path.endsWith('/org')){orgCalls++;
  const b={wallet_address:org,hub_url:profiles[0].hub,cluster_id:'dev',chain_id:profiles[0].chain_id};const w={schema:'main-computer.slh-org-wallet.v1',state:'CURRENT',binding:b};
  if(body.operation==='inspect')return w;
  if(body.operation==='portfolio')return {wallet:w,portfolio:view(org,'dev',b.chain_id),managedSigner:true};
  if(body.operation==='managed-transfer'){transfers++;const intent=body.arguments.intent;pendingReceipt={ok:true,status:'confirmed',receipt_id:'receipt-org',...intent,intent_digest:createHash('sha256').update(McelSemanticWalletPorts.canonical(intent)).digest('hex')};if(simulateLost){archive.push({scope:{wallet:org,network:'dev',cluster_id:'dev',chain_id:intent.chain_id},type:'transfer-receipt',status:'CONFIRMED',evidence:{...intent,receipt_id:'receipt-org'}});throw Error('simulated disconnect');}return pendingReceipt;}
  if(body.operation==='managed-transfer-status')return pendingReceipt;
 }
 if(body.operation==='inventory')return {networks:profiles,orgTargets:[],localOrg:{state:'BOUND',binding}};
 if(body.operation==='local-observe')return hubOffline?{state:'HUB_READ_UNAVAILABLE_OR_NOT_AUTHORIZED',binding}:{state:'CURRENT',binding,portfolio:view(org,'dev',binding.chain_id)};
 const p=profiles.find(n=>n.network===body.network);
 if(body.operation==='observe')return {network:p.network,wallet_address:body.wallet,hub:p.hub,cluster_id:p.network,chain_id:p.chain_id,creditState:'CURRENT',nativeState:'CURRENT',nativeWei:'3000000000000000000',currency:'MCXLAG',checkpoint:{number:'0x1',hash:'0xabc'},portfolio:view(body.wallet,p.network,p.chain_id)};
 if(body.operation==='send'){assert.equal(body.intent.wallet_address,user);transfers++;return {ok:true,status:'confirmed',receipt_id:'receipt-user',...body.intent,intent_digest:createHash('sha256').update(McelSemanticWalletPorts.canonical(body.intent)).digest('hex')};}
 throw Error('unexpected '+JSON.stringify(body));};
 const x=result();return {ok:true,json:async()=>path.endsWith('/identities')?x:{ok:true,result:x}};
};
const eth={request:async({method})=>{if(method==='eth_accounts'||method==='eth_requestAccounts')return [user];if(method==='personal_sign')return '0x'+'aa'.repeat(65);throw Error('unexpected provider method '+method);}};
function request(intent,cap,op,runtime,risk,args={}){return {intentId:'intent:'+intent,appId:'wallet',capabilityId:'capability:'+cap,operation:op,runtimeMethod:runtime,risk,effectId:'effect:'+intent+'.request',arguments:args};}
const read=(i,o,m,a={})=>request(i,'wallet-observer',o,m,'external-read',a);
const send=(selected,destination='',recipient=org)=>request('send-credits','wallet-transfer','send','sendFunds','consequential',{selected,destination,recipient,amount:'1.000000000000000001',asset:'compute-credit'});
(async()=>{const port=McelSemanticWalletPorts.create({fetcher,provider:()=>eth,confirm:()=>true,storage});
 const discovered=await port.invoke(read('discover-wallets','inventory','discoverWallets'));assert.equal(discovered.find(r=>r.owner.startsWith('ORG-SLH')).wallet,org);assert.equal(orgCalls,0);
 const refresh=read('refresh-portfolio','portfolio','refreshPortfolio');assert(await port.authorize(refresh));let rows=await port.invoke(refresh);assert.equal(rows.length,5);assert.equal(rows.filter(r=>r.owner==='User').length,4);const source=rows.find(r=>r.owner==='User'&&r.network==='dev');const target=rows.find(r=>r.owner.startsWith('ORG-SLH'));assert.equal(target.bridged,'1');assert.equal(target.signer,'Read only / signer not connected');assert.equal(orgCalls,0);
 hubOffline=true;const offline=await port.invoke(refresh);assert.equal(offline.find(r=>r.id===target.id).wallet,org);assert.equal(offline.find(r=>r.id===target.id).available,'Not observed');assert.equal(orgCalls,0);hubOffline=false;
 identityUnavailable=false;await port.invoke(read('refresh-identities','identities','observeIdentities'));rows=await port.invoke(read('add-org','org','addOrg',{identity:'admin',target:'local',address:'',port:'',pin:''}));assert.equal(rows.find(r=>r.id===target.id).signer,'ORG managed signer');
 const review=async req=>port.invoke(read('review-transfer','review-transfer','reviewTransfer',req.arguments));
 const req=send(source.id,target.id,'');await assert.rejects(()=>port.invoke(req),/REVIEW_EXACT_DRAFT_FIRST/);assert.equal(transfers,0);await review(req);
 await assert.rejects(()=>port.invoke({...req,arguments:{...req.arguments,amount:'2'}}),/REVIEW_EXACT_DRAFT_FIRST/);assert.equal(transfers,0);await review(req);
 let r=await port.invoke(req);assert.equal(r.status,'CONFIRMED');assert.equal(transfers,1);
 simulateLost=true;const orgReq=send(target.id,'',user);await review(orgReq);r=await port.invoke(orgReq);assert.equal(r.status,'UNVERIFIED');assert.equal(transfers,2);assert.ok(JSON.parse(memory.get('mcel.wallet.portfolio.v2')).unresolved);const restored=McelSemanticWalletPorts.create({fetcher,provider:()=>eth,confirm:()=>true,storage});r=await restored.invoke(read('pending-status','pending-status','pendingStatus'));assert.equal(r.status,'CONFIRMED');assert.equal(transfers,2);assert.equal(JSON.parse(memory.get('mcel.wallet.portfolio.v2')).unresolved,undefined);
 const foreign=rows.find(r=>r.owner==='User'&&r.network==='testnet');await assert.rejects(()=>review(send(source.id,foreign.id,'')),/CROSS_NETWORK/);assert.equal(transfers,2);
 const detail=await port.invoke(read('inspect-wallet','inspect','inspectWallet',{selected:source.id}));assert.equal(detail.available,'5');assert.equal(detail.bridged,'1');console.log('WALLET_PORTS PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
