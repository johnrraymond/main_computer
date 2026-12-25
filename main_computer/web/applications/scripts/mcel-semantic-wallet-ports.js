"use strict";
(function(global){
 const addr=/^0x[0-9a-f]{40}$/;const identityRE=/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;
 const str=v=>v==null?"":String(v);
 const normalize=v=>{const s=str(v).trim().toLowerCase();if(!addr.test(s)||s==="0x"+"0".repeat(40))throw Error("INVALID_WALLET_ADDRESS");return s;};
 const amountWei=value=>{if(typeof value!=="string"||! /^(?:0|[1-9][0-9]{0,58})(?:\.[0-9]{1,18})?$/.test(value))throw Error("INVALID_AMOUNT");const [w,f=""]=value.split(".");const n=BigInt(w)*10n**18n+BigInt(f.padEnd(18,"0"));if(n<=0n||n>=2n**256n)throw Error("INVALID_AMOUNT");return n.toString();};
 const displayWei=v=>{if(v==null)return "Not observed";if(!/^(0|[1-9][0-9]{0,77})$/.test(str(v)))throw Error("INVALID_BALANCE");const p=str(v).padStart(19,"0"),f=p.slice(-18).replace(/0+$/,"");return p.slice(0,-18)+(f?"."+f:"");};
 const canonical=v=>JSON.stringify(Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])));
 const hexMessage=v=>"0x"+Array.from(new TextEncoder().encode(canonical(v)),x=>x.toString(16).padStart(2,"0")).join("");
 const specs={
  "refresh-identities":["wallet-observer","identities","observeIdentities","external-read",[]],"discover-wallets":["wallet-observer","inventory","discoverWallets","external-read",[]],"refresh-portfolio":["wallet-observer","portfolio","refreshPortfolio","external-read",[]],"connect-provider":["wallet-observer","connect","connectProvider","external-read",[]],"add-wallet":["wallet-observer","watch","addWallet","external-read",["wallet"]],"add-org":["wallet-observer","org","addOrg","external-read",["identity","target","address","port","pin"]],"inspect-wallet":["wallet-observer","inspect","inspectWallet","external-read",["selected"]],"authorize-read":["wallet-observer","authorize","authorizeWalletRead","external-read",["selected"]],"next-history":["wallet-observer","history","nextHistoryPage","external-read",["selected"]],"send-credits":["wallet-transfer","send","sendFunds","consequential",["selected","destination","recipient","amount","asset"]],"retry-transfer":["wallet-transfer","retry","retryTransfer","consequential",[]]};
 const addSpec=(id,method,args=[],op=id)=>specs[id]=["wallet-observer",op,method,"external-read",args];
 for(const [id,original] of Object.entries({"background-discover":"discover-wallets","background-refresh":"refresh-portfolio","background-identities":"refresh-identities","background-inspect":"inspect-wallet"}))specs[id]=specs[original];
 for(const [id,method,args] of [["wallet-summary","summary"],["portfolio-preview","portfolioPreview"],["detail-preview","detailPreview",["selected"]],["transfer-preview","transferPreview",["selected"]],["organization-preview","organizationPreview"],["probe-networks","networkHealth"],["organization-status","organization"],["organization-wallets","organizationWallets"],["review-transfer","reviewTransfer",["selected","destination","recipient","amount","asset"]],["pending-status","pendingStatus"],["query-history","queryHistory",["search","network","wallet","target","type","from","to"]],["reload-history","reloadHistory",["network"]],["older-history","olderHistory",["network"]],["history-summary","historySummary",["network"]],["inspect-record","inspectRecord",["id"]],["export-history","exportHistory",["network"]],["watch-add","watchAdd",["network","wallet"]],["watch-remove","watchRemove",["network","wallet"]]])addSpec(id,method,args);
 for(const [id,original] of Object.entries({"background-summary":"wallet-summary","background-pending":"pending-status","background-history":"reload-history","background-network-health":"probe-networks","background-organization":"organization-status","background-inspect-record":"inspect-record"}))specs[id]=specs[original];
 specs["attach-native-hash"]=["wallet-transfer","attach","attachNativeHash","consequential",["hash"]];
 function admitted(r){const s=specs[r?.intentId?.slice(7)];return !!s&&r.appId==="wallet"&&r.capabilityId==="capability:"+s[0]&&r.operation===s[1]&&r.runtimeMethod===s[2]&&r.risk===s[3]&&r.effectId==="effect:"+r.intentId.slice(7)+".request"&&r.arguments&&Object.keys(r.arguments).sort().join(",")===s[4].slice().sort().join(",")&&Object.values(r.arguments).every(v=>typeof v==="string");}
 const emptyReceipt=(status,message)=>({status,message,transferId:"",receiptId:"",source:"",recipient:"",amount:""});
 const contextKey=c=>c.target==="local"?"local":`network:${c.address}:${c.port}`;
 function create({fetcher=global.fetch.bind(global),provider=()=>global.ethereum,confirm=message=>global.confirm(message),storage=global.localStorage}={}){
  const STORAGE="mcel.wallet.portfolio.v2";let saved={wallets:[],orgs:[],pending:null};
  try{const value=JSON.parse(storage?.getItem(STORAGE)||"null");if(value&&Array.isArray(value.wallets)&&Array.isArray(value.orgs))saved=value;}catch(_){}
  const persist=()=>{storage?.setItem(STORAGE,JSON.stringify(saved));};
  let known=new Map(),networkInfo=[],identities=[],accounts=new Set(),proofs=new Map(),busy=false,orgDiscovered=false;
  const entries=new Map();
  let parityRequestId=0;
  function parityTransport(detail){try{global.document?.dispatchEvent(new global.CustomEvent("mcel:parity-transport",{detail}));}catch(_){}}
  async function post(path,header,body){const requestId=++parityRequestId,start=performance.now();let status=0;
    parityTransport({phase:"request",requestId,endpoint:path,method:"POST"});
    try{const response=await fetcher(path,{method:"POST",credentials:"same-origin",headers:{Accept:"application/json","Content-Type":"application/json","X-MCEL-Wallet-Operation":header},body:JSON.stringify(body)});status=response.status;const out=await response.json();if(!response.ok||out.ok!==true)throw Error([str(out.error?.code)||"WALLET_REQUEST_FAILED",`HTTP ${response.status??"unknown"}`,str(out.error?.stage),str(out.error?.upstream_http_status??out.error?.upstream_status)].filter(Boolean).join(" / "));
      parityTransport({phase:"response",requestId,endpoint:path,status,outcome:"http-ok",durationMs:Math.round(performance.now()-start)});return out.result;}
    catch(error){parityTransport({phase:"response",requestId,endpoint:path,status,outcome:status>=400?"http-failed":"rejected",durationMs:Math.round(performance.now()-start)});throw error;}}
  const backend=(operation,args={})=>post("/api/applications/wallet/backend","backend",{operation,...args});
  let reviewed=null,reviewEpoch=0,historyFilters={from:Math.floor(Date.now()/1000)-7*86400},historyPage=null,historyRecords=[];
  const digest=async intent=>Array.from(new Uint8Array(await global.crypto.subtle.digest("SHA-256",new TextEncoder().encode(canonical(intent)))),b=>b.toString(16).padStart(2,"0")).join("");
  const iso=v=>v==null?"Unknown":new Date(v*1000).toISOString();
  const json=v=>JSON.stringify(v??null,null,2);
  const shortEvidence=e=>Object.entries(e||{}).slice(0,5).map(([k,v])=>`${k}: ${typeof v==="object"?JSON.stringify(v):v}`).join(" | ");
  const eventRow=r=>({id:r.id,time:iso(r.time),type:str(r.type),wallet:str(r.scope?.wallet),network:str(r.scope?.network),target:str(r.scope?.target),status:str(r.status),source:str(r.source),details:shortEvidence(r.evidence)});
  const api=body=>post("/api/applications/wallet/portfolio","portfolio",body);
  const orgApi=(context,operation,args={})=>post("/api/applications/wallet/org","org-wallet",{...context,operation,arguments:args});
  async function identityList(){const r=await fetcher("/api/applications/slh/identities",{credentials:"same-origin",headers:{Accept:"application/json"}});const x=await r.json();if(!r.ok||x.schema!=="mcel.slh.identities.v4b"||x.state!=="AVAILABLE"||!Array.isArray(x.identities))throw Error("IDENTITY_DIRECTORY_UNAVAILABLE");identities=x.identities.filter(i=>identityRE.test(i.deviceId)&&typeof i.label==="string").map(i=>({deviceId:i.deviceId,label:i.label}));return identities;}
  async function browserAccounts(request=false){const eth=provider();if(!eth?.request){accounts=new Set();return;}const a=await eth.request({method:request?"eth_requestAccounts":"eth_accounts"});accounts=new Set((Array.isArray(a)?a:[]).map(str).map(a=>a.toLowerCase()).filter(a=>addr.test(a)));if(request){saved.wallets=[...new Set([...saved.wallets,...accounts])];persist();}}
  async function sign(wallet,intent){const eth=provider();if(!eth?.request)throw Error("BROWSER_WALLET_PROVIDER_REQUIRED");const list=await eth.request({method:"eth_requestAccounts"});if(!Array.isArray(list)||!list.some(a=>str(a).toLowerCase()===wallet))throw Error("AUTHORIZE_SOURCE_ACCOUNT_IN_BROWSER_WALLET");const signature=await eth.request({method:"personal_sign",params:[hexMessage(intent),wallet]});if(!/^0x[0-9a-fA-F]{130}$/.test(signature))throw Error("INVALID_WALLET_SIGNATURE");return {intent,signature};}
  function project(e){const x=e.data||{},v=x.portfolio||{},b=v.balance||x.balance||{};return {id:e.id,owner:e.owner,network:e.network,wallet:e.wallet||"",hub:str(x.hub||e.hub),cluster:str(x.cluster_id),chain:str(x.chain_id),available:displayWei(b.available_credit_wei),held:displayWei(b.held_credit_wei),spent:displayWei(b.spent_credit_wei),earned:displayWei(b.earned_credit_wei??b.hub_earned_credit_wei),bridged:displayWei(b.bridge_completed_credit_wei),native:x.nativeWei!=null?displayWei(x.nativeWei)+" "+str(x.currency):str(x.nativeState||"Not observed"),status:str(x.creditState||"NOT_OBSERVED")+(x.nativeState&&x.nativeState!=="CURRENT"?" / "+x.nativeState:""),signer:e.managed?"ORG managed signer":accounts.has(e.wallet)?"Browser account":"Read only / signer not connected",observedAt:v.observed_at?new Date(v.observed_at*1000).toISOString():""};}
  function rows(){return [...entries.values()].sort((a,b)=>a.network.localeCompare(b.network)||a.owner.localeCompare(b.owner)||str(a.wallet).localeCompare(str(b.wallet))).map(project);}
  async function readUser(e,before=""){const proof=proofs.get(e.id);if(proof&&proof.intent.expires_at<=Math.floor(Date.now()/1000))proofs.delete(e.id);try{e.data=await api({operation:"observe",network:e.network,wallet:e.wallet,proof:proofs.get(e.id)||null,before});if(e.data.wallet_address!==e.wallet||e.data.network!==e.network)throw Error("WALLET_OBSERVATION_MISMATCH");}catch(err){e.data={creditState:"UNAVAILABLE: "+str(err.message),hub:e.hub};}return e;}
  async function readOrg(e,before=""){
    try{let x=await orgApi(e.context,"portfolio",{limit:50,before});if(x.pairingRequired){e.data={creditState:"PAIRING_REQUIRED: verify TLS pin "+str(x.tlsSha256)};return e;}
      const w=x.wallet,b=w?.binding,v=x.portfolio;if(w?.schema!=="main-computer.slh-org-wallet.v1"||!b||!v||v.wallet_address!==b.wallet_address||v.cluster_id!==b.cluster_id||v.chain_id!==b.chain_id)throw Error("ORG_OBSERVATION_MISMATCH");
      e.wallet=normalize(b.wallet_address);e.hub=b.hub_url;e.managed=x.managedSigner===true;
      const p=networkInfo.find(n=>n.hub.replace(/\/$/,"")===b.hub_url.replace(/\/$/,"")&&n.chain_id===b.chain_id);e.network=p?.network||"ORG custom Hub";
      e.data={portfolio:v,hub:b.hub_url,cluster_id:b.cluster_id,chain_id:b.chain_id,creditState:w.state,nativeState:"RPC_NOT_CONFIGURED"};
      if(p){const native=await api({operation:"observe",network:p.network,wallet:e.wallet,proof:null,before:""}).catch(()=>null);if(native){for(const k of ["nativeWei","nativeState","checkpoint","currency","escrow","escrowState"])if(k in native)e.data[k]=native[k];}}
    }catch(err){e.managed=false;e.data={creditState:"ORG_UNAVAILABLE: "+str(err.message),hub:e.hub};}
    return e;
  }
  async function readLocal(e,before=""){
    const binding=e.binding;
    try{
      const x=await api({operation:"local-observe",wallet:e.wallet,before});
      if(!x.binding||["wallet_address","hub_url","cluster_id","chain_id","revision"].some(k=>x.binding[k]!==binding[k]))throw Error("LOCAL_ORG_BINDING_CHANGED");
      e.data={hub:binding.hub_url,cluster_id:binding.cluster_id,chain_id:binding.chain_id,creditState:x.state,nativeState:"RPC_NOT_CONFIGURED"};
      if(x.state==="CURRENT"){
        if(x.portfolio?.wallet_address!==e.wallet||x.portfolio?.cluster_id!==binding.cluster_id||x.portfolio?.chain_id!==binding.chain_id)throw Error("LOCAL_ORG_OBSERVATION_MISMATCH");
        e.data.portfolio=x.portfolio;
      }
      if(e.network!=="ORG custom Hub"){
        const native=await api({operation:"observe",network:e.network,wallet:e.wallet,proof:null,before:""}).catch(()=>null);
        if(native?.wallet_address===e.wallet&&native.network===e.network)for(const k of ["nativeWei","nativeState","checkpoint","currency","escrow","escrowState"])if(k in native)e.data[k]=native[k];
      }
    }catch(err){e.data={hub:e.hub,cluster_id:binding.cluster_id,chain_id:binding.chain_id,creditState:"LOCAL_ORG_UNAVAILABLE: "+str(err.message)};}
    return e;
  }
  async function read(e,before=""){return e.local?readLocal(e,before):e.context?readOrg(e,before):readUser(e,before);}
  function installLocal(status){
    const b=status?.binding;
    if(!b){entries.delete("org:local");entries.set("org:local-status",{id:"org:local-status",owner:"ORG-SLH (This Computer)",network:"Unbound",wallet:"",statusOnly:true,data:{creditState:status?.state||"LOCAL_ORG_DISCOVERY_UNAVAILABLE"}});return;}
    entries.delete("org:local-status");
    const wallet=normalize(b.wallet_address),p=networkInfo.find(n=>n.hub.replace(/\/$/,"")===b.hub_url.replace(/\/$/,"")&&n.chain_id===b.chain_id);
    const old=entries.get("org:local"),same=old?.wallet===wallet&&old?.binding?.revision===b.revision&&old?.hub===b.hub_url&&old?.binding?.cluster_id===b.cluster_id&&old?.binding?.chain_id===b.chain_id;
    const e={id:"org:local",owner:"ORG-SLH (This Computer)",local:true,binding:b,wallet,hub:b.hub_url,network:p?.network||"ORG custom Hub",data:{hub:b.hub_url,cluster_id:b.cluster_id,chain_id:b.chain_id,creditState:"BOUND_NOT_OBSERVED"}};
    if(same&&old.context){e.context=old.context;e.managed=old.managed;}
    entries.set(e.id,e);
  }
  async function parallel(items,fn,n=6){let index=0;await Promise.all(Array.from({length:Math.min(n,items.length)},async()=>{while(index<items.length){const item=items[index++];await fn(item);}}));}
  function addContext(c){const key=contextKey(c),id="org:"+key;const e=entries.get(id)||{id,owner:"ORG-SLH "+key,network:"Unbound",wallet:"",context:c};e.context=c;entries.set(id,e);return e;}
  async function discoverOrgs(targets){
    if(orgDiscovered||!targets.length)return;
    try{if(!identities.length)await identityList();}catch(_){return;}
    orgDiscovered=true;
    const candidates=targets.map(t=>({target:"network",address:t.address,port:t.port,pin:""}));
    await parallel(candidates.filter(c=>!saved.orgs.some(x=>contextKey(x)===contextKey(c))),async c=>{
      // Try the user's existing LMS identities; never trust a new TLS fingerprint automatically.
      for(const identity of identities){const context={...c,identity:identity.deviceId};try{const v=await orgApi(context,"inspect");if(v.pairingRequired)break;if(v.schema!=="main-computer.slh-org-wallet.v1")continue;saved.orgs.push(context);addContext(context);persist();return;}catch(_){}}
      const e=addContext({...c,identity:""});e.data={creditState:"ADMIN_IDENTITY_REQUIRED"};
    },3);
  }
  async function discover(){
    const inventory=await backend("inventory");networkInfo=inventory.networks;installLocal(inventory.localOrg);try{await browserAccounts();}catch(_){}
    const wallets=new Set([...saved.wallets,...accounts].map(str).map(v=>v.toLowerCase()).filter(v=>addr.test(v)));
    // Remember public addresses, not provider credentials or private keys.
    saved.wallets=[...wallets];persist();
    for(const n of networkInfo)for(const wallet of new Set([...wallets,...(n.wallets||[]).map(v=>str(v).toLowerCase()).filter(v=>addr.test(v))])){const id=`user:${n.network}:${wallet}`;if(!entries.has(id))entries.set(id,{id,owner:"User",network:n.network,wallet,hub:n.hub});}
    const allowed=new Set();for(const w of inventory.watches||[]){const n=networkInfo.find(n=>n.network===w.network);if(!n)continue;const wallet=normalize(w.wallet),id=`user:${n.network}:${wallet}`;allowed.add(id);if(!entries.has(id))entries.set(id,{id,owner:"User",network:n.network,wallet,hub:n.hub,watchOnly:true});}
    for(const [id,e] of entries)if(e.watchOnly&&!allowed.has(id)&&!wallets.has(e.wallet)&&!networkInfo.some(n=>n.network===e.network&&(n.wallets||[]).map(v=>str(v).toLowerCase()).includes(e.wallet)))entries.delete(id);
    for(const c of saved.orgs){if(c&&identityRE.test(c.identity)&&c.target==="network")addContext(c);}
    return inventory;
  }
  async function refresh(){
    const inventory=await discover();
    await discoverOrgs(inventory.orgTargets||[]);
    await parallel([...entries.values()].filter(e=>!e.statusOnly&&(e.local||!e.context||e.context.identity)),e=>read(e));return rows();
  }
  function entry(id){const e=entries.get(id);if(!e||!e.wallet)throw Error("SELECT_OBSERVED_WALLET");return e;}
  function detail(e){const p=project(e);delete p.id;delete p.owner;const view=e.data?.portfolio;return {...p,history:view?.transactions?.map(t=>`${t.created_at} | ${t.transaction_type} | ${displayWei(t.credit_wei)} | ${t.transaction_id}${t.deposit_id?" | deposit "+t.deposit_id:""}`).join("\n")||"No verified transaction history",nextPage:view?.next_cursor?"More transactions available":"No further page",bridgeDetails:view?.bridge_deposits?.map(d=>`${d.created_at} | ${d.status} | ${displayWei(d.deposit_amount_units)} | ${d.deposit_id}${d.completion_tx_hash?" | completed "+d.completion_tx_hash:""}`).join("\n")||"No verified deposit records",escrow:e.data?.escrow?Object.entries(e.data.escrow).map(([k,v])=>k+": "+displayWei(v)).join("\n")+"\nOn-chain collateral, not additional spendable Hub credits":str(e.data?.escrowState||"Not observed")};}
  async function inspectWallet(e){await read(e);const live=detail(e);try{const summary=await backend("summary");const target=e.local?"local-org":e.context?"org:"+e.context.address+":"+e.context.port:"user";const match=summary.snapshots?.find(r=>!r.superseded&&r.scope?.network===e.network&&r.scope?.wallet===e.wallet&&r.scope?.cluster_id===str(e.data?.cluster_id)&&r.scope?.chain_id===str(e.data?.chain_id)&&r.scope?.target===target);if(match){const r=await backend("detail",{scope_id:match.id});live.status+=" / Archive "+r.freshness;}}catch(err){live.status+=" / Archive unavailable: "+str(err.message);}return live;}
  async function authorizeRead(e){if(e.local||e.context)return detail(await read(e));if(!e.data?.cluster_id)await read(e);const x=e.data;if(!x?.cluster_id||!x.chain_id)throw Error("HUB_SCOPE_UNVERIFIED");if(!confirm(`Authorize read-only Hub inspection for ${e.wallet} on ${e.network} (${x.cluster_id}) for 24 hours? This cannot spend credits.`))return detail(e);const intent={schema:"main-computer.wallet-read.v1",cluster_id:x.cluster_id,chain_id:x.chain_id,wallet_address:e.wallet,expires_at:Math.floor(Date.now()/1000)+86300};proofs.set(e.id,await sign(e.wallet,intent));return detail(await read(e));}
  async function overview(){const x=await backend("summary");const scoped=[...entries.values()].filter(e=>e.wallet);const connected=scoped.filter(e=>accounts.has(e.wallet)||e.managed).length;return {connected:`${connected} / ${scoped.length} observed scopes`,credits:x.credit_totals.map(r=>`${r.cluster_id} / ${r.chain_id}: ${displayWei(r.available_wei)} credits`).join("\n")||"No recent verified credit totals",native:x.native_totals.map(r=>`${r.network} / ${r.chain_id}: ${displayWei(r.balance_wei)} ${r.currency}`).join("\n")||"No recent verified native totals",pending:x.pending?`${x.pending.kind}: ${x.pending.status}`:saved.pending||saved.unresolved?"Browser submission requires reconciliation":"None recorded",coverage:x.coverage+" • "+iso(x.observed_at)};}
  async function networkHealth(){return Promise.all(networkInfo.map(async n=>{try{const x=await backend("network-health",{network:n.network});return {id:n.network,network:n.network,hub:n.hub,chain:str(n.chain_id),status:x.network_state||(x.hub_state==="SCOPE_VERIFIED"&&x.native_state==="CHAIN_VERIFIED"?"OPERATIONAL":"PARTIALLY AVAILABLE / UNVERIFIED"),hubState:str(x.hub_state),rpcState:str(x.native_state),diagnostic:[x.hub_error?.code,x.hub_error?.http_status,x.native_error,x.credit_transfer_supported===false?"Hub credit transfers unsupported":null].filter(v=>v!=null).join(" / ")};}catch(err){return {id:n.network,network:n.network,hub:n.hub,chain:str(n.chain_id),status:"PROBE FAILED",hubState:"Unknown",rpcState:"Unknown",diagnostic:str(err.message)};}}));}
  async function organization(){const x=await backend("organization");const b=x.localOrg?.binding;return {binding:[x.localOrg?.state,b?.wallet_address,b?.hub_url,b?.cluster_id,b?.chain_id,b?.revision==null?null:`Revision ${b.revision}`].filter(v=>v!=null).join(" | ")||"Unbound / unknown",targets:(x.orgTargets||[]).map(t=>`${t.address}:${t.port}`).join("\n")||"No saved remote targets",diagnostics:(x.diagnostics||[]).slice(0,10).map(r=>`${iso(r.time)} | ${r.status} | ${shortEvidence(r.evidence)}`).join("\n")||"No endpoint evidence recorded",coverage:x.coverage};}
  function filters(a){const f={};for(const k of ["search","network","wallet","target","type"]){const v=a[k].trim();if(v && !(k==="network"&&v==="all"))f[k]=k==="wallet"?normalize(v):v;}for(const k of ["from","to"]){const v=a[k].trim();if(!v)continue;if(!/^\d{4}-\d{2}-\d{2}$/.test(v))throw Error("USE_UTC_DATE_YYYY_MM_DD");const ms=Date.parse(v+"T00:00:00Z");if(!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,10)!==v||ms<0)throw Error("INVALID_HISTORY_DATE");f[k]=ms/1000+(k==="to"?86399:0);}if(f.from!=null&&f.to!=null&&f.from>f.to)throw Error("INVALID_HISTORY_DATE_RANGE");return f;}
  function scopedHistoryFilters(network){
    const f={...historyFilters};
    if(network==="all"||network==="")delete f.network;
    else f.network=network;
    return f;
  }
  async function loadHistory(next=false,f=historyFilters){
    if(next&&canonical(f)!==canonical(historyFilters))next=false;
    if(next&&!historyPage?.next_cursor)return historyRecords;const x=await backend("history",{filters:f,limit:50,cursor:next?historyPage.next_cursor:""});historyFilters=f;historyPage=x;historyRecords=next?[...new Map([...historyRecords,...x.records.map(eventRow)].map(r=>[r.id,r])).values()]:x.records.map(eventRow);return historyRecords;}
  async function evidencePreview(kind,selected){
    if(kind==="portfolio"||kind==="organization"){
      const filters=kind==="organization"?{type:"org-endpoint"}:{};
      const x=await backend("history",{filters,limit:5,cursor:""});return x.records.map(eventRow);
    }
    const e=entries.get(selected);if(!e?.wallet||!e.data?.chain_id)return [];
    const target=e.local?"local-org":e.context?"org:"+e.context.address+":"+e.context.port:"user";
    const filters={network:e.network,wallet:e.wallet,target};
    const types=kind==="transfer"?["transfer-receipt","native-receipt"]:[null];
    const batches=await Promise.all(types.map(type=>backend("history",{filters:{...filters,...(type?{type}:{})},limit:20,cursor:""})));
    const scoped=batches.flatMap(x=>x.records).filter(r=>r.scope?.network===e.network && r.scope?.wallet===e.wallet && r.scope?.target===target && str(r.scope?.chain_id)===str(e.data.chain_id) && str(r.scope?.cluster_id)===str(e.data.cluster_id));
    return [...new Map(scoped.map(r=>[r.id,r])).values()].sort((a,b)=>(b.time??-1)-(a.time??-1)||b.id.localeCompare(a.id)).slice(0,5).map(eventRow);
  }
  function historySummary(network){const f=scopedHistoryFilters(network);const page=canonical(f)===canonical(historyFilters)?historyPage:null;return {total:page?`${historyRecords.length} loaded / ${page.total} matching`:"No query completed",counts:page?Object.entries(page.counts||{}).map(([type,count])=>`${type}: ${count}`).join("\n")||"No matching record types":"Unknown",filters:Object.keys(f).length?Object.entries(f).map(([key,value])=>`${key}: ${["from","to"].includes(key)?iso(value):value}`).join("\n"):"All scopes and times",coverage:page?`${page.coverage} / ${page.native_history}`:"Not observed",pagination:page?.next_cursor?"Older records available":"No additional archived page observed"};}
  async function inspectRecord(id){if(!id)return {id:"",scope:"",time:"",type:"",status:"No record selected",source:"",evidence:""};if(!historyRecords.some(r=>r.id===id))throw Error("SELECT_RECORD_FROM_CURRENT_QUERY");const r=await backend("record",{id});return {id:r.id,scope:json(r.scope),time:iso(r.time),type:r.type,status:r.status,source:r.source,evidence:json(r.evidence)};}
  async function exportHistory(network){const x=await backend("history-export",{filters:scopedHistoryFilters(network),limit:100,cursor:""});const url=global.URL.createObjectURL(new Blob([json(x)],{type:"application/json"}));try{const a=global.document.createElement("a");a.href=url;a.download="wallet-history.json";a.click();}finally{global.setTimeout(()=>global.URL.revokeObjectURL(url),1000);}return `${x.records.length} records exported${x.truncated?" (bounded first page; continuation cursor included)":""}. Observed evidence only.`;}
  function pendingReceipt(p,status=p?.status||"NONE",message=""){return p?{status,message,transferId:p.id,receiptId:p.hash||"",source:p.scope?.wallet||"",recipient:p.recipient,amount:displayWei(p.amount_wei)}:emptyReceipt(status,message||"No durable pending transfer");}
  async function reconcileMarker(){const m=saved.unresolved;if(!m)return null;const x=await backend("history",{filters:{network:m.network,wallet:m.source,type:"transfer-receipt",search:m.transferId},limit:50,cursor:""});const row=x.records.find(r=>r.scope?.wallet===m.source&&r.scope?.network===m.network&&r.scope?.cluster_id===m.cluster&&r.scope?.chain_id===m.chain&&r.evidence?.transfer_id===m.transferId&&r.evidence?.recipient_wallet_address===m.recipient&&r.evidence?.credit_wei===m.amount&&["CONFIRMED","EXPIRED_NOT_COMMITTED"].includes(r.status));if(!row)return null;delete saved.unresolved;persist();return {...emptyReceipt(row.status,"Verified original credit receipt in durable History"),transferId:m.transferId,receiptId:row.evidence.receipt_id||"",source:m.source,recipient:m.recipient,amount:displayWei(m.amount)};}
  async function pendingStatus(){const {pending}=await backend("pending");if(pending)return pendingReceipt(pending,pending.status,"Resolve the original transaction; do not send again"+(saved.nativeCandidate?.id===pending.id?"; candidate "+saved.nativeCandidate.hash:""));if(saved.unresolved){const r=await reconcileMarker();if(r)return r;return {...emptyReceipt("UNVERIFIED","Previous credit submission lacks verified resolution; inspect History before another send"),transferId:saved.unresolved.transferId};}return saved.pending?emptyReceipt("LEGACY_PENDING","Legacy browser pending preserved; owner/scope reconciliation required before another submission"):emptyReceipt("NONE","No durable pending transfer");}
  async function settlePending(){const {pending:p}=await backend("pending");if(!p)return pendingStatus();if(p.kind==="native"&&!p.hash&&saved.nativeCandidate?.id===p.id&&/^0x[0-9a-f]{64}$/.test(saved.nativeCandidate.hash)){if(confirm(`Verify retained candidate hash ${saved.nativeCandidate.hash}? No funds will be submitted.`)){const result=await backend("native-attach",{id:p.id,hash:saved.nativeCandidate.hash});return pendingReceipt({...p,hash:saved.nativeCandidate.hash},result.status,"Registry receipt verification: "+result.status);}}if(p.kind==="native"&&!p.hash)return pendingReceipt(p,"SUBMISSION_OUTCOME_UNKNOWN","No verified hash; reconcile browser transaction before any new send");try{const status=await backend(p.kind==="native"?"native-status":"credit-status",{id:p.id});if(p.kind==="credit"&&status.pending&&confirm(`Retry the same stored credit transfer ${p.id} from ${p.scope.wallet} to ${p.recipient}? No new transfer ID will be created.`)){const result=await backend("credit-retry",{id:p.id,confirmed:true});return pendingReceipt(p,str(result.status),"Original intent status: "+str(result.status));}return pendingReceipt(p,str(status.status),"Original transfer status: "+str(status.status));}catch(err){return pendingReceipt(p,"UNVERIFIED",str(err.message));}}
  async function verifyNativeNetwork(e,eth,checkpoint=e.data?.checkpoint){if(!eth?.request||!checkpoint||e.data.nativeState!=="CURRENT")throw Error("CHAIN_OBSERVATION_REQUIRED");const chain=await eth.request({method:"eth_chainId"});if(BigInt(chain)!==BigInt(e.data.chain_id))throw Error("SWITCH_BROWSER_WALLET_TO_SELECTED_NETWORK");const block=await eth.request({method:"eth_getBlockByNumber",params:[checkpoint.number,false]});if(!block||str(block.hash).toLowerCase()!==str(checkpoint.hash).toLowerCase())throw Error("BROWSER_RPC_NETWORK_MISMATCH");}
  async function draft(a){const e=entry(a.selected);await read(e);const x=e.data;const wei=amountWei(a.amount.trim());if(a.destination&&a.recipient.trim())throw Error("CHOOSE_RECIPIENT_OR_ADDRESS_NOT_BOTH");const dest=a.destination?entry(a.destination):null;if(dest){await read(dest);if(dest.network!==e.network||!dest.data?.chain_id||dest.data.chain_id!==x.chain_id||(a.asset==="compute-credit"&&(!dest.data.cluster_id||dest.data.cluster_id!==x.cluster_id)))throw Error("CROSS_NETWORK_OR_CLUSTER_TRANSFER_NOT_SUPPORTED");}const recipient=normalize(dest?dest.wallet:a.recipient);if(recipient===e.wallet)throw Error("SELF_TRANSFER");if((e.local||e.context)&&!e.context)throw Error("AUTHORIZE_LOCAL_ORG_TRANSFER_FIRST");const source=e.context?{kind:"org",context:{...e.context,pin:""},wallet:e.wallet,cluster_id:str(x.cluster_id),chain_id:str(x.chain_id)}:{kind:"user",network:e.network,wallet:e.wallet,proof:proofs.get(e.id)||null,cluster_id:str(x.cluster_id),chain_id:str(x.chain_id)};return {e,body:{source,recipient,asset:a.asset,amount_wei:wei}};}
  const draftKey=a=>canonical(a);
  function reviewProjection(r){return {status:r.reviewable?"REVIEWED":"BLOCKED",source:r.scope.wallet,recipient:r.recipient,asset:str(r.currency||r.asset),amount:displayWei(r.amount_wei),available:displayWei(r.available_wei),fee:displayWei(r.fee_wei)+" / "+r.fee_state,total:displayWei(r.total_debit_wei),max:displayWei(r.max_estimate_wei),scope:`${r.scope.network} / ${r.scope.cluster_id} / ${r.scope.chain_id}`,authority:r.managed_signer_available?"Managed signer eligible; explicit consent required":"Browser signature required; read proof is not spend authority",blockers:r.blockers.join(" / ")||"None reported; confirmation and signer still required"};}
  async function reviewTransfer(a){reviewed=null;const epoch=reviewEpoch;const {body}=await draft(a);const r=await backend("review",body);if(saved.unresolved)await reconcileMarker();if(saved.pending||saved.unresolved)r.blockers=[...r.blockers,"BROWSER_PENDING_RECONCILIATION_REQUIRED"],r.reviewable=false;if(epoch!==reviewEpoch)throw Error("DRAFT_CHANGED_REVIEW_AGAIN");reviewed={key:draftKey(a),body,result:r,at:Date.now(),epoch};return reviewProjection(r);}
  const sameReview=(r,q)=>r.reviewable&&q.reviewable&&canonical(r.scope)===canonical(q.scope)&&["recipient","asset","amount_wei","fee_wei","total_debit_wei","managed_signer_available"].every(k=>r[k]===q[k]);
  async function send(e,a){const prior=reviewed;reviewed=null;if(!prior||prior.key!==draftKey(a)||Date.now()-prior.at>60000||!prior.result.reviewable)throw Error("REVIEW_EXACT_DRAFT_FIRST");if(saved.pending||saved.unresolved)throw Error("BROWSER_PENDING_RECONCILIATION_REQUIRED");const {body}=await draft(a);const r=await backend("review",body);if(prior.epoch!==reviewEpoch||!sameReview(prior.result,r))throw Error("REVIEW_CHANGED_REFRESH_REQUIRED");const source=e.wallet,recipient=body.recipient,wei=body.amount_wei,eth=provider();if(a.asset==="native"){await verifyNativeNetwork(e,eth,r.checkpoint);const acc=await eth.request({method:"eth_requestAccounts"});if(!acc.some(v=>str(v).toLowerCase()===source))throw Error("SOURCE_WALLET_SIGNER_REQUIRED");}
    if(!confirm(`Authorize and submit ${displayWei(wei)} ${r.currency||r.asset}?\nFrom: ${source}\nTo: ${recipient}\nNetwork: ${r.scope.network} / ${r.scope.chain_id}\nCluster: ${r.scope.cluster_id}\nEstimated fee: ${displayWei(r.fee_wei)}\nEstimated total debit: ${displayWei(r.total_debit_wei)}\nFee estimates are not maximums.`))return emptyReceipt("CANCELLED","No funds submitted");
    if(prior.epoch!==reviewEpoch)throw Error("DRAFT_CHANGED_REVIEW_AGAIN");
    if(a.asset==="native"){
      await verifyNativeNetwork(e,eth,r.checkpoint);const p=await backend("native-prepare",body);let hash;
      try{await verifyNativeNetwork(e,eth,p.checkpoint);hash=await eth.request({method:"eth_sendTransaction",params:[{from:source,to:recipient,value:"0x"+BigInt(wei).toString(16)}]});if(!/^0x[0-9a-fA-F]{64}$/.test(hash))throw Error("INVALID_CHAIN_TRANSACTION_HASH");}catch(err){if(err?.code===4001){await backend("native-reject",{id:p.id,provider_code:4001,confirmed:true});return pendingReceipt(p,"CANCELLED_CLIENT_REPORTED","Provider rejected transaction");}return pendingReceipt(p,"UNVERIFIED","Submission outcome unknown; no resend. "+str(err.message));}
      saved.nativeCandidate={id:p.id,hash:hash.toLowerCase()};persist();try{const x=await backend("native-attach",{id:p.id,hash});if(["CONFIRMED","FAILED"].includes(x.status)){delete saved.nativeCandidate;persist();}return pendingReceipt({...p,hash},x.status,"Registry receipt verification: "+x.status);}catch(err){return pendingReceipt({...p,hash},"UNVERIFIED","Retain candidate hash; use recovery. "+str(err.message));}
    }
    const intent={schema:"main-computer.org-credit-transfer.v1",transfer_id:global.crypto.randomUUID(),cluster_id:r.scope.cluster_id,chain_id:r.scope.chain_id,wallet_address:source,recipient_wallet_address:recipient,credit_wei:wei,expires_at:Math.floor(Date.now()/1000)+300};const managed=r.managed_signer_available===true;const proof=managed?{intent}:await sign(source,intent);const base={transferId:intent.transfer_id,receiptId:"",source,recipient,amount:displayWei(wei)};if(prior.epoch!==reviewEpoch)throw Error("DRAFT_CHANGED_REVIEW_AGAIN");saved.unresolved={transferId:intent.transfer_id,network:r.scope.network,cluster:r.scope.cluster_id,chain:r.scope.chain_id,source,recipient,amount:wei};persist();try{const result= e.context?await orgApi({...e.context,pin:""},managed?"managed-transfer":"transfer",proof):await api({operation:"send",network:e.network,wallet:source,...proof});if(result?.ok!==true||result.status!=="confirmed"||!result.receipt_id||Object.keys(intent).some(k=>intent[k]!==result[k])||result.intent_digest!==await digest(intent))throw Error("TRANSFER_RECEIPT_UNVERIFIED");delete saved.unresolved;persist();return {...base,status:"CONFIRMED",message:"Hub confirmed original atomic transfer",receiptId:result.receipt_id};}catch(err){return {...base,status:"UNVERIFIED",message:"Check durable pending and History before another submission: "+str(err.message)};}
  }
  let queue=Promise.resolve();
  return Object.freeze({invalidateReview:()=>{reviewed=null;++reviewEpoch;},authorize:async r=>admitted(r),invoke:r=>{if(!admitted(r))return Promise.reject(Error("WALLET_OPERATION_NOT_ADMITTED"));const task=queue.then(async()=>{busy=true;try{const a=r.arguments;switch(r.intentId.replace("intent:background-discover","intent:discover-wallets").replace("intent:background-refresh","intent:refresh-portfolio").replace("intent:background-identities","intent:refresh-identities").replace("intent:background-inspect","intent:inspect-wallet").replace("intent:background-summary","intent:wallet-summary").replace("intent:background-pending","intent:pending-status").replace("intent:background-history","intent:reload-history").replace("intent:background-network-health","intent:probe-networks").replace("intent:background-organization","intent:organization-status").replace("intent:background-inspect-record","intent:inspect-record")){
   case "intent:wallet-summary":return overview();
   case "intent:portfolio-preview":return evidencePreview("portfolio");
   case "intent:detail-preview":return evidencePreview("detail",a.selected);
   case "intent:transfer-preview":return evidencePreview("transfer",a.selected);
   case "intent:organization-preview":return evidencePreview("organization");
   case "intent:probe-networks":return networkHealth();
   case "intent:organization-status":return organization();
   case "intent:organization-wallets":return rows().filter(r=>r.owner.startsWith("ORG-SLH"));
   case "intent:review-transfer":return reviewTransfer(a);
   case "intent:pending-status":return pendingStatus();
   case "intent:query-history":return loadHistory(false,filters(a));
   case "intent:reload-history":return loadHistory(false,scopedHistoryFilters(a.network));
   case "intent:older-history":return loadHistory(true,scopedHistoryFilters(a.network));
   case "intent:history-summary":return historySummary(a.network);
   case "intent:inspect-record":return inspectRecord(a.id);
   case "intent:export-history":return exportHistory(a.network);
   case "intent:watch-add":case "intent:watch-remove":await backend(r.intentId.slice(7),{network:a.network.trim(),wallet:normalize(a.wallet)});return refresh();
   case "intent:refresh-identities":return identityList();
   case "intent:discover-wallets":await discover();return rows();
   case "intent:refresh-portfolio":return refresh();
   case "intent:connect-provider":await browserAccounts(true);return refresh();
   case "intent:add-wallet":saved.wallets=[...new Set([...saved.wallets,normalize(a.wallet)])];persist();return refresh();
   case "intent:add-org":{if(!identityRE.test(a.identity)||!identities.some(i=>i.deviceId===a.identity))throw Error("SELECT_ADMIN_IDENTITY");const c={identity:a.identity,target:a.target,address:a.target==="local"?"":a.address.trim(),port:a.target==="local"?"":a.port.trim(),pin:a.target==="local"?"":a.pin.trim().toLowerCase()};const local=c.target==="local"?entries.get("org:local"):null;if(c.target==="local"&&!local)throw Error("LOCAL_ORG_WALLET_NOT_CONFIGURED");
      const e=local?{id:local.id,owner:local.owner,wallet:local.wallet,hub:local.hub,network:local.network,context:c}:addContext(c);await readOrg(e);
      if(local){if(!e.data?.portfolio||e.wallet!==local.wallet||e.data.cluster_id!==local.binding.cluster_id||e.data.chain_id!==local.binding.chain_id||e.hub!==local.hub)throw Error("LOCAL_ORG_AUTHORIZATION_UNVERIFIED");local.context=c;local.managed=e.managed;await readLocal(local);}
      if(e.data?.portfolio){e.context={...c,pin:""};if(local)local.context=e.context;saved.orgs=saved.orgs.filter(x=>contextKey(x)!==contextKey(c));saved.orgs.push({...c,pin:""});persist();}return rows();}
   case "intent:inspect-wallet":return inspectWallet(entry(a.selected));
   case "intent:authorize-read":return authorizeRead(entry(a.selected));
   case "intent:next-history":{const e=entry(a.selected),cursor=e.data?.portfolio?.next_cursor;return cursor?detail(await read(e,cursor)):detail(e);}
   case "intent:send-credits":return send(entry(a.selected),a);
   case "intent:retry-transfer":return settlePending();
   case "intent:attach-native-hash":{const {pending:p}=await backend("pending");if(!p||p.kind!=="native")throw Error("NO_NATIVE_PENDING_TRANSFER");const hash=a.hash.trim().toLowerCase();if(!/^0x[0-9a-f]{64}$/.test(hash))throw Error("INVALID_TRANSACTION_HASH");if(!confirm(`Verify candidate ${hash} against the original pending transfer? This does not submit funds.`))return pendingReceipt(p,"UNVERIFIED","Candidate not attached");const x=await backend("native-attach",{id:p.id,hash});return pendingReceipt({...p,hash},x.status,"Registry receipt verification: "+x.status);}

   default:throw Error("WALLET_OPERATION_NOT_ADMITTED");
  }}finally{busy=false;}});queue=task.catch(()=>{});return task;}});
 }
 global.McelSemanticWalletPorts=Object.freeze({create,canonical,amountWei,displayWei,admitted});
})(globalThis);
