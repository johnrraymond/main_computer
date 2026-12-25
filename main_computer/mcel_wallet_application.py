"""Native canonical MCEL Wallet; no authored HTML layout or wallet secrets."""
from __future__ import annotations
import json
from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_applications_registry import attach_inert_presentation
from main_computer.mcel_knowledge.semantic_composition import P3_POLICY,synthesize_composition,verify_composition

ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path('mcel_apps/wallet/application.js')
BASE=Path('main_computer/web/applications')
ASSETS=('mcel-diagnostic-early-bootstrap.js','mcel-resource-navigation.js','mcel-semantic-layout-inference.js',
        'mcel-semantic-value-updaters.js','mcel-semantic-operational-runtime.js','mcel-semantic-wallet-ports.js')


def compile_wallet_application(repo=ROOT):
    report=compile_dsl_application(repo/SOURCE)
    if not report.valid or not report.normalized_ir:
        raise ValueError('Invalid Wallet semantics: '+str(report.diagnostics))
    ir=report.normalized_ir
    if ir['application']['appId']!='wallet' or ir.get('layouts'):
        raise ValueError('Wallet must use native MCEL composition')
    composition=synthesize_composition(ir,policy=P3_POLICY)
    verify_composition(ir,composition)
    return ir,composition


def render_wallet_page(repo=ROOT):
    ir,composition=compile_wallet_application(repo)
    presentation=json.loads((repo/'mcel_apps/wallet/workarea-presentation.json').read_text(encoding='utf-8'))
    payload=json.dumps({'ir':ir,'composition':composition,'presentation':presentation},separators=(',',':')).replace('<','\\u003c')
    css=(repo/BASE/'styles/mcel-semantic-workbench.css').read_text(encoding='utf-8')
    if '</style' in css.lower(): raise ValueError('Unsafe style')
    scripts=[]
    for name in ASSETS:
        code=(repo/BASE/'scripts'/name).read_text(encoding='utf-8')
        if '</script' in code.lower(): raise ValueError('Unsafe script')
        scripts.append('<script>\n'+code+'\n</script>')
    page='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Wallet · MCEL</title><style>'''+css+'''</style></head>
<body class="mcel-workbench-page"><div id="mcel-workbench" aria-label="MCEL Wallet workspace"></div><p id="mcel-workbench-status" role="status">Loading Wallet</p>
<script type="application/json" id="mcel-generated-data">'''+payload+'''</script>'''+''.join(scripts)+'''
<script>(function(){"use strict";
 const status=document.getElementById("mcel-workbench-status");
 try {
   const data=JSON.parse(document.getElementById("mcel-generated-data").textContent);
   const port=McelSemanticWalletPorts.create();
   function initialHub(key,allowed,fallback){try{const v=localStorage.getItem(key);if(allowed.includes(v))return v;}catch(_){}return fallback;}
   const walletWorkspaceAddress=window.location.pathname==="/applications/wallet";
   const walletAddressDefaults={network:initialHub("mcel.wallet.hub-choice.v1",["mainnet","testnet","test","dev"],"dev"),historyNetwork:initialHub("mcel.wallet.history-hub-choice.v1",["all","mainnet","testnet","test","dev"],"all")};
   const app=McelSemanticOperationalRuntime.mount(document.getElementById("mcel-workbench"),data.ir,{capabilities:port,composition:data.composition,presentation:"expert",labelGeneratedNodes:true,inlineActivity:true,...data.presentation,walletWorkspaceAddress,walletAddressDefaults,
     regionTitles:{collection:"",results:"",controls:"",queries:"",operations:""},collectionMessages:{
       "surface-node:wallet.observed-records":{pending:"Loading archived evidence. Use the History query or Refresh.",empty:"No archived records match these filters. Try clearing filters or refreshing observations."},
       "surface-node:wallet.all-wallets":{pending:"Discovering wallets…",empty:"No wallet addresses discovered. Connect a browser wallet or monitor an address."},
       "surface-node:wallet.detail-wallets":{pending:"Discovering wallets…",empty:"No wallets available to inspect."},
       "surface-node:wallet.source-wallets":{pending:"Discovering source wallets…",empty:"No source wallet available."},
       "surface-node:wallet.recipient-wallets":{pending:"Discovering wallets…",empty:"No saved recipients; enter an explicit address."},
       "surface-node:wallet.local-identities":{pending:"Identity directory not yet available. Refresh identities.",empty:"No identities available for this organization."},
       "surface-node:wallet.network-health":{pending:"Network checks not yet completed.",empty:"No registry network probes returned."},
       "surface-node:wallet.organization-wallets":{pending:"Discovering organization bindings…",empty:"No organization wallets observed."},
       ...Object.fromEntries(["portfolio-preview","detail-preview","transfer-preview","organization-preview"].map(name=>["surface-node:wallet."+name,{pending:"No archived preview loaded yet.",empty:"No matching archived evidence in this bounded preview."}]))
     }});
   window.__mcelWallet=Object.freeze({app,appId:"wallet",composition:data.composition});window.__mcelWorkbench=window.__mcelWallet;
   status.textContent="User and ORG-SLH portfolio. Available credits are spendable; cumulative bridged credits are not an additional balance.";
   const root=document.getElementById("mcel-workbench");
   let chain=Promise.resolve(),refreshing=false,closed=false;
   function schedule(task){chain=chain.then(async()=>{if(!closed)await task();}).catch(error=>{status.textContent=String(error?.message||error);});return chain;}
   async function run(intent,args={}){const r=await app.execute("intent:"+intent,args);if(!["completed","selected"].includes(r?.disposition))status.textContent=intent+": "+String(r?.reason||r?.disposition||"unavailable");return r;}
   async function preview(){const v=app.readState("state:view"), selected=app.readState("state:selected-wallet");if(v==="portfolio")await run("portfolio-preview");else if(v==="organization-slh")await run("organization-preview");else if(selected&&v==="wallet-details")await run("detail-preview");else if(selected&&v==="transfer")await run("transfer-preview");}
   async function projections(){await run("background-summary");await run("background-pending");await run("organization-wallets");await preview();}
   async function history(){await run("background-history");await run("history-summary");}
   async function refresh(){if(refreshing)return;refreshing=true;try{await run("background-refresh");await projections();if(app.readState("state:view")==="history")await history();}finally{refreshing=false;}}
   // Persist only non-authorizing, origin-local Hub preferences. Restore
   // through the same atomic selection transition as a user click, before
   // inventory reads; never restore a spending wallet, review or authorization.
   const hubPreferences=[
     {state:"state:wallet-hub-choice",intent:"choose-wallet-hub",key:"mcel.wallet.hub-choice.v1",fallback:"dev",allowed:["mainnet","testnet","test","dev"]},
     {state:"state:history-hub-choice",intent:"choose-history-hub",key:"mcel.wallet.history-hub-choice.v1",fallback:"all",allowed:["all","mainnet","testnet","test","dev"]}
   ];
   function rememberedHub(pref){try{const value=window.localStorage.getItem(pref.key);if(pref.allowed.includes(value))return value;}catch(_){}return pref.fallback;}
   let restoringHubs=true;
   root.addEventListener("mcel:collection-selection",event=>{
     if(restoringHubs)return;
     const id=event.detail?.intentId;
     for(const pref of hubPreferences){
       // Selecting a Portfolio wallet can also atomically change the Hub.
       if(id!=="intent:"+pref.intent && !(pref.intent==="choose-wallet-hub"&&id==="intent:choose-wallet"))continue;
       const value=app.readState(pref.state);
       if(pref.allowed.includes(value))try{window.localStorage.setItem(pref.key,value);}catch(error){console.warn("MCEL Wallet Hub preference could not be saved",String(error));}
     }
   });
   void schedule(async()=>{try{if(!walletWorkspaceAddress || hubPreferences.some(pref=>!pref.allowed.includes(app.readState(pref.state))))await Promise.all(hubPreferences.map(pref=>run(pref.intent,{key:rememberedHub(pref)})));}finally{restoringHubs=false;}await run("background-discover");await refresh();if(app.readState("state:view")==="organization-slh")await run("background-organization");await run("background-identities");await run("background-network-health");});
   root.addEventListener("mcel:parity-operation",event=>{
     if(event.detail?.phase!=="settled")return;
     const intent=event.detail.intentId.replace("intent:","");
     if(!["completed","selected"].includes(event.detail.disposition)){
       const r=app.receipts().at(-1);status.textContent=intent+": "+String(r?.reason||event.detail.disposition);return;
     }
     if(intent==="choose-wallet" && app.readState("state:selected-wallet"))void schedule(async()=>{if(app.readState("state:selected-wallet")){await run("background-inspect");await preview();}});
     if(intent==="choose-wallet-hub" && app.readState("state:selected-wallet"))void schedule(preview);
     if(intent==="choose-history-hub" && app.readState("state:view")==="history")void schedule(history);
     if(intent==="choose-record")void schedule(()=>run("background-inspect-record"));
     if(intent==="switch-view")void schedule(async()=>{const v=app.readState("state:view");if(v==="history")await history();if(v==="organization-slh"){await run("background-organization");await run("organization-wallets");}if(v==="wallet-details"&&app.readState("state:selected-wallet"))await run("background-inspect");if(v==="transfer")await run("background-pending");await preview();});
     if(["query-history","reload-history","older-history"].includes(intent))void schedule(async()=>{await run("history-summary");await run("background-inspect-record");});
     if(["refresh-portfolio","connect-provider","add-wallet","watch-add","watch-remove","add-org","discover-wallets"].includes(intent))void schedule(projections);
     if(["authorize-read","send-credits","retry-transfer","attach-native-hash"].includes(intent))void schedule(refresh);
     if(intent==="organization-refresh")void schedule(preview);
   });
   const timer=setInterval(()=>{if(!document.hidden&&!refreshing)void schedule(refresh);},60000);
   const providerChanged=()=>{port.invalidateReview();if(!document.hidden)void schedule(refresh);};
   const eth=window.ethereum;eth?.on?.("accountsChanged",providerChanged);eth?.on?.("chainChanged",providerChanged);
   root.addEventListener("input",event=>{if(event.target.closest('[data-mcel-node="surface-node:wallet.transfer-funds"]'))port.invalidateReview();});
   root.addEventListener("mcel:collection-selection",event=>{if(["intent:choose-wallet","intent:choose-recipient","intent:choose-wallet-hub"].includes(event.detail.intentId))port.invalidateReview();});
   app.onDispose(()=>{closed=true;clearInterval(timer);eth?.removeListener?.("accountsChanged",providerChanged);eth?.removeListener?.("chainChanged",providerChanged);});
 }catch(error){status.textContent="MCEL Wallet mount refused: "+String(error?.message||error);}
})();</script></body></html>'''
    return attach_inert_presentation(page,repo,'wallet','mcel-workbench',promoted=True)
