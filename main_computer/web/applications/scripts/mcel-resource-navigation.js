/* MCEL Navigation Law D2b/c/D3: registry-backed planning, live receiver leases,
 * and conservative handoff delivery. This helper belongs to the shell. It owns
 * neither browser history nor domain operations. Adapters must independently
 * validate permissions/resource identity at the authenticated capability port.
 * Same-origin JavaScript is not a security boundary.
 */
(function (global) {
  "use strict";
  const schema = "mcel.resource-navigation.v1";
  const receiptSchema = "mcel.resource-navigation-receipt.v1";
  const own = (o,k) => Object.prototype.hasOwnProperty.call(o,k);
  const record = x => x !== null && typeof x === "object" && !Array.isArray(x);
  const keys = (o,expected) => record(o) && Object.keys(o).sort().join(",") === expected;
  const text = (x,max=256) => typeof x === "string" && x.length>0 && x.length<=max && !/[\x00-\x1f\x7f]/.test(x);
  const identifier = x => text(x,128) && /^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(x);
  const handoffId = x => typeof x === "string" && /^[A-Za-z0-9_-]{16,128}$/.test(x);
  const relative = x => text(x,4096) && !/[\\:]/.test(x) && !x.split("/").some(p=>!p||p==="."||p==="..");
  function require(ok,reason) { if (!ok) throw Error(reason); }
  // Portable addresses are separate from physical placement and grants.
  const addressFields = Object.freeze({
    "task-manager": ["query","limit","includeConnections"],
    "email": ["account","folder"],
    "worker": ["view"],
    "revision-control": ["project","site"],
    "web-studio": ["site"],
    "slh": [],
    "wallet": ["view","network","historyNetwork"],
    "calculator": ["mode","expression","xMin","xMax","yMin","yMax"],
    "onlyoffice": ["workbook"], "chat-console": ["thread"],
    "document": ["document"], "terminal": ["session"], "code-editor": ["repo","file"], "file-explorer": ["root","directory","search","preview"]
  });
  function workspaceAddress(appId, href) {
    require(typeof href==="string"&&href.length<=2048&&href.startsWith("/applications/")&&!href.startsWith("//")&&!/[#\\\s]/.test(href)&&!/%(?![0-9a-f]{2})/i.test(href),"workspace-address-invalid");
    const u=new URL(href,"https://mcel.invalid"), base="/applications/"+appId;
    require(href.split("?")[0]===u.pathname,"workspace-path-normalization-forbidden");
    if(u.search)for(const pair of u.search.slice(1).split("&")){require(pair.includes("="),"workspace-field-invalid");decodeURIComponent(pair.replace(/\+/g," "));}
    require(own(addressFields,appId)&&u.origin==="https://mcel.invalid"&&(u.pathname===base||appId==="slh"&&["local","workers","local/workers","network","network/workers","remote-seh"].some(v=>u.pathname===base+"/"+v)||appId==="task-manager"&&["server-processes","all-processes","connections","hardware","operations"].some(v=>u.pathname===base+"/"+v)||appId==="revision-control"&&["changes","history","branches","integrate","change-sets","shelves","patches","archives","remote","groups","operations","repositories","exclusions","recovery","binaries"].some(v=>u.pathname===base+"/"+v)),"workspace-route-invalid");
    const params=new URLSearchParams(), seen=new Set();
    for(const [k,v] of u.searchParams){
      require(addressFields[appId].includes(k)&&!seen.has(k)&&!/[\x00-\x1f\x7f]/.test(v),"workspace-field-invalid");seen.add(k);
      const pathValue=Array.from(v).length<=512&&!/[\\:]/.test(v)&&(!v||v.split("/").every(part=>part&&part!=="."&&part!==".."));
      const valid=appId==="web-studio"?/^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$/.test(v):appId==="revision-control"?(k==="site"?/^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$/.test(v):/^[0-9a-f]{32}$/.test(v)):appId==="wallet"?(k==="view"?["portfolio","wallet-details","transfer","organization-slh","history"].includes(v):k==="network"?["mainnet","testnet","test","dev"].includes(v):["all","mainnet","testnet","test","dev"].includes(v)):appId==="worker"?["hub-choice","worker","requester"].includes(v):appId==="email"?(k==="account"?/^(?:unified|account:[A-Za-z0-9][A-Za-z0-9._:-]{0,149})$/.test(v):["inbox","starred","sent","drafts","all","spam","trash"].includes(v)):appId==="calculator"?(k==="mode"?["basic","graphing","symbolic","help"].includes(v):k==="expression"?v.trim().length>0&&Array.from(v).length<=512:/^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/.test(v)&&Number.isFinite(Number(v))):k==="repo"?(v==="."||!!v&&pathValue):k==="file"?pathValue:k==="document"?(pathValue||/^new:[0-9a-f]{32}$/.test(v)):k==="session"||k==="root"?identifier(v):k==="directory"?pathValue:k==="preview"?!!v&&pathValue:k==="search"?v.trim().length>0&&Array.from(v).length<=256:k==="query"?Array.from(v).length<=512:k==="limit"?/^(?:[5-9]|[1-9][0-9]|100)$/.test(v):k==="includeConnections"?["true","false"].includes(v):k==="workbook"?v.length>0&&Array.from(v).length<=256&&!/[\\:]/.test(v)&&v.split("/").every(part=>part&&!part.startsWith("."))&&/\.xlsx$/i.test(v):/^[A-Za-z0-9][A-Za-z0-9._-]{0,255}$/.test(v);
      require(valid,"workspace-value-invalid");params.set(k,v);
    }
    require(!seen.size||appId!=="task-manager"||[base,base+"/server-processes",base+"/all-processes",base+"/connections",base+"/hardware"].includes(u.pathname),"workspace-fields-not-applicable");
    require(appId!=="file-explorer"||!seen.size||seen.has("root"),"workspace-root-required");
    require(appId!=="revision-control"||!seen.has("site")||seen.has("project"),"workspace-repository-required");
    require(appId!=="code-editor"||!seen.size||seen.has("repo"),"workspace-repository-required");
    if(appId==="email"&&seen.size){
      const account=params.get("account");
      require(account==="unified"?!seen.has("folder"):!!account&&seen.has("folder"),"workspace-email-folder-invalid");
    }
    if(appId==="calculator"&&seen.size){
      const mode=params.get("mode"),expression=seen.has("expression"),bounds=["xMin","xMax","yMin","yMax"];
      require(seen.has("mode"),"workspace-calculator-mode-required");
      require(!expression||mode==="basic"||mode==="graphing","workspace-calculator-expression-forbidden");
      require(mode==="graphing"&&expression?bounds.every(k=>seen.has(k))&&Number(params.get("xMin"))<Number(params.get("xMax"))&&Number(params.get("yMin"))<Number(params.get("yMax")):bounds.every(k=>!seen.has(k)),"workspace-calculator-bounds-invalid");
    }
    const sorted=new URLSearchParams();for(const k of addressFields[appId])if(params.has(k))sorted.set(k,params.get(k));
    return u.pathname+(sorted.size?"?"+sorted:"");
  }
  function buildWorkspaceAddress(appId,path,params={}) {
    const q=new URLSearchParams(params);return workspaceAddress(appId,path+(q.size?"?"+q:""));
  }
  function bindWorkspaceAddress(appId, restore=null, projectView=null) {
    let shell=null;try{if(global.parent!==global)shell=global.parent.__mcelApplicationsShell;}catch(_){}
    let released=false,current=null;
    const receive=typeof restore==='function'?(href=>{
      href=workspaceAddress(appId,href);
      if(released||restore(href)!==true)return false;
      current=href;return true;
    }):null;
    const registration=shell?.registerWorkspaceAddress?.(global,appId,receive,projectView);
    // A physically standalone host owns its own traversal; embedded hosts must
    // never alter joint browser history from their child document.
    const onPop=()=>{if(!released&&receive)receive(global.location.pathname+global.location.search);};
    if(!shell&&typeof restore==='function')global.addEventListener?.('popstate',onPop);
    return Object.freeze({navigate(href){
      if(released)return false;
      href=workspaceAddress(appId,href);
      if(shell)return registration?.navigate(href)===true;
      if(!global.location?.protocol?.startsWith("http"))return false;
      global.location.assign(href);return true;
    },commit(href,mode="push"){
      if(released)return false;
      href=workspaceAddress(appId,href);
      require(['push','replace'].includes(mode),'workspace-history-mode-invalid');
      if(shell){if(registration?.commit(href,mode)!==true)return false;}
      else if(global.location?.protocol?.startsWith("http")&&global.location.pathname+global.location.search!==href)global.history[mode==="replace"?"replaceState":"pushState"](null,"",href);
      current=href;return true;
    },getAddress:()=>current,release(){released=true;registration?.release();if(!shell)global.removeEventListener?.("popstate",onPop);}});
  }
  function create(catalog, options={}) {
    require(catalog?.schema===schema && record(catalog.routes) && record(catalog.fileHandlers) && record(catalog.slots),"catalog-invalid");
    const routes = Object.freeze({...catalog.routes}), handlers = Object.freeze({...catalog.fileHandlers});
    const slots = Object.fromEntries(Object.entries(catalog.slots).map(([id,values])=>[id,Object.freeze(Object.fromEntries(Object.entries(values).map(([slot,types])=>[slot,Object.freeze([...types])])))]));
    for(const [id,route] of Object.entries(routes)) require(identifier(id)&&route===(id==="desktop"?"/applications":"/applications/"+id),"catalog-route-invalid");
    for(const app of Object.values(handlers)) require(own(routes,app),"catalog-handler-invalid");
    require(own(routes,"file-explorer"),"catalog-file-explorer-missing");
    for(const [host,values] of Object.entries(slots)) {
      require(own(routes,host),"catalog-host-invalid");
      for(const [slot,types] of Object.entries(values)) require(identifier(slot)&&types.length>0&&types.every(t=>own(routes,t)),"catalog-slot-invalid");
    }
    const maxDepth=options.maxDepth??4, maxInstances=options.maxInstances??32, maxReceipts=options.maxReceipts??1024;
    require([maxDepth,maxInstances,maxReceipts].every(n=>Number.isSafeInteger(n)&&n>0),"budget-invalid");
    require(typeof options.currentRoot==="function"&&typeof options.storage==="function","host-adapter-required");
    const nodes=new Map(), handles=new WeakMap(), receipts=new Map();
    let root=null, focused=null, serial=0, mutating=false, checking=false;
    const prefix="mcel.navigation.handoff.v1:";
    const outcome=(status,reason=null,id=null,extra={})=>Object.freeze({schema:receiptSchema,status,reason,handoffId:id,...extra});
    const rejected=(reason,id=null)=>outcome("refused",reason,id);
    function resolve(request) {
      require(keys(request,"handoffId,operation,placement,schema,target") && request.schema===schema,"request-invalid");
      require(["activate","open","reveal"].includes(request.operation),"operation-not-admitted");
      require(["current","ancestor","embedded","new-tab","new-window"].includes(request.placement),"placement-not-admitted");
      require(handoffId(request.handoffId),"handoff-id-invalid");
      const t=request.target; let appId, resource=null;
      if(request.operation==="activate") {
        require(keys(t,"appId,kind")&&t.kind==="application"&&typeof t.appId==="string"&&own(routes,t.appId),"application-not-admitted");
        appId=t.appId;
      } else {
        require(keys(t,"appId,category,kind,relativePath,rootId")&&t.kind==="file"&&identifier(t.rootId)&&relative(t.relativePath)&&identifier(t.category),"resource-invalid");
        appId=request.operation==="reveal"?"file-explorer":own(handlers,t.category)?handlers[t.category]:null;
        require(appId!==null && (t.appId===null||t.appId===appId),"resource-handler-not-admitted");
        resource=Object.freeze({kind:"file",rootId:t.rootId,relativePath:t.relativePath,category:t.category});
      }
      return Object.freeze({appId,route:routes[appId],resource,operation:request.operation,placement:request.placement,handoffId:request.handoffId});
    }
    const signature=plan=>JSON.stringify(plan);
    function checkLive(n) {
      if(!n || nodes.get(n.id)!==n || n.retired) return false;
      try {
        if(n.adapter.isCurrent(n.bindingId)!==true) return false;
        return n.parent ? checkLive(n.parent) && n.parent.lease===n.parentLease : root===n && options.currentRoot(n.documentIdentity,n.appId)===true;
      } catch (_) { return false; }
    }
    const from=h=>record(h)?handles.get(h):undefined;
    function live(h) { const n=from(h); return n?.lease===h&&checkLive(n)?n:null; }
    const descendants=n=>[n,...[...nodes.values()].filter(x=>x.parent===n).flatMap(descendants)];
    const ancestors=n=>{const a=[];for(let p=n.parent;p;p=p.parent)a.push(p);return a;};
    function safeToDiscard(n) {
      return descendants(n).every(x=>{
        try { return !x.busy&&x.adapter.isDirty()===false; } catch (_) { return false; }
      });
    }
    function issueLease(n) {
      n.lease=Object.freeze({instanceId:n.id,appId:n.appId,mountGeneration:n.generation,bindingGeneration:n.epoch});
      handles.set(n.lease,n);return n.lease;
    }
    function checkAdapter(a) {
      require(record(a)&&identifier(a.bindingId)&&["isCurrent","isDirty","authorize","deliver","dispose"].every(k=>typeof a[k]==="function"),"receiver-adapter-invalid");
      // Copy callbacks once; subsequent mutation of an adapter object does not
      // change the enrolled receiver. Callbacks close over actual domain state.
      return Object.freeze({bindingId:a.bindingId,isCurrent:a.isCurrent,isDirty:a.isDirty,authorize:a.authorize,deliver:a.deliver,dispose:a.dispose,confirmLeave:typeof a.confirmLeave==="function"?a.confirmLeave:null,reconcile:typeof a.reconcile==="function"?a.reconcile:null,describeAddress:typeof a.describeAddress==="function"?a.describeAddress:null,workspaceAddress:typeof a.workspaceAddress==="function"?a.workspaceAddress:null,readEmbeddedAddress:typeof a.readEmbeddedAddress==="function"?a.readEmbeddedAddress:null,writeEmbeddedAddress:typeof a.writeEmbeddedAddress==="function"?a.writeEmbeddedAddress:null});
    }
    function node(appId,documentIdentity,adapter,parent=null,slot=null) {
      require(nodes.size<maxInstances,"instance-budget");
      const a=checkAdapter(adapter);
      require(a.isCurrent(a.bindingId)===true,"binding-not-current");
      const n={id:"instance-"+(++serial),appId,generation:serial,epoch:1,bindingId:a.bindingId,adapter:a,documentIdentity,parent,parentLease:parent?.lease??null,slot,lease:null,busy:false,retired:false,grants:new Map()};
      nodes.set(n.id,n);issueLease(n);return n;
    }
    function retire(n) {
      if(!n||nodes.get(n.id)!==n||n.retired)return;
      // Invalidate before calling host code; no reentrant use of a departing lease.
      n.retired=true;nodes.delete(n.id);n.grants.clear();
      for(const child of [...nodes.values()].filter(x=>x.parent===n)) retire(child);
      if(focused===n)focused=n.parent&&!n.parent.retired?n.parent:null;
      if(root===n){root=null;focused=null;}
      try { n.adapter.dispose(); } catch (_) { /* host cleanup failure cannot revive authority */ }
    }
    function prune() {
      if(mutating)return;
      mutating=true;try {for(const n of [...nodes.values()])if(!checkLive(n))retire(n);} finally {mutating=false;}
    }
    function invalidateRoot() {
      if(mutating)return;
      mutating=true;try {if(root)retire(root);} finally {mutating=false;}
    }
    function attachRoot(appId,documentIdentity,adapter) {
      require(!mutating,"transition-in-progress");
      prune();require(!root&&own(routes,appId)&&options.currentRoot(documentIdentity,appId)===true,"root-not-admitted");
      root=node(appId,documentIdentity,adapter);focused=root;return port(root.lease);
    }
    function admit(parentLease,slot,appId,adapter,{automatic=false}={}) {
      require(!mutating,"transition-in-progress");
      const p=live(parentLease);require(p,"stale-parent");
      require(own(slots,p.appId)&&own(slots[p.appId],slot)&&slots[p.appId][slot].includes(appId),"slot-incompatible");
      const chain=[p,...ancestors(p)];
      require(chain.length<=maxDepth,"depth-budget");
      require(!automatic||!chain.some(x=>x.appId===appId),"automatic-cycle");
      require(![...nodes.values()].some(x=>x.parent===p&&x.slot===slot),"slot-occupied");
      return port(node(appId,null,adapter,p,slot).lease);
    }
    function close(h) {
      const n=live(h); if(!n||mutating||!safeToDiscard(n))return false;
      mutating=true;try {retire(n);return true;} finally {mutating=false;}
    }
    // Release describes an already-ending host lifetime, not permission to
    // discard a running workspace. An obsolete lease cannot release its successor.
    function release(h) {
      const n=from(h);if(!n||n.lease!==h||nodes.get(n.id)!==n||n.retired||mutating)return false;
      mutating=true;try {retire(n);return true;} finally {mutating=false;}
    }
    function canLeaveWithConsent() {
      if(checking)return false;prune();if(mutating)return false;if(!root||safeToDiscard(root))return true;
      const n=root,h=n.lease;
      // Only the root's own unknown/dirty state is eligible for explicit
      // consent. No confirmation can override a busy/dirty descendant.
      if(n.busy||!descendants(n).slice(1).every(safeToDiscard)||!n.adapter.confirmLeave)return false;
      checking=true;
      try {return n.adapter.confirmLeave()===true&&live(h)===n&&!n.busy&&descendants(n).slice(1).every(safeToDiscard);}
      catch(_){return false;}finally{checking=false;}
    }
    function rebind(h,adapter) {
      const n=live(h);require(n&&!mutating&&safeToDiscard(n),"rebind-not-admitted");
      const a=checkAdapter(adapter);require(a.isCurrent(a.bindingId)===true,"replacement-binding-not-current");
      mutating=true;
      try {
        // No host teardown of the retained mount: the host owns its resource
        // switch. All descendants and old binding leases become invalid.
        for(const child of [...nodes.values()].filter(x=>x.parent===n))retire(child);
        n.epoch++;n.adapter=a;n.bindingId=a.bindingId;n.grants.clear();issueLease(n);focused=n;
        return port(n.lease);
      } finally {mutating=false;}
    }
    function grant(targetHandle,sourceHandle,request) {
      const t=live(targetHandle),s=live(sourceHandle);require(t&&s&&!mutating,"grant-not-admitted");
      const p=resolve(request);require(p.appId===t.appId,"grant-target-mismatch");
      // Grant is exact to both lease objects, operation, resource and handoff.
      // The two domain adapters still authorize at delivery and reconciliation.
      t.grants.set(p.handoffId,{source:sourceHandle,signature:signature(p),target:targetHandle});
      return true;
    }
    function revoke(targetHandle,id) { const t=live(targetHandle);return !!t&&t.grants.delete(id); }
    function placementAllows(s,t,p) {
      if(p.placement==="current") return s===t;
      if(p.placement==="ancestor") return ancestors(s).includes(t);
      if(p.placement==="embedded") return ancestors(t).includes(s);
      return false; // independent contexts need a real activation adapter (E1)
    }
    function authorized(s,t,p) {
      if(checking||!checkLive(s)||!checkLive(t)||!placementAllows(s,t,p)||t.appId!==p.appId)return false;
      const g=t.grants.get(p.handoffId);
      if(s!==t && (!g||g.source!==s.lease||g.target!==t.lease||g.signature!==signature(p)))return false;
      checking=true;
      try {
        const sourceLease=s.lease,targetLease=t.lease;
        return s.adapter.authorize("source",p,targetLease)===true&&t.adapter.authorize("target",p,sourceLease)===true&&
          live(sourceLease)===s&&live(targetLease)===t&&(s===t||t.grants.get(p.handoffId)===g);
      }
      catch (_) {return false;} finally {checking=false;}
    }
    function storage() {
      const s=options.storage();require(s&&["getItem","setItem","key"].every(k=>typeof s[k]==="function"),"receipt-storage-unavailable");return s;
    }
    function reserve(id) {
      const s=storage();if(s.getItem(prefix+id)!==null)return false;
      let count=0;for(let i=0;i<s.length;i++)if(s.key(i)?.startsWith(prefix))count++;
      require(count<maxReceipts,"receipt-budget");
      s.setItem(prefix+id,"pending");require(s.getItem(prefix+id)==="pending","receipt-reservation-failed");return true;
    }
    function finish(entry,phase) {
      entry.phase=phase;
      try {const s=storage();s.setItem(prefix+entry.plan.handoffId,phase);require(s.getItem(prefix+entry.plan.handoffId)===phase,"receipt-write-failed");}
      catch (_) {entry.phase="uncertain";}
      return entry.phase;
    }
    // The shell owns staged document admission. Share the same receipt budget
    // and persistence boundary with ordinary resource delivery. "presented"
    // records a confirmation surface, never a domain write or import receipt.
    function reserveActivation(req) {
      let plan;try{plan=resolve(req);}catch(e){return rejected(e.message);}
      const id=plan.handoffId;
      if(mutating||checking)return rejected("transition-in-progress",id);
      try {if(!reserve(id))return outcome("reconciliation-required","prior-handoff",id);}
      catch(e){return rejected(e.message,id);}
      let finalized=false;const entry={plan,phase:"pending"};
      return Object.freeze({status:"reserved",plan,complete:(phase)=>{
        if(finalized)return entry.phase;
        if(!["presented","refused","uncertain"].includes(phase))phase="uncertain";
        finalized=true;return finish(entry,phase);
      }});
    }
    function classify(value,id) {
      if(value?.handoffId!==id)return "uncertain";
      if(value.status==="delivered")return "delivered";
      if(value.status==="refused"&&value.effect==="none")return "refused";
      return "uncertain";
    }
    async function request(sourceHandle,req,targetHandle=null) {
      let p;try {p=resolve(req);}catch(e){return rejected(e.message);}
      const id=p.handoffId,s=live(sourceHandle);if(!s||mutating||checking)return rejected("stale-source-or-transition",id);
      const existing=receipts.get(id);
      if(existing) {
        if(existing.source!==sourceHandle||existing.target!==targetHandle||existing.signature!==signature(p))return rejected("handoff-conflict",id);
        const t=live(targetHandle);
        if(!t||!authorized(s,t,p))return rejected("authorization-or-binding-changed",id);
        return outcome(existing.phase==="delivered"?"already-delivered":existing.phase==="refused"?"already-refused":"reconciliation-required",null,id);
      }
      try {if(storage().getItem(prefix+id)!==null)return outcome("reconciliation-required","prior-context-receipt",id);}catch(_){return rejected("receipt-storage-unavailable",id);}
      // Resolution alone does not activate, mount, or claim authorization.
      // The pilot must supply a concrete admitted receiver, or report an
      // activation plan to its shell host rather than silently fall back.
      if(targetHandle===null)return outcome("activation-required","no-receiver-selected",id,{appId:p.appId,placement:p.placement});
      const t=live(targetHandle);if(!t||!authorized(s,t,p))return rejected("authorization-or-binding-invalid",id);
      if(s.busy||t.busy)return rejected("transition-in-progress",id);
      // This slice refuses delivery to a dirty receiver; verified nondestructive
      // movement belongs to the receiving adapter in the application pilot.
      if(!safeToDiscard(t))return rejected("dirty-or-busy-receiver",id);
      if(live(sourceHandle)!==s||live(targetHandle)!==t)return rejected("stale-binding",id);
      const entry={source:sourceHandle,target:targetHandle,plan:p,signature:signature(p),phase:"pending"};
      try {if(!reserve(id))return outcome("reconciliation-required","receipt-exists",id);}catch(e){return rejected(e.message,id);}
      receipts.set(id,entry);s.busy=true;t.busy=true;
      try {
        if(!authorized(s,t,p))return outcome(finish(entry,"refused"),"authorization-changed-before-delivery",id);
        let phase;
        try {phase=classify(await t.adapter.deliver(p),id);}catch(_){phase="uncertain";}
        if(live(sourceHandle)!==s||live(targetHandle)!==t||!authorized(s,t,p))phase="uncertain";
        return outcome(finish(entry,phase),phase==="uncertain"?"delivery-unverified":null,id);
      } finally {s.busy=false;t.busy=false;}
    }
    async function reconcile(sourceHandle,id,targetHandle) {
      const e=receipts.get(id),s=live(sourceHandle),t=live(targetHandle);
      if(!e||e.source!==sourceHandle||e.target!==targetHandle||!s||!t||!authorized(s,t,e.plan))return rejected("reconciliation-not-admitted",id);
      if(e.phase!=="uncertain"||!t.adapter.reconcile||s.busy||t.busy)return rejected("reconciliation-not-available",id);
      s.busy=true;t.busy=true;
      try {
        let phase;try {phase=classify(await t.adapter.reconcile(id,e.plan),id);}catch(_){phase="uncertain";}
        if(live(sourceHandle)!==s||live(targetHandle)!==t||!authorized(s,t,e.plan))phase="uncertain";
        return outcome(finish(e,phase),phase==="uncertain"?"reconciliation-unverified":null,id);
      } finally {s.busy=false;t.busy=false;}
    }
    // An address snapshot is a plan, never a serialized mount or grant.
    // Only the enrolled root may describe its tree; adapters that have no
    // portable resource address contribute their application identity only.
    function addressFor(appId,target) {
      require(record(target),"address-invalid");
      const operation=target.kind==="application"?"activate":"open";
      const p=resolve({schema,operation,placement:"current",handoffId:"address-validation-only",target});
      require(p.appId===appId,"address-handler-mismatch");
      return p.resource?Object.freeze({...p.resource,appId}):Object.freeze({kind:"application",appId});
    }
    function focus(h) {
      const n=live(h);if(!n||mutating||checking)return false;
      focused=n;return true;
    }
    function capture(h) {
      const n=live(h);require(n&&n===root&&!mutating&&!checking,"snapshot-root-not-admitted");
      const focusNode=checkLive(focused)?focused:root;
      function visit(x) {
        require(checkLive(x),"snapshot-binding-changed");
        const target=addressFor(x.appId,x.adapter.describeAddress?x.adapter.describeAddress():{kind:"application",appId:x.appId});
        return {target,children:[...nodes.values()].filter(c=>c.parent===x&&checkLive(c)).map(c=>({slot:c.slot,node:visit(c)}))};
      }
      const path=[];for(let x=focusNode;x&&x.parent;x=x.parent)path.unshift(x.slot);
      const snapshot={schema:"mcel.navigation-address-tree.v1",root:visit(n),focus:path};
      require(live(h)===n,"snapshot-root-changed");
      return snapshot;
    }
    function planRestore(snapshot) {
      require(keys(snapshot,"focus,root,schema")&&snapshot.schema==="mcel.navigation-address-tree.v1"&&Array.isArray(snapshot.focus)&&snapshot.focus.every(identifier),"snapshot-invalid");
      const seen=new Set(),steps=[];let focusFound=false;
      function visit(n,path,parent=null,slot=null) {
        require(keys(n,"children,target")&&Array.isArray(n.children)&&!seen.has(n),"snapshot-node-invalid");
        seen.add(n);require(steps.length<maxInstances&&path.length<=maxDepth,"snapshot-budget");
        const appId=n.target?.appId;require(typeof appId==="string"&&own(routes,appId),"snapshot-app-invalid");
        if(parent)require(own(slots,parent)&&own(slots[parent],slot)&&slots[parent][slot].includes(appId),"snapshot-slot-incompatible");
        const target=addressFor(appId,n.target);
        steps.push({path:[...path],target});
        if(JSON.stringify(path)===JSON.stringify(snapshot.focus))focusFound=true;
        const used=new Set();for(const edge of n.children) {
          require(keys(edge,"node,slot")&&identifier(edge.slot)&&!used.has(edge.slot),"snapshot-edge-invalid");
          used.add(edge.slot);visit(edge.node,[...path,edge.slot],appId,edge.slot);
        }
      }
      visit(snapshot.root,[]);require(focusFound,"snapshot-focus-invalid");
      // No authorization, activation, history mutation or handoff is performed.
      return {status:"restoration-plan",requiresFreshAdmission:true,steps,focus:[...snapshot.focus]};
    }
    function currentWorkspaceAddress(h){
      const n=live(h);require(n?.adapter.workspaceAddress,"workspace-address-not-current");
      const address=workspaceAddress(n.appId,n.adapter.workspaceAddress());require(live(h)===n,"workspace-binding-changed");return address;
    }
    function retainedAddress(h,slot,appId) {
      const p=live(h);require(p&&p.adapter.readEmbeddedAddress&&p.adapter.workspaceAddress,"address-owner-not-current");
      require(slots[p.appId]?.[slot]?.includes(appId),"slot-incompatible");
      const owner=currentWorkspaceAddress(h);
      const value=p.adapter.readEmbeddedAddress(owner,slot,appId);
      require(live(h)===p&&currentWorkspaceAddress(h)===owner,"workspace-binding-changed");
      return value==null?null:workspaceAddress(appId,value);
    }
    function commitChildAddress(h,href) {
      const n=live(h);require(n?.parent&&n.parent.adapter.writeEmbeddedAddress&&n.parent.adapter.workspaceAddress,"address-owner-not-current");
      const p=n.parent, owner=workspaceAddress(p.appId,p.adapter.workspaceAddress());
      const address=workspaceAddress(n.appId,href);
      // The durable adapter owns its revision/conflict and authenticated write.
      // Pass a captured owner and guard; never infer owner from global active state.
      return p.adapter.writeEmbeddedAddress(owner,n.slot,n.appId,address,()=>live(h)===n&&workspaceAddress(p.appId,p.adapter.workspaceAddress())===owner);
    }
    function port(h) {
      return Object.freeze({lease:h,isLive:()=>!!live(h),focus:()=>focus(h),captureAddressTree:()=>capture(h),getAddress:()=>currentWorkspaceAddress(h),retainedAddress:(slot,id)=>retainedAddress(h,slot,id),commitAddress:href=>commitChildAddress(h,href),admit:(slot,id,adapter,policy)=>admit(h,slot,id,adapter,policy),
        close:()=>close(h),release:()=>release(h),rebind:adapter=>rebind(h,adapter),grant:(source,req)=>grant(h,source,req),revoke:id=>revoke(h,id),
        request:(req,target=null)=>request(h,req,target),reconcile:(id,target)=>reconcile(h,id,target)});
    }
    return Object.freeze({resolve,reserveActivation,planRestore,attachRoot,prune,invalidateRoot,canLeaveWithConsent,canLeave:()=>{prune();return !mutating&&(!root||safeToDiscard(root));}});
  }
  function completedExportDestination(receipt, id) {
    require(record(receipt)&&receipt.schema==='mcel.navigation-export-receipt.v1'&&receipt.status==='completed'&&receipt.effect==='workbook-created'&&/^[a-f0-9]{32}$/.test(id)&&receipt.operation_id===id&&receipt.id===id,'export-receipt-invalid');
    const href='/applications/onlyoffice?chat_vars='+id;
    require(receipt.spreadsheet_url===href&&/^Chat variables-[a-f0-9]{32}\.xlsx$/.test(receipt.path),'export-destination-invalid');
    return Object.freeze({schema:'mcel.navigation-export-destination.v1',appId:'onlyoffice',placement:'new-tab',href,handoffId:id});
  }
  global.McelResourceNavigation=Object.freeze({create,schema,receiptSchema,completedExportDestination,workspaceAddress,buildWorkspaceAddress,bindWorkspaceAddress,workspaceFieldNames:()=>[...new Set(Object.values(addressFields).flat())]});
})(typeof window!=="undefined"?window:globalThis);
