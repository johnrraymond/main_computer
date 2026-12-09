/* Canonical MCEL applications shell: navigation belongs to the host;
 * application capabilities, storage and layout remain in the child page.
 */
(function (root) {
  "use strict";
  const irTag = document.getElementById("mcel-applications-shell-ir");
  const catalogTag = document.getElementById("mcel-applications-shell-registry");
  const shell = document.getElementById("mcel-applications-shell");
  const status = document.getElementById("mcel-shell-status");
  const entries = document.getElementById("mcel-shell-launcher-items");
  const panel = document.getElementById("mcel-shell-launcher-panel");
  const mount = document.getElementById("mcel-shell-application-mount");
  let frame = document.getElementById("mcel-shell-frame");
  function refuse(reason) {
    document.body.dataset.mcelShellReady = "false";
    if (status) { status.dataset.error = "true"; status.textContent = "MCEL shell refused: " + reason; }
    if (shell) shell.inert = true;
    return null;
  }
  if (!irTag || !catalogTag || !shell || !status || !entries || !panel || !mount || !frame)
    return refuse("required-shell-element-missing");

  let ir, catalog;
  try {
    ir = JSON.parse(irTag.textContent);
    catalog = JSON.parse(catalogTag.textContent);
  } catch (e) { return refuse("compiled-source-or-registry-invalid"); }
  const expected = ["application", "shell", "launcher", "workspace", "application-mount", "status"];
  const regionIds = new Set(ir?.surfaces?.[0]?.interfaceIntent?.regions?.map(r => r.id) || []);
  if (ir?.application?.appId !== "semantic-applications-shell" ||
      ir?.layouts?.[0]?.layoutTree?.schema !== "mcel.layout-tree.v1" ||
      ir?.capabilities?.length || ir?.intents?.length || ir?.effects?.length ||
      !expected.every(name => regionIds.has("interface-region:semantic-applications-shell." + name) &&
        document.querySelectorAll('[data-mcel-region-id="interface-region:semantic-applications-shell.' + name + '"]').length === 1))
    return refuse("semantic-shell-contract-mismatch");

  const layout = root.McelSemanticLayoutInference;
  if (typeof layout?.mountCanonicalLayoutTree !== "function") return refuse("canonical-layout-engine-missing");
  let layoutMount;
  try { layoutMount = layout.mountCanonicalLayoutTree(shell, ir, {observeResize: false, observeMutations: false}); }
  catch(e) { return refuse("canonical-layout-exception: " + String(e?.message || e)); }
  if (layoutMount?.status !== "pass") return refuse("canonical-layout-refused: " + String(layoutMount?.reason));

  if (catalog?.schema !== "mcel.applications-shell.registry.v1" || !Array.isArray(catalog.apps))
    return refuse("registry-contract-invalid");
  const allowed = new Map();
  function childHref(app, task = null, useLocation = true) {
    const target = new URL(app.route, location.origin === "null" ? "http://127.0.0.1" : location.origin);
    // Deep links (task-manager tabs, website-builder sites) stay in the native
    // child when the parent is initially opened at that exact canonical path.
    if (useLocation && routeFaithful && (!routePreview || app.id in viewRoutes) &&
        (location.pathname === app.route || location.pathname.startsWith(app.route + "/"))) {
      target.pathname = location.pathname;
      if (app.id === "browser") {
        // The entire suffix (including ?app=, #fragment, and arbitrary
        // external query keys) belongs to the backend browser destination.
        target.search = location.search;
        target.hash = location.hash;
      } else {
        for (const [key, value] of new URLSearchParams(location.search)) {
          if (key !== "mcel-shell-preview" && key !== childOnlyKey && key !== "app")
            target.searchParams.append(key, value);
        }
      }
    }
    if (useLocation && !routeFaithful) {
      const view = new URLSearchParams(location.search).get("mcel-view");
      if (validViewPath(app.id, view)) target.pathname = view;
    }
    if (task) target.searchParams.set("mcel-task", task);
    target.searchParams.set(childOnlyKey, "1");
    return target.pathname + target.search;
  }
  for (const app of catalog.apps) {
    if (!app || !/^[a-z][a-z0-9-]*$/.test(app.id) ||
        !["overview", "semantic", "legacy"].includes(app.mount) ||
        app.route !== (app.id === "desktop" ? "/applications" : "/applications/" + app.id) ||
        allowed.has(app.id)) return refuse("registry-entry-invalid");
    allowed.set(app.id, app);
  }
  if (allowed.get("desktop")?.mount !== "overview") return refuse("desktop-identity-missing");
  // A route-preview keeps canonical-looking URLs while retaining this parent
  // shell.  Child iframe URLs never carry this preview flag, avoiding recursion.
  const routePreview = document.body.dataset.mcelShellRoutePreview === "true";
  const canonicalPromoted = document.body.dataset.mcelShellCanonicalPromoted === "true";
  const routeFaithful = routePreview || canonicalPromoted;
  const childOnlyKey = "mcel-shell-child";
  const viewRoutes = catalog.viewRoutes || {};
  const buttons = new Map();
  let active = null;
  let committedHistoryKey = null;
  let recoveringHistory = false;
  function rememberHistory() {try {committedHistoryKey=root.navigation?.currentEntry?.key||null;}catch(_){committedHistoryKey=null;}}
  function refusedDeparture() {
    status.textContent="Navigation refused: finish pending work or explicitly confirm leaving the current application.";
    return false;
  }
  let workspaceReceiver=null, committedWorkspace=null;
  function liveWorkspace(){
    const r=workspaceReceiver;
    try{return r&&r.id===active&&r.document===frame.contentDocument&&r.child===frame.contentWindow?r:null;}catch(_){return null;}
  }
  function registerWorkspaceAddress(child,id,restore,projectView){
    try{if(id!==active||child!==frame.contentWindow||child.document!==frame.contentDocument||liveWorkspace())return null;}catch(_){return null;}
    const r={id,child,document:child.document,restore,projectView};workspaceReceiver=r;
    return Object.freeze({release(){if(workspaceReceiver===r)workspaceReceiver=null;},navigate(href){
      if(liveWorkspace()!==r||viewTransitionBusy||recoveringHistory||staged||!routeFaithful||!resourceCoordinator.canLeave())return false;
      try{
        href=root.McelResourceNavigation.workspaceAddress(id,href);
        if(location.pathname+location.search===href)return true;
        const app=allowed.get(id),target=new URL(href,location.origin);target.searchParams.set(childOnlyKey,'1');
        history.pushState({mcelShellApp:id},'',href);replaceNativeFrame(app,target.pathname+target.search);rememberHistory();return true;
      }catch(_){return false;}
    },commit(href,mode){
      if(liveWorkspace()!==r||!['push','replace'].includes(mode)||viewTransitionBusy)return false;
      try{
        href=root.McelResourceNavigation.workspaceAddress(id,href);
        if(routeFaithful){
          if(location.pathname+location.search!==href)history[mode==='replace'?'replaceState':'pushState']({mcelShellApp:id},'',href);
        }else{
          const outer=new URL(location.href);const target=new URL(href,'https://mcel.invalid');
          for(const k of root.McelResourceNavigation.workspaceFieldNames())outer.searchParams.delete(k);
          for(const [k,v] of target.searchParams)outer.searchParams.set(k,v);
          history[mode==='replace'?'replaceState':'pushState']({mcelShellApp:id},'',outer.pathname+outer.search);
        }
        committedWorkspace=href;rememberHistory();return true;
      }catch(_){return false;}
    }});
  }
  let viewReceiver = null;
  let viewTransitionBusy = false;
  let viewSequence = 0;
  let lastViewReceipt = null;
  const viewProtocol = catalog.viewNavigationProtocol;
  if (!viewProtocol || viewProtocol.requestSchema !== "mcel.navigation-view-request.v1" ||
      viewProtocol.receiptSchema !== "mcel.navigation-view-receipt.v1" ||
      viewProtocol.operation !== "navigate-view") return refuse("view-navigation-protocol-invalid");
  function validViewPath(id, path) {
    return typeof path === "string" && Object.values(viewRoutes[id] || {}).includes(path);
  }
  function liveReceiver() {
    if (!viewReceiver || viewReceiver.id !== active) return null;
    try {
      return frame.contentWindow === viewReceiver.child &&
        frame.contentDocument === viewReceiver.document ? viewReceiver : null;
    } catch (_) { return null; }
  }
  function registerViewNavigation(child, receive) {
    const app = allowed.get(active);
    // Source-window identity alone is not sufficient: WindowProxy survives
    // iframe document replacement. This is a continuity check, not an auth grant.
    try {
      if (!app || !viewRoutes[active] || typeof receive !== "function" ||
          child !== frame.contentWindow || child.document !== frame.contentDocument ||
          liveReceiver()) return null;
    } catch (_) { return null; }
    const registration = {id:active, child, document:child.document, receive};
    viewReceiver = registration;
    const release = () => { if (viewReceiver === registration) viewReceiver = null; };
    // Bind requests to the registration, not to a reusable WindowProxy.
    Object.defineProperty(release, "requestNavigation", {
      value: request => requestNavigation(registration, request)
    });
    return Object.freeze(release);
  }
  function viewReceipt(status, reason, path = null) {
    const receipt = Object.freeze({schema:viewProtocol.receiptSchema, sequence:++viewSequence,
      appId:active, path, status, reason});
    lastViewReceipt = receipt;
    return receipt;
  }
  // The registered receiver is a synchronous acknowledgement of a renderer-
  // local view change. It is NOT a resource handoff or domain-operation receipt.
  // Commit the shell address only after the current receiver confirms the view.
  function deliverView(receiver, path, href) {
    if (viewTransitionBusy) return viewReceipt("refused", "transition-in-progress", path);
    if (liveReceiver() !== receiver) return viewReceipt("refused", "stale-receiver", path);
    viewTransitionBusy = true;
    try {
      const accepted = receiver.receive(path);
      if (liveReceiver() !== receiver)
        return viewReceipt("uncertain", "receiver-changed-during-delivery", path);
      if (accepted === false) return viewReceipt("refused", "view-not-accepted", path);
      if (accepted !== true) return viewReceipt("uncertain", "missing-view-acknowledgement", path);
      if (href !== null && href !== location.pathname + location.search + location.hash)
        history.pushState({mcelShellApp: active}, "", href);
      if(routeFaithful&&liveWorkspace())committedWorkspace=location.pathname+location.search;
      rememberHistory();
      return viewReceipt("completed", null, path);
    } catch (_) {
      // Delivery may already have changed state. Do not replay or manufacture
      // a rollback; the caller has an explicit uncertain outcome to reconcile.
      return viewReceipt("uncertain", "view-delivery-or-history-failed", path);
    } finally { viewTransitionBusy = false; }
  }
  function requestNavigation(registration, request) {
    const receiver = liveReceiver();
    if (!receiver || receiver !== registration) return viewReceipt("refused", "source-not-current");
    let path;
    try {
      if (!request || typeof request !== "object" ||
          Object.keys(request).sort().join(",") !== "appId,operation,path,schema" ||
          request.schema !== viewProtocol.requestSchema || request.operation !== viewProtocol.operation ||
          request.appId !== active || !validViewPath(active, request.path))
        return viewReceipt("refused", "view-request-not-admitted");
      path = request.path;
    } catch (_) { return viewReceipt("refused", "view-request-invalid"); }
    const target = new URL(location.href);
    if (routeFaithful) {
      target.pathname = path;
      const w=liveWorkspace();
      if(typeof w?.projectView==='function'){
        try{const href=root.McelResourceNavigation.workspaceAddress(active,w.projectView(path));const projected=new URL(href,'https://mcel.invalid');if(projected.pathname!==path)return viewReceipt('refused','view-address-mismatch',path);target.search=projected.search;}catch(_){return viewReceipt('refused','view-address-invalid',path);}
      }
    }
    else target.searchParams.set("mcel-view", path);
    return deliverView(receiver, path, target.pathname + target.search + target.hash);
  }
  // Resource coordination is attached to this shell, not a second router.
  // Existing view history remains governed by the acknowledged view bridge.
  let resourceCoordinator;
  const retiredResourceDocuments = new WeakSet();
  function currentResourceDocument(doc, id) {
    return active === id && !!doc && frame.contentDocument === doc &&
      !retiredResourceDocuments.has(doc) &&
      (doc.body?.dataset.activeApp === id || frame.contentWindow?.__mcelWorkbench?.appId === id);
  }
  function retireResourceDocument() {
    try { if (frame.contentDocument) retiredResourceDocuments.add(frame.contentDocument); } catch (_) {}
    resourceCoordinator.invalidateRoot();
  }
  try {
    if (typeof root.McelResourceNavigation?.create !== "function") throw Error("resource-navigation-missing");
    resourceCoordinator = root.McelResourceNavigation.create(catalog.resourceNavigationProtocol, {
      storage: () => root.sessionStorage,
      currentRoot: currentResourceDocument,
    });
  } catch (_) { return refuse("resource-navigation-contract-invalid"); }
  function registerResourceNavigation(child, adapter) {
    try {
      if (allowed.get(active)?.mount === "overview" || child !== frame.contentWindow || !currentResourceDocument(child.document, active)) return null;
      return resourceCoordinator.attachRoot(active, child.document, adapter);
    } catch (_) { return null; }
  }
  // E1: prepare a second native document only for an admitted resource opening.
  // The source remains authoritative until the destination acknowledges its
  // confirmation surface. This receipt is NOT a workbook import receipt.
  let staged = null, lastActivation = null;
  function activationReceipt(status, reason, id) {
    lastActivation = Object.freeze({schema:"mcel.resource-activation-receipt.v1",status,reason,handoffId:id});
    return lastActivation;
  }
  function finishStage(t, status, reason) {
    if (staged !== t) return false;
    staged = null; clearTimeout(t.timer);
    const recorded=t.reservation.complete(status);
    if(recorded!==status){status="uncertain";reason="activation-receipt-unavailable";}
    if (t.frame !== frame) t.frame.remove();
    t.resolve(activationReceipt(status,reason,t.plan.handoffId));
    return true;
  }
  function sourceCurrent(t) {
    try { return active==="file-explorer" && frame===t.sourceFrame &&
      frame.contentDocument===t.sourceDocument && t.stillAuthorized()===true &&
      resourceCoordinator.canLeave() && staged===t && frame===t.sourceFrame && frame.contentDocument===t.sourceDocument; } catch (_) { return false; }
  }
  function stagedDocument(t,child) {
    try { return staged===t && child===t.frame.contentWindow &&
      child.document===t.frame.contentDocument && child.location.origin===location.origin &&
      child.location.pathname===t.plan.route &&
      child.location.search===('?'+childOnlyKey+'=1') &&
      child.document.body?.dataset.activeApp===t.plan.appId; } catch (_) { return false; }
  }
  function requestResourceActivation(child,request,stillAuthorized) {
    let plan, sourceDocument, reservation;
    try {
      sourceDocument=child.document;
      if (staged||viewTransitionBusy||active!=="file-explorer"||child!==frame.contentWindow||
          sourceDocument!==frame.contentDocument||child.__mcelWorkbench?.appId!=="file-explorer"||
          typeof stillAuthorized!=="function"||stillAuthorized()!==true||!resourceCoordinator.canLeave())
        return Promise.resolve(activationReceipt("refused","source-or-transition-not-admitted",null));
      plan=resourceCoordinator.resolve(request);
      if(plan.appId!=="onlyoffice"||plan.resource?.category!=="spreadsheet"||plan.operation!=="open"||plan.placement!=="current")
        return Promise.resolve(activationReceipt("refused","pilot-destination-not-admitted",plan.handoffId));
      reservation=resourceCoordinator.reserveActivation(request);
      if(reservation.status!=="reserved")return Promise.resolve(activationReceipt(reservation.status,reservation.reason,plan.handoffId));
    } catch (_) { return Promise.resolve(activationReceipt("refused","activation-preflight-failed",plan?.handoffId??null)); }
    return new Promise(resolve=>{
      const candidate=document.createElement("iframe");
      candidate.className=frame.className;candidate.title="Preparing ONLYOFFICE";
      candidate.referrerPolicy=frame.referrerPolicy;
      candidate.dataset.mcelStagedResource="true";
      candidate.setAttribute("aria-hidden","true");candidate.inert=true;
      // Keep a real layout viewport while preventing interaction with staging.
      candidate.style.cssText="position:absolute;inset:0;visibility:hidden;pointer-events:none";
      const t={plan,reservation,sourceFrame:frame,sourceDocument,stillAuthorized,frame:candidate,resolve,timer:null,claimed:null};
      staged=t;t.timer=setTimeout(()=>finishStage(t,"refused","receiver-readiness-timeout"),15000);
      try { candidate.src=plan.route+"?"+childOnlyKey+"=1";frame.after(candidate); }
      catch (_) { finishStage(t,"refused","receiver-mount-failed"); }
    });
  }
  function claimStagedResource(child) {
    const t=staged;
    if(!t||t.claimed||!stagedDocument(t,child))return null;
    if(!sourceCurrent(t)){finishStage(t,"refused","source-not-current");return null;}
    t.claimed=child.document;
    return Object.freeze({handoffId:t.plan.handoffId,resource:t.plan.resource});
  }
  function acknowledgeStagedResource(child,id,accepted) {
    const t=staged;
    if(!t||id!==t.plan.handoffId||!stagedDocument(t,child)||child.document!==t.claimed)return false;
    if(accepted!==true||!sourceCurrent(t)) {finishStage(t,"refused","receiver-or-source-not-ready");return false;}
    // The receiver only acknowledges displaying an import confirmation. A
    // durable address must not contain the transient import instruction.
    try { history.pushState({mcelShellApp:t.plan.appId},"",candidateHref(t.plan.appId)); }
    catch (_) {finishStage(t,"uncertain","history-commit-failed");return false;}
    try {
      const previous=frame, app=allowed.get(t.plan.appId);
      viewReceiver=null;retireResourceDocument();
      // Explicitly release the source runtime before removing its document.
      // Removal alone is not a reliable pagehide notification in every host.
      try { previous.contentWindow.__mcelWorkbench.app.unmount(); } catch (_) {}
      previous.removeEventListener("load",onFrameLoad);previous.removeAttribute("id");frame=t.frame;frame.id="mcel-shell-frame";
      frame.removeAttribute("style");frame.removeAttribute("aria-hidden");frame.inert=false;
      delete frame.dataset.mcelStagedResource;
      frame.title=app.title+" (canonical application)";
      frame.addEventListener("load",onFrameLoad);
      active=app.id;mount.dataset.mode=app.mount;
      for(const [slug,link] of buttons) {if(slug===active)link.setAttribute("aria-current","page");else link.removeAttribute("aria-current");}
      document.title="MCEL Shell · "+app.title;document.body.dataset.mcelShellActiveApp=active;
      status.textContent=(canonicalPromoted?"Canonical":"Candidate")+" · semantic shell authority · "+app.title;
      previous.remove();firstHoverPending=true;traceLauncher("application-selected",{mount:app.mount});
      closeLauncher(false);root.dispatchEvent(new CustomEvent("mcel-shell-selection",{detail:{appId:active}}));
      rememberHistory();finishStage(t,"presented",null);return true;
    } catch (_) {finishStage(t,"uncertain","activation-commit-failed");return false;}
  }
  let firstHoverPending = false;
  let firstHoverTimer = null;
  function traceLauncher(kind, extra = {}) {
    const rect = panel.getBoundingClientRect();
    root.dispatchEvent(new CustomEvent("mcel-shell-launcher-trace", {detail: {
      scope: "mcel-applications-shell.launcher", kind, appId: active,
      dismissed: panel.dataset.dismissed === "true",
      explicitlyOpen: panel.dataset.open === "true",
      hovered: panel.matches(":hover"),
      focused: panel.contains(document.activeElement),
      left: Math.round(rect.left * 100) / 100,
      right: Math.round(rect.right * 100) / 100,
      viewportWidth: root.innerWidth,
      ...extra,
    }}));
  }
  function candidateHref(id, task = null) {
    if (routeFaithful) {
      const target = new URL(allowed.get(id).route, location.origin === "null" ? "http://127.0.0.1" : location.origin);
      if (routePreview) target.searchParams.set("mcel-shell-preview", "1");
      if (task) target.searchParams.set("mcel-task", task);
      return target.pathname + target.search;
    }
    const target = new URL(location.href);
    target.search = "";
    if (id !== "desktop") target.searchParams.set("app", id);
    if (task) target.searchParams.set("mcel-task", task);
    return target.pathname + target.search;
  }
  // Read the live desktop's canonical order. Its five icon clusters are
  // already composed by the shell host; the rail must not maintain a second
  // ordering table or fall back silently to the older registry order.
  const desktopOrder = [...document.querySelectorAll(
    '#mcel-shell-desktop-overlay .desktop-icon[data-app]'
  )].map(icon => icon.dataset.app);
  if (desktopOrder.length !== allowed.size - 1 ||
      new Set(desktopOrder).size !== desktopOrder.length ||
      desktopOrder.some(id => id === "desktop" || !allowed.has(id)))
    return refuse("launcher-desktop-order-mismatch");
  const launcherApps = [allowed.get("desktop"), ...desktopOrder.map(id => allowed.get(id))];
  for (const app of launcherApps) {
    const a = document.createElement("a");
    a.className = "mcel-shell-app-card";
    // The element always exposes its canonical URL.  Only an ordinary
    // unmodified primary click may be captured by the persistent shell.
    // Native browser Open Link in New Tab/Window must remain available.
    a.href = app.route;
    a.dataset.mcelDestinationId = "applications." + app.id;
    a.dataset.app = app.id;
    // Reuse desktop MCEL Icon geometry and each app's established accent.
    // The navigation row has no independently maintained icon/color table.
    const desktopIcon = document.querySelector('.desktop-icon[data-app="' + app.id + '"]');
    const svg = app.id === "desktop"
      ? document.querySelector("#mcel-shell-home-icon")?.content.firstElementChild
      : desktopIcon?.querySelector(".desktop-glyph-svg");
    if (!svg) return refuse("launcher-icon-missing:" + app.id);
    const glyph = document.createElement("span");
    glyph.className = "mcel-shell-app-icon";
    glyph.setAttribute("aria-hidden", "true");
    const drawing = svg.cloneNode(true);
    drawing.classList.add("mcel-shell-app-icon-svg");
    glyph.append(drawing);
    const accent = desktopIcon
      ? getComputedStyle(desktopIcon).getPropertyValue("--desktop-icon-accent").trim()
      : "var(--mcel-gold)";
    if (!accent) return refuse("launcher-accent-missing:" + app.id);
    a.style.setProperty("--mcel-app-accent", accent);
    const strong = document.createElement("strong");
    strong.textContent = app.title;
    // Descriptions remain available on hover, not as a second text line.
    a.title = app.title + " — " + app.description;
    a.append(glyph, strong);
    a.addEventListener("click", event => {
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.shiftKey ||
          event.metaKey || event.altKey || a.target || a.hasAttribute("download")) return;
      event.preventDefault();
      select(app.id, true, null, event.isTrusted);
    });
    entries.append(a); buttons.set(app.id, a);
  }
  const taskAllowed = (id, task) => (id === "email" && task === "add-account") ||
    (id === "worker" && task === "hub-choice");
  // The shell owns address history. Assigning src on a previously loaded
  // iframe can append a child session-history step (and prune Forward after
  // popstate). A new child with its initial URL set before insertion has no
  // previous child destination to traverse. Same-view navigation never uses
  // this path. Keep the shell and its launcher mounted.
  function replaceNativeFrame(app, href) {
    const previous = frame;
    const next = document.createElement("iframe");
    next.id = previous.id;
    next.className = previous.className;
    next.referrerPolicy = previous.referrerPolicy;
    next.title = app.mount === "overview" ? "MCEL application" : app.title + " (canonical application)";
    if (href !== null) next.src = href;
    next.addEventListener("load", onFrameLoad);
    viewReceiver = null;workspaceReceiver=null;committedWorkspace=null;
    retireResourceDocument();
    previous.removeEventListener("load", onFrameLoad);
    try { previous.contentWindow.__mcelWorkbench.app.unmount(); } catch (_) {}
    frame = next;
    previous.replaceWith(next);
  }
  // A read-only, observed resource handoff may open an addressed workspace
  // without first creating an intermediate bare application history entry.
  function requestWorkspaceOpen(child,id,href,isCurrent){
    try{
      if(!((active==='file-explorer'&&id==='code-editor')||(active==='code-editor'&&id==='revision-control')||(active==='web-studio'&&id==='revision-control'))||!routeFaithful||child!==frame.contentWindow||child.document!==frame.contentDocument||typeof isCurrent!=='function'||!isCurrent())return false;
      href=root.McelResourceNavigation.workspaceAddress(id,href);
      const fields=new URL(href,'https://mcel.invalid').searchParams;
      if(!fields.has(id==='code-editor'?'repo':'project')||(active==='web-studio'&&!fields.has('site')))return false;
      return select(id,true,null,false,href);
    }catch(_){return false;}
  }
  function select(id, push, task = null, userConsent = false, destination = null) {
    if (viewTransitionBusy || recoveringHistory) return false;
    if (staged) finishStage(staged,"refused",push?"cancelled-by-navigation":"history-traversal");
    const app = allowed.get(id);
    if (!app || (task !== null && !taskAllowed(id, task))) return false;
    if (!push) {
      const requested = new URLSearchParams(location.search).get("mcel-task");
      task = taskAllowed(id, requested) ? requested : null;
    }
    const changed = active !== id;
    // A parameter change is a workspace transition, not merely a view switch.
    // Never infer the accepted workspace from the iframe's original src.
    const wr=liveWorkspace();
    if(!changed&&!push&&routeFaithful&&wr&&committedWorkspace!==null){
      const wanted=location.pathname+location.search;
      if(wanted===committedWorkspace){rememberHistory();return true;}
      const old=new URL(committedWorkspace,'https://mcel.invalid'),next=new URL(wanted,'https://mcel.invalid');
      if(old.search!==next.search||id!=='task-manager'||(old.pathname!==next.pathname&&typeof wr.restore==='function'&&(old.search||next.search))){
        if(!(resourceCoordinator.canLeave()))return refusedDeparture();
        if(typeof wr.restore==='function'){
          try{if(wr.restore(wanted)!==true)return refusedDeparture();committedWorkspace=wanted;rememberHistory();return true;}catch(_){return refusedDeparture();}
        }
        replaceNativeFrame(app,childHref(app,task,true));rememberHistory();return true;
      }
    }
    if(!changed&&push&&task===null&&id!=='task-manager'&&wr&&committedWorkspace){closeLauncher(false);return true;}
    // Enrolled resource hosts can veto destructive shell transitions; legacy
    // unregistered hosts retain their existing behavior until migration.
    if (changed && !(userConsent ? resourceCoordinator.canLeaveWithConsent() : resourceCoordinator.canLeave())) return refusedDeparture();
    // A registered native child owns view state, never browser history.
    // Same-application Back/Forward (or selecting its launcher) synchronizes
    // the existing instance instead of resetting the iframe source.
    if (!changed && app.mount !== "overview" && task === null) {
      const receiver = liveReceiver();
      const path = push ? app.route : routeFaithful ? location.pathname :
        (new URLSearchParams(location.search).get("mcel-view") || app.route);
      if (receiver && (path === app.route || validViewPath(id, path))) {
        const receipt = deliverView(receiver, path, push ? candidateHref(id, task) : null);
        if (receipt.status !== "completed") {
          // On popstate the browser has already moved; the failed restoration
          // is explicitly uncertain until browser reconciliation is implemented.
          if (!push && receipt.status === "refused")
            viewReceipt("uncertain", "history-traversal-view-not-accepted", path);
          return false;
        }
        if (push) closeLauncher(false);
        else panel.dataset.open = "false";
        return true;
      }
    }
    if(destination){
      // Commit the canonical address before retiring the source document. A
      // history write failure must not destroy the source workspace.
      if(!changed||!push||task!==null)return false;
      try{history.pushState({mcelShellApp:id},'',destination);}catch(_){return false;}
    }
    if (changed) {
      active = id;
      for (const [slug, link] of buttons) {
        if (slug === id) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      }
      document.title = "MCEL Shell · " + app.title;
      mount.dataset.mode = app.mount;
      const target=destination?new URL(destination,'https://mcel.invalid'):null;
      if(target)target.searchParams.set(childOnlyKey,'1');
      replaceNativeFrame(app, app.mount === "overview" ? null : target?target.pathname+target.search:childHref(app, task, !push));
      status.textContent = (canonicalPromoted ? "Canonical" : "Candidate") +
        " · semantic shell authority · " + app.title +
        (app.mount !== "overview" ? " · child application authority unchanged" : " · choose an app");
      document.body.dataset.mcelShellActiveApp = app.id;
      firstHoverPending = true;
      traceLauncher("application-selected", {mount:app.mount});
    }
    // Browser Back/Forward can change a deep link within the same app.
    if ((!push || task) && app.mount !== "overview") {
      const desired = childHref(app, task, !push);
      if (frame.getAttribute("src") !== desired) {
        if (!(userConsent ? resourceCoordinator.canLeaveWithConsent() : resourceCoordinator.canLeave())) return refusedDeparture();
        replaceNativeFrame(app, desired);
      }
    }
    if (push && !destination && location.pathname + location.search !== candidateHref(id, task))
      history.pushState({mcelShellApp: id}, "", candidateHref(id, task));
    rememberHistory();
    if (changed) root.dispatchEvent(new CustomEvent("mcel-shell-selection", {detail:{appId:id}}));
    if (push) closeLauncher(false);
    else panel.dataset.open = "false";
    return true;
  }
  function currentId() {
    const routeApp = routeFaithful
      ? [...allowed.values()].find(app => app.route === location.pathname ||
          (app.id !== "desktop" && location.pathname.startsWith(app.route + "/")))?.id
      : null;
    const app = routeApp || new URLSearchParams(location.search).get("app") || "desktop";
    return allowed.has(app) ? app : "desktop";
  }
  root.addEventListener("popstate", () => {
    // A refused traversal has already moved the browser. Return to the last
    // accepted entry without pushing/replacing and pruning the Forward branch.
    const previous=committedHistoryKey;
    if(recoveringHistory){if(previous&&root.navigation?.currentEntry?.key===previous)recoveringHistory=false;return;}
    if(select(currentId(), false))return;
    if(previous&&root.navigation?.currentEntry?.key!==previous&&typeof root.navigation?.traverseTo==="function") {
      recoveringHistory=true;
      try {root.navigation.traverseTo(previous).finished.then(()=>{recoveringHistory=false;if(root.navigation?.currentEntry?.key!==previous)status.textContent="Navigation restoration uncertain; address may not match the retained application.";},()=>{recoveringHistory=false;status.textContent="Navigation restoration uncertain; address may not match the retained application.";});return;}catch(_) {recoveringHistory=false;}
    }
    status.textContent="Navigation restoration uncertain; address may not match the retained application.";
  });
  document.querySelectorAll("[data-shell-launch]").forEach(link =>
    link.addEventListener("click", event => {
      // An actual href must remain usable through modifier keys and the
      // browser context menu. Never swallow an explicit new-window choice.
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.shiftKey ||
          event.metaKey || event.altKey || link.target || link.hasAttribute("download")) return;
      const app = allowed.get(link.dataset.shellLaunch);
      if (!app || link.getAttribute("href") !== app.route) return;
      event.preventDefault();
      select(app.id, true, null, event.isTrusted);
    }));
  function closeLauncher(returnFocus) {
    // The latch is only needed when dismissing a launcher that is already
    // exposed by hover, keyboard focus, or explicit opening. Desktop-icon
    // navigation never opened this panel: latching it there swallowed the
    // first subsequent hover until a pointerleave event arrived.
    const suppressHover = panel.dataset.open === "true" ||
      panel.matches(":hover") || panel.contains(document.activeElement);
    panel.dataset.open = "false";
    panel.dataset.dismissed = suppressHover ? "true" : "false";
    if (panel.contains(document.activeElement)) document.activeElement.blur();
    traceLauncher("launcher-closed", {reason:returnFocus ? "keyboard" : "navigation", suppressHover});
  }
  panel.addEventListener("pointerenter", event => {
    if (!firstHoverPending) return;
    firstHoverPending = false;
    clearTimeout(firstHoverTimer);
    traceLauncher("first-pointer-enter", {pointerType:event.pointerType});
    // Allow the 180-ms CSS transition to finish before measuring the result.
    firstHoverTimer = setTimeout(() => {
      firstHoverTimer = null;
      if (!panel.matches(":hover")) {
        traceLauncher("first-hover-abandoned");
        return;
      }
      const opened = Math.abs(panel.getBoundingClientRect().left) <= 3;
      traceLauncher(opened ? "first-hover-expanded" : "first-hover-did-not-expand");
    }, 260);
  });
  panel.addEventListener("pointerleave", () => {
    const wasDismissed = panel.dataset.dismissed === "true";
    panel.dataset.dismissed = "false";
    if (wasDismissed) traceLauncher("hover-rearmed");
  });
  root.addEventListener("keydown", event => {
    if (event.key === "Escape" &&
        (panel.dataset.open === "true" || panel.matches(":hover") || panel.contains(document.activeElement))) {
      closeLauncher(true);
      event.preventDefault();
    }
  });
  // An application may navigate its own iframe to another application URL.
  // If it lands on a shell document, recover the intended selection in this
  // existing parent instead of allowing a recursively nested shell.
  root.addEventListener("pagehide", event => {
    if (!event.persisted) {if(staged)finishStage(staged,"refused","shell-departed");retireResourceDocument();}
  });
  function onFrameLoad(event) {
    // An abandoned document must not reconcile a new destination into history.
    if (event.currentTarget !== frame) return;
    if(staged&&!sourceCurrent(staged))finishStage(staged,"refused","source-document-replaced");
    resourceCoordinator.prune();
    try {
      const child = frame.contentWindow;
      if (!child) return;
      const path = child.location.pathname;
      const destination = [...allowed.values()].find(app => app.route === path ||
        (app.id !== "desktop" && path.startsWith(app.route + "/")));
      if (!destination) return;
      // Native children may navigate between apps without involving the host.
      // Reconcile their destination with this one persistent launcher.
      if (destination.id !== active) {
        select(destination.id, true);
      } else if (child.document?.getElementById("mcel-applications-shell")) {
        // Defensive recovery for a nested shell (e.g., lost child-only query).
        const native = new URL(child.location.href);
        native.searchParams.set(childOnlyKey, "1");
        replaceNativeFrame(destination, native.pathname + native.search);
      }
    } catch (e) { /* Cross-origin child: do not inspect or modify it. */ }
  }
  frame.addEventListener("load",onFrameLoad);
  if (!select(currentId(), false)) return refuse("initial-navigation-refused");
  document.body.dataset.mcelShellReady = "true";
  root.__mcelApplicationsShell = Object.freeze({
    appId: ir.application.appId, contract: "mcel.applications-shell.candidate.v1",
    layoutAuthority: "mcel.layout-tree.v1", select:(id,push,task=null)=>select(id,push,task), getActive: () => active,
    routePreview, canonicalPromoted, registerViewNavigation, registerWorkspaceAddress, requestWorkspaceOpen,
    getLastViewNavigationReceipt: () => lastViewReceipt,
    registerResourceNavigation, requestResourceActivation, claimStagedResource, acknowledgeStagedResource,
    getLastResourceActivationReceipt:()=>lastActivation,
    planResourceRestoration: snapshot => resourceCoordinator.planRestore(snapshot),
    availableApplications: () => [...allowed.keys()],
  });
})(window);
