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
const network=['none','mainnet','testnet','test','dev','slh']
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
export async function observeContext(context,{expectedAddress='',intervalMs=1000}={}){
  if(!enabled)return {stop:async()=>{},requireCoverage:()=>{},releaseCoverage:()=>{},sample:async()=>{}}
  const pages=new Map(),frames=new Map(),requests=new WeakMap(),targets=new Map(),last=new Map(),coverage=new Set();let latest=new Set(),requiredNow=new Set(),missingSamples=0
  let id=0,requestId=0,stopped=false,inflight=null,timer=null,cdp=null,cdpPage=null,errors=0
  const req= r=>{const e=endpoint(r.url());if(!e)return;const n=++requestId;requests.set(r,n);event('http','network','request',{id:n,endpoint:e,method:['GET','POST','PUT','PATCH','DELETE','OPTIONS'].includes(r.method())?r.method():'other'})}
  context.on('request',req)
  context.on('response',r=>{const n=requests.get(r.request());if(n)event('http','network','response',{id:n,status:r.status()})})
  context.on('requestfailed',r=>{const n=requests.get(r);if(n)event('http','network','failed',{id:n})})
  const attach=p=>{if(pages.has(p))return;const n=++id;pages.set(p,n);event('target','browser','page-open',{id:n,surface:classifyUrl(p.url())})
    p.on('close',()=>event('target','browser','page-close',{id:n}))
    p.on('crash',()=>event('fault','browser','page-crash',{id:n}))
    p.on('pageerror',()=>event('fault','browser','page-error',{id:n}))
    p.on('console',m=>{if(['error','warning'].includes(m.type()))event('fault','browser',m.type()==='error'?'console-error':'console-warning',{id:n})})
    // Do not register a dialog listener: doing so changes Playwright's default dismissal semantics.
    p.on('framenavigated',f=>event('target','browser','navigation',{id:n,surface:classifyUrl(f.url())}))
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
  const install=()=>{if(window.__fa12Installed)return;Object.defineProperty(window,'__fa12Installed',{value:true});const emit=(k,c)=>window.__fa12Action(k,c).catch(()=>{})
    const kind=e=>{const t=e.target?.closest?.('button,[role=button],input,[role=checkbox],[role=switch]');if(!t)return 'other';const id=t.id||t.getAttribute('data-testid')||'',intent=t.getAttribute('data-intent')||'';if(id==='worker-connect-wallet')return 'wallet-connect';if(id==='worker-request-multisession-key')return 'msk-request';if(intent==='intent:register-offer')return 'offer-register';if(id==='metametrics-no-thanks'||t.matches('[role=checkbox],[role=switch],input[type=checkbox]'))return 'consent';if(intent==='intent:start-work-now')return 'work-now';return 'other'};document.addEventListener('click',e=>emit('click',kind(e)),true);document.addEventListener('change',e=>emit('change',kind(e)),true)
    window.addEventListener('main-computer-worker-wallet',e=>emit('provider',e?.detail?.type))
    document.addEventListener('mcel:parity-operation',e=>{const d=e?.detail||{},intent=String(d.intentId||'');const surface=window.__mcelWallet?'wallet':window.__mcelWorker?'worker':null;if(!surface)return;const category=/refresh|observe|discover|background/.test(intent)?'refresh':/connect|provider/.test(intent)?'connect':/settings|policy|save/.test(intent)?'settings':/select|choose/.test(intent)?'selection':/offer|marketplace|work-now/.test(intent)?'marketplace':/requester/.test(intent)?'requester':'other';const disposition=d.phase==='settled'?(['completed','selected','refused','failed'].includes(d.disposition)?d.disposition:'other'):'started';emit('application',surface+'-'+category+'-'+disposition)},true)}
  await context.addInitScript(install)
  async function sample(){if(stopped)return;let count=0,unavailable=0;const currentCoverage=new Set()
    const live=context.pages().filter(p=>!p.isClosed());live.forEach(attach)
    // CDP lists side panels and background targets invisible to Playwright.
    try{if(!cdp||cdpPage?.isClosed()){cdpPage=live[0];if(cdpPage)cdp=await limited(context.newCDPSession(cdpPage))}
      if(cdp){const info=await limited(cdp.send('Target.getTargets'));const current=new Set()
        for(const t of info.targetInfos||[]){const s=classifyUrl(t.url);if(!s.startsWith('metamask-'))continue;const key=t.targetId;current.add(key);const prev=targets.get(key)
          const category=['page','other','service_worker','background_page'].includes(t.type)?t.type:'other'
          if(!prev){targets.set(key,{id:++id,s,category});event('target','cdp','discovered',{id, surface:s,category})}
          else if(prev.s!==s){prev.s=s;event('target','cdp','changed',{id:prev.id,surface:s,category})}}
        for(const [key,t] of targets)if(!current.has(key)){event('target','cdp','destroyed',{id:t.id});targets.delete(key)}
      }
    }catch{event('fault','cdp','target-enumeration-unavailable');cdp=null}
    await Promise.all(live.flatMap(p=>p.frames().map(async f=>{const s=classifyUrl(f.url());if(!['worker','wallet'].includes(s)&&!s.startsWith('metamask-'))return
      if(!frames.has(f))frames.set(f,++id);const n=frames.get(f)
      try{await limited(f.evaluate(install));const snapshot=await limited(f.evaluate(rendererSnapshot,expectedAddress));count++;if(snapshot.workerMounted){coverage.add('worker');currentCoverage.add('worker')}if(snapshot.walletMounted){coverage.add('wallet');currentCoverage.add('wallet')}if(s.startsWith('metamask-')){coverage.add('metamask');currentCoverage.add('metamask')};const key=JSON.stringify(snapshot),prev=last.get(n)
        if(!prev||prev.key!==key||Date.now()-prev.at>=5000){event('snapshot',s,'renderer',{id:n,...snapshot});last.set(n,{key,at:Date.now()})}
      }catch{unavailable++;event('fault',s,'snapshot-unavailable',{id:n})}
    })))
    latest=currentCoverage
    missingSamples=[...requiredNow].some(name=>!currentCoverage.has(name))?missingSamples+1:0
    if(missingSamples>=3)event('fault','observer','coverage-lost')
    errors=count===0&&unavailable>0?errors+1:0
    event('heartbeat','observer','sample',{count,unavailable,targets:targets.size,worker:coverage.has('worker'),wallet:coverage.has('wallet'),metamask:coverage.has('metamask'),cdp:!!cdp})
    if(errors>=3)event('fault','observer','coverage-lost')
  }
  const tick=()=>{if(stopped||inflight)return;inflight=sample().catch(()=>event('fault','observer','sampling-failed')).finally(()=>{inflight=null})}
  await sample();timer=setInterval(tick,intervalMs)
  return {sample:async()=>{while(inflight)await inflight;inflight=sample().finally(()=>{inflight=null});await inflight},requireCoverage:(...names)=>{for(const name of names)if(!latest.has(name)){event('fault','observer','required-surface-missing',{surface:name});throw Error('FA12_REQUIRED_SURFACE_MISSING')}else requiredNow.add(name)},releaseCoverage:()=>{requiredNow.clear();missingSamples=0},stop:async()=>{stopped=true;clearInterval(timer);if(inflight)await inflight;if(cdp)await cdp.detach().catch(()=>{});event('lifecycle','observer','stopped')}}
}
