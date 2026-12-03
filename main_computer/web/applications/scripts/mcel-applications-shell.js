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
  const frame = document.getElementById("mcel-shell-frame");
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
  let viewReceiver = null;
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
    if (!app || !viewRoutes[active] || typeof receive !== "function" ||
        child !== frame.contentWindow || child.document !== frame.contentDocument) return null;
    const registration = {id:active, child, document:child.document, receive};
    viewReceiver = registration;
    return () => { if (viewReceiver === registration) viewReceiver = null; };
  }
  function navigateView(child, path) {
    const receiver = liveReceiver();
    if (!receiver || receiver.child !== child || !validViewPath(active, path)) return false;
    const target = new URL(location.href);
    if (routeFaithful) target.pathname = path;
    else target.searchParams.set("mcel-view", path);
    if (target.href !== location.href)
      history.pushState({mcelShellApp: active}, "", target.pathname + target.search + target.hash);
    receiver.receive(path);
    return true;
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
      select(app.id, true);
    });
    entries.append(a); buttons.set(app.id, a);
  }
  const taskAllowed = (id, task) => (id === "email" && task === "add-account") ||
    (id === "worker" && task === "hub-choice");
  function select(id, push, task = null) {
    const app = allowed.get(id);
    if (!app || (task !== null && !taskAllowed(id, task))) return false;
    if (!push) {
      const requested = new URLSearchParams(location.search).get("mcel-task");
      task = taskAllowed(id, requested) ? requested : null;
    }
    const changed = active !== id;
    // A registered native child owns view state, never browser history.
    // Same-application Back/Forward (or selecting its launcher) synchronizes
    // the existing instance instead of resetting the iframe source.
    if (!changed && app.mount !== "overview" && task === null) {
      const receiver = liveReceiver();
      const path = push ? app.route : routeFaithful ? location.pathname :
        (new URLSearchParams(location.search).get("mcel-view") || app.route);
      if (receiver && (path === app.route || validViewPath(id, path))) {
        if (push && location.pathname + location.search !== candidateHref(id, task))
          history.pushState({mcelShellApp:id}, "", candidateHref(id, task));
        receiver.receive(path);
        if (push) closeLauncher(false);
        else panel.dataset.open = "false";
        return true;
      }
    }
    if (changed) {
      viewReceiver = null;
      active = id;
      for (const [slug, link] of buttons) {
        if (slug === id) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      }
      document.title = "MCEL Shell · " + app.title;
      mount.dataset.mode = app.mount;
      if (app.mount !== "overview") {
        frame.title = app.title + " (canonical application)";
        frame.src = childHref(app, task, !push); // Explicit native child, never shell recursion
      } else {
        frame.removeAttribute("src");
      }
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
        frame.src = desired;
      }
    }
    if (push && location.pathname + location.search !== candidateHref(id, task))
      history.pushState({mcelShellApp: id}, "", candidateHref(id, task));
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
  root.addEventListener("popstate", () => select(currentId(), false));
  document.querySelectorAll("[data-shell-launch]").forEach(link =>
    link.addEventListener("click", event => {
      // An actual href must remain usable through modifier keys and the
      // browser context menu. Never swallow an explicit new-window choice.
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.shiftKey ||
          event.metaKey || event.altKey || link.target || link.hasAttribute("download")) return;
      const app = allowed.get(link.dataset.shellLaunch);
      if (!app || link.getAttribute("href") !== app.route) return;
      event.preventDefault();
      select(app.id, true);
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
  frame.addEventListener("load", () => {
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
        frame.src = native.pathname + native.search;
      }
    } catch (e) { /* Cross-origin child: do not inspect or modify it. */ }
  });
  if (!select(currentId(), false)) return refuse("initial-navigation-refused");
  document.body.dataset.mcelShellReady = "true";
  root.__mcelApplicationsShell = Object.freeze({
    appId: ir.application.appId, contract: "mcel.applications-shell.candidate.v1",
    layoutAuthority: "mcel.layout-tree.v1", select, getActive: () => active,
    routePreview, canonicalPromoted, registerViewNavigation, navigateView,
    availableApplications: () => [...allowed.keys()],
  });
})(window);
