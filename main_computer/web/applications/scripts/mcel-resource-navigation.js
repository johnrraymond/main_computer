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
      return Object.freeze({bindingId:a.bindingId,isCurrent:a.isCurrent,isDirty:a.isDirty,authorize:a.authorize,deliver:a.deliver,dispose:a.dispose,reconcile:typeof a.reconcile==="function"?a.reconcile:null,describeAddress:typeof a.describeAddress==="function"?a.describeAddress:null});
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
    function port(h) {
      return Object.freeze({lease:h,isLive:()=>!!live(h),focus:()=>focus(h),captureAddressTree:()=>capture(h),admit:(slot,id,adapter,policy)=>admit(h,slot,id,adapter,policy),
        close:()=>close(h),rebind:adapter=>rebind(h,adapter),grant:(source,req)=>grant(h,source,req),revoke:id=>revoke(h,id),
        request:(req,target=null)=>request(h,req,target),reconcile:(id,target)=>reconcile(h,id,target)});
    }
    return Object.freeze({resolve,planRestore,attachRoot,prune,invalidateRoot,canLeave:()=>{prune();return !mutating&&(!root||safeToDiscard(root));}});
  }
  global.McelResourceNavigation=Object.freeze({create,schema,receiptSchema});
})(typeof window!=="undefined"?window:globalThis);
