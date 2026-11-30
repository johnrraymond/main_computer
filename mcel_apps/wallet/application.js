"use strict";
const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"wallet",title:"Wallet",semanticVersion:"2"},dsl=>{
  const text=dsl.field.text();
  const row=dsl.field.record({id:text,owner:text,network:text,wallet:text,hub:text,cluster:text,chain:text,available:text,held:text,spent:text,earned:text,bridged:text,native:text,status:text,signer:text,observedAt:text});
  const rows=dsl.field.list(row,{key:"id"});
  const portfolio=dsl.state.derived("portfolio",rows);
  // Same native radio-collection presentation as Worker. Choices are local
  // financial context, not Worker connection or authorization requests.
  const hubChoiceSchema=dsl.field.list(dsl.field.record({network:text,label:text}),{key:"network"});
  const choices=[{network:"mainnet",label:"Mainnet"},{network:"testnet",label:"Testnet"},
    {network:"test",label:"Local Test"},{network:"dev",label:"Local Dev"}];
  const hubChoices=dsl.state.rendererLocal("wallet-hub-choices",hubChoiceSchema,{initial:choices});
  const historyChoices=dsl.state.rendererLocal("history-hub-choices",hubChoiceSchema,{initial:[{network:"all",label:"All Networks"},...choices]});
  const hubChoice=dsl.state.rendererLocal("wallet-hub-choice",text,{initial:""});
  const historyChoice=dsl.state.rendererLocal("history-hub-choice",text,{initial:""});
  const chooseHub=dsl.intent.selectFromCollection("choose-wallet-hub",hubChoices,hubChoice);
  const chooseHistoryHub=dsl.intent.selectFromCollection("choose-history-hub",historyChoices,historyChoice);
  const selected=dsl.state.rendererLocal("selected-wallet",text,{initial:""});
  const choose=dsl.intent.selectFromCollection("choose-wallet",portfolio,selected);
  const destination=dsl.state.rendererLocal("selected-recipient",text,{initial:""});
  const chooseDestination=dsl.intent.selectFromCollection("choose-recipient",portfolio,destination);
  const info=dsl.field.record({wallet:text,network:text,hub:text,cluster:text,chain:text,available:text,held:text,spent:text,earned:text,bridged:text,native:text,status:text,signer:text,observedAt:text,history:text,nextPage:text,bridgeDetails:text,escrow:text});
  const detail=dsl.state.derived("wallet-detail",info);
  const receiptShape=dsl.field.record({status:text,message:text,transferId:text,receiptId:text,source:text,recipient:text,amount:text});
  const receipt=dsl.state.derived("transfer-receipt",receiptShape);
  const identityRows=dsl.field.list(dsl.field.record({deviceId:text,label:text}),{key:"deviceId"});
  const identities=dsl.state.derived("identities",identityRows);
  const identity=dsl.state.rendererLocal("selected-identity",text,{initial:""});
  const chooseIdentity=dsl.intent.selectFromCollection("choose-identity",identities,identity);
  const reader=dsl.capability.external("wallet-observer",{risk:"external-read",description:"Wallet-scoped authoritative Hub, chain, provider and authenticated ORG-SLH observations"});
  reader.operation("identities","observeIdentities",{result:identityRows});
  reader.operation("inventory","discoverWallets",{result:rows});
  reader.operation("portfolio","refreshPortfolio",{result:rows});
  reader.operation("connect","connectProvider",{result:rows});
  reader.operation("watch","addWallet",{inputs:{wallet:text},result:rows});
  reader.operation("org","addOrg",{inputs:{identity:text,target:text.oneOf(["local","network"]),address:text,port:text,pin:text},result:rows});
  reader.operation("inspect","inspectWallet",{inputs:{selected:text},result:info});
  reader.operation("authorize","authorizeWalletRead",{inputs:{selected:text},result:info});
  reader.operation("history","nextHistoryPage",{inputs:{selected:text},result:info});
  const control=dsl.capability.external("wallet-transfer",{risk:"consequential",description:"Explicit wallet spending authorization; atomic Hub transfer or native chain transaction"});
  control.operation("send","sendFunds",{inputs:{selected:text,destination:text,recipient:text,amount:text,asset:text.oneOf(["compute-credit","native"])},result:receiptShape,risk:"consequential"});
  control.operation("retry","retryTransfer",{result:receiptShape,risk:"consequential"});
  const refreshIdentities=dsl.intent.capabilityRequest("refresh-identities",reader,{operation:"identities",resultTo:identities});
  const discover=dsl.intent.capabilityRequest("discover-wallets",reader,{operation:"inventory",resultTo:portfolio});
  const refresh=dsl.intent.capabilityRequest("refresh-portfolio",reader,{operation:"portfolio",resultTo:portfolio});
  const connect=dsl.intent.capabilityRequest("connect-provider",reader,{operation:"connect",resultTo:portfolio});
  const watch=dsl.intent.capabilityRequest("add-wallet",reader,{operation:"watch",inputs:{wallet:text},resultTo:portfolio});
  const org=dsl.intent.capabilityRequest("add-org",reader,{operation:"org",inputs:{target:text.oneOf(["local","network"]),address:text,port:text,pin:text},arguments:{identity},resultTo:portfolio});
  const inspect=dsl.intent.capabilityRequest("inspect-wallet",reader,{operation:"inspect",arguments:{selected},resultTo:detail});
  const authorize=dsl.intent.capabilityRequest("authorize-read",reader,{operation:"authorize",arguments:{selected},resultTo:detail});
  const next=dsl.intent.capabilityRequest("next-history",reader,{operation:"history",arguments:{selected},resultTo:detail});
  const asset=text.oneOf(["compute-credit","native"]);
  const draftRecipient=dsl.state.rendererLocal("draft-recipient",text,{initial:""});
  const draftAmount=dsl.state.rendererLocal("draft-amount",text,{initial:""});
  const draftAsset=dsl.state.rendererLocal("draft-asset",asset,{initial:"compute-credit"});
  const send=dsl.intent.capabilityRequest("send-credits",control,{operation:"send",arguments:{selected,destination,recipient:draftRecipient,amount:draftAmount,asset:draftAsset},optionalArguments:["destination","recipient"],resultTo:receipt,confirmationRequired:true});
  const retry=dsl.intent.capabilityRequest("retry-transfer",control,{operation:"retry",resultTo:receipt,confirmationRequired:true});
  const summary=dsl.state.derived("summary",dsl.field.record({credits:text,native:text,pending:text,coverage:text,connected:text}));
  const networkRows=dsl.field.list(dsl.field.record({id:text,network:text,hub:text,chain:text,status:text,hubState:text,rpcState:text,diagnostic:text}),{key:"id"});
  const networks=dsl.state.derived("network-health",networkRows);
  const orgInfo=dsl.state.derived("organization",dsl.field.record({binding:text,targets:text,diagnostics:text,coverage:text}));
  const orgRows=dsl.state.derived("organization-wallets",rows);
  const reviewShape=dsl.field.record({status:text,source:text,recipient:text,asset:text,amount:text,available:text,fee:text,total:text,max:text,scope:text,authority:text,blockers:text});
  const reviewed=dsl.state.derived("transfer-review",reviewShape);
  const pending=dsl.state.derived("pending-transfer",receiptShape);
  const historyRows=dsl.field.list(dsl.field.record({id:text,time:text,type:text,wallet:text,network:text,target:text,status:text,source:text,details:text}),{key:"id"});
  const records=dsl.state.derived("observed-records",historyRows);
  const portfolioEvidence=dsl.state.derived("portfolio-evidence",historyRows);
  const detailEvidence=dsl.state.derived("detail-evidence",historyRows);
  const transferEvidence=dsl.state.derived("transfer-evidence",historyRows);
  const organizationEvidence=dsl.state.derived("organization-evidence",historyRows);
  const recordId=dsl.state.rendererLocal("selected-record",text,{initial:""});
  const chooseRecord=dsl.intent.selectFromCollection("choose-record",records,recordId);
  const record=dsl.state.derived("record-evidence",dsl.field.record({id:text,scope:text,time:text,type:text,status:text,source:text,evidence:text}));
  const historyMeta=dsl.state.derived("history-summary",dsl.field.record({total:text,counts:text,filters:text,coverage:text,pagination:text}));
  const exportStatus=dsl.state.derived("export-status",text);
  const historyFilters={search:text,wallet:text,target:text,type:text,from:text,to:text};
  const historyDefaults={search:"",wallet:"",target:"",type:"",from:"",to:""};
  function readOp(name,method,result,target,inputs={},args={}){
    reader.operation(name,method,{inputs:{...inputs,...Object.fromEntries(Object.keys(args).map(k=>[k,text]))},result});
    return dsl.intent.capabilityRequest(name,reader,{operation:name,inputs,arguments:args,optionalArguments:Object.keys(args).filter(k=>k==="destination"),resultTo:target});
  }
  const overview=readOp("wallet-summary","summary",dsl.field.record({credits:text,native:text,pending:text,coverage:text,connected:text}),summary);
  const health=readOp("probe-networks","networkHealth",networkRows,networks);
  const orgStatus=readOp("organization-status","organization",dsl.field.record({binding:text,targets:text,diagnostics:text,coverage:text}),orgInfo);
  const orgWallets=readOp("organization-wallets","organizationWallets",rows,orgRows);
  const review=readOp("review-transfer","reviewTransfer",reviewShape,reviewed,{recipient:text,amount:text,asset},{selected,destination});
  const pendingStatus=readOp("pending-status","pendingStatus",receiptShape,pending);
  const query=readOp("query-history","queryHistory",historyRows,records,historyFilters,{network:historyChoice});
  const reloadHistory=readOp("reload-history","reloadHistory",historyRows,records,{}, {network:historyChoice});
  const older=readOp("older-history","olderHistory",historyRows,records,{}, {network:historyChoice});
  const meta=readOp("history-summary","historySummary",dsl.field.record({total:text,counts:text,filters:text,coverage:text,pagination:text}),historyMeta,{}, {network:historyChoice});
  const inspectRecord=readOp("inspect-record","inspectRecord",dsl.field.record({id:text,scope:text,time:text,type:text,status:text,source:text,evidence:text}),record,{}, {id:recordId});
  const exportHistory=readOp("export-history","exportHistory",text,exportStatus,{}, {network:historyChoice});
  const portfolioPreview=readOp("portfolio-preview","portfolioPreview",historyRows,portfolioEvidence);
  const detailPreview=readOp("detail-preview","detailPreview",historyRows,detailEvidence,{}, {selected});
  const transferPreview=readOp("transfer-preview","transferPreview",historyRows,transferEvidence,{}, {selected});
  const organizationPreview=readOp("organization-preview","organizationPreview",historyRows,organizationEvidence);
  const standardNetwork=text.oneOf(["mainnet","testnet","test","dev"]);
  const scopedWatch=readOp("watch-add","watchAdd",rows,portfolio,{network:standardNetwork,wallet:text});
  const removeWatch=readOp("watch-remove","watchRemove",rows,portfolio,{network:standardNetwork,wallet:text});
  const bgDiscover=dsl.intent.capabilityRequest("background-discover",reader,{operation:"inventory",resultTo:portfolio});
  const bgRefresh=dsl.intent.capabilityRequest("background-refresh",reader,{operation:"portfolio",resultTo:portfolio});
  const bgIdentities=dsl.intent.capabilityRequest("background-identities",reader,{operation:"identities",resultTo:identities});
  const bgInspect=dsl.intent.capabilityRequest("background-inspect",reader,{operation:"inspect",arguments:{selected},resultTo:detail});
  const bgOverview=dsl.intent.capabilityRequest("background-summary",reader,{operation:"wallet-summary",resultTo:summary});
  const bgPending=dsl.intent.capabilityRequest("background-pending",reader,{operation:"pending-status",resultTo:pending});
  const bgHistory=dsl.intent.capabilityRequest("background-history",reader,{operation:"reload-history",arguments:{network:historyChoice},resultTo:records});
  const bgHealth=dsl.intent.capabilityRequest("background-network-health",reader,{operation:"probe-networks",resultTo:networks});
  const bgOrg=dsl.intent.capabilityRequest("background-organization",reader,{operation:"organization-status",resultTo:orgInfo});
  const bgRecord=dsl.intent.capabilityRequest("background-inspect-record",reader,{operation:"inspect-record",arguments:{id:recordId},resultTo:record});
  control.operation("attach","attachNativeHash",{inputs:{hash:text},result:receiptShape,risk:"consequential"});
  const attach=dsl.intent.capabilityRequest("attach-native-hash",control,{operation:"attach",inputs:{hash:text},resultTo:receipt,confirmationRequired:true});
  const view=dsl.state.rendererLocal("view",text.oneOf(["portfolio","wallet-details","transfer","organization-slh","history"]),{initial:"portfolio"});
  const switchView=dsl.intent.selectView("switch-view",view);
  const inView=equals=>({state:view,equals});
  const nav=dsl.surface.region("navigation",{role:"navigation",priority:"secondary",prefer:{side:"start"},children:[dsl.surface.action("wallet-navigation",{intent:switchView})]});
  const headings=[];
  const heading=(id,label,description,v)=>{const value=dsl.state.rendererLocal(id+"-copy",text,{initial:description});headings.push(value);return dsl.surface.text(id,{label,value,when:inView(v)});};
  const action=(id,intent,label,v)=>dsl.surface.action(id,{intent,label,when:inView(v)});
  const show=(id,value,label,v)=>dsl.surface.text(id,{value,label,when:inView(v)});
  const wallets=(id,label,v)=>dsl.surface.collection(id,{key:"id",fields:id==="all-wallets"?["owner","network","wallet","available","native","status"]:["owner","network","wallet","status"],state:portfolio,select:choose,clearable:false,label,when:inView(v)});
  const hubRadio=(id,v,history=false)=>dsl.surface.collection(id,{key:"network",fields:["label","network"],state:history?historyChoices:hubChoices,select:history?chooseHistoryHub:chooseHub,selectionPresentation:"radio",label:history?"History Hub Choice":"Hub Choice",clearable:false,when:inView(v)});
  const preview=(id,state,label,v)=>dsl.surface.collection(id,{key:"id",fields:["time","type","wallet","network","details","status"],state,label,when:inView(v)});
  const balances=dsl.surface.region("portfolio",{role:"main-workarea",priority:"primary",children:[
    heading("portfolio-heading","Portfolio overview","Current observed balances by network and authority. Unknown balances are not zero; bridged credits are cumulative.","portfolio"),
    show("portfolio-summary",summary,"Verified scoped totals and pending operations","portfolio"),
    wallets("all-wallets","Wallets by network • select a wallet for Details or Transfer","portfolio"),
    action("refresh-portfolio",refresh,"Refresh all wallets","portfolio"),action("connect-wallets",connect,"Connect browser wallets","portfolio"),
    dsl.surface.form("watch-wallet",{fields:{network:standardNetwork,wallet:text},defaults:{network:"dev",wallet:""},resetControl:false,submitLabel:"Monitor address on network",intent:scopedWatch,when:inView("portfolio")}),
    dsl.surface.form("unwatch-wallet",{fields:{network:standardNetwork,wallet:text},defaults:{network:"dev",wallet:""},resetControl:false,submitLabel:"Remove monitored address",intent:removeWatch,when:inView("portfolio")}),
    action("network-probe",health,"Check network connectivity","portfolio"),
    dsl.surface.collection("network-health",{key:"id",fields:["network","hub","chain","status","hubState","rpcState","diagnostic"],state:networks,label:"Independent Hub and RPC status",when:inView("portfolio")}),preview("portfolio-preview",portfolioEvidence,"Latest archived activity • up to five records","portfolio")]});
  const history=dsl.surface.region("history",{role:"main-workarea",priority:"primary",children:[
    heading("history-heading","History","Search archived observations, ledger events and receipts. Native history covers submitted receipts only.","history"),
    hubRadio("history-hub-choice","history",true),
    dsl.surface.form("history-query",{fields:historyFilters,defaults:historyDefaults,placeholders:{from:"YYYY-MM-DD UTC (optional)",to:"YYYY-MM-DD UTC (optional)",type:"Event type or blank"},intent:query,submitLabel:"Query / clear filters",when:inView("history")}),
    action("history-refresh",reloadHistory,"Refresh current query","history"),action("history-older",older,"Load older records","history"),action("history-export",exportHistory,"Export filtered evidence (JSON)","history"),
    show("history-summary",historyMeta,"Results, filters and coverage","history"),
    dsl.surface.collection("observed-records",{key:"id",fields:["time","type","wallet","network","target","details","status","source"],state:records,select:chooseRecord,clearable:true,label:"Observed Records • select to inspect evidence",when:inView("history")}),
    action("inspect-record",inspectRecord,"Inspect selected record","history"),show("record-evidence",record,"Selected record / operation evidence","history"),show("export-status",exportStatus,"Export result","history") ]});
  const details=dsl.surface.region("details",{role:"main-workarea",priority:"primary",children:[
    heading("details-heading","Wallet details","Inspect one scoped wallet. Read authorization does not authorize spending.","wallet-details"),hubRadio("detail-hub-choice","wallet-details"),wallets("detail-wallets","Select wallet to inspect","wallet-details"),
    action("inspect-wallet",inspect,"Refresh selected wallet","wallet-details"),action("authorize-read",authorize,"Authorize Hub inspection (read only)","wallet-details"),
    show("wallet-detail",detail,"Selected wallet • balances, signer, escrow and recent ledger evidence","wallet-details"),action("next-history",next,"Observe older Hub transactions","wallet-details"),preview("detail-preview",detailEvidence,"Recent scoped observations and ledger evidence • bounded preview","wallet-details") ]});
  const transfer=dsl.surface.region("transfer",{role:"main-workarea",priority:"primary",children:[
    heading("transfer-heading","Transfer funds","Select source and recipient, enter exact amount, review fees and scope, then explicitly authorize and submit.","transfer"),hubRadio("transfer-hub-choice","transfer"),wallets("source-wallets","Source wallet","transfer"),
    dsl.surface.collection("recipient-wallets",{key:"id",fields:["owner","network","wallet"],state:portfolio,select:chooseDestination,clearable:true,label:"Recipient wallet (or enter an address, not both)",when:inView("transfer")}),
    dsl.surface.form("transfer-funds",{fields:{recipient:text,amount:text,asset},fieldState:{recipient:draftRecipient,amount:draftAmount,asset:draftAsset},defaults:{recipient:"",amount:"",asset:"compute-credit"},resetControl:false,submitLabel:"Review transfer (no signing)",intent:review,when:inView("transfer")}),
    show("transfer-review",reviewed,"Reviewed draft • any edit requires a fresh review","transfer"),dsl.surface.action("submit-transfer",{intent:send,label:"Authorize and submit reviewed transfer",when:inView("transfer"),enabledWhen:{state:reviewed,path:"status",equals:"REVIEWED"}}),
    show("pending-transfer",pending,"Durable unresolved transfer","transfer"),dsl.surface.form("attach-native-hash",{fields:{hash:text},defaults:{hash:""},resetControl:false,intent:attach,submitLabel:"Verify candidate hash for pending native transfer",when:inView("transfer")}),action("retry-transfer",retry,"Resolve original transfer (explicit retry)","transfer"),show("transfer-receipt",receipt,"Transfer result","transfer"),preview("transfer-preview",transferEvidence,"Recent scoped transfer receipts • bounded preview","transfer") ]});
  const orgs=dsl.surface.region("org-slh",{role:"main-workarea",priority:"primary",children:[
    heading("org-heading","Organization SLH","Inspect local and remote bindings, endpoint evidence and managed signing authority separately.","organization-slh"),
    action("discover-local-wallet",discover,"Discover saved wallet addresses","organization-slh"),action("organization-refresh",orgStatus,"Refresh organization diagnostics","organization-slh"),show("organization-status",orgInfo,"Binding, targets and endpoint diagnostics","organization-slh"),
    dsl.surface.collection("organization-wallets",{key:"id",fields:["owner","network","wallet","hub","cluster","chain","available","status","signer"],state:orgRows,label:"Observed organization wallets",when:inView("organization-slh")}),
    dsl.surface.collection("local-identities",{key:"deviceId",fields:["label"],state:identities,select:chooseIdentity,clearable:true,label:"Identity for remote connection or managed spending",when:inView("organization-slh")}),action("refresh-identities",refreshIdentities,"Refresh identities","organization-slh"),
    dsl.surface.form("organization-target",{fields:{target:text.oneOf(["local","network"]),address:text,port:text,pin:text},defaults:{target:"network",address:"",port:"",pin:""},resetControl:false,submitLabel:"Connect remote ORG-SLH or authorize local spending",intent:org,when:inView("organization-slh")}),preview("organization-preview",organizationEvidence,"Recent organization endpoint evidence • up to five records","organization-slh") ]});
  const activity=dsl.surface.region("activity",{role:"status",priority:"supporting",children:[dsl.surface.receipt("wallet-activity",{entries:[
    dsl.activity.info("Wallet portfolio observed",{intent:refresh,dispositions:["completed"]}),
    dsl.activity.warn("Portfolio refresh failed",{intent:refresh,dispositions:["failed","refused","unknown"]}),
    dsl.activity.info("Transfer operation returned; inspect receipt",{intent:send,dispositions:["completed"]}),
    dsl.activity.warn("Transfer not verified",{intent:send,dispositions:["failed","refused","unknown"]})]})]});
  const surface=dsl.surface.define("wallet",{purpose:"manage",root:dsl.surface.region("source",{children:[nav,balances,details,transfer,orgs,history,activity]}),relations:[dsl.surface.relate(nav,"selects",balances),dsl.surface.relate(nav,"selects",history),dsl.surface.relate(balances,"informs",history),dsl.surface.relate(history,"informs",details),dsl.surface.relate(details,"informs",transfer),dsl.surface.relate(orgs,"informs",balances),dsl.surface.relate(activity,"reports-for",transfer)]});
  return {states:[portfolio,hubChoices,historyChoices,hubChoice,historyChoice,selected,destination,detail,receipt,identities,identity,view,summary,networks,orgInfo,orgRows,reviewed,pending,records,recordId,record,historyMeta,exportStatus,portfolioEvidence,detailEvidence,transferEvidence,organizationEvidence,draftRecipient,draftAmount,draftAsset,...headings],capabilities:[reader,control],intents:[chooseHub,chooseHistoryHub,choose,chooseDestination,chooseIdentity,refreshIdentities,discover,refresh,connect,watch,org,inspect,authorize,next,send,retry,switchView,overview,health,orgStatus,orgWallets,review,pendingStatus,query,reloadHistory,older,meta,inspectRecord,exportHistory,scopedWatch,removeWatch,chooseRecord,bgDiscover,bgRefresh,bgIdentities,bgInspect,bgOverview,bgPending,bgHistory,bgHealth,bgOrg,bgRecord,attach,portfolioPreview,detailPreview,transferPreview,organizationPreview],surfaces:[surface]};
});
