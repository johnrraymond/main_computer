// Acceptance-only telemetry. No arbitrary strings, DOM dumps, request payloads,
// credentials, screenshots, browser storage or raw exception messages enter it.
import {openSync, writeSync, fsyncSync, closeSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {safeWalletLifecycleEvent} from './mcel_wallet_connect_evidence.mjs'
const file=process.env.MC_FA12_JOURNAL
let fd=null, seq=0, failed=false, ended=false
const start=performance.now()
export const enabled=Boolean(file)
export function event(kind, surface, code, data={}) {
  if(!enabled||ended)return
  if(failed)throw Error('FA12_JOURNAL_FAILED')
  try {
    if(fd===null)fd=openSync(file,'ax',0o600)
    const row={v:1,seq:++seq,ms:Math.round(performance.now()-start),kind,surface,code,data}
    const line=JSON.stringify(row)+'\n'
    if(line.length>32768)throw Error('FA12_EVENT_TOO_LARGE')
    writeSync(fd,line);fsyncSync(fd)
  }catch{failed=true;throw Error('FA12_JOURNAL_FAILED')}
}
export function correlation(value){return typeof value==='string'&&value?createHash('sha256').update(value).digest('hex').slice(0,24):null}
export function stage(code){event('stage','harness',code)}
export function risk(code){event('risk','harness',code)}
export function lifecycle(code){event('lifecycle','harness',code)}
export function finish(ok){event('terminal','harness',ok?'completed':'failed');ended=true;if(fd!==null){closeSync(fd);fd=null}}
// Only elapsed time, not a number of polling attempts, determines loss.
// A renderer is allowed to disappear during a bounded navigation transition.
export class CoverageWatch {
  constructor({startupGraceMs=25000,requiredGraceMs=12000}={}) {
    this.startupGraceMs=startupGraceMs;this.requiredGraceMs=requiredGraceMs
    this.expected=new Set();this.required=new Set();this.missing=new Map();this.failed=new Set()
  }
  expect(name){this.expected.add(name)}
  require(name){this.expect(name);this.required.add(name)}
  release(){this.expected.clear();this.required.clear();this.missing.clear();this.failed.clear()}
  update(current,now){const out=[]
    for(const name of this.expected){
      if(current.has(name)){if(this.missing.has(name))out.push({code:'coverage-restored',surface:name,elapsed:Math.round(now-this.missing.get(name))});this.missing.delete(name);continue}
      if(!this.missing.has(name)){this.missing.set(name,now);out.push({code:'coverage-interrupted',surface:name,elapsed:0})}
      const elapsed=Math.round(now-this.missing.get(name)),grace=this.required.has(name)?this.requiredGraceMs:this.startupGraceMs
      if(elapsed>=grace&&!this.failed.has(name)){this.failed.add(name);out.push({code:'coverage-lost',surface:name,elapsed})}
    }return out
  }
}
export function routeCategory(value){try{const u=new URL(value)
  if(u.protocol==='chrome-error:')return 'browser-error-page'
  if(u.protocol==='about:')return 'blank-or-internal'
  if(u.protocol!=='chrome-extension:')return 'non-extension'
  if(u.pathname!=='/home.html')return 'extension-other-page'
  const h=u.hash
  if(!h)return 'home-root'
  if(/^#\/onboarding\/welcome(?:[/?]|$)/.test(h))return 'onboarding-welcome'
  if(/^#\/onboarding\/import-with-recovery-phrase(?:[/?]|$)/.test(h))return 'onboarding-import-phrase'
  if(/^#\/onboarding\/(?:create-password|password)(?:[/?]|$)/.test(h))return 'onboarding-password'
  if(/^#\/onboarding\//.test(h))return 'onboarding-other'
  if(/^#\/(?:unlock|home)(?:[/?]|$)/.test(h))return 'wallet-home-or-unlock'
  return 'extension-other-route'
}catch{return 'unavailable'}}
export function observationError(error){const msg=String(error?.message||'')
  if(/execution context was destroyed|cannot find context|context.*destroyed|navigation.*interrupted|inspected target navigated/i.test(msg))return 'navigation-context-replaced'
  if(/frame.*detached|detached frame/i.test(msg))return 'frame-detached'
  if(/target.*closed|page.*closed|session closed|browser.*closed/i.test(msg))return 'target-closed'
  if(/observation-timeout|timeout/i.test(msg))return 'probe-timeout'
  if(/binding|__fa12Installed|__fa12Action/i.test(msg))return 'binding-unavailable'
  if(/isolated-world-unavailable|createIsolatedWorld/i.test(msg))return 'isolated-world-unavailable'
  if(/isolated-frame-unavailable/i.test(msg))return 'isolated-frame-unavailable'
  if(/isolated-result-unavailable/i.test(msg))return 'isolated-result-unavailable'
  if(/isolated-evaluation-exception/i.test(msg))return 'isolated-evaluation-exception'
  if(/isolated-origin-changed/i.test(msg))return 'navigation-context-replaced'
  if(/TypeError|is not a function|Cannot read properties/i.test(msg))return 'renderer-type-error'
  if(/ReferenceError|is not defined/i.test(msg))return 'renderer-reference-error'
  if(/SyntaxError|not a valid selector/i.test(msg))return 'renderer-syntax-error'
  if(/EvalError|unsafe-eval|Content Security Policy|Possible direct eval/i.test(msg))return 'renderer-evaluation-refused'
  if(/access.*denied|permission|not allowed|SecurityError/i.test(msg))return 'access-refused'
  return 'unclassified-probe-error'
}
// Executed in the renderer. No secret fields are read. Even unknown labels
// become a fixed category rather than verbatim text.
export function rendererSnapshot(expected='') {
  const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'}
  const fixed=[['decline-analytics',/^(no thanks|i do not agree|not now|skip|decline|don't share|do not share|do not send data|don't send data|no,? do not send data|no,? don't send data|no,? thanks)$/i],['basic-usage',/^gather basic usage data$/i],['product-updates',/^product updates$/i],['continue',/^continue$/i],['agree',/^agree$/i],['import-wallet',/^(i have an existing wallet|import (an existing |my )?wallet|i already have a wallet)$/i],['recovery-phrase',/^(confirm secret recovery phrase|secret recovery phrase|import with secret recovery phrase)$/i],['unlock',/^unlock$/i],['later',/^maybe later$/i],['confirm',/^(confirm|approve|sign|connect|next|switch|switch network|add network|connect to site)$/i],['finish',/^(done|got it|all done|open (my )?wallet|go to (my )?wallet)$/i],['worker-connect',/^connect wallet$/i],['msk',/^(request|revoke) multi[- ]session key$/i],['work-now',/^(start|stop) work now$/i],['save',/^save(?: settings| policy| offer)?$/i]]
  const controls={}
  for(const e of document.querySelectorAll('button,[role="button"],input[type="checkbox"],[role="checkbox"],[role="switch"],a')){
    if(!visible(e))continue
    // Never read any input value or label belonging to a secret field.
    const label=(e.getAttribute('aria-label')||e.textContent||'').trim().replace(/\s+/g,' ')
    let k=fixed.find(([,re])=>re.test(label))?.[0]||'other'
    const id=e.id||e.getAttribute('data-testid')||''
    if(id==='metametrics-no-thanks')k='decline-analytics'
    if(id==='worker-connect-wallet')k='worker-connect'
    if(id==='worker-request-multisession-key')k='msk'
    const c=controls[k]||{visible:0,enabled:0,checked:0,unchecked:0}
    c.visible++;if(!e.disabled&&e.getAttribute('aria-disabled')!=='true')c.enabled++
    const ch=e.matches('input[type="checkbox"]')?e.checked:e.getAttribute('aria-checked')==='true'?true:e.getAttribute('aria-checked')==='false'?false:null
    if(ch===true)c.checked++;if(ch===false)c.unchecked++;controls[k]=c
  }
  const read=(app,key)=>{try{return app?.readState?.('state:'+key)}catch{return null}}
  const allowed=(v,list)=>list.includes(v)?v:'unknown'
  const number=v=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0?v:null
  const amount=v=>typeof v==='string'&&/^[0-9]{1,40}(?:\.[0-9]{1,18})?$/.test(v)?v:typeof v==='number'&&Number.isSafeInteger(v)&&v>=0?String(v):null
  const w=window.__mcelWorker?.app, wallet=window.__mcelWallet?.app
  const result={ready:allowed(document.readyState,['loading','interactive','complete']),visible:document.visibilityState==='visible',controls,
    workerMounted:!!w,walletMounted:!!wallet,dialogs:document.querySelectorAll('[role="dialog"],dialog[open]').length,
    passwordFields:document.querySelectorAll('input[type="password"]').length,phraseFields:document.querySelectorAll('[data-testid^="import-srp__srp-word-"],textarea').length}
  if(w){const d=read(w,'destination')||{},r=read(w,'runtime')||{},p=read(w,'policy')||{},q=read(w,'requester-configuration')||{},m=read(w,'marketplace-status')||{}
    result.worker={view:allowed(read(w,'worker-view'),['hub-choice','worker','requester']),network:allowed(read(w,'selected-network'),['none','mainnet','testnet','test','dev','slh']),
      connected:!!d.workerId,ring:number(d.requestedRing),connection:allowed(m.connectionStatus||d.connectionStatus,['connected','disconnected','connecting','ready','failed','idle','registered','unavailable']),registration:allowed(m.registrationStatus,['registered','unregistered','pending','accepted','failed','withdrawn','deferred','idle','not-registered']),phase:allowed(m.phase||r.phase,['accepting','idle','working','executing','busy','stopped','disabled','offline','connecting','registered','starting','running']),activeJobs:number(r.activeJobs),accepting:r.allowedToAccept===true,seller:p.sellerEnabled===true,
      remoteEnabled:q.remoteEnabled===true,ask:q.remoteAskBeforeSpend===true,busyOnly:q.remoteOnlyWhenBusy===true,
      mode:allowed(q.remoteMode,['never','ask-when-busy','auto-when-busy']),daily:amount(q.remoteDailyLimit),rate:amount(q.remoteCreditsPerToken),maxTokens:number(q.remoteMaxOutputTokens)}}
  if(wallet){const portfolio=read(wallet,'portfolio'),rows=Array.isArray(portfolio)?portfolio:[], matching=expected?rows.filter(r=>String(r.wallet||'').toLowerCase()===expected&&r.network==='testnet'):[]
    result.wallet={network:allowed(read(wallet,'wallet-hub-choice'),['none','mainnet','testnet','test','dev','slh']),rows:rows.length,matching:matching.length,
      balances:matching.slice(0,4).map(r=>({available:amount(r.available),held:amount(r.held),spent:amount(r.spent),earned:amount(r.earned)}))}}
  // Fixed screen anchors even if an extension target has no Playwright Page.
  const heading=[...document.querySelectorAll('h1,h2,h3,[role="heading"]')].filter(visible).map(e=>(e.textContent||'').trim())
  result.anchors=['onboarding-import-wallet','onboarding-existing-wallet','onboarding-terms-checkbox','onboarding-import-with-srp-button','metametrics-no-thanks','srp-input-import__srp-note','import-srp-confirm','create-password-new','create-password-confirm','create-password-import','onboarding-complete-done','unlock-password','account-menu-icon','network-display'].filter(k=>[...document.querySelectorAll('[data-testid="'+k+'"],#'+k)].some(visible))
  result.startupError=heading.some(x=>/MetaMask (encountered an error|had trouble starting)/i.test(x))
  result.consent=heading.some(x=>/^(help improve metamask|help us improve metamask)$/i.test(x))||!!controls['basic-usage']||!!controls['decline-analytics']
  return result
}
export function classifyUrl(value){try{const u=new URL(value);if(u.protocol==='chrome-extension:'){
  const page=['home','notification','popup','sidepanel','side-panel','sidebar'].find(x=>u.pathname===`/${x}.html`)
  return page?'metamask-'+page:'metamask-other'
}if(u.pathname==='/applications/worker')return 'worker';if(u.pathname==='/applications/wallet')return 'wallet';if(u.pathname.startsWith('/api/auth/'))return 'gateway';return 'other'}catch{return 'other'}}
export function endpoint(value){try{const u=new URL(value),p=u.pathname
  if(p.startsWith('/api/auth/'))return 'gateway-auth'
  if(p.startsWith('/api/applications/worker/')){const k=p.split('/')[4];return ['settings','network-session','runtime-status','mcel-observation','multisession-key','work-now','offer','requester-guard','wallet-session'].includes(k)?'worker-'+k:'worker-other'}
  if(p.startsWith('/api/applications/wallet/'))return 'wallet-api'
  if(u.hostname==='testnet-hub.greatlibrary.io')return 'hub-testnet'
  if(u.hostname==='testnet-rpc.greatlibrary.io')return 'rpc-testnet'
  if(p.startsWith('/applications/'))return 'application'
  return null
}catch{return null}}
function limited(p,ms=3000){let timer;return Promise.race([p,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('observation-timeout')),ms)})]).finally(()=>clearTimeout(timer))}
// Extension documents may harden their main JavaScript realm after startup.
// Use a CDP-created isolated world, with normal origin permissions. This
// observes the same DOM without depending on page-owned JS globals or hooks.
// The expression is fixed harness code. Never read a secret field or return a
// raw exception, CDP target identifier, URL or DOM text to the journal.
export async function probeIsolatedRenderer(context,page,expectedUrl){
  let session, pending, operation='cdp-attach'
  try{
    pending=context.newCDPSession(page)
    try{session=await limited(pending)}catch(error){
      // If an attach arrives after its deadline, detach the orphan too.
      pending.then(s=>s.detach().catch(()=>{}),()=>{});throw error
    }
    operation='cdp-frame-tree'
    const tree=await limited(session.send('Page.getFrameTree'))
    const frameId=tree?.frameTree?.frame?.id
    if(typeof frameId!=='string'||!frameId)throw Error('isolated-frame-unavailable')
    operation='cdp-create-world'
    const world=await limited(session.send('Page.createIsolatedWorld',{frameId,worldName:'mcel-fa12-dom-observer'}))
    if(!Number.isInteger(world?.executionContextId)||world.executionContextId<=0)throw Error('isolated-world-unavailable')
    const expression=`(()=>{if(location.href!==${JSON.stringify(expectedUrl)})return {status:'navigation'};try{return {status:'observed',snapshot:(${rendererSnapshot.toString()})('')}}catch(error){const name=error?.name;return {status:['TypeError','ReferenceError','SyntaxError','EvalError','SecurityError'].includes(name)?name:'other-error'}}})()`
    operation='cdp-evaluate'
    const result=await limited(session.send('Runtime.evaluate',{expression,contextId:world.executionContextId,returnByValue:true,silent:true,awaitPromise:false}))
    if(result?.exceptionDetails)throw Error('isolated-evaluation-exception')
    const envelope=result?.result?.value
    if(envelope?.status==='navigation'||page.url()!==expectedUrl)throw Error('isolated-origin-changed')
    if(['TypeError','ReferenceError','SyntaxError','EvalError','SecurityError'].includes(envelope?.status))throw Error('isolated '+envelope.status)
    const snapshot=envelope?.snapshot
    if(envelope?.status!=='observed'||!validRendererSnapshot(snapshot))throw Error('isolated-result-unavailable')
    return snapshot
  }catch(error){const wrapped=Error(observationError(error));wrapped.probeOperation=operation;wrapped.probeReason=observationError(error);throw wrapped}finally{if(session)await limited(session.detach()).catch(()=>{})}
}
function validRendererSnapshot(snapshot){return !!snapshot&&typeof snapshot==='object'&&['loading','interactive','complete'].includes(snapshot.ready)&&typeof snapshot.visible==='boolean'&&!!snapshot.controls&&Array.isArray(snapshot.anchors)&&Number.isSafeInteger(snapshot.passwordFields)&&Number.isSafeInteger(snapshot.phraseFields)}
// Independent fallback is deliberately bounded and returns a classified fault
// for each transport. It never substitutes target discovery for DOM coverage.
export async function probeExtensionRenderer(context,page,frame,url,onFailure=()=>{}){
  try{return {snapshot:await probeIsolatedRenderer(context,page,url),transport:'cdp-isolated'}}catch(error){onFailure('cdp-isolated',error.probeReason||observationError(error),error.probeOperation||'cdp-unknown')}
  try{if(frame.url()!==url||page.url()!==url)throw Error('isolated-origin-changed');const snapshot=await limited(frame.evaluate(rendererSnapshot,''));if(frame.url()!==url||page.url()!==url)throw Error('isolated-origin-changed');if(!validRendererSnapshot(snapshot))throw Error('isolated-result-unavailable');return {snapshot,transport:'playwright-main'}}catch(error){onFailure('playwright-main',observationError(error),'main-evaluate');throw error}
}
export async function observeContext(context,{expectedAddress='',intervalMs=1000,expectExtensionStartup=false}={}){
  if(!enabled)return {stop:async()=>{},requireCoverage:()=>{},waitForCoverage:async()=>{},releaseCoverage:()=>{},sample:async()=>{},setExtensionId:()=>{},waitForExtensionPage:async()=>{}}
  const pages=new Map(),frames=new Map(),requests=new WeakMap(),targets=new Map(),last=new Map(),coverage=new Set();let latest=new Set(),latestExtensionPages=new Map(),released=false,extensionId=null;const watch=new CoverageWatch()
  let id=0,requestId=0,stopped=false,inflight=null,timer=null,cdp=null,cdpPage=null
  const req= r=>{const e=endpoint(r.url())||(r.isNavigationRequest?.()&&classifyUrl(r.url()).startsWith('metamask-')?'extension-navigation':null);if(!e)return;const n=++requestId;requests.set(r,n);event('http','network','request',{id:n,endpoint:e,method:['GET','POST','PUT','PATCH','DELETE','OPTIONS'].includes(r.method())?r.method():'other'})}
  context.on('request',req)
  context.on('response',r=>{const n=requests.get(r.request());if(n)event('http','network','response',{id:n,status:r.status()})})
  context.on('requestfailed',r=>{const n=requests.get(r);if(n){const error=r.failure()?.errorText||'';const reason=/^net::ERR_(?:ABORTED|BLOCKED_BY_CLIENT|BLOCKED_BY_ADMINISTRATOR|FAILED|FILE_NOT_FOUND|ACCESS_DENIED|CONNECTION_RESET|TIMED_OUT|NAME_NOT_RESOLVED|INTERNET_DISCONNECTED|CERT_AUTHORITY_INVALID)$/.test(error)?error.slice(5):'other-network-error';event('http','network','failed',{id:n,reason})}})
  const attach=p=>{if(pages.has(p))return;const n=++id;pages.set(p,n);event('target','browser','page-open',{id:n,surface:classifyUrl(p.url()),route:routeCategory(p.url())})
    p.on('close',()=>event('target','browser','page-close',{id:n}))
    p.on('crash',()=>event('fault','browser','page-crash',{id:n}))
    p.on('pageerror',()=>event('fault','browser','page-error',{id:n}))
    p.on('console',m=>{if(['error','warning'].includes(m.type()))event('fault','browser',m.type()==='error'?'console-error':'console-warning',{id:n})})
    // Do not register a dialog listener: doing so changes Playwright's default dismissal semantics.
    p.on('framenavigated',f=>{const surface=classifyUrl(f.url());if(expectExtensionStartup&&surface.startsWith('metamask-')&&extensionId&&new URL(f.url()).host===extensionId&&!released)watch.expect('metamask');event('target','browser','navigation',{id:n,surface,route:routeCategory(f.url())})})
  }
  context.on('page',attach);context.pages().forEach(attach)
  const service=w=>event('target','browser','service-worker',{surface:classifyUrl(w.url())})
  context.on('serviceworker',service);context.serviceWorkers().forEach(service)
  // Binding runs on every frame and survives remounts. Only fixed event categories cross the boundary.
  await context.exposeBinding('__fa12Action',({page,frame},kind,code)=>{
    const surface=classifyUrl(frame.url());if(!['worker','wallet'].includes(surface)&&!surface.startsWith('metamask-'))return
    if(kind==='provider'){const safe=safeWalletLifecycleEvent(code);if(safe)event('provider',surface,safe,{id:pages.get(page)||0})}
    else if(kind==='application'&&/^(?:wallet|worker)-(?:refresh|connect|settings|selection|marketplace|requester|other)-(?:started|completed|selected|refused|failed|other)$/.test(code))event('checkpoint',surface,code,{id:pages.get(page)||0})
    else if(kind==='click'||kind==='change')event('action',surface,kind,{id:pages.get(page)||0,operation:['wallet-connect','msk-request','offer-register','work-now','consent','other'].includes(code)?code:'other'})
  })
  const install=()=>{if(!['/applications/worker','/applications/wallet'].includes(location.pathname)&&!window.__mcelWorker&&!window.__mcelWallet)return;if(window.__fa12Installed)return;Object.defineProperty(window,'__fa12Installed',{value:true});const emit=(k,c)=>window.__fa12Action(k,c).catch(()=>{})
    const kind=e=>{const t=e.target?.closest?.('button,[role=button],input,[role=checkbox],[role=switch]');if(!t)return 'other';const id=t.id||t.getAttribute('data-testid')||'',intent=t.getAttribute('data-intent')||'';if(id==='worker-connect-wallet')return 'wallet-connect';if(id==='worker-request-multisession-key')return 'msk-request';if(intent==='intent:register-offer')return 'offer-register';if(id==='metametrics-no-thanks'||t.matches('[role=checkbox],[role=switch],input[type=checkbox]'))return 'consent';if(intent==='intent:start-work-now')return 'work-now';return 'other'};document.addEventListener('click',e=>emit('click',kind(e)),true);document.addEventListener('change',e=>emit('change',kind(e)),true)
    window.addEventListener('main-computer-worker-wallet',e=>emit('provider',e?.detail?.type))
    document.addEventListener('mcel:parity-operation',e=>{const d=e?.detail||{},intent=String(d.intentId||'');const surface=window.__mcelWallet?'wallet':window.__mcelWorker?'worker':null;if(!surface)return;const category=/refresh|observe|discover|background/.test(intent)?'refresh':/connect|provider/.test(intent)?'connect':/settings|policy|save/.test(intent)?'settings':/select|choose/.test(intent)?'selection':/offer|marketplace|work-now/.test(intent)?'marketplace':/requester/.test(intent)?'requester':'other';const disposition=d.phase==='settled'?(['completed','selected','refused','failed'].includes(d.disposition)?d.disposition:'other'):'started';emit('application',surface+'-'+category+'-'+disposition)},true)}
  await context.addInitScript(install)
  async function sample(){if(stopped)return;let count=0,unavailable=0;const currentCoverage=new Set(),currentExtensionPages=new Map()
    const live=context.pages().filter(p=>!p.isClosed());live.forEach(attach)
    // CDP lists side panels and background targets invisible to Playwright.
    try{if(!cdp||cdpPage?.isClosed()){cdpPage=live[0];if(cdpPage)cdp=await limited(context.newCDPSession(cdpPage))}
      if(cdp){const info=await limited(cdp.send('Target.getTargets'));const current=new Set()
        for(const t of info.targetInfos||[]){const s=classifyUrl(t.url);if(!s.startsWith('metamask-'))continue;const key=t.targetId;current.add(key);const prev=targets.get(key),route=routeCategory(t.url)
          const category=['page','other','service_worker','background_page'].includes(t.type)?t.type:'other'
          if(!prev){targets.set(key,{id:++id,s,category,route});event('target','cdp','discovered',{id, surface:s,category,route})}
          else if(prev.s!==s||prev.route!==route){prev.s=s;prev.route=route;event('target','cdp','changed',{id:prev.id,surface:s,category,route})}}
        for(const [key,t] of targets)if(!current.has(key)){event('target','cdp','destroyed',{id:t.id});targets.delete(key)}
      }
    }catch(error){event('fault','cdp','target-enumeration-unavailable',{reason:observationError(error)});cdp=null}
    await Promise.all(live.flatMap(p=>p.frames().map(async f=>{const s=classifyUrl(f.url());if(!['worker','wallet'].includes(s)&&!s.startsWith('metamask-'))return
      if(!frames.has(f))frames.set(f,++id);const n=frames.get(f)
      const extension=s.startsWith('metamask-')
      const url=f.url()
      // Only the verified installed extension's top-level UI can certify
      // MetaMask coverage. Background workers and stale child frames cannot.
      if(extension&&(f!==p.mainFrame()||!extensionId||new URL(url).host!==extensionId))return
      if(expectExtensionStartup&&extension&&!released)watch.expect('metamask')
      // Never let optional application action hooks suppress passive observations.
      // The extension uses read-only probes; its sensitive renderer is not instrumented with our DOM listeners.
      if(!extension){try{await limited(f.evaluate(install))}catch(error){event('fault',s,'action-hook-unavailable',{id:n,reason:observationError(error)})}}
      try{const observed=extension?await probeExtensionRenderer(context,p,f,url,(transport,reason,operation)=>event('fault',s,'snapshot-transport-failed',{id:n,category:transport,reason,operation,route:routeCategory(url)})):{snapshot:await limited(f.evaluate(rendererSnapshot,expectedAddress)),transport:'playwright-main'};
        const {snapshot,transport}=observed;
        if(f.url()!==url||classifyUrl(f.url())!==s)throw Error('execution context was destroyed during navigation');count++;if(snapshot.workerMounted){coverage.add('worker');currentCoverage.add('worker')}if(snapshot.walletMounted){coverage.add('wallet');currentCoverage.add('wallet')}if(s.startsWith('metamask-')){coverage.add('metamask');currentCoverage.add('metamask');currentExtensionPages.set(p,{url,id:n,transport,snapshot})};const key=JSON.stringify([routeCategory(f.url()),transport,snapshot]),prev=last.get(n)
        if(!prev||prev.key!==key||Date.now()-prev.at>=5000){event('snapshot',s,'renderer',{id:n,route:routeCategory(f.url()),category:transport,...snapshot});last.set(n,{key,at:Date.now()})}
      }catch(error){unavailable++;event('fault',s,'snapshot-unavailable',{id:n,reason:observationError(error),route:routeCategory(f.url())})}
    })))
    latest=currentCoverage;latestExtensionPages=currentExtensionPages
    for(const {code,surface,elapsed} of watch.update(currentCoverage,performance.now()))event(code==='coverage-lost'?'fault':'checkpoint','observer',code,{surface,elapsed})
    event('heartbeat','observer','sample',{count,unavailable,targets:targets.size,worker:coverage.has('worker'),wallet:coverage.has('wallet'),metamask:coverage.has('metamask'),cdp:!!cdp,currentWorker:currentCoverage.has('worker'),currentWallet:currentCoverage.has('wallet'),currentMetamask:currentCoverage.has('metamask')})
  }
  const tick=()=>{if(stopped||inflight)return;inflight=sample().catch(()=>event('fault','observer','sampling-failed')).finally(()=>{inflight=null})}
  await sample();timer=setInterval(tick,intervalMs)
  const sampleNow=async()=>{while(inflight)await inflight;inflight=sample().finally(()=>{inflight=null});await inflight}
  const requireCoverage=(...names)=>{for(const name of names)if(!latest.has(name)){event('fault','observer','required-surface-missing',{surface:name});throw Error('FA12_REQUIRED_SURFACE_MISSING')}else {released=false;watch.require(name)}}
  return {sample:sampleNow,requireCoverage,setExtensionId:value=>{if(!/^[a-p]{32}$/.test(value)||extensionId&&extensionId!==value)throw Error('FA12_EXTENSION_ID_UNVERIFIED');extensionId=value},waitForExtensionPage:async page=>{const until=performance.now()+10000;do{await sampleNow();const witness=latestExtensionPages.get(page);if(witness&&page&&!page.isClosed()&&witness.url===page.url()&&['interactive','complete'].includes(witness.snapshot.ready)){requireCoverage('metamask');const data={id:witness.id,route:routeCategory(witness.url),category:witness.transport};event('snapshot',classifyUrl(witness.url),'selected-renderer',{...data,...witness.snapshot});event('checkpoint','observer','selected-extension-observed',data);return}await new Promise(resolve=>setTimeout(resolve,250))}while(performance.now()<until);event('fault','observer','required-surface-missing',{surface:'metamask',reason:'selected-page-unobserved'});throw Error('FA12_SELECTED_EXTENSION_UNOBSERVED')},waitForCoverage:async(...names)=>{const until=performance.now()+10000;do{await sampleNow();if(names.every(name=>latest.has(name))){requireCoverage(...names);return}await new Promise(resolve=>setTimeout(resolve,250))}while(performance.now()<until);requireCoverage(...names)},releaseCoverage:()=>{released=true;watch.release()},stop:async()=>{stopped=true;clearInterval(timer);if(inflight)await inflight;if(cdp)await cdp.detach().catch(()=>{});event('lifecycle','observer','stopped')}}
}
