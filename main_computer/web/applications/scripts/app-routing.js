    function applicationFromPath(pathname = window.location.pathname) {
      const cleaned = String(pathname || "").replace(/\/+$/, "") || "/";
      const parts = cleaned.split("/").filter(Boolean);
      if (!parts.length) return "desktop";
      if (!["applications", "apps", "app"].includes(parts[0])) return "desktop";
      if (parts.length < 2) return "desktop";
      const candidate = applicationRouteAliases[parts[1]] || parts[1];
      return routeableApps.has(candidate) ? candidate : "desktop";
    }

    // Keep an explicit Task Manager lab opt-in across canonical tab routes only.
    // Never persist the flag in storage or propagate it to other applications.
    function taskManagerLabRouteSuffix() {
      const mode = new URLSearchParams(window.location.search).get("mcel_task_notebook");
      return mode === "lab" || mode === "candidate" ? `?mcel_task_notebook=${mode}` : "";
    }

    function syncApplicationRoute(appName, {replace = false} = {}) {
      const selectedWebsiteBuilderSite = String(
        window.MainComputerWebsiteBuilderRouteState?.selectedSiteId || ""
      ).trim();
      const nextPath = appName === "task-manager"
        ? taskManagerTabPath(taskNotebookTabFromPath(window.location.pathname))
        : appName === "website-builder"
          ? websiteBuilderPath(selectedWebsiteBuilderSite || websiteBuilderSiteIdFromPath(window.location.pathname))
          : applicationPath(appName);
      if (window.location.pathname === nextPath) return;
      const routeTarget = appName === "task-manager" ? nextPath + taskManagerLabRouteSuffix() : nextPath;
      const state = {app: appName};
      if (replace) {
        window.history.replaceState(state, "", routeTarget);
      } else {
        window.history.pushState(state, "", routeTarget);
      }
    }

    function syncWebsiteBuilderRoute(siteId, {replace = false} = {}) {
      if (applicationFromPath(window.location.pathname) !== "website-builder") return;
      const routeSiteId = normalizeWebsiteBuilderRouteSiteId(siteId);
      const nextPath = websiteBuilderPath(routeSiteId);
      if (window.location.pathname === nextPath) return;
      const state = {app: "website-builder", websiteSite: routeSiteId};
      if (replace) {
        window.history.replaceState(state, "", nextPath);
      } else {
        window.history.pushState(state, "", nextPath);
      }
    }
    function syncTaskManagerTabRoute(tabName, {replace = false} = {}) {
      if (applicationFromPath(window.location.pathname) !== "task-manager") return;
      const activeTab = normalizedTaskNotebookTab(tabName);
      const nextPath = taskManagerTabPath(activeTab);
      if (window.location.pathname === nextPath) return;
      const state = {app: "task-manager", taskTab: activeTab};
      const routeTarget = nextPath + taskManagerLabRouteSuffix();
      if (replace) {
        window.history.replaceState(state, "", routeTarget);
      } else {
        window.history.pushState(state, "", routeTarget);
      }
    }
    // The four accepted semantic apps are canonical standalone routes.
    // A desktop-icon click must navigate there, rather than rendering the
    // incumbent panel inside the already-loaded legacy application shell.
    const semanticCanonicalApps = new Set(["calculator", "file-explorer", "task-manager", "code-editor", "chat-console", "onlyoffice", "terminal", "document", "worker"]);
    function setActiveApp(appName, options = {}) {
      const normalizedApp = routeableApps.has(appName) ? appName : "desktop";
      if (semanticCanonicalApps.has(normalizedApp)) {
        window.location.assign(applicationPath(normalizedApp));
        return;
      }
      const syncRoute = options.syncRoute !== false;
      const replaceRoute = Boolean(options.replaceRoute);
      const previousApp = currentApp;
      currentApp = normalizedApp;
      document.body.dataset.activeApp = normalizedApp;
      if (syncRoute) {
        syncApplicationRoute(normalizedApp, {replace: replaceRoute});
      }
      document.querySelectorAll("[data-app]").forEach((button) => {
        button.classList.toggle("active", button.dataset.app === normalizedApp);
      });
      const [title, summary, state] = appCopy[normalizedApp];
      activeTitle.textContent = title;
      activeSummary.textContent = summary;
      activeState.textContent = state;
      const isDesktop = normalizedApp === "desktop";
      const isWebgl = normalizedApp === "webgl";
      const isAstrometric = normalizedApp === "astrometric";
      const isTaskManager = normalizedApp === "task-manager";
      const isConductor = normalizedApp === "conductor";
      const isChatConsole = normalizedApp === "chat-console";
      const isAiControl = normalizedApp === "ai-control";
      const isEmail = normalizedApp === "email";
      const isGitTools = normalizedApp === "git-tools";
      const isFileExplorer = normalizedApp === "file-explorer";
      const isGameEditor = normalizedApp === "game-editor";
      const isWebsiteBuilder = normalizedApp === "website-builder";
      const isMcelLab = normalizedApp === "mcel-lab";
      const isWallet = normalizedApp === "wallet";
      if (previousApp === "task-manager" && normalizedApp !== "task-manager") {
        window.McelTaskManagerNotebookLab?.unmount(taskManagerApp);
        stopTaskManagerAutoRefresh();
      }
      if (previousApp === "webgl" && normalizedApp !== "webgl") {
        pauseGameSurface();
      }
      if (previousApp === "astrometric" && normalizedApp !== "astrometric") {
        pauseAstrometricApp();
      }
      if (previousApp === "game-editor" && normalizedApp !== "game-editor") {
        disposeGameEditorSurface();
      }
      canvas.style.display = isWebgl ? "block" : "none";
      if (desktopOverlay) desktopOverlay.style.display = isDesktop ? "grid" : "none";
      if (astrometricApp) astrometricApp.style.display = isAstrometric ? "grid" : "none";
      taskManagerApp.style.display = isTaskManager ? "grid" : "none";
      if (conductorApp) conductorApp.style.display = isConductor ? "grid" : "none";
      chatConsoleApp.style.display = isChatConsole ? "grid" : "none";
      if (aiControlApp) aiControlApp.style.display = isAiControl ? "grid" : "none";
      if (emailApp) emailApp.style.display = isEmail ? "grid" : "none";
      gitToolsApp.style.display = isGitTools ? "grid" : "none";
      systemFileExplorerApp.style.display = isFileExplorer ? "grid" : "none";
      gameEditorApp.style.display = isGameEditor ? "grid" : "none";
      if (websiteBuilderApp) websiteBuilderApp.style.display = isWebsiteBuilder ? "grid" : "none";
      if (mcelLabApp) mcelLabApp.style.display = isMcelLab ? "grid" : "none";
      if (walletApp) walletApp.style.display = isWallet ? "grid" : "none";
      stubMessage.style.display = isDesktop || isWebgl || isAstrometric || isTaskManager || isConductor || isChatConsole || isAiControl || isEmail || isGitTools || isFileExplorer || isGameEditor || isWebsiteBuilder || isMcelLab || isWallet ? "none" : "grid";
      demoControls.style.display = isWebgl ? "grid" : "none";
      layoutDesktopIcons(normalizedApp);
      if (isDesktop) {
        running = false;
        glStatus.textContent = "desktop ready";
      } else if (isWebgl) {
        running = true;
        glStatus.textContent = "game surface loading";
        initWebgl();
      } else if (isAstrometric) {
        running = false;
        glStatus.textContent = "astrometric renderer ready";
        initAstrometricApp();
      } else if (isTaskManager) {
        running = false;
        glStatus.textContent = "task manager ready";
        setTaskNotebookTab(taskNotebookTabFromPath(window.location.pathname), {syncRoute: false});
        initTaskManagerApp();
        taskQuery.focus();
      } else if (isConductor) {
        running = false;
        glStatus.textContent = "conductor ready";
        initConductorApp();
      } else if (isChatConsole) {
        running = false;
        glStatus.textContent = "chat console ready";
        initChatConsoleApp();
      } else if (isAiControl) {
        running = false;
        glStatus.textContent = "AI Control ready";
        initAiControlApp();
      } else if (isEmail) {
        running = false;
        glStatus.textContent = "email ready";
        initEmailApp();
      } else if (isGitTools) {
        running = false;
        glStatus.textContent = "git tools ready";
        initGitToolsApp();
      } else if (isFileExplorer) {
        running = false;
        glStatus.textContent = "file explorer read-only";
        initSystemFileExplorerApp();
        const generatedSearch=systemFileExplorerApp.querySelector('.mcel-file-explorer-candidate-host [data-mcel-field="query"]');
        (generatedSearch||systemFileExplorerSearch).focus();
      } else if (isGameEditor) {
        running = false;
        glStatus.textContent = "scene builder ready";
        initGameEditorApp().catch(() => {});
      } else if (isWebsiteBuilder) {
        running = false;
        glStatus.textContent = "website builder ready";
        initWebsiteBuilderApp();
      } else if (isMcelLab) {
        running = false;
        glStatus.textContent = "MCEL Lab ready";
        initMcelLabApp();
      } else if (isWallet) {
        running = false;
        glStatus.textContent = "wallet workbench ready";
        initWalletApp();
      } else {
        glStatus.textContent = "stub selected";
      }
      if (widgetEditorChromeReady) scheduleWidgetEditorHandleRefresh({delay: 120});
    }


    ensureApplicationWidgets();
    ensureWidgetEditorChrome();
    applyWidgetOverrides();

    function markWidgetEditorChromeReady() {
      widgetEditorChromeReady = true;
      scheduleWidgetEditorHandleRefresh({delay: 120});
    }

    if (document.readyState === "complete") {
      markWidgetEditorChromeReady();
    } else {
      window.addEventListener("load", markWidgetEditorChromeReady, {once: true});
    }

    document.fonts?.ready?.then(() => {
      if (widgetEditorChromeReady) scheduleWidgetEditorHandleRefresh({delay: 60});
    }).catch(() => {});
    const widgetEditorMutationObserver = new MutationObserver((mutations) => {
      if (!widgetEditorChromeReady) return;
      const changedWidgets = mutations.some((mutation) =>
        [...mutation.addedNodes, ...mutation.removedNodes].some((node) =>
          node instanceof HTMLElement &&
          (node.matches?.("[data-mc-widget-id]") || node.querySelector?.("[data-mc-widget-id]"))
        )
      );
      if (changedWidgets) {
        mutations.forEach((mutation) => {
          mutation.addedNodes.forEach((node) => {
            if (node instanceof HTMLElement) MainComputerWidgets.hydrate(node);
          });
        });
        scheduleWidgetEditorHandleRefresh({delay: 80});
      }
    });
    widgetEditorMutationObserver.observe(document.body, {
      childList: true,
      subtree: true
    });
    document.addEventListener("mousedown", handleWidgetEditorCtrlClick, true);
    document.addEventListener("click", handleWidgetEditorCtrlClick, true);
    document.addEventListener("click", (event) => {
      const button = event.target.closest("[data-fullscreen-target]");
      if (!button || !taskManagerApp?.closest("#desktop-stage")) {
        // continue even outside task manager; the apps page owns this listener.
      }
      if (!button) return;
      const widget = button.closest(".app-fullscreen-widget");
      if (!widget) return;
      event.preventDefault();
      toggleApplicationWidgetFullscreen(widget);
    });
    document.addEventListener("fullscreenchange", () => {
      document.querySelectorAll(".app-fullscreen-widget [data-fullscreen-target]").forEach((button) => {
        button.textContent = document.fullscreenElement === button.closest(".app-fullscreen-widget") ? "Exit Full Screen" : "Full Screen";
      });
      if (widgetEditorChromeReady) scheduleWidgetEditorHandleRefresh({delay: 80});
    });
    document.addEventListener("scroll", () => {
      updateWidgetEditorSelection();
      if (widgetEditorChromeReady) scheduleWidgetEditorHandleRefresh();
    }, true);
    window.addEventListener("resize", () => {
      if (widgetEditorChromeReady) scheduleWidgetEditorHandleRefresh({delay: 60});
    });

    function pauseGameSurface() {
      cancelAnimationFrame(animationFrame);
      animationFrame = null;
      if (gameSurfaceRuntime?.dispose) {
        gameSurfaceRuntime.dispose();
      }
      gameSurfaceRuntime = null;
      running = false;
    }
