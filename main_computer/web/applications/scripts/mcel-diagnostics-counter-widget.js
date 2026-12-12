(() => {
  "use strict";

  const VERSION = "mcel-diagnostics-counter-widget-v8";
  const STARTUP_ERROR_WARNING_MS = 5000;
  const REFRESH_INTERVAL_MS = 30000;
  const DIAGNOSTIC_EVENT_ENDPOINT = "/api/mcel/diagnostics/events";
  const DIAGNOSTIC_EVENT_HEARTBEAT_MS = 5 * 60 * 1000;
  const DEFAULT_APP_ID = "code-editor";

  const APP_WIDGETS = Object.freeze({
    "code-editor": {
      root: "#code-editor-app",
      placeholder: "#code-editor-diagnostics-counter",
      id: "code-editor-diagnostics-counter",
      anchors: [
        "#code-editor-app .code-studio-title-actions",
        "#code-editor-app .code-studio-titlebar"
      ]
    },
    calculator: {
      root: "#calculator-app",
      placeholder: "#calculator-diagnostics-counter",
      id: "calculator-diagnostics-counter",
      anchors: [
        "#calculator-app .calculator-mode-switch",
        "#calculator-app .calculator-shell"
      ]
    },
    document: {
      root: "#document-app",
      placeholder: "#document-diagnostics-counter",
      id: "document-diagnostics-counter",
      anchors: [
        "#document-app .document-head-actions",
        "#document-app .document-head",
        "#document-app .document-shell"
      ]
    },
    onlyoffice: {
      root: "#mcel-onlyoffice-root",
      placeholder: "#onlyoffice-diagnostics-counter",
      id: "onlyoffice-diagnostics-counter",
      anchors: [
        '[data-mcel-region="interface-region:onlyoffice.header"]',
        "#mcel-onlyoffice-root"
      ]
    },
    "file-explorer": {
      root: "#file-explorer-app",
      placeholder: "#file-explorer-diagnostics-counter",
      id: "file-explorer-diagnostics-counter",
      anchors: [
        "#file-explorer-app .file-explorer-toolbar",
        "#file-explorer-app .file-explorer-roots-panel > div:first-child",
        "#file-explorer-app .file-explorer-shell"
      ]
    },
    "git-tools": {
      root: "#git-tools-app",
      placeholder: "#git-tools-diagnostics-counter",
      id: "git-tools-diagnostics-counter",
      anchors: [
        "#git-tools-app .git-tools-feedback-resolution",
        "#git-tools-app .git-tools-feedback-operation",
        "#git-tools-app"
      ]
    },
    "website-builder": {
      root: "#website-builder-app",
      placeholder: "#website-builder-diagnostics-counter",
      id: "website-builder-diagnostics-counter",
      anchors: [
        "#website-builder-app .website-builder-actions",
        "#website-builder-app .website-builder-summary",
        "#website-builder-app"
      ]
    },
    "mcel-lab": {
      root: "#mcel-lab-app",
      placeholder: "#mcel-lab-diagnostics-counter",
      id: "mcel-lab-diagnostics-counter",
      anchors: [
        "#mcel-lab-app #mcel-lab-diagnostics-slot",
        "#mcel-lab-app .mcel-lab-blueprint-status",
        "#mcel-lab-app .mcel-lab-blueprint-actions",
        "#mcel-lab-app"
      ]
    }
  });

  // Modern semantic hosts register their own root/title and preserve the
  // generic diagnostic contract, rather than pretending to be a legacy app.
  const semanticWidgets = new Map();
  const mountTestWidgets = new WeakMap(), lightWidgets = new Map();
  const mountTestsOnly = typeof window !== "undefined" && window.__mcelMountTestsOnly === true;

  // Generic temporal-instability monitor: preserve every confirmed offender, not
  // just the busiest subtree. Measurement clones and redundant mode writes are
  // observed, never modified or suppressed by this module.
  const STRUCTURAL_WINDOW_MS = 10000;
  const STRUCTURAL_MIN_CYCLES = 12;
  const STRUCTURAL_CAVEAT_CYCLES = Math.floor(STRUCTURAL_MIN_CYCLES / 2);
  const STRUCTURAL_MIN_NODES = 8;
  const REDUNDANT_ATTRIBUTE_MIN_WRITES = 12;
  const REDUNDANT_ATTRIBUTE_CAVEAT_WRITES = Math.floor(REDUNDANT_ATTRIBUTE_MIN_WRITES / 2);
  const structuralEvents = new Map();
  const redundantAttributeEvents = new Map();
  const retainedRuntimeFindings = new Map();
  let evidenceGeneration = 0;
  let structuralObserver = null;
  let structuralRefreshScheduled = false;

  function structuralIdentity(node) {
    if (!node || node.nodeType !== 1) return null;
    if (node.closest?.(".mcel-diagnostics-counter")) return null;
    // Preview clones use ordinary app component identities, and are ephemeral.
    // Identify the logical clone itself, including when it is nested in an
    // inserted/removed wrapper. Do not depend on Code Editor selectors.
    const preview = node.matches?.("[data-mcel-layout-preview]") ? node :
      node.querySelector?.("[data-mcel-layout-preview]");
    if (preview) {
      const identity = preview.getAttribute("data-mc-component-id") ||
        preview.getAttribute("data-mc-layout-root") || preview.id || preview.tagName.toLowerCase();
      return `layout-preview:${identity}`;
    }
    const descendants = node.querySelectorAll?.("*").length || 0;
    if (descendants < STRUCTURAL_MIN_NODES && node.tagName !== "IFRAME") return null;
    const component = node.getAttribute("data-mc-component-id") || node.id ||
      (typeof node.className === "string" ? node.className.trim().split(/\s+/).slice(0, 2).join(".") : "");
    return component ? `${node.tagName.toLowerCase()}:${component}` : null;
  }

  // Activity Dock is a bounded live feed: new event IDs entering as old IDs
  // leave are not structural replacement. Scope this exception to its cards.
  function activityEventIdentity(node, parent) {
    if (parent?.id !== "machine-activity-events" || node?.nodeType !== 1 ||
        !node.matches?.("article.machine-activity-event")) return null;
    const id = node.__activityEventId;
    return id == null || String(id) === "" ? null : String(id);
  }

  // A MutationObserver delivery covers a synchronous Dock reconciliation.
  // Cancel moves of the same DOM node; only a different node with the SAME
  // logical event ID is an unnecessary replacement. Missing IDs continue
  // through the generic structural detector.
  function recordActivityCardReplacements(mutations, now) {
    const byNode = new Map();
    for (const {node, id, operation} of mutations) {
      let counts = byNode.get(node);
      if (!counts) {
        counts = {id, added: 0, removed: 0};
        byNode.set(node, counts);
      }
      counts[operation] += 1;
    }
    const byId = new Map();
    for (const {id, added, removed} of byNode.values()) {
      const remainingAdded = Math.max(0, added - removed);
      const remainingRemoved = Math.max(0, removed - added);
      if (!remainingAdded && !remainingRemoved) continue;
      let counts = byId.get(id);
      if (!counts) {
        counts = {added: 0, removed: 0};
        byId.set(id, counts);
      }
      counts.added += remainingAdded;
      counts.removed += remainingRemoved;
    }
    for (const {added, removed} of byId.values()) {
      const replacements = Math.min(added, removed);
      for (let index = 0; index < replacements; index++) {
        recordTemporalEvent(structuralEvents, "article:machine-activity-event", "added", now);
        recordTemporalEvent(structuralEvents, "article:machine-activity-event", "removed", now);
      }
    }
  }

  function recordTemporalEvent(map, key, operation, now) {
    let events = map.get(key);
    if (!events) {
      events = [];
      map.set(key, events);
    }
    events.push({operation, at: now});
    while (events.length && now - events[0].at > STRUCTURAL_WINDOW_MS) events.shift();
  }

  function attributeOwner(node) {
    const owner = node.closest?.("[data-mc-component-id]") || node;
    const identity = owner.getAttribute?.("data-mc-component-id") || owner.id ||
      (typeof owner.className === "string" ? owner.className.trim().split(/\s+/).slice(0, 2).join(".") : "") || owner.tagName?.toLowerCase();
    return identity || "unknown";
  }

  // Evidence is classified at observation time. A caveat (half the existing
  // churn threshold) does not imply failure. Crossing the original threshold
  // produces a NEW warning, not a rewrite of the earlier green observation.
  // A failure still requires separate functional-failure evidence.
  function rememberRuntimeFindings(now = Date.now()) {
    const previouslyActive = new Set([...retainedRuntimeFindings.entries()]
      .filter(([, evidence]) => evidence.active).map(([key]) => key));
    for (const evidence of retainedRuntimeFindings.values()) evidence.active = false;

    function observe(code, key, severity, values, lastActivityAt) {
      const mapKey = `${code}:${key}:${severity}`;
      let evidence = retainedRuntimeFindings.get(mapKey);
      if (!evidence || !previouslyActive.has(mapKey) ||
          now - evidence.lastActivityAt > STRUCTURAL_WINDOW_MS) {
        evidence = {
          code, key, severity, ...values,
          observedAt: new Date(now).toISOString(),
          observationId: `${mapKey}:${now}`, windowMs: STRUCTURAL_WINDOW_MS
        };
        retainedRuntimeFindings.set(mapKey, evidence);
        evidenceGeneration += 1;
      }
      evidence.active = true;
      evidence.lastActivityAt = lastActivityAt;
    }

    for (const [key, events] of structuralEvents) {
      while (events.length && now - events[0].at > STRUCTURAL_WINDOW_MS) events.shift();
      if (!events.length) { structuralEvents.delete(key); continue; }
      const added = events.filter((event) => event.operation === "added").length;
      const removed = events.length - added;
      const cycles = Math.min(added, removed);
      const lastActivityAt = events[events.length - 1].at;
      if (cycles >= STRUCTURAL_CAVEAT_CYCLES) {
        observe("runtime-structural-churn", key, "good", {added, removed, cycles}, lastActivityAt);
      }
      if (cycles >= STRUCTURAL_MIN_CYCLES) {
        observe("runtime-structural-churn", key, "warning", {added, removed, cycles}, lastActivityAt);
      }
    }
    for (const [key, events] of redundantAttributeEvents) {
      while (events.length && now - events[0].at > STRUCTURAL_WINDOW_MS) events.shift();
      if (!events.length) { redundantAttributeEvents.delete(key); continue; }
      const lastActivityAt = events[events.length - 1].at;
      if (events.length >= REDUNDANT_ATTRIBUTE_CAVEAT_WRITES) {
        observe("runtime-redundant-attribute-writes", key, "good", {writes: events.length}, lastActivityAt);
      }
      if (events.length >= REDUNDANT_ATTRIBUTE_MIN_WRITES) {
        observe("runtime-redundant-attribute-writes", key, "warning", {writes: events.length}, lastActivityAt);
      }
    }
    return [...retainedRuntimeFindings.values()].filter((evidence) => evidence.active);
  }

  function runtimeInstabilityFindings() {
    return rememberRuntimeFindings().map((evidence) => ({
      severity: evidence.severity,
      issueId: `${evidence.code}:${evidence.key}`,
      observationId: evidence.observationId,
      observedAt: evidence.observedAt,
      code: evidence.code,
      finding: evidence.code === "runtime-structural-churn"
        ? `Repeated replacement of ${evidence.key}: ${evidence.added} additions and ${evidence.removed} removals (${evidence.cycles} cycles) in ${evidence.windowMs / 1000}s, observed ${evidence.observedAt}.`
        : `Redundant attribute writes on ${evidence.key}: ${evidence.writes} unchanged-value mutations in ${evidence.windowMs / 1000}s, observed ${evidence.observedAt}.`,
      recommendedNextProbe: evidence.code === "runtime-structural-churn"
        ? "Inspect repeated mount/refresh scheduling for the affected component."
        : "Inspect repeated writes and mutation observers for the affected attribute."
    }));
  }

  // Mutations are evidence collection, not a reason to rerun all app diagnoses.
  // Publish only when new caveat/warning evidence is established; regular widget
  // refreshes cover non-DOM changes and resolve inactive observations.
  function scheduleStructuralFindingRefresh(doc) {
    if (structuralRefreshScheduled) return;
    structuralRefreshScheduled = true;
    window.setTimeout(() => {
      structuralRefreshScheduled = false;
      for (const appId of Object.keys(APP_WIDGETS)) {
        if (!isAppVisible(doc, appId)) continue;
        const widget = doc.querySelector(appConfig(appId).placeholder);
        if (widget) update(widget, {appId});
      }
    }, 0);
  }

  function startStructuralMonitor(doc) {
    if (structuralObserver || typeof MutationObserver === "undefined" || !doc?.documentElement) return;
    structuralObserver = new MutationObserver((records) => {
      const now = Date.now();
      const priorEvidenceGeneration = evidenceGeneration;
      const activityCardMutations = [];
      for (const record of records) {
        if (record.type === "attributes") {
          const node = record.target;
          if (node.closest?.(".mcel-diagnostics-counter")) continue;
          // Mode changes can legitimately trigger work; only repeated writes of
          // the already-current value count. Keep both modes generic to any app.
          const attr = record.attributeName;
          if (attr && /(?:^|-)mode$/.test(attr) && record.oldValue === node.getAttribute(attr)) {
            recordTemporalEvent(redundantAttributeEvents,
              `${attributeOwner(node)}:${attr}`, "unchanged", now);
          }
          continue;
        }
        if (record.type !== "childList") continue;
        for (const node of record.addedNodes) {
          const id = activityEventIdentity(node, record.target);
          if (id !== null) {
            activityCardMutations.push({node, id, operation: "added"});
            continue;
          }
          const key = structuralIdentity(node);
          if (key) recordTemporalEvent(structuralEvents, key, "added", now);
        }
        for (const node of record.removedNodes) {
          const id = activityEventIdentity(node, record.target);
          if (id !== null) {
            activityCardMutations.push({node, id, operation: "removed"});
            continue;
          }
          const key = structuralIdentity(node);
          if (key) recordTemporalEvent(structuralEvents, key, "removed", now);
        }
      }
      recordActivityCardReplacements(activityCardMutations, now);
      rememberRuntimeFindings(now);
      if (evidenceGeneration > priorEvidenceGeneration) {
        scheduleStructuralFindingRefresh(doc);
      }
    });
    structuralObserver.observe(doc.documentElement, {
      subtree: true, childList: true, attributes: true, attributeOldValue: true
    });
  }

  function getDocument() {
    try {
      if (typeof document !== "undefined" && document?.querySelector) return document;
    } catch {}
    return null;
  }

  function clampCount(value) {
    const number = Number.isFinite(Number(value)) ? Math.max(0, Math.floor(Number(value))) : 0;
    return Math.min(99, number);
  }

  function formatCount(value) {
    return String(clampCount(value)).padStart(2, "0");
  }

  function isVisibleElement(el) {
    if (!el || typeof el.getBoundingClientRect !== "function") return false;
    try {
      const rect = el.getBoundingClientRect();
      const style = typeof getComputedStyle === "function" ? getComputedStyle(el) : {};
      return rect.width > 0 &&
        rect.height > 0 &&
        style.display !== "none" &&
        style.visibility !== "hidden" &&
        Number(style.opacity || 1) !== 0 &&
        !el.hidden;
    } catch {
      return false;
    }
  }

  function appConfig(appId) {
    return semanticWidgets.get(appId) || APP_WIDGETS[appId] || APP_WIDGETS[DEFAULT_APP_ID];
  }

  function appRoot(doc, appId) {
    const config = appConfig(appId);
    return doc?.querySelector(config.root) || null;
  }

  function conformanceApi() {
    const global = typeof window !== "undefined" ? window : globalThis;
    return global.McelAppSurfaceConformance || global.MCEL?.appSurfaceConformance || null;
  }

  function attachConformanceFallback(report) {
    const api = conformanceApi();
    if (!report || !api || typeof api.evaluateAppSurfaceConformance !== "function") return report;
    try {
      const summary = api.evaluateAppSurfaceConformance({
        appId: report.appId,
        report
      });
      report.appSurfaceConformance = summary;
      report.summary = {
        ...(report.summary || {}),
        appSurfaceConformance: summary
      };
      report.measurements = {
        ...(report.measurements || {}),
        appSurfaceConformance: {
          status: summary?.status || "unavailable",
          valid: !!summary?.valid,
          failedLayerIds: Array.isArray(summary?.failedLayerIds) ? summary.failedLayerIds : [],
          unavailableLayerIds: Array.isArray(summary?.unavailableLayerIds) ? summary.unavailableLayerIds : []
        }
      };
    } catch {}
    return report;
  }

  function isAppVisible(doc, appId) {
    const root = appRoot(doc, appId);
    return isVisibleElement(root);
  }

  function isVisibleBox(box) {
    return Boolean(box?.exists && box.visible);
  }

  function isUsefulBox(box) {
    return Boolean(box?.exists && box.visible && Number(box.width) > 0 && Number(box.height) > 0);
  }

  function timestampMs(value) {
    const ms = Date.parse(String(value || ""));
    return Number.isFinite(ms) ? ms : null;
  }

  function isStartupWindow(history, now = new Date().toISOString()) {
    if (!history?.pageStartedAt) return false;
    const started = timestampMs(history.pageStartedAt);
    const current = timestampMs(now);
    if (started === null || current === null) return false;
    return current >= started && current - started <= STARTUP_ERROR_WARNING_MS;
  }

  function normalizeIssueSeverity(severity) {
    const value = String(severity || "").toLowerCase();
    if (value === "critical" || value === "error") return "error";
    if (value === "warning") return "warning";
    if (value === "good" || value === "caveat") return "good";
    return "";
  }

  function issueCounts(report, options = {}) {
    const findings = Array.isArray(report?.findings) ? report.findings : [];
    return findings.reduce(
      (counts, finding) => {
        const severity = normalizeIssueSeverity(finding?.severity);
        if (severity === "error") counts.errors += 1;
        else if (severity === "warning") counts.warnings += 1;
        return counts;
      },
      {errors: 0, warnings: 0}
    );
  }

  function uniqueRegionEntries(requiredRegions) {
    if (!requiredRegions || typeof requiredRegions !== "object") return [];
    return Object.entries(requiredRegions)
      .filter(([key]) => !String(key).startsWith("#") && !String(key).startsWith("."))
      .map(([, value]) => value)
      .filter(Boolean);
  }

  function uniqueForbiddenEntries(forbiddenRegions) {
    if (!Array.isArray(forbiddenRegions)) return [];
    const seen = new Set();
    return forbiddenRegions.filter((entry) => {
      const key = `${entry?.id || entry?.selector || "unknown"}:${entry?.matchIndex ?? "single"}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }

  function contractModeAliases(report) {
    const aliases = report?.contract?.modeAliases || report?.contract?.mode_aliases || [];
    return Array.isArray(aliases) ? aliases.map((mode) => String(mode || "").trim()).filter(Boolean) : [];
  }

  function reportModeMatchesContract(report) {
    const actual = String(report?.mode || "").trim();
    const expected = String(report?.contract?.mode || "").trim();
    return Boolean(actual && expected && (actual === expected || contractModeAliases(report).includes(actual)));
  }

  function reportPrimarySurfaceMinimums(report, primarySurface) {
    const contractSurface = report?.contract?.primarySurface || {};
    return {
      minWidth: Number(
        primarySurface?.minWidth ||
        contractSurface.effectiveMinWidth ||
        contractSurface.minWidth ||
        1
      ),
      minHeight: Number(
        primarySurface?.minHeight ||
        contractSurface.effectiveMinHeight ||
        contractSurface.minHeight ||
        1
      )
    };
  }

  function derivedOkCount(report) {
    if (!report || typeof report !== "object") return 0;

    if(report.mountSelfTestsOnly)return report.diagnosticEvidence?.mountSelfTests?.checks.filter(c=>c.status==="pass").length||0;
    let ok = 0;
    const measurements = report.measurements || {};
    const summary = report.summary || {};
    const primarySurface = summary.primarySurface || {};
    const minimums = reportPrimarySurfaceMinimums(report, primarySurface);
    const minWidth = minimums.minWidth;
    const minHeight = minimums.minHeight;

    if (report.verdict === "pass") ok += 1;
    if (reportModeMatchesContract(report)) ok += 1;

    for (const region of uniqueRegionEntries(measurements.requiredRegions)) {
      if (region?.exists && region.visible) ok += 1;
    }

    const host = measurements.surfaces?.primaryHost || measurements.surfaces?.monacoHost || primarySurface.host;
    const editor = measurements.surfaces?.primaryEditor || measurements.surfaces?.monacoEditor || primarySurface.editor || host;

    if (host?.exists) ok += 1;
    if (isVisibleBox(host)) ok += 1;
    if (isUsefulBox(host) && Number(host.width) >= minWidth && Number(host.height) >= minHeight) ok += 1;

    if (editor?.exists) ok += 1;
    if (isVisibleBox(editor)) ok += 1;
    if (isUsefulBox(editor) && Number(editor.width) >= minWidth && Number(editor.height) >= minHeight) ok += 1;

    if (primarySurface.usable) ok += 1;
    if (primarySurface.exactlyOneAuthoritativeSurface) ok += 1;

    for (const entry of uniqueForbiddenEntries(measurements.forbiddenRegions)) {
      if (!entry?.box?.exists || !entry.box.visible) ok += 1;
    }

    const findings = Array.isArray(report.findings) ? report.findings : [];
    if (!findings.some((finding) => finding?.code === "collapsed-layout-owner")) ok += 1;
    if (!findings.some((finding) => finding?.code === "competing-editor-surface-visible")) ok += 1;

    return ok+(report.diagnosticEvidence?.mountSelfTests?.checks.filter(c=>c.status==="pass").length||0);
  }

  // The E/W counter is a session ledger, not a gauge of only active defects.
  // Each distinct issue contributes once to each observed severity. Repeated
  // episodes remain in history without inflating the compact counter.
  function observedIssueCounts(history) {
    const errors = new Set();
    const warnings = new Set();
    for (const entry of history?.entries || []) {
      const severity = entry.normalizedSeverity || normalizeIssueSeverity(entry.severity);
      const identity = entry.issueId || entry.key || entry.observationId;
      if (!identity) continue;
      if (severity === "error") errors.add(identity);
      if (severity === "warning") warnings.add(identity);
    }
    return {errors: errors.size, warnings: warnings.size};
  }

  function summarizeReport(report, history) {
    const active = issueCounts(report);
    const observed = observedIssueCounts(history);
    return {
      errors: Math.max(active.errors, observed.errors),
      warnings: Math.max(active.warnings, observed.warnings),
      ok: derivedOkCount(report)
    };
  }

  function normalizedVerdict(report, counts) {
    if (!report || typeof report !== "object") return "unknown";
    const safeCounts = counts || {errors: 0, warnings: 0};
    if (Number(safeCounts.errors || 0) > 0 || String(report.verdict || "").toLowerCase() === "fail") return "fail";
    if (String(report.verdict || "").toLowerCase() === "unknown") return "unknown";
    return "pass";
  }

  function compactIssue(finding) {
    const severity = normalizeIssueSeverity(finding?.severity);
    return {
      severity: finding?.severity || "",
      normalizedSeverity: severity,
      originalNormalizedSeverity: severity,
      countedAsStartupWarning: false, // Legacy copied-report field; no clock-based downgrade.
      issueId: issueKey(finding),
      observationId: finding?.observationId || "",
      observedAt: finding?.observedAt || "",
      code: finding?.code || "",
      finding: finding?.finding || "",
      recommendedNextProbe: finding?.recommendedNextProbe || ""
    };
  }

  function shouldRememberIssue(finding) {
    return Boolean(normalizeIssueSeverity(finding?.severity));
  }

  function issueKey(finding) {
    if (finding?.issueId) return String(finding.issueId);
    const code = finding?.code || "";
    if (code === "runtime-structural-churn" || code === "runtime-redundant-attribute-writes") {
      const component = String(finding?.finding || "").match(/^(?:Repeated replacement of |Redundant attribute writes on )(.+?): \d+/)?.[1];
      if (component) return `${code}:${component}`;
    }
    return [code, finding?.finding || "", finding?.recommendedNextProbe || ""].join("\u001f");
  }

  function pageStartTimestamp() {
    const origin = typeof performance !== "undefined" && Number.isFinite(performance.timeOrigin)
      ? performance.timeOrigin : Date.now();
    return new Date(origin).toISOString();
  }

  function createIssueHistory(now = pageStartTimestamp()) {
    return {
      schema: "mcel-diagnostics-counter-history-v3",
      pageStartedAt: now,
      startupErrorWarningMs: STARTUP_ERROR_WARNING_MS,
      lastUpdatedAt: now,
      entries: []
    };
  }

  function findingObservationTime(finding, now) {
    return timestampMs(finding?.observedAt) !== null ? finding.observedAt : now;
  }

  function lifecyclePhase(history, observedAt) {
    const origin = timestampMs(history?.pageStartedAt);
    const event = timestampMs(observedAt);
    return origin !== null && event !== null &&
      event >= origin && event - origin <= STARTUP_ERROR_WARNING_MS ? "startup" : "runtime";
  }

  // Each stage is a separate record. We may update whether a stage is still
  // active; we never rewrite its original severity, observation or evidence.
  function updateIssueHistory(history, report, now = new Date().toISOString()) {
    const findings = Array.isArray(report?.findings) ? report.findings : [];
    const activeStageKeys = new Set();
    for (const finding of findings) {
      if (!shouldRememberIssue(finding)) continue;
      const issueId = issueKey(finding);
      const severity = normalizeIssueSeverity(finding.severity);
      const observedAt = findingObservationTime(finding, now);
      const observationId = String(finding.observationId || "");
      const key = `${issueId}\u001f${severity}`;
      const matching = history.entries.filter((entry) => entry.key === key);
      const active = matching.find((entry) => entry.currentlyActive);
      // An explicit new observation ID opens a new episode even if the prior
      // episode was never absent from an intermediate periodic report.
      let entry = active && (!observationId || active.observationId === observationId)
        ? active : null;
      if (!entry) {
        entry = {
          key, issueId, observationId,
          ...compactIssue(finding),
          stage: severity,
          lifecyclePhase: lifecyclePhase(history, observedAt),
          firstSeen: observedAt, lastSeen: observedAt,
          firstReportTimestamp: report?.timestamp || now,
          lastReportTimestamp: report?.timestamp || now,
          seenCount: 1,
          currentlyActive: true, clearedAt: ""
        };
        history.entries.push(entry);
      } else {
        // A repeated report is not a new observation and must not cause a
        // severity change, new stage or synthetic historical event.
        entry.lastReportTimestamp = report?.timestamp || now;
      }
      activeStageKeys.add(entry);
    }
    for (const entry of history.entries) {
      if (!activeStageKeys.has(entry) && entry.currentlyActive) {
        entry.currentlyActive = false;
        entry.clearedAt = now;
      }
    }
    history.lastUpdatedAt = now;
    return history;
  }

  function issueHistoryCounts(history) {
    return (history?.entries || []).reduce((counts, entry) => {
      const severity = entry.normalizedSeverity;
      if (severity === "error") {
        counts.errorsSeen += 1;
        if (entry.currentlyActive) counts.activeErrors += 1;
        else counts.resolvedErrors += 1;
      } else if (severity === "warning") {
        counts.warningsSeen += 1;
        if (entry.currentlyActive) counts.activeWarnings += 1;
        else counts.resolvedWarnings += 1;
      } else if (severity === "good") {
        counts.greenCaveatsSeen += 1;
        if (entry.currentlyActive) counts.activeGreenCaveats += 1;
        else counts.resolvedGreenCaveats += 1;
      }
      return counts;
    }, {
      errorsSeen: 0, warningsSeen: 0, activeErrors: 0, activeWarnings: 0,
      resolvedErrors: 0, resolvedWarnings: 0,
      greenCaveatsSeen: 0, activeGreenCaveats: 0, resolvedGreenCaveats: 0
    });
  }

  function compactIssueHistory(history) {
    const safeHistory = history || createIssueHistory();
    const issues = (safeHistory.entries || []).map((entry) => ({
      severity: entry.severity || "",
      normalizedSeverity: entry.normalizedSeverity || normalizeIssueSeverity(entry.severity),
      originalNormalizedSeverity: entry.originalNormalizedSeverity || normalizeIssueSeverity(entry.severity),
      countedAsStartupWarning: false,
      stage: entry.stage || entry.normalizedSeverity,
      issueId: entry.issueId || "",
      observationId: entry.observationId || "",
      observedAt: entry.firstSeen || "",
      lifecyclePhase: entry.lifecyclePhase || "",
      code: entry.code || "",
      finding: entry.finding || "",
      recommendedNextProbe: entry.recommendedNextProbe || "",
      firstSeen: entry.firstSeen || "", lastSeen: entry.lastSeen || "",
      firstReportTimestamp: entry.firstReportTimestamp || "",
      lastReportTimestamp: entry.lastReportTimestamp || "",
      seenCount: Number(entry.seenCount || 0),
      currentlyActive: Boolean(entry.currentlyActive),
      clearedAt: entry.clearedAt || ""
    }));
    return {
      schema: safeHistory.schema || "mcel-diagnostics-counter-history-v3",
      pageStartedAt: safeHistory.pageStartedAt || "",
      lastUpdatedAt: safeHistory.lastUpdatedAt || "",
      counts: issueHistoryCounts(safeHistory),
      issues,
      greenCaveats: issues.filter((issue) => issue.normalizedSeverity === "good"),
      warnings: issues.filter((issue) => issue.normalizedSeverity === "warning"),
      errors: issues.filter((issue) => issue.normalizedSeverity === "error")
    };
  }

  function compactBuckets(report, history) {
    const reportBuckets = report?.buckets || {};
    const historyIssues = compactIssueHistory(history).issues;
    return {
      activeRuntimeIssues: reportBuckets.activeRuntimeIssues || [],
      activeOverlayIssues: reportBuckets.activeOverlayIssues || [],
      activeLayoutIssues: reportBuckets.activeLayoutIssues || [],
      activeSurfaceIssues: reportBuckets.activeSurfaceIssues || [],
      activeContractIssues: reportBuckets.activeContractIssues || [],
      resolvedStartupWarnings: historyIssues.filter((issue) =>
        !issue.currentlyActive && issue.lifecyclePhase === "startup" && issue.normalizedSeverity === "warning"
      ),
      resolvedRuntimeIssues: historyIssues.filter((issue) =>
        !issue.currentlyActive && issue.lifecyclePhase !== "startup"
      )
    };
  }

  function compactMeasurements(report) {
    const measurements = report?.measurements || {};
    const result = {};
    for (const key of [
      "visualIntegrityViolations",
      "layoutCollisions",
      "contentFitViolations",
      "nativeSurface",
      "overlays",
      "forbiddenRegions",
      "appSurfaceConformance",
      "runtimeStructuralChurn"
    ]) {
      if (Object.prototype.hasOwnProperty.call(measurements, key)) {
        result[key] = measurements[key];
      }
    }
    return result;
  }

  function compactPayload(report, counts, history) {
    const safeCounts = counts || summarizeReport(report, history);
    // Keep the present-state assessment separate from session-latched E/W.
    const activeCounts = issueCounts(report);
    const currentCounts = {...activeCounts, ok: safeCounts.ok};
    const currentFindings = Array.isArray(report?.findings) ? report.findings : [];
    const currentIssues = currentFindings
      .filter((finding) => ["warning", "error"].includes(normalizeIssueSeverity(finding?.severity)))
      .map(compactIssue);
    const currentGreenCaveats = currentFindings
      .filter((finding) => normalizeIssueSeverity(finding?.severity) === "good")
      .map(compactIssue);
    return {
      schema: "mcel-diagnostics-counter-copy-v4",
      widgetVersion: VERSION,
      appId: report?.appId || DEFAULT_APP_ID,
      contractId: report?.contractId || "",
      route: report?.route || (typeof location !== "undefined" ? location.href : ""),
      timestamp: report?.timestamp || new Date().toISOString(),
      verdict: normalizedVerdict(report, currentCounts),
      rawVerdict: report?.verdict || "unknown",
      counts: safeCounts,
      current: {
        counts: currentCounts,
        issues: currentIssues,
        greenCaveats: currentGreenCaveats
      },
      history: compactIssueHistory(history),
      buckets: compactBuckets(report, history),
      primarySurface: report?.summary?.primarySurface || null,
      appSurfaceConformance: report?.summary?.appSurfaceConformance || report?.appSurfaceConformance || null,
      measurements: compactMeasurements(report),
      diagnosticEvidence: report?.diagnosticEvidence || null,
      issues: currentIssues
    };
  }

  function render(el, counts) {
    const errors = formatCount(counts.errors);
    const warnings = formatCount(counts.warnings);
    const ok = formatCount(counts.ok);
    el.dataset.errors = errors;
    el.dataset.warnings = warnings;
    el.dataset.ok = ok;
    el.dataset.state = counts.errors > 0 ? "error" : counts.warnings > 0 ? "warning" : "ok";
    // E/W/G declares meaning only. Theme/Color Law owns the actual hues.
    el.setAttribute("data-mcel-color-role", counts.errors > 0 ? "diagnostic.error" :
      counts.warnings > 0 ? "diagnostic.warning" : "diagnostic.success");
    el.setAttribute(
      "aria-label",
      `MCEL diagnostics this session: ${counts.errors} observed error issues, ${counts.warnings} observed warning issues, ${counts.ok} currently passing checks. Click to copy current and historical issues.`
    );
    el.innerHTML = [
      '<span class="mcel-diagnostics-counter__bracket">[</span>',
      `<span class="mcel-diagnostics-counter__error" data-mcel-color-role="diagnostic.error">${errors}</span>`,
      '<span class="mcel-diagnostics-counter__slash">/</span>',
      `<span class="mcel-diagnostics-counter__warning" data-mcel-color-role="diagnostic.warning">${warnings}</span>`,
      '<span class="mcel-diagnostics-counter__slash">/</span>',
      `<span class="mcel-diagnostics-counter__ok" data-mcel-color-role="diagnostic.success">${ok}</span>`,
      '<span class="mcel-diagnostics-counter__bracket">]</span>'
    ].join("");
  }

  function findMountTarget(doc, appId) {
    const config = appConfig(appId);
    for (const selector of config.anchors || []) {
      const target = doc.querySelector(selector);
      if (target) return target;
    }
    return appRoot(doc, appId);
  }

  function ensureWidget(doc, appId = DEFAULT_APP_ID) {
    const config = appConfig(appId);
    let el = doc.querySelector(config.placeholder);
    if (el) return el;

    const root = appRoot(doc, appId);
    if (!root) return null;

    el = doc.createElement("button");
    el.type = "button";
    el.id = config.id;
    el.className = "mcel-diagnostics-counter";
    el.setAttribute("data-mcel-diagnostics-counter", appId);
    el.setAttribute("aria-label", "MCEL diagnostics counter");
    render(el, {errors: 0, warnings: 0, ok: 0});

    const target = findMountTarget(doc, appId);
    if (target) target.appendChild(el);
    return el;
  }

  function mountTestFindings(snapshot) {
    return (snapshot?.checks||[]).filter(c=>c.status==="fail").map(c=>({
      severity:"error",code:"mcel-selftest-"+c.test,issueId:"mcel-selftest-"+c.test,
      observationId:c.timestamp,observedAt:c.timestamp,
      finding:c.appId+" "+c.phase+": "+c.failed.map(f=>f.law+" "+f.status+" ("+f.reason+")").join("; ")+
        (c.diagnostics.length?"; "+c.diagnostics.join("; "):""),recommendedNextProbe:"MCEL presentation Law bindings"}));
  }
  function diagnose(appId, fullNative=false) {
    const global = typeof window !== "undefined" ? window : globalThis;
    if(fullNative){
      const roots=[...getDocument().querySelectorAll("[data-mcel-semantic-operational]")]
        .filter(el=>el.getAttribute("data-mcel-semantic-operational")===appId);
      if(roots.length){
        const report=global.MCELDiagnosticEvidence?.nativeReport?.(appId,roots[0]);
        if(!report)throw Error("native-diagnostic-report-unavailable");
        return report;
      }
    }
    if (semanticWidgets.has(appId)) {
      const evidence = global.MCELDiagnosticEvidence?.snapshot?.(appId);
      const findings = (evidence?.findings || []).map(item => ({
        ...item, finding: item.code + ": " + (item.evidence?.note || item.identity?.role || item.identity?.region || "rendered composition"),
        recommendedNextProbe: "layout-provenance"}));
      const root=appRoot(getDocument(),appId);
      const selfTests=global.McelMountSelfTests?.snapshot(root);
      findings.push(...mountTestFindings(selfTests));
      if (!evidence) findings.push({severity:"warning",code:"diagnostic-collector-unavailable",
        finding:"MCEL semantic evidence collector not registered",recommendedNextProbe:"diagnostics-integration"});
      const warning = findings.filter(x=>x.severity==='warning').length;
      const critical = findings.filter(x=>x.severity==='error'||x.severity==='critical').length;
      return {schema:"mcel-self-diagnosis-report-v2",appId,contractId:evidence?.contractId||appId,
        timestamp:evidence?.timestamp||new Date().toISOString(),route:evidence?.route||"",
        verdict:critical?'fail':warning?'warning':'pass',summary:{critical,warning,info:0},findings,
        diagnosticEvidence:{...(evidence||{status:"unavailable"}),...(selfTests?{mountSelfTests:selfTests}:{})},
        measurements:{diagnosticEvidence:{coverage:evidence?.coverage||{status:"unavailable"},
          layouts:evidence?.layoutDecisions?.length||0,findings:findings.length}}};
    }
    const api = global.MCEL;
    if (api && typeof api.diagnose === "function") return api.diagnose(appId, {silent: true});
    if (global.McelSelfDiagnosis && typeof global.McelSelfDiagnosis.diagnose === "function") return global.McelSelfDiagnosis.diagnose(appId, {silent: true});
    if (global.MCELDiagnosis && typeof global.MCELDiagnosis.diagnose === "function") return global.MCELDiagnosis.diagnose(appId, {silent: true});
    return {
      schema: "mcel-self-diagnosis-report-v2",
      version: VERSION,
      appId,
      contractId: "",
      route: typeof location !== "undefined" ? location.href : "",
      timestamp: new Date().toISOString(),
      verdict: "fail",
      summary: {critical: 1, warning: 0, info: 0},
      findings: [
        {
          severity: "critical",
          code: "diagnosis-api-missing",
          finding: "MCEL diagnosis API is not available.",
          recommendedNextProbe: "mcel.selfDiagnosis"
        }
      ],
      measurements: {}
    };
  }

  async function copyText(text, doc) {
    const nav = typeof navigator !== "undefined" ? navigator : null;
    if (nav?.clipboard?.writeText) {
      await nav.clipboard.writeText(text);
      return true;
    }

    if (!doc?.body) return false;
    const area = doc.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "readonly");
    area.style.position = "fixed";
    area.style.left = "-9999px";
    area.style.top = "0";
    doc.body.appendChild(area);
    area.select();

    let copied = false;
    try {
      copied = Boolean(doc.execCommand && doc.execCommand("copy"));
    } catch {
      copied = false;
    } finally {
      area.remove();
    }
    return copied;
  }

  function flashCopied(el, ok) {
    el.dataset.copyState = ok ? "copied" : "copy-failed";
    window.clearTimeout(el.__mcelDiagnosticsCopyTimer);
    el.__mcelDiagnosticsCopyTimer = window.setTimeout(() => {
      delete el.dataset.copyState;
    }, 1200);
  }

  function diagnosticEventSignature(payload) {
    const issues = Array.isArray(payload?.issues) ? payload.issues : [];
    const issueSignature = issues
      .map((issue) => [
        issue?.normalizedSeverity || issue?.severity || "",
        issue?.code || "",
        issue?.finding || "",
        issue?.recommendedNextProbe || ""
      ].join(":"))
      .sort()
      .join("|");
    const counts = payload?.counts || {};
    const stageSignature = (payload?.history?.issues || [])
      .map((issue) => `${issue.issueId}:${issue.stage}:${issue.observationId || issue.firstSeen}:${issue.currentlyActive}`)
      .sort().join("|");
    return [
      stageSignature,
      payload?.appId || "",
      payload?.contractId || "",
      payload?.verdict || "",
      counts.errors || 0,
      counts.warnings || 0,
      issueSignature
    ].join("\u001f");
  }

  function shouldEmitDiagnosticEvent(widget, payload, nowMs = Date.now()) {
    if (!widget || !payload) return false;
    const signature = diagnosticEventSignature(payload);
    const lastSignature = widget.__mcelDiagnosticsLastEventSignature || "";
    const lastEventAt = Number(widget.__mcelDiagnosticsLastEventAt || 0);
    if (signature !== lastSignature) return true;
    // An unchanged retained issue must not emit a fresh diagnostic event merely
    // because the report or a heartbeat timer ran again.
    return false;
  }

  function emitDiagnosticEvent(payload) {
    if (!payload || typeof payload !== "object") return false;
    const body = JSON.stringify({event: payload});
    const nav = typeof navigator !== "undefined" ? navigator : null;

    if (nav?.sendBeacon && typeof Blob !== "undefined") {
      try {
        const blob = new Blob([body], {type: "application/json"});
        if (nav.sendBeacon(DIAGNOSTIC_EVENT_ENDPOINT, blob)) return true;
      } catch {}
    }

    if (typeof fetch === "function") {
      try {
        fetch(DIAGNOSTIC_EVENT_ENDPOINT, {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body,
          credentials: "same-origin",
          keepalive: true
        }).catch(() => {});
        return true;
      } catch {}
    }

    return false;
  }

  function maybeEmitDiagnosticEvent(widget, report, counts, history) {
    const payload = compactPayload(report, counts, history);
    const nowMs = Date.now();
    if (!shouldEmitDiagnosticEvent(widget, payload, nowMs)) return payload;

    widget.__mcelDiagnosticsLastEventSignature = diagnosticEventSignature(payload);
    widget.__mcelDiagnosticsLastEventAt = nowMs;
    widget.__mcelDiagnosticsLastEventPayload = payload;
    emitDiagnosticEvent(payload);
    return payload;
  }

  function inactiveStatus(widget) {
    const counts = summarizeReport(null, widget.__mcelDiagnosticsIssueHistory);
    render(widget, counts);
    widget.__mcelDiagnosticsCounts = counts;
    widget.__mcelDiagnosticsInactive = true;
    return {report: null, counts, history: widget.__mcelDiagnosticsIssueHistory || createIssueHistory()};
  }

  function update(widget, options = {}) {
    const appId = options.appId || widget?.getAttribute?.("data-mcel-diagnostics-counter") || DEFAULT_APP_ID;
    const doc = getDocument();
    if (options.skipHidden !== false && doc && !isAppVisible(doc, appId)) {
      return inactiveStatus(widget);
    }

    let report;
    try {
      report = diagnose(appId, options.fullNative === true);
    } catch (error) {
      report = {
        schema: "mcel-self-diagnosis-report-v2",
        version: VERSION,
        appId,
        contractId: "",
        route: typeof location !== "undefined" ? location.href : "",
        timestamp: new Date().toISOString(),
        verdict: "fail",
        summary: {critical: 1, warning: 0, info: 0},
        findings: [
          {
            severity: "critical",
            code: "diagnosis-threw",
            finding: error?.message || String(error),
            recommendedNextProbe: "console"
          }
        ],
        measurements: {}
      };
      report = attachConformanceFallback(report);
    }

    if(!semanticWidgets.has(appId)||report.nativeSurfaceEvidence){
      const nativeRoot=report.nativeSurfaceEvidence?[...doc.querySelectorAll("[data-mcel-semantic-operational]")].find(el=>el.getAttribute("data-mcel-semantic-operational")===appId):null;
      const snapshot=globalThis.McelMountSelfTests?.snapshot(nativeRoot||appRoot(doc,appId));
      if(snapshot){const findings=mountTestFindings(snapshot);
        report={...report,findings:[...(report.findings||[]),...findings],
          diagnosticEvidence:{...report.diagnosticEvidence,mountSelfTests:snapshot},
          verdict:findings.length?"fail":report.verdict};}
    }
    // E/W/G includes all confirmed runtime offenders, not only the largest.
    const instability = runtimeInstabilityFindings().filter((finding) =>
      normalizeIssueSeverity(finding.severity) !== "good" || report.verdict === "pass");
    if (instability.length) {
      report.findings = [...(Array.isArray(report.findings) ? report.findings : []), ...instability];
      report.measurements = {...(report.measurements || {}), runtimeInstability: {
        windowMs: STRUCTURAL_WINDOW_MS,
        thresholdCycles: STRUCTURAL_MIN_CYCLES,
        thresholdRedundantWrites: REDUNDANT_ATTRIBUTE_MIN_WRITES,
        evidence: rememberRuntimeFindings().map((item) => ({...item}))
      }};
    }

    const history = widget.__mcelDiagnosticsIssueHistory || createIssueHistory();
    updateIssueHistory(history, report, report?.timestamp || new Date().toISOString());
    const counts = summarizeReport(report, history);
    render(widget, counts);
    widget.__mcelDiagnosticsReport = report;
    widget.__mcelDiagnosticsLastUpdatedAt = Date.now();
    widget.__mcelDiagnosticsCounts = counts;
    widget.__mcelDiagnosticsIssueHistory = history;
    widget.__mcelDiagnosticsInactive = false;
    // The modern semantic diagnostic channel is clipboard-only: do not
    // automatically transmit geometry or plugin evidence to an endpoint.
    if (!semanticWidgets.has(appId) && !report.nativeSurfaceEvidence && !lightWidgets.has(appId)) maybeEmitDiagnosticEvent(widget, report, counts, history);
    return {report, counts, history};
  }

  function bindWidgetClick(widget, appId, doc) {
    if (widget.__mcelDiagnosticsClickBound) return;
    widget.addEventListener("click", async () => {
      const current = update(widget, {appId, skipHidden: false, fullNative:true});
      const payload = compactPayload(current.report, current.counts, current.history || widget.__mcelDiagnosticsIssueHistory);
      const text = JSON.stringify(payload, null, 2);
      let copied = false;
      try {
        copied = await copyText(text, doc);
      } catch {
        copied = false;
      }
      if (!copied) {
        try {
          console.log(text);
        } catch {}
      }
      flashCopied(widget, copied);
    });
    widget.__mcelDiagnosticsClickBound = true;
  }

  function mount(appId = DEFAULT_APP_ID, options = {}) {
    const doc = getDocument();
    if (!doc) return null;

    const widget = ensureWidget(doc, appId);
    if (!widget) return null;

    const intervalMs = Number(options.intervalMs || REFRESH_INTERVAL_MS);
    if (widget.__mcelDiagnosticsInterval) {
      window.clearInterval(widget.__mcelDiagnosticsInterval);
    }

    update(widget, {appId});

    widget.__mcelDiagnosticsInterval = window.setInterval(() => {
      // The event-triggered structural refresh can happen just before this tick.
      // Skip that duplicate while retaining the periodic non-DOM safety check.
      if (Date.now() - (widget.__mcelDiagnosticsLastUpdatedAt || 0) < 1000) return;
      update(widget, {appId});
    }, intervalMs);

    bindWidgetClick(widget, appId, doc);
    return widget;
  }

  function mountSemantic(appId, root, ir, childIr) {
    if(typeof appId!=="string" || !root?.querySelector || !appId.trim()) return null;
    const title = root.querySelector('[data-mcel-application-title]') || root.querySelector('h1');
    if(!title) return null;
    // The widget is a title peer, never a child of the semantic heading.
    const id='mcel-semantic-ewg-'+appId.replace(/[^a-z0-9_-]/gi,'-');
    const config={root:'[data-mcel-diagnostics-app="'+appId.replace(/[^a-z0-9_-]/gi,'-')+'"]',
      placeholder:'#'+id,id,anchors:[]};
    root.setAttribute('data-mcel-diagnostics-app',appId);
    semanticWidgets.set(appId,config);
    const evidence=globalThis.MCELDiagnosticEvidence;
    if(evidence?.register) evidence.register(appId,root,ir,childIr);
    let element=root.querySelector(config.placeholder);
    if(!element) {
      element=root.ownerDocument.createElement('button');element.type='button';
      element.id=id;element.className='mcel-diagnostics-counter';
      element.setAttribute('data-mcel-diagnostics-counter',appId);
      title.insertAdjacentElement('afterend',element);
    }
    element.setAttribute('data-mcel-diagnostic-title-control','');
    return mount(appId);
  }

  function publishMountSelfTests(root, snapshot) {
    if(!root?.isConnected||!snapshot)return;
    const entry=mountTestWidgets.get(root);
    if(!entry)return; // post-mount registration will replay retained findings
    const findings=mountTestFindings(snapshot);
    if(entry.existing){
      // Existing EWG owns its normal collection cadence. Merge the one small
      // self-test result into its current report without running its audits.
      const prior=entry.widget.__mcelDiagnosticsReport;
      if(!prior)return;
      const combined=[...(prior.findings||[]).filter(f=>!String(f.code).startsWith('mcel-selftest-')),...findings];
      const priorFailed=prior.diagnosticEvidence?.mountSelfTests?.checks.some(c=>c.status==="fail");
      const baseVerdict=priorFailed?(entry.baseVerdict??"pass"):prior.verdict;
      // Never replace an independently unknown/failed report with a green self-test.
      const report={...prior,findings:combined,diagnosticEvidence:{...prior.diagnosticEvidence,mountSelfTests:snapshot},
        verdict:combined.some(f=>normalizeIssueSeverity(f.severity)==='error')?'fail':combined.some(f=>normalizeIssueSeverity(f.severity)==='warning')?'warning':baseVerdict};
      entry.baseVerdict=baseVerdict;
      const history=entry.widget.__mcelDiagnosticsIssueHistory||createIssueHistory();
      updateIssueHistory(history,report,snapshot.checks[0]?.timestamp);
      const counts=summarizeReport(report,history);
      render(entry.widget,counts);entry.widget.__mcelDiagnosticsReport=report;
      entry.widget.__mcelDiagnosticsCounts=counts;entry.widget.__mcelDiagnosticsIssueHistory=history;
      return;
    }
    const report={schema:'mcel-self-diagnosis-report-v2',appId:snapshot.appId,contractId:snapshot.appId,
      timestamp:snapshot.checks[0]?.timestamp,verdict:findings.length?'fail':'pass',findings,
      mountSelfTestsOnly:true,diagnosticEvidence:{mountSelfTests:snapshot},measurements:{}};
    // Replay changes (including failures before registration) only once.
    for(const event of snapshot.history){
      if(entry.seen.has(event.timestamp+'|'+event.status+'|'+event.test))continue;
      entry.seen.add(event.timestamp+'|'+event.status+'|'+event.test);
      if(entry.seen.size>48)entry.seen.delete(entry.seen.values().next().value);
      updateIssueHistory(entry.history,{findings:mountTestFindings({checks:[event]}),timestamp:event.timestamp},event.timestamp);
    }
    updateIssueHistory(entry.history,report,report.timestamp);
    entry.report=report;entry.counts=summarizeReport(report,entry.history);
    render(entry.widget,entry.counts);
    entry.widget.__mcelDiagnosticsReport=report;entry.widget.__mcelDiagnosticsCounts=entry.counts;
    entry.widget.__mcelDiagnosticsIssueHistory=entry.history;
  }
  function mountSelfTests(appId,root){
    if(!root?.isConnected)return null;
    if(mountTestWidgets.has(root))return mountTestWidgets.get(root).widget;
    const snapshot=globalThis.McelMountSelfTests?.snapshot(root);
    if(!snapshot)return null;
    const existing=root.querySelector('[data-mcel-diagnostics-counter]');
    if(existing){mountTestWidgets.set(root,{widget:existing,existing:true});publishMountSelfTests(root,snapshot);return existing;}
    const title=root.querySelector('[data-mcel-application-title]')||root.querySelector('h1');
    if(!title)return null;
    const widget=root.ownerDocument.createElement('button');widget.type='button';
    widget.id='mcel-mount-selftest-ewg-'+appId;widget.className='mcel-diagnostics-counter';
    widget.setAttribute('data-mcel-diagnostics-counter',appId);
    widget.setAttribute('data-mcel-diagnostic-title-control','');
    title.insertAdjacentElement('afterend',widget);
    const entry={widget,history:createIssueHistory(),seen:new Set()};mountTestWidgets.set(root,entry);lightWidgets.set(appId,entry);
    widget.addEventListener('click',async()=>{
      const text=JSON.stringify(compactPayload(entry.report,entry.counts,entry.history),null,2);
      let copied=false;try{copied=await copyText(text,root.ownerDocument);}catch(_){}
      if(!copied)console.log(text);flashCopied(widget,copied);
    });
    publishMountSelfTests(root,snapshot);return widget;
  }

  function releaseMountSelfTests(root){
    const entry=mountTestWidgets.get(root);if(!entry)return;
    mountTestWidgets.delete(root);
    if(!entry.existing){
      lightWidgets.delete(entry.widget.getAttribute('data-mcel-diagnostics-counter'));
      entry.widget.remove();
    }
  }
  function mountAll(options = {}) {
    return Object.keys(APP_WIDGETS)
      .map((appId) => mount(appId, options))
      .filter(Boolean);
  }

  function getStatus(appId = DEFAULT_APP_ID) {
    const light=lightWidgets.get(appId);
    if(light?.widget.isConnected)return {counts:light.counts,report:light.report,history:light.history};
    if(light)lightWidgets.delete(appId);
    const doc = getDocument();
    const config = appConfig(appId);
    const widget = doc?.querySelector(config.placeholder) || null;
    if (!widget) return null;
    if (!widget.__mcelDiagnosticsReport && isAppVisible(doc, appId)) update(widget, {appId});
    return {
      counts: widget.__mcelDiagnosticsCounts || {errors: 0, warnings: 0, ok: 0},
      report: widget.__mcelDiagnosticsReport || null,
      history: widget.__mcelDiagnosticsIssueHistory || createIssueHistory()
    };
  }

  const api = Object.freeze({
    VERSION,
    REFRESH_INTERVAL_MS,
    APP_WIDGETS,
    mount,
    mountAll,
    mountSemantic,
    mountSelfTests,publishMountSelfTests,releaseMountSelfTests,
    refresh(appId = DEFAULT_APP_ID) {
      const light=lightWidgets.get(appId);
      if(light?.widget.isConnected){
        const root=light.widget.closest("[data-mcel-semantic-operational]");
        if(!root)return {counts:light.counts,report:light.report,history:light.history};
        const current=update(light.widget,{appId,skipHidden:false,fullNative:true});
        light.report=current.report;light.counts=current.counts;light.history=current.history;
        return current;
      }
      const doc = getDocument();
      const widget = ensureWidget(doc, appId);
      return widget ? update(widget, {appId, skipHidden: false,fullNative:true}) : null;
    },
    refreshAll() {
      return Object.keys(APP_WIDGETS).map((appId) => this.refresh(appId)).filter(Boolean);
    },
    getStatus,
    _private: Object.freeze({
      summarizeReport,
      observedIssueCounts,
      derivedOkCount,
      compactPayload,
      compactMeasurements,
      compactBuckets,
      diagnosticEventSignature,
      shouldEmitDiagnosticEvent,
      emitDiagnosticEvent,
      maybeEmitDiagnosticEvent,
      formatCount,
      createIssueHistory,
      updateIssueHistory,
      compactIssueHistory,
      issueHistoryCounts,
      isStartupWindow,
      normalizeIssueSeverity,
      recordTemporalEvent,
      rememberRuntimeFindings,
      runtimeInstabilityFindings,
      normalizedVerdict,
      STARTUP_ERROR_WARNING_MS,
      DIAGNOSTIC_EVENT_ENDPOINT,
      DIAGNOSTIC_EVENT_HEARTBEAT_MS,
      APP_WIDGETS
    })
  });

  const global = typeof window !== "undefined" ? window : globalThis;
  try {
    global.MCELDiagnosticsCounterWidget = api;
  } catch {}

  function boot() {
    startStructuralMonitor(getDocument());
    mountAll();
  }

  const doc = getDocument();
  if (mountTestsOnly) return; // no general-purpose collector/observer/interval
  if (doc?.readyState === "loading") {
    doc.addEventListener("DOMContentLoaded", boot, {once: true});
  } else {
    boot();
  }
})();
