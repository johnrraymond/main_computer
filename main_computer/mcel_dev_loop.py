#!/usr/bin/env python3
"""Backend MCEL dev-loop claim ledger.

This runner is the first backend-only step toward cutting the user out of the
MCEL dev-test cycle.  It checks the environment, the authored package, and
diagnostic-plugin visibility, then runs one deterministic Calculator
mode-switch scenario in headless Chromium when Playwright is available.

The output is a claim ledger, not a certification.  Missing Playwright or
Chromium is reported as SMOKE, named claim failures are FAIL, and a passing
scenario still does not by itself prove ``semantic-runtime-proven`` status.
Progress logs go to stderr with ``where=`` paths; ``--json`` keeps stdout as
pure JSON.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

try:
    from .mcel_application_packages import build_application_package_catalog, repository_root
    from .mcel_node_runtime import resolve_node_executable
except ImportError:  # pragma: no cover - direct script execution fallback
    _ROOT = Path(__file__).resolve().parents[1]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from main_computer.mcel_application_packages import build_application_package_catalog, repository_root
    from main_computer.mcel_node_runtime import resolve_node_executable


RUNNER_VERSION = "mcel-dev-loop-v4"
REPORT_SCHEMA = "mcel.dev-loop-report.v1"
SUPPORTED_SCENARIOS = {
    ("calculator", "mode-switch"),
    ("code-editor", "list-files"),
    ("file-explorer", "load-roots"),
    ("task-manager", "refresh"),
    ("code-editor", "open-source"),
    ("file-explorer", "preview-entry"),
    ("task-manager", "query-refresh"),
    ("pantry", "list-items"),
    ("byzantine-scheduler", "list-chats"),
    ("byzantine-scheduler", "list-obligations"),
    ("byzantine-scheduler", "list-findings"),
    ("byzantine-scheduler", "list-remedies"),
}
SEMANTIC_SCENARIOS = {
    ("code-editor", "list-files"): {
        "hostKind": "code-editor",
        "intentId": "intent:list-files",
        "endpoint": "/api/applications/editor/files",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-file.txt",
        "intentClass": "activation",
    },
    ("file-explorer", "load-roots"): {
        "hostKind": "file-manager",
        "intentId": "intent:load-roots",
        "endpoint": "/api/applications/file-explorer/roots",
        "readyText": "Semantic candidate ready",
        "surfaceText": "README.md",
        "intentClass": "activation",
    },
    ("task-manager", "refresh"): {
        "hostKind": "task-manager",
        "intentId": "intent:refresh",
        "endpoint": "/api/applications/task/overview",
        "readyText": "Task Manager ready",
        "surfaceText": "private-process-name",
        "intentClass": "activation",
    },
    ("code-editor", "open-source"): {
        "hostKind": "code-editor",
        "intentId": "intent:open-source",
        "endpoint": "/api/applications/editor/read",
        "readyText": "Semantic candidate ready",
        "surfaceText": "Private source",
        "intentClass": "manual",
        "activationIntentId": "intent:list-files",
        "manualAction": "code-editor-open-source",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("file-explorer", "preview-entry"): {
        "hostKind": "file-manager",
        "intentId": "intent:preview-entry",
        "endpoint": "/api/applications/file-explorer/read",
        "readyText": "Semantic candidate ready",
        "surfaceText": "Project documentation",
        "intentClass": "manual",
        "activationIntentId": "intent:load-roots",
        "manualAction": "file-explorer-preview-entry",
    },
    ("pantry", "list-items"): {
        "hostKind": "pantry",
        "intentId": "intent:list-items",
        "endpoint": "/api/applications/pantry/items",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-pantry-item",
        "intentClass": "manual",
        "activationIntentId": "intent:list-items",
        "manualAction": "pantry-list-items",
    },
    ("byzantine-scheduler", "list-chats"): {
        "hostKind": "byzantine-scheduler",
        "intentId": "intent:list-chats",
        "endpoint": "/api/applications/byzantine-scheduler/ledger",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat",
        "intentClass": "manual",
        "activationIntentId": "intent:list-chats",
        "manualAction": "byzantine-list-chats",
    },
    ("byzantine-scheduler", "list-obligations"): {
        "hostKind": "byzantine-scheduler",
        "intentId": "intent:list-obligations",
        "endpoint": "/api/applications/byzantine-scheduler/ledger",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat",
        "intentClass": "manual",
        "activationIntentId": "intent:list-obligations",
        "manualAction": "byzantine-list-obligations",
    },
    ("byzantine-scheduler", "list-findings"): {
        "hostKind": "byzantine-scheduler",
        "intentId": "intent:list-findings",
        "endpoint": "/api/applications/byzantine-scheduler/ledger",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat",
        "intentClass": "manual",
        "activationIntentId": "intent:list-findings",
        "manualAction": "byzantine-list-findings",
    },
    ("byzantine-scheduler", "list-remedies"): {
        "hostKind": "byzantine-scheduler",
        "intentId": "intent:list-remedies",
        "endpoint": "/api/applications/byzantine-scheduler/ledger",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat",
        "intentClass": "manual",
        "activationIntentId": "intent:list-remedies",
        "manualAction": "byzantine-list-remedies",
    },
    ("task-manager", "query-refresh"): {
        "hostKind": "task-manager",
        "intentId": "intent:refresh",
        "endpoint": "/api/applications/task/overview",
        "readyText": "Task Manager ready",
        "surfaceText": "private-process-name",
        "intentClass": "manual",
        "activationIntentId": "intent:refresh",
        "manualAction": "task-manager-query-refresh",
    },
}
BROWSER_CLAIM_IDS = (
    "browser.chromium-launched",
    "browser.page-ready",
    "browser.harness-init",
    "plugins.enabled-before-activation",
    "plugins.parity-identity",
    "plugins.regions-visible",
    "scenario.mode-switch-state",
    "scenario.mode-switch-surface",
    "scenario.mode-switch-style-geometry",
    "browser.console-errors",
    "network.no-live-effects",
    "trace.recorded",
)
SEMANTIC_BROWSER_CLAIM_IDS = (
    "browser.chromium-launched",
    "browser.page-ready",
    "browser.harness-init",
    "plugins.enabled-before-activation",
    "plugins.parity-identity",
    "plugins.regions-visible",
    "scenario.intent",
    "scenario.surface",
    "scenario.style-geometry",
    "browser.console-errors",
    "network.no-live-effects",
    "trace.recorded",
    "trace.redaction",
)
PLUGIN_ASSETS = (
    (
        "mcel-diagnostic-plugins",
        Path("main_computer/web/applications/scripts/mcel-diagnostic-plugins.js"),
        ("MCELDiagnosticPlugins", "mcel-hover-pointer"),
    ),
    (
        "mcel-app-parity",
        Path("main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"),
        ("MCELAppParityTrace", "mcel-app-parity"),
    ),
)
PLAYWRIGHT_INSTALL_HINT = (
    "python -m pip install playwright; python -m playwright install chromium"
)


class BrowserUnavailable(RuntimeError):
    """Raised when the browser dependency cannot run in this environment."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _log(step: str, status: str, where: Path | str, started: float) -> None:
    elapsed = time.monotonic() - started
    print(
        f"{_utc_now()} step={step} status={status} elapsed={elapsed:.3f}s where={where}",
        file=sys.stderr,
        flush=True,
    )


def make_claim(
    claim_id: str,
    status: str,
    evidence: Mapping[str, Any] | None = None,
    *,
    where: str,
) -> dict[str, Any]:
    """Build one claim-ledger row.

    ``status`` is one of ``PASS``, ``FAIL``, or ``SMOKE``.  SMOKE means the
    experiment could not prove the claim in this environment; it is never a
    quiet pass.
    """

    if status not in {"PASS", "FAIL", "SMOKE"}:
        raise ValueError(f"Unknown claim status: {status!r}")
    return {
        "id": claim_id,
        "status": status,
        "where": where,
        "evidence": dict(evidence or {}),
    }


def _status_from_claims(claims: Sequence[Mapping[str, Any]]) -> str:
    statuses = {str(claim.get("status") or "") for claim in claims}
    if "FAIL" in statuses:
        return "fail"
    if "SMOKE" in statuses:
        return "smoke"
    return "pass"


def exit_code_for_status(status: str) -> int:
    return {"pass": 0, "fail": 1, "smoke": 2}[status]


def _playwright_available() -> bool:
    try:
        return importlib.util.find_spec("playwright") is not None
    except (ImportError, AttributeError, ValueError):
        return False


def _browser_smoke_claims(reason: str, *, where: str, claim_ids: Sequence[str] = BROWSER_CLAIM_IDS) -> list[dict[str, Any]]:
    return [
        make_claim(
            claim_id,
            "SMOKE",
            {"reason": reason, "installHint": PLAYWRIGHT_INSTALL_HINT},
            where=where,
        )
        for claim_id in claim_ids
    ]


def _package_claims(
    repo: Path,
    app_id: str,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    claims: list[dict[str, Any]] = []
    try:
        catalog = build_application_package_catalog(repo)
    except Exception as exc:  # catalog authority failure is a named FAIL
        claims.append(
            make_claim(
                "package.catalog-valid",
                "FAIL",
                {"error": f"{type(exc).__name__}: {exc}"},
                where="mcel_apps/",
            )
        )
        return claims, None

    catalog_ok = bool(catalog.ok and not catalog.invalid_count and not catalog.errors)
    claims.append(
        make_claim(
            "package.catalog-valid",
            "PASS" if catalog_ok else "FAIL",
            {
                "packageCount": catalog.package_count,
                "validCount": catalog.valid_count,
                "invalidCount": catalog.invalid_count,
                "catalogFingerprint": catalog.fingerprint,
                "errors": [issue.to_dict() for issue in catalog.errors[:5]],
            },
            where="mcel_apps/",
        )
    )

    matches = [record for record in catalog.packages if record.app_id == app_id]
    record = matches[0] if len(matches) == 1 else None
    discovered = bool(record is not None and record.valid and record.fingerprint)
    claims.append(
        make_claim(
            "package.app-discovered",
            "PASS" if discovered else "FAIL",
            {
                "appId": app_id,
                "matchCount": len(matches),
                "packageRoot": record.package_root if record else None,
                "manifest": record.manifest if record else None,
                "fingerprint": record.fingerprint if record else None,
                "valid": record.valid if record else False,
                "errors": [issue.to_dict() for issue in record.errors[:5]] if record else [],
            },
            where=record.package_root if record else "mcel_apps/",
        )
    )
    if record is None:
        return claims, None

    conformance = dict(record.conformance or {})
    claims.append(
        make_claim(
            "package.conformance-declared",
            "PASS" if conformance else "FAIL",
            {
                "currentMode": conformance.get("currentMode"),
                "targetMode": conformance.get("targetMode"),
                "missingBridges": list(conformance.get("missingBridges") or []),
                "proofBoundary": (
                    "Declared conformance is recorded as evidence only; "
                    "this dev-loop scenario is not semantic-runtime-proven certification."
                ),
            },
            where=record.manifest,
        )
    )
    return claims, record.to_dict()


def _calculator_declared_intent_claim(repo: Path) -> dict[str, Any]:
    where = "mcel_apps/calculator/application.js"
    try:
        from main_computer.mcel_calculator_expanded_host import compile_expanded

        ir = compile_expanded(repo)
    except Exception as exc:
        return make_claim(
            "scenario.declared-intent",
            "FAIL",
            {"error": f"{type(exc).__name__}: {exc}"},
            where=where,
        )

    intents = {str(intent.get("id") or "") for intent in ir.get("intents") or []}
    states = {
        str(state.get("id") or ""): state
        for state in ir.get("states") or []
        if isinstance(state, Mapping)
    }
    mode_state = states.get("state:mode") or {}
    # The normalized IR shape has changed across compiler waves; accept the
    # declared intent plus the authored source values as the stable evidence.
    source = (repo / where).read_text(encoding="utf-8", errors="replace")
    declared_modes = [
        mode for mode in ("basic", "graphing", "symbolic", "help") if f'"{mode}"' in source
    ]
    passed = "intent:switch-mode" in intents and declared_modes == [
        "basic",
        "graphing",
        "symbolic",
        "help",
    ]
    return make_claim(
        "scenario.declared-intent",
        "PASS" if passed else "FAIL",
        {
            "intentId": "intent:switch-mode",
            "declaredIntentIds": sorted(intents),
            "modeStatePresent": bool(mode_state),
            "declaredModes": declared_modes,
        },
        where=where,
    )


def _plugin_asset_claim(repo: Path) -> dict[str, Any]:
    assets: list[dict[str, Any]] = []
    passed = True
    for plugin_id, relative_path, required_fragments in PLUGIN_ASSETS:
        path = repo / relative_path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            passed = False
            assets.append(
                {
                    "pluginId": plugin_id,
                    "path": relative_path.as_posix(),
                    "present": False,
                    "error": str(exc),
                }
            )
            continue
        missing = [fragment for fragment in required_fragments if fragment not in text]
        if missing:
            passed = False
        assets.append(
            {
                "pluginId": plugin_id,
                "path": relative_path.as_posix(),
                "present": True,
                "bytes": len(text.encode("utf-8")),
                "missingFragments": missing,
            }
        )
    return make_claim(
        "plugins.assets-visible",
        "PASS" if passed else "FAIL",
        {"assets": assets},
        where="main_computer/web/applications/scripts/",
    )


def _calculator_init_script(repo: Path) -> str:
    diagnostic_source = (
        repo / "main_computer/web/applications/scripts/mcel-diagnostic-plugins.js"
    ).read_text(encoding="utf-8")
    parity_source = (
        repo / "main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"
    ).read_text(encoding="utf-8")
    boot_source = r"""
(() => {
  "use strict";
  const boot = {
    phase: "add_init_script",
    startedAtMs: performance.now(),
    parityEnableRequestedAtMs: null,
    parityEnabledAtMs: null,
    parityEnableError: null,
    hoverEnableRequestedAtMs: null,
    hoverEnabledAtMs: null,
    hoverEnableError: null,
    expandedAssignedAtMs: null
  };
  window.__mcelDevLoopBoot = boot;
  window.__mcelDevLoopFetchRequests = [];
  let expandedValue;
  Object.defineProperty(window, "__mcelExpanded", {
    configurable: true,
    enumerable: true,
    get() { return expandedValue; },
    set(value) {
      expandedValue = value;
      if (boot.expandedAssignedAtMs === null) {
        boot.expandedAssignedAtMs = performance.now();
      }
    }
  });
  const data = new Map();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (key) => data.get(String(key)) ?? null,
      setItem: (key, value) => data.set(String(key), String(value)),
      removeItem: (key) => data.delete(String(key)),
      clear: () => data.clear(),
      key: (index) => [...data.keys()][index] ?? null,
      get length() { return data.size; }
    }
  });
  window.fetch = async (input, options = {}) => {
    const raw = typeof input === "string" ? input : String(input?.url || input || "");
    let path = raw;
    try { path = new URL(raw, "http://127.0.0.1/").pathname; } catch (_) {}
    window.__mcelDevLoopFetchRequests.push({
      path,
      method: String(options?.method || input?.method || "GET").toUpperCase(),
      fakeCapabilityHost: true
    });
    let payload = {ok: true, status: "ready", source: "mcel-dev-loop-fake-capability-host"};
    if (path.includes("/ai/capacity")) {
      payload = {ok: true, busy: false, available_now: true, active_run_count: 0,
        max_local_concurrency: 1, source: "mcel-dev-loop-fake-capability-host"};
    } else if (path === "/api/activity/snapshot") {
      payload = {ok: true, events: [], source: "mcel-dev-loop-fake-capability-host"};
    } else if (path === "/api/activity/ollama-ps") {
      payload = {ok: true, models: [], source: "mcel-dev-loop-fake-capability-host"};
    } else if (path.endsWith("/mathics/evaluate")) {
      payload = {ok: true, result_text: "x^2 / 2", source: "mcel-dev-loop-fake-capability-host"};
    } else if (path.endsWith("/cell/evaluate")) {
      payload = {ok: true, status: "completed", output_cell: {id: "dev-loop-fake", type: "output",
        status: "ok", parts: [{id: "dev-loop-fake-part", kind: "text", title: "Fake",
        content: "Deterministic dev-loop fake capability response."}]}};
    }
    return new Response(JSON.stringify(payload), {
      status: 200,
      headers: {"Content-Type": "application/json"}
    });
  };
})();
"""
    enable_source = r"""
(() => {
  "use strict";
  const boot = window.__mcelDevLoopBoot;
  const plugins = window.MCELDiagnosticPlugins;
  if (!boot || !plugins) return;
  try { plugins.configure("mcel-hover-pointer", {scope: "#mcel-expanded-root"}); } catch (_) {}
  boot.parityEnableRequestedAtMs = performance.now();
  Promise.resolve(plugins.enable("mcel-app-parity"))
    .then(() => { boot.parityEnabledAtMs = performance.now(); })
    .catch((error) => { boot.parityEnableError = String(error?.message || error); });
  let hoverRequested = false;
  const enableHover = () => {
    if (hoverRequested || !document.querySelector("#mcel-expanded-root")) return;
    hoverRequested = true;
    boot.hoverEnableRequestedAtMs = performance.now();
    Promise.resolve(plugins.enable("mcel-hover-pointer"))
      .then(() => { boot.hoverEnabledAtMs = performance.now(); })
      .catch((error) => { boot.hoverEnableError = String(error?.message || error); });
  };
  const hoverTimer = setInterval(() => {
    enableHover();
    if (hoverRequested) clearInterval(hoverTimer);
  }, 5);
  document.addEventListener("DOMContentLoaded", enableHover, {once: true});
  enableHover();
})();
"""
    return "\n".join((boot_source, diagnostic_source, parity_source, enable_source))


_SNAPSHOT_SCRIPT = r"""
() => {
  const root = document.querySelector("#mcel-expanded-root");
  const isVisible = (element) => {
    if (!element) return false;
    const style = getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return style.display !== "none" && style.visibility !== "hidden" &&
      rect.width > 0 && rect.height > 0;
  };
  const describe = (element) => {
    if (!element) return null;
    const style = getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return {
      visible: isVisible(element),
      rect: {
        left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom,
        width: rect.width, height: rect.height
      },
      computedStyle: {
        display: style.display,
        visibility: style.visibility,
        overflowX: style.overflowX,
        overflowY: style.overflowY,
        backgroundColor: style.backgroundColor,
        color: style.color
      }
    };
  };
  const regions = [...document.querySelectorAll("[data-mcel-region]")].map((element) => ({
    id: element.getAttribute("data-mcel-region") || "",
    purpose: element.getAttribute("data-mcel-purpose") || "",
    visible: isVisible(element)
  }));
  const forms = {};
  for (const intent of ["evaluate", "draw-graph", "evaluate-symbolic"]) {
    forms[intent] = isVisible(document.querySelector(`form[data-intent="intent:${intent}"]`));
  }
  const modeButtons = [...document.querySelectorAll("[data-mcel-mode-tabs] button[data-value]")]
    .map((button) => ({
      value: button.getAttribute("data-value") || "",
      visible: isVisible(button),
      ariaPressed: button.getAttribute("aria-pressed"),
      ariaSelected: button.getAttribute("aria-selected"),
      className: String(button.className || "").slice(0, 120)
    }));
  const modeSelect = document.querySelector('select[data-intent="intent:switch-mode"]');
  const plugins = window.MCELDiagnosticPlugins?.list?.() || [];
  const parityStatus = window.MCELAppParityTrace?.status?.() || null;
  const parityTrace = window.MCELAppParityTrace?.exportTrace?.() || null;
  let hover = null;
  try {
    const trace = window.MCELDiagnosticPlugins?.exportHoverTrace?.();
    if (trace) {
      hover = {
        recording: trace.recording === true,
        scope: trace.scope || "",
        eventCounts: trace.summary?.eventCounts || {},
        eventCount: Array.isArray(trace.events) ? trace.events.length : 0
      };
    }
  } catch (error) {
    hover = {error: String(error?.message || error)};
  }
  const findings = (window.MCELDiagnosticPlugins?.findings?.() || []).slice(-20).map((finding) => ({
    pluginId: finding.pluginId || "",
    code: finding.code || "",
    severity: finding.severity || ""
  }));
  return {
    appId: window.__mcelExpanded?.appId || "",
    diagnosticText: document.querySelector("#mcel-expanded-diagnostic")?.textContent?.trim() || "",
    mode: window.__mcelExpanded?.app?.readState?.("state:mode") || "",
    rootPresent: !!root,
    regions,
    visibleRegionIds: regions.filter((region) => region.visible).map((region) => region.id),
    forms,
    modeButtons,
    modeSelectValue: modeSelect?.value || "",
    modeRegion: describe(document.querySelector('[data-mcel-region$=".mode"], [data-mcel-purpose="mode-control"]')),
    rootBox: describe(root),
    horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    viewport: {width: window.innerWidth, height: window.innerHeight},
    plugins: plugins.map((plugin) => ({
      id: plugin.id,
      enabled: plugin.enabled === true,
      availability: plugin.availability || ""
    })),
    parityStatus,
    parityIdentity: parityTrace?.identity || parityStatus?.app || null,
    parityEventCounts: parityTrace?.eventCounts || {},
    parityEventCount: Array.isArray(parityTrace?.events) ? parityTrace.events.length : 0,
    hover,
    findings,
    boot: window.__mcelDevLoopBoot || null,
    fetchRequests: window.__mcelDevLoopFetchRequests || []
  };
}
"""


def _select_calculator_mode(page: Any, mode: str) -> None:
    tabs = page.locator(f'[data-mcel-mode-tabs] button[data-value="{mode}"]')
    if tabs.count() and tabs.first.is_visible():
        tabs.first.click()
    else:
        page.locator('select[data-intent="intent:switch-mode"]').select_option(mode)
    page.wait_for_function(
        "(expected) => window.__mcelExpanded?.app?.readState?.('state:mode') === expected",
        arg=mode,
        timeout=10_000,
    )
    page.wait_for_timeout(200)


def _run_calculator_browser_scenario(
    repo: Path,
    *,
    headed: bool = False,
) -> dict[str, Any]:
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserUnavailable(f"Playwright Python package is unavailable: {exc}") from exc

    try:
        from main_computer.mcel_calculator_expanded_host import render_expanded_page

        html = render_expanded_page(repo)
        init_script = _calculator_init_script(repo)
    except Exception as exc:
        return {
            "browser": {"engine": "playwright-chromium", "headless": not headed},
            "claims": [
                make_claim(
                    "browser.chromium-launched",
                    "SMOKE",
                    {"reason": "Calculator page could not be rendered before browser launch."},
                    where="main_computer/mcel_calculator_expanded_host.py",
                ),
                make_claim(
                    "browser.page-ready",
                    "FAIL",
                    {"error": f"{type(exc).__name__}: {exc}"},
                    where="main_computer/mcel_calculator_expanded_host.py",
                ),
                *[
                    make_claim(
                        claim_id,
                        "SMOKE",
                        {"reason": "Calculator page render failed before the scenario could run."},
                        where="mcel_apps/calculator/",
                    )
                    for claim_id in BROWSER_CLAIM_IDS[2:]
                ],
            ],
            "trace": {},
        }

    page_errors: list[str] = []
    console_errors: list[str] = []
    external_requests: list[str] = []

    with sync_playwright() as playwright:
        launch_attempts: list[dict[str, Any]] = [{"headless": not headed}]
        executable = (
            os.environ.get("MCEL_CHROMIUM_EXECUTABLE")
            or os.environ.get("CHROMIUM_EXECUTABLE")
            or shutil.which("chromium")
            or shutil.which("chromium-browser")
            or shutil.which("google-chrome")
            or shutil.which("msedge")
        )
        if executable:
            launch_attempts.append(
                {
                    "headless": not headed,
                    "executable_path": executable,
                    "args": [
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-dev-shm-usage",
                        "--no-proxy-server",
                        "--proxy-bypass-list=*",
                    ],
                }
            )
        browser = None
        launch_errors: list[str] = []
        for launch_options in launch_attempts:
            try:
                browser = playwright.chromium.launch(**launch_options)
                break
            except PlaywrightError as exc:
                launch_errors.append(str(exc)[:1000])
        if browser is None:
            raise BrowserUnavailable(
                "Playwright Chromium is unavailable. Run: python -m playwright install chromium. "
                + " | ".join(launch_errors[-2:])
            )

        browser_meta = {
            "engine": "playwright-chromium",
            "version": browser.version,
            "headless": not headed,
        }
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 900})

            calculator_url = "http://127.0.0.1:8765/applications/calculator?mcel_trace=1"

            def route_handler(route: Any) -> None:
                url = route.request.url
                if url.startswith("http://127.0.0.1:8765/applications/calculator"):
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
                elif url.startswith(("http://", "https://")):
                    external_requests.append(url.split("?", 1)[0])
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", route_handler)
            page = context.new_page()
            page.on("pageerror", lambda exc: page_errors.append(str(exc)[:1000]))
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text[:1000])
                if msg.type == "error"
                else None,
            )
            page.add_init_script(init_script)
            snapshots: dict[str, Any] = {}
            page_error: str | None = None
            try:
                page.goto(calculator_url, wait_until="domcontentloaded", timeout=30_000)
                page.wait_for_function(
                    "window.__mcelExpanded?.appId === 'calculator' && "
                    "document.querySelector('#mcel-expanded-diagnostic')?.textContent?.includes('ready')",
                    timeout=30_000,
                )
                page.wait_for_timeout(250)
                snapshots["basic"] = page.evaluate(_SNAPSHOT_SCRIPT)
                for mode in ("graphing", "symbolic", "basic"):
                    _select_calculator_mode(page, mode)
                    snapshots[mode if mode != "basic" else "basic-return"] = page.evaluate(
                        _SNAPSHOT_SCRIPT
                    )
            except Exception as exc:  # page/assertion failures are claim FAILs
                page_error = f"{type(exc).__name__}: {exc}"
                try:
                    snapshots.setdefault("failure", page.evaluate(_SNAPSHOT_SCRIPT))
                except Exception:
                    pass
            finally:
                context.close()
        finally:
            browser.close()

    initial = snapshots.get("basic") or snapshots.get("failure") or {}
    graphing = snapshots.get("graphing") or {}
    symbolic = snapshots.get("symbolic") or {}
    basic_return = snapshots.get("basic-return") or {}
    final = basic_return or symbolic or graphing or initial
    sequence = [
        initial.get("mode"),
        graphing.get("mode"),
        symbolic.get("mode"),
        basic_return.get("mode"),
    ]
    plugin_enabled = {
        str(plugin.get("id")): plugin.get("enabled") is True
        for plugin in initial.get("plugins") or []
        if isinstance(plugin, Mapping)
    }
    boot = initial.get("boot") or {}
    expanded_assigned = boot.get("expandedAssignedAtMs")
    parity_enabled = boot.get("parityEnabledAtMs")
    hover_enabled = boot.get("hoverEnabledAtMs")
    enabled_before_activation = bool(
        boot.get("phase") == "add_init_script"
        and plugin_enabled.get("mcel-app-parity")
        and plugin_enabled.get("mcel-hover-pointer")
        and isinstance(expanded_assigned, (int, float))
        and isinstance(parity_enabled, (int, float))
        and isinstance(hover_enabled, (int, float))
        and parity_enabled <= expanded_assigned
        and hover_enabled <= expanded_assigned
    )
    parity_identity = final.get("parityIdentity") or initial.get("parityIdentity") or {}
    regions = initial.get("regions") or []
    visible_region_ids = initial.get("visibleRegionIds") or []
    surface_pass = bool(
        (initial.get("forms") or {}).get("evaluate") is True
        and (initial.get("forms") or {}).get("draw-graph") is False
        and (graphing.get("forms") or {}).get("draw-graph") is True
        and (graphing.get("forms") or {}).get("evaluate") is False
        and (symbolic.get("forms") or {}).get("evaluate-symbolic") is True
        and (symbolic.get("forms") or {}).get("draw-graph") is False
        and (basic_return.get("forms") or {}).get("evaluate") is True
    )

    def style_geometry_ok(snapshot: Mapping[str, Any]) -> bool:
        mode_region = snapshot.get("modeRegion") or {}
        rect = mode_region.get("rect") or {}
        style = mode_region.get("computedStyle") or {}
        return bool(
            mode_region.get("visible") is True
            and float(rect.get("width") or 0) > 0
            and float(rect.get("height") or 0) > 0
            and style.get("display") != "none"
            and style.get("visibility") != "hidden"
            and snapshot.get("horizontalOverflow") is False
        )

    style_pass = all(
        style_geometry_ok(snapshot)
        for snapshot in (initial, graphing, symbolic, basic_return)
        if snapshot
    ) and bool(initial and graphing and symbolic and basic_return)
    fetch_requests = final.get("fetchRequests") or []
    claims = [
        make_claim(
            "browser.chromium-launched",
            "PASS",
            browser_meta,
            where="main_computer/mcel_dev_loop.py",
        ),
        make_claim(
            "browser.page-ready",
            "PASS" if page_error is None and initial.get("appId") == "calculator" else "FAIL",
            {
                "appId": initial.get("appId"),
                "diagnosticText": initial.get("diagnosticText"),
                "error": page_error,
            },
            where="mcel_apps/calculator/",
        ),
        make_claim(
            "browser.harness-init",
            "PASS" if boot.get("phase") == "add_init_script" else "FAIL",
            {"boot": boot, "url": "http://127.0.0.1:8765/applications/calculator?mcel_trace=1"},
            where="main_computer/mcel_dev_loop.py",
        ),
        make_claim(
            "plugins.enabled-before-activation",
            "PASS" if enabled_before_activation else "FAIL",
            {
                "boot": boot,
                "pluginEnabled": plugin_enabled,
                "activationTimestampProxy": "window.__mcelExpanded assignment",
            },
            where="main_computer/web/applications/scripts/mcel-diagnostic-plugins.js",
        ),
        make_claim(
            "plugins.parity-identity",
            "PASS" if parity_identity.get("app") == "calculator" else "FAIL",
            {
                "expectedApp": "calculator",
                "parityIdentity": parity_identity,
                "parityStatus": final.get("parityStatus") or initial.get("parityStatus"),
            },
            where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js",
        ),
        make_claim(
            "plugins.regions-visible",
            "PASS" if regions and visible_region_ids else "FAIL",
            {
                "regionCount": len(regions),
                "visibleRegionCount": len(visible_region_ids),
                "visibleRegionIds": visible_region_ids[:20],
            },
            where="mcel_apps/calculator/application.html",
        ),
        make_claim(
            "scenario.mode-switch-state",
            "PASS" if sequence == ["basic", "graphing", "symbolic", "basic"] else "FAIL",
            {"expectedSequence": ["basic", "graphing", "symbolic", "basic"], "observedSequence": sequence},
            where="mcel_apps/calculator/application.js",
        ),
        make_claim(
            "scenario.mode-switch-surface",
            "PASS" if surface_pass else "FAIL",
            {
                "basicForms": initial.get("forms"),
                "graphingForms": graphing.get("forms"),
                "symbolicForms": symbolic.get("forms"),
                "basicReturnForms": basic_return.get("forms"),
            },
            where="mcel_apps/calculator/application.html",
        ),
        make_claim(
            "scenario.mode-switch-style-geometry",
            "PASS" if style_pass else "FAIL",
            {
                "basicModeRegion": initial.get("modeRegion"),
                "graphingModeRegion": graphing.get("modeRegion"),
                "symbolicModeRegion": symbolic.get("modeRegion"),
                "basicReturnModeRegion": basic_return.get("modeRegion"),
                "horizontalOverflow": {
                    "basic": initial.get("horizontalOverflow"),
                    "graphing": graphing.get("horizontalOverflow"),
                    "symbolic": symbolic.get("horizontalOverflow"),
                    "basicReturn": basic_return.get("horizontalOverflow"),
                },
            },
            where="mcel_apps/calculator/application.html",
        ),
        make_claim(
            "browser.console-errors",
            "PASS" if not page_errors and not console_errors else "FAIL",
            {"pageErrors": page_errors[:10], "consoleErrors": console_errors[:10]},
            where="mcel_apps/calculator/",
        ),
        make_claim(
            "network.no-live-effects",
            "PASS" if not external_requests else "FAIL",
            {
                "externalRequests": external_requests[:20],
                "fakeCapabilityRequests": fetch_requests[:20],
            },
            where="main_computer/mcel_dev_loop.py",
        ),
        make_claim(
            "trace.recorded",
            "PASS" if int(final.get("parityEventCount") or 0) > 0 else "FAIL",
            {
                "parityEventCount": final.get("parityEventCount"),
                "parityEventCounts": final.get("parityEventCounts"),
                "hover": final.get("hover"),
                "findings": final.get("findings"),
            },
            where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js",
        ),
    ]
    return {
        "browser": browser_meta,
        "claims": claims,
        "trace": {
            "modeSequence": sequence,
            "parityIdentity": parity_identity,
            "parityEventCount": final.get("parityEventCount"),
            "parityEventCounts": final.get("parityEventCounts"),
            "hover": final.get("hover"),
            "findings": final.get("findings"),
        },
    }



def _semantic_declared_intent_claim(repo: Path, app_id: str, scenario: str) -> dict[str, Any]:
    spec = SEMANTIC_SCENARIOS[(app_id, scenario)]
    where = f"mcel_apps/{app_id}/application.js"
    try:
        from main_computer.mcel_semantic_other_apps_host import compile_semantic_app

        ir = compile_semantic_app(str(spec["hostKind"]))
    except Exception as exc:
        return make_claim(
            "scenario.declared-intent",
            "FAIL",
            {"error": f"{type(exc).__name__}: {exc}"},
            where=where,
        )
    intents = {str(intent.get("id") or "") for intent in ir.get("intents") or []}
    return make_claim(
        "scenario.declared-intent",
        "PASS" if spec["intentId"] in intents else "FAIL",
        {
            "intentId": spec["intentId"],
            "intentClass": spec.get("intentClass", "activation"),
            "declaredIntentIds": sorted(intents),
            "hostKind": spec["hostKind"],
        },
        where=where,
    )


def _semantic_init_script(repo: Path) -> str:
    diagnostic_source = (
        repo / "main_computer/web/applications/scripts/mcel-diagnostic-plugins.js"
    ).read_text(encoding="utf-8")
    parity_source = (
        repo / "main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"
    ).read_text(encoding="utf-8")
    boot_source = r"""
(() => {
  "use strict";
  const boot = {phase:"add_init_script",startedAtMs:performance.now(),
    parityEnableRequestedAtMs:null,parityEnabledAtMs:null,parityEnableError:null,
    hoverEnableRequestedAtMs:null,hoverEnabledAtMs:null,hoverEnableError:null,
    workbenchAssignedAtMs:null};
  window.__mcelDevLoopBoot = boot;
  window.__mcelDevLoopFetchRequests = [];
  let workbenchValue;
  Object.defineProperty(window, "__mcelWorkbench", {configurable:true,enumerable:true,
    get(){return workbenchValue;},
    set(value){workbenchValue=value;if(boot.workbenchAssignedAtMs===null)boot.workbenchAssignedAtMs=performance.now();}});
  const data = new Map();
  Object.defineProperty(window, "localStorage", {configurable:true,value:{
    getItem:(key)=>data.get(String(key))??null,
    setItem:(key,value)=>data.set(String(key),String(value)),
    removeItem:(key)=>data.delete(String(key)),clear:()=>data.clear(),
    key:(index)=>[...data.keys()][index]??null,get length(){return data.size;}}});
  window.fetch = async (input, options={}) => {
    const raw = typeof input === "string" ? input : String(input?.url || input || "");
    let path = raw; try { path = new URL(raw, "http://127.0.0.1/").pathname; } catch (_) {}
    window.__mcelDevLoopFetchRequests.push({path,method:String(options?.method||input?.method||"GET").toUpperCase(),fakeCapabilityHost:true});
    let payload = {ok:true,source:"mcel-dev-loop-fake-capability-host"};
    if (path === "/api/applications/editor/files") {
      payload = {ok:true,entries:[{path:"private-file.txt",name:"private-file.txt",kind:"file"},{path:"src",name:"src",kind:"dir"}]};
    } else if (path === "/api/applications/file-explorer/roots") {
      payload = {ok:true,roots:[{id:"workspace",label:"Workspace"}]};
    } else if (path === "/api/applications/file-explorer/list") {
      payload = {ok:true,entries:[{relative_path:"README.md",name:"README.md",kind:"file"},{relative_path:"src",name:"src",kind:"directory"}]};
    } else if (path === "/api/applications/editor/read") {
      payload = {ok:true,files:[{path:"private-file.txt",content:"# Private source"}]};
    } else if (path === "/api/applications/file-explorer/read") {
      payload = {ok:true,readable:true,content:"Project documentation"};
    } else if (path === "/api/applications/pantry/items") {
      payload = {ok:true,items:[{id:"item-1",title:"private-pantry-item",detail:"pantry",value:"3 count",quantity:3,unit:"count",expires:"",lowStock:false}]};
    } else if (path === "/api/applications/byzantine-scheduler/ledger") {
      payload = {ok:true,rows:[{id:"chat-1",title:"private-scheduler-chat",detail:"provisional",value:"paranoid",status:"suspect",source:"ledger",strength:"heuristic",scope:"turn"}]};
    } else if (path === "/api/applications/task/overview") {
      payload = {ok:true,processes:[{pid:123,name:"private-process-name",status:"running",created_at:"2026-10-31T12:00",memory_human:"34 MB",command_line:"private-process-name --secret"}]};
    }
    return new Response(JSON.stringify(payload),{status:200,headers:{"Content-Type":"application/json"}});
  };
})();
"""
    enable_source = r"""
(() => {
  "use strict";
  const boot = window.__mcelDevLoopBoot;
  const plugins = window.MCELDiagnosticPlugins;
  if (!boot || !plugins) return;
  try { plugins.configure("mcel-hover-pointer", {scope:"#mcel-workbench"}); } catch (_) {}
  boot.parityEnableRequestedAtMs = performance.now();
  Promise.resolve(plugins.enable("mcel-app-parity"))
    .then(()=>{boot.parityEnabledAtMs=performance.now();})
    .catch((error)=>{boot.parityEnableError=String(error?.message||error);});
  let hoverRequested=false;
  const enableHover=()=>{
    if(hoverRequested || !document.querySelector("#mcel-workbench")) return;
    hoverRequested=true; boot.hoverEnableRequestedAtMs=performance.now();
    Promise.resolve(plugins.enable("mcel-hover-pointer"))
      .then(()=>{boot.hoverEnabledAtMs=performance.now();})
      .catch((error)=>{boot.hoverEnableError=String(error?.message||error);});
  };
  const timer=setInterval(()=>{enableHover();if(hoverRequested)clearInterval(timer);},5);
  document.addEventListener("DOMContentLoaded",enableHover,{once:true});
  enableHover();
})();
"""
    return "\n".join((boot_source, diagnostic_source, parity_source, enable_source))


_SEMANTIC_SNAPSHOT_SCRIPT = r"""
([intentId, surfaceText]) => {
  const root = document.querySelector("#mcel-workbench");
  const isVisible = (el) => { if(!el) return false; const cs=getComputedStyle(el); const r=el.getBoundingClientRect();
    return cs.display!=="none" && cs.visibility!=="hidden" && r.width>0 && r.height>0; };
  const describe = (el) => { if(!el) return null; const cs=getComputedStyle(el); const r=el.getBoundingClientRect();
    return {visible:isVisible(el),rect:{left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height},
      computedStyle:{display:cs.display,visibility:cs.visibility,overflowX:cs.overflowX,overflowY:cs.overflowY,backgroundColor:cs.backgroundColor,color:cs.color}}; };
  const regions=[...document.querySelectorAll("[data-mcel-region]")].map(el=>({id:el.getAttribute("data-mcel-region")||"",visible:isVisible(el)}));
  const controls=[...document.querySelectorAll("[data-intent]")].map(el=>({intent:el.getAttribute("data-intent")||"",visible:isVisible(el)}));
  const target=document.querySelector(`[data-intent="${intentId}"]`);
  const ancestorChain=[]; let el=target;
  while(el && ancestorChain.length<6){const cs=getComputedStyle(el);ancestorChain.push({tag:el.tagName,region:el.getAttribute?.("data-mcel-region")||"",display:cs.display,visibility:cs.visibility});el=el.parentElement;}
  const trace=window.MCELAppParityTrace?.exportTrace?.() || null;
  let hover=null;
  try{const h=window.MCELDiagnosticPlugins?.exportHoverTrace?.();if(h)hover={recording:h.recording===true,scope:h.scope||"",eventCounts:h.summary?.eventCounts||{},eventCount:Array.isArray(h.events)?h.events.length:0};}catch(error){hover={error:String(error?.message||error)};}
  return {
    appId: window.__mcelWorkbench?.appId || "",
    statusText: document.querySelector("#mcel-workbench-status")?.textContent?.trim() || "",
    rootPresent: !!root,
    regions,
    visibleRegionIds: regions.filter(r=>r.visible).map(r=>r.id),
    intentControls:{declared:controls.length,visible:controls.filter(c=>c.visible).length,hidden:controls.filter(c=>!c.visible).length,
      target:{intent:intentId,present:!!target,visible:isVisible(target),ancestorChain}},
    surfaceTextPresent: (document.body?.innerText || "").includes(surfaceText),
    rootBox: describe(root),
    horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    plugins:(window.MCELDiagnosticPlugins?.list?.()||[]).map(p=>({id:p.id,enabled:p.enabled===true})),
    parityStatus: window.MCELAppParityTrace?.status?.() || null,
    parityIdentity: trace?.identity || null,
    parityEvents: trace?.events || [],
    parityEventCount: Array.isArray(trace?.events) ? trace.events.length : 0,
    traceJson: JSON.stringify(trace || {}),
    hover,
    findings:(window.MCELDiagnosticPlugins?.findings?.()||[]).slice(-20).map(f=>({pluginId:f.pluginId||"",code:f.code||"",severity:f.severity||""})),
    boot: window.__mcelDevLoopBoot || null,
    fetchRequests: window.__mcelDevLoopFetchRequests || []
  };
}
"""


def _run_semantic_browser_scenario(
    repo: Path,
    *,
    app_id: str,
    scenario: str,
    headed: bool = False,
) -> dict[str, Any]:
    spec = SEMANTIC_SCENARIOS[(app_id, scenario)]
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserUnavailable(f"Playwright Python package is unavailable: {exc}") from exc
    try:
        from main_computer.mcel_semantic_other_apps_host import render_semantic_page

        html = render_semantic_page(str(spec["hostKind"]))
        init_script = _semantic_init_script(repo)
    except Exception as exc:
        return {
            "browser": {"engine": "playwright-chromium", "headless": not headed},
            "claims": [
                make_claim("browser.chromium-launched", "SMOKE",
                           {"reason": "Semantic page could not be rendered before browser launch."},
                           where="main_computer/mcel_semantic_other_apps_host.py"),
                make_claim("browser.page-ready", "FAIL",
                           {"error": f"{type(exc).__name__}: {exc}"},
                           where="main_computer/mcel_semantic_other_apps_host.py"),
                *[
                    make_claim(claim_id, "SMOKE",
                               {"reason": "Semantic page render failed before the scenario could run."},
                               where=f"mcel_apps/{app_id}/")
                    for claim_id in SEMANTIC_BROWSER_CLAIM_IDS[2:]
                ],
            ],
            "trace": {},
        }

    page_errors: list[str] = []
    console_errors: list[str] = []
    external_requests: list[str] = []
    with sync_playwright() as playwright:
        launch_attempts: list[dict[str, Any]] = [{"headless": not headed}]
        executable = (
            os.environ.get("MCEL_CHROMIUM_EXECUTABLE")
            or os.environ.get("CHROMIUM_EXECUTABLE")
            or shutil.which("chromium")
            or shutil.which("chromium-browser")
            or shutil.which("google-chrome")
            or shutil.which("msedge")
        )
        if executable:
            launch_attempts.append({"headless": not headed, "executable_path": executable,
                "args": ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage",
                         "--no-proxy-server", "--proxy-bypass-list=*"]})
        browser = None
        launch_errors: list[str] = []
        for launch_options in launch_attempts:
            try:
                browser = playwright.chromium.launch(**launch_options)
                break
            except PlaywrightError as exc:
                launch_errors.append(str(exc)[:1000])
        if browser is None:
            raise BrowserUnavailable(
                "Playwright Chromium is unavailable. Run: python -m playwright install chromium. "
                + " | ".join(launch_errors[-2:])
            )
        browser_meta = {"engine": "playwright-chromium", "version": browser.version, "headless": not headed}
        snapshot: dict[str, Any] = {}
        page_error: str | None = None
        app_url = f"http://127.0.0.1:8765/applications/{app_id}?mcel_trace=1"
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            def route_handler(route: Any) -> None:
                url = route.request.url
                if url.startswith(f"http://127.0.0.1:8765/applications/{app_id}"):
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
                elif url.startswith(("http://", "https://")):
                    external_requests.append(url.split("?", 1)[0])
                    route.abort()
                else:
                    route.continue_()
            context.route("**/*", route_handler)
            page = context.new_page()
            page.on("pageerror", lambda exc: page_errors.append(str(exc)[:1000]))
            page.on("console", lambda msg: console_errors.append(msg.text[:1000]) if msg.type == "error" else None)
            page.add_init_script(init_script)
            try:
                page.goto(app_url, wait_until="domcontentloaded", timeout=30_000)
                activation_intent = spec.get("activationIntentId", spec["intentId"])
                if spec.get("manualAction") in {"pantry-list-items","byzantine-list-chats","byzantine-list-obligations","byzantine-list-findings","byzantine-list-remedies"}:
                    page.wait_for_timeout(500)
                else:
                  page.wait_for_function(
                    """([appId, intentId]) => window.__mcelWorkbench?.appId === appId &&
                      (window.MCELAppParityTrace?.exportTrace?.().events || []).some(
                        e => e.kind === 'intent' && e.intent === intentId &&
                             e.phase === 'settled' && e.disposition === 'completed')""",
                    arg=[app_id, activation_intent],
                    timeout=30_000,
                  )
                if spec.get("intentClass") == "manual":
                    settled_before = page.evaluate(
                        """(intentId) => (window.MCELAppParityTrace?.exportTrace?.().events || [])
                          .filter(e => e.kind === 'intent' && e.intent === intentId &&
                                       e.phase === 'settled' && e.disposition === 'completed').length""",
                        spec["intentId"],
                    )
                    action = spec.get("manualAction")
                    if action == "code-editor-open-source":
                        page.evaluate(
                            """() => {
                              window.__mcelDevLoopFakeMonaco = {mounted:false,path:"",value:""};
                              window.MainComputerMonacoAdapter = {
                                load: async () => ({ok:true,externalOutcome:"fake-adapter",source:"mcel-dev-loop"}),
                                mount: async (opts={}) => {
                                  window.__mcelDevLoopFakeMonaco = {mounted:true,path:String(opts.path||""),value:String(opts.value||"")};
                                  if (opts.host) opts.host.textContent = String(opts.value || "");
                                  return {ok:true,externalOutcome:"mounted",source:"mcel-dev-loop-fake-monaco"};
                                },
                                setModel: (opts={}) => {
                                  window.__mcelDevLoopFakeMonaco = {mounted:true,path:String(opts.path||""),value:String(opts.value||"")};
                                  return {ok:true};
                                },
                                getValue: () => window.__mcelDevLoopFakeMonaco?.value || "",
                                layout: () => ({ok:true}),
                                inspect: () => ({mounted:window.__mcelDevLoopFakeMonaco?.mounted===true,
                                                 path:window.__mcelDevLoopFakeMonaco?.path||"",readOnly:false}),
                                dispose: () => { window.__mcelDevLoopFakeMonaco.mounted=false; return {ok:true}; },
                                normalizeLanguage: () => "plaintext",
                              };
                            }"""
                        )
                        page.locator('[data-record-key="private-file.txt"] button').first.click()
                    elif action == "file-explorer-preview-entry":
                        page.locator('[data-record-key="README.md"] button').first.click()
                        page.wait_for_timeout(300)
                        page.get_by_role("button", name="Preview Entry").click()
                    elif action == "pantry-list-items":
                        page.locator('form[data-intent="intent:list-items"] button[type="submit"]').click()
                    elif action.startswith("byzantine-list-"):
                        view = action.removeprefix("byzantine-list-")
                        if view != "chats":
                            page.get_by_role("button", name=view.capitalize(), exact=True).first.click()
                            page.wait_for_timeout(300)
                        page.locator(f'form[data-intent="{spec["intentId"]}"] button[type="submit"]').click()
                    elif action == "task-manager-query-refresh":
                        page.locator('form[data-intent="intent:refresh"] input[name="query"]').fill("private-process")
                        page.locator('form[data-intent="intent:refresh"] button[type="submit"]').click()
                    else:
                        raise RuntimeError(f"Unknown manual action: {action}")
                    page.wait_for_function(
                        """([intentId, before]) => (window.MCELAppParityTrace?.exportTrace?.().events || [])
                          .filter(e => e.kind === 'intent' && e.intent === intentId &&
                                       e.phase === 'settled' && e.disposition === 'completed').length > before""",
                        arg=[spec["intentId"], settled_before],
                        timeout=30_000,
                    )
                page.wait_for_timeout(350)
                snapshot = page.evaluate(_SEMANTIC_SNAPSHOT_SCRIPT, [spec["intentId"], spec["surfaceText"]])
            except Exception as exc:
                page_error = f"{type(exc).__name__}: {exc}"
                try:
                    snapshot = page.evaluate(_SEMANTIC_SNAPSHOT_SCRIPT, [spec["intentId"], spec["surfaceText"]])
                except Exception:
                    snapshot = {}
            finally:
                context.close()
        finally:
            browser.close()

    boot = snapshot.get("boot") or {}
    plugin_enabled = {
        str(plugin.get("id")): plugin.get("enabled") is True
        for plugin in snapshot.get("plugins") or []
        if isinstance(plugin, Mapping)
    }
    assigned = boot.get("workbenchAssignedAtMs")
    parity_enabled = boot.get("parityEnabledAtMs")
    hover_enabled = boot.get("hoverEnabledAtMs")
    # Parity must be recording before activation or activation intents are
    # lost. Hover cannot record before its scope root mounts (enabling it
    # earlier leaves recording=false on the lifecycle-acid scope), so hover
    # is asserted as enabled on the mounted workbench root instead.
    enabled_before = bool(
        boot.get("phase") == "add_init_script"
        and plugin_enabled.get("mcel-app-parity")
        and plugin_enabled.get("mcel-hover-pointer")
        and isinstance(assigned, (int, float))
        and isinstance(parity_enabled, (int, float))
        and isinstance(hover_enabled, (int, float))
        and parity_enabled <= assigned
        and (snapshot.get("hover") or {}).get("recording") is True
        and (snapshot.get("hover") or {}).get("scope") == "#mcel-workbench"
    )
    parity_identity = snapshot.get("parityIdentity") or {}
    events = snapshot.get("parityEvents") or []
    intent_events = [e for e in events if e.get("kind") == "intent" and e.get("intent") == spec["intentId"]]
    backend_events = [e for e in events if str(e.get("kind") or "").startswith("backend-") and e.get("endpoint") == spec["endpoint"]]
    activation_pass = bool(
        any(e.get("phase") == "dispatch" for e in intent_events)
        and any(e.get("phase") == "settled" and e.get("disposition") == "completed" for e in intent_events)
        and any(e.get("kind") == "backend-response" and e.get("outcome") == "http-ok" for e in backend_events)
    )
    regions = snapshot.get("regions") or []
    visible_regions = snapshot.get("visibleRegionIds") or []
    root_box = snapshot.get("rootBox") or {}
    root_rect = root_box.get("rect") or {}
    root_style = root_box.get("computedStyle") or {}
    style_pass = bool(
        root_box.get("visible") is True
        and float(root_rect.get("width") or 0) > 0
        and float(root_rect.get("height") or 0) > 0
        and root_style.get("display") != "none"
        and root_style.get("visibility") != "hidden"
        and snapshot.get("horizontalOverflow") is False
    )
    fetch_requests = snapshot.get("fetchRequests") or []
    trace_json = str(snapshot.get("traceJson") or "")
    claims = [
        make_claim("browser.chromium-launched", "PASS", browser_meta, where="main_computer/mcel_dev_loop.py"),
        make_claim("browser.page-ready",
                   "PASS" if page_error is None and snapshot.get("appId") == app_id and spec["readyText"] in str(snapshot.get("statusText") or "") else "FAIL",
                   {"appId": snapshot.get("appId"), "statusText": snapshot.get("statusText"), "error": page_error},
                   where=f"mcel_apps/{app_id}/"),
        make_claim("browser.harness-init",
                   "PASS" if boot.get("phase") == "add_init_script" else "FAIL",
                   {"boot": boot, "url": app_url}, where="main_computer/mcel_dev_loop.py"),
        make_claim("plugins.enabled-before-activation",
                   "PASS" if enabled_before else "FAIL",
                   {"activationTimestampProxy": "window.__mcelWorkbench assignment", "boot": boot, "pluginEnabled": plugin_enabled},
                   where="main_computer/web/applications/scripts/mcel-diagnostic-plugins.js"),
        make_claim("plugins.parity-identity",
                   "PASS" if parity_identity.get("app") == app_id and parity_identity.get("variant") == "semantic" else "FAIL",
                   {"expectedApp": app_id, "parityIdentity": parity_identity, "parityStatus": snapshot.get("parityStatus")},
                   where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"),
        make_claim("plugins.regions-visible",
                   "PASS" if regions and visible_regions else "FAIL",
                   {"regionCount": len(regions), "visibleRegionCount": len(visible_regions), "visibleRegionIds": visible_regions},
                   where=f"mcel_apps/{app_id}/application.html"),
        make_claim("scenario.intent",
                   "PASS" if activation_pass else "FAIL",
                   {"intentId": spec["intentId"], "intentClass": spec.get("intentClass", "activation"),
                    "adapterBoundary": spec.get("adapterBoundary"), "intentEvents": intent_events, "backendEvents": backend_events},
                   where=f"mcel_apps/{app_id}/application.js"),
        make_claim("scenario.surface",
                   "PASS" if snapshot.get("surfaceTextPresent") is True else "FAIL",
                   {"surfaceTextPresent": snapshot.get("surfaceTextPresent"), "intentControls": snapshot.get("intentControls")},
                   where=f"mcel_apps/{app_id}/application.html"),
        make_claim("scenario.style-geometry",
                   "PASS" if style_pass else "FAIL",
                   {"rootBox": root_box, "horizontalOverflow": snapshot.get("horizontalOverflow")},
                   where=f"mcel_apps/{app_id}/application.html"),
        make_claim("browser.console-errors",
                   "PASS" if not console_errors and not page_errors else "FAIL",
                   {"consoleErrors": console_errors, "pageErrors": page_errors},
                   where=f"mcel_apps/{app_id}/"),
        make_claim("network.no-live-effects",
                   "PASS" if not external_requests and fetch_requests else "FAIL",
                   {"externalRequests": external_requests, "fakeCapabilityRequests": fetch_requests},
                   where="main_computer/mcel_dev_loop.py"),
        make_claim("trace.recorded",
                   "PASS" if int(snapshot.get("parityEventCount") or 0) > 0 and (snapshot.get("hover") or {}).get("recording") is True else "FAIL",
                   {"parityEventCount": snapshot.get("parityEventCount"), "hover": snapshot.get("hover"), "findings": snapshot.get("findings")},
                   where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"),
        make_claim("trace.redaction",
                   "PASS" if str(spec["surfaceText"]) not in trace_json else "FAIL",
                   {"surfaceTextInTrace": str(spec["surfaceText"]) in trace_json},
                   where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"),
    ]
    return {
        "browser": browser_meta,
        "claims": claims,
        "trace": {
            "parityIdentity": parity_identity,
            "parityEventCount": snapshot.get("parityEventCount"),
            "intentEvents": intent_events,
            "backendEvents": backend_events,
            "intentControls": snapshot.get("intentControls"),
            "hover": snapshot.get("hover"),
            "findings": snapshot.get("findings"),
        },
    }


BrowserRunner = Callable[..., Mapping[str, Any]]


def run_dev_loop(
    *,
    repo: Path,
    app_id: str = "calculator",
    scenario: str = "mode-switch",
    headed: bool = False,
    playwright_available: bool | None = None,
    browser_runner: BrowserRunner | None = None,
) -> dict[str, Any]:
    """Run the backend dev-loop ledger for one supported scenario."""

    started = time.monotonic()
    repo = Path(repo).resolve()
    app_id = app_id.strip()
    scenario = scenario.strip()
    claims: list[dict[str, Any]] = []
    package_record: dict[str, Any] | None = None
    browser_meta: dict[str, Any] = {"engine": "playwright-chromium", "headless": not headed}
    trace: dict[str, Any] = {}

    _log("dev-loop-start", "running", repo, started)
    supported = (app_id, scenario) in SUPPORTED_SCENARIOS
    claims.append(
        make_claim(
            "scenario.supported",
            "PASS" if supported else "FAIL",
            {
                "appId": app_id,
                "scenario": scenario,
                "supportedScenarios": [
                    {"appId": supported_app, "scenario": supported_scenario}
                    for supported_app, supported_scenario in sorted(SUPPORTED_SCENARIOS)
                ],
            },
            where="main_computer/mcel_dev_loop.py",
        )
    )
    claims.append(
        make_claim(
            "environment.repo-root",
            "PASS" if repo.is_dir() else "FAIL",
            {"repoRoot": str(repo)},
            where=str(repo),
        )
    )
    if not supported or not repo.is_dir():
        status = _status_from_claims(claims)
        _log("dev-loop-complete", status, repo, started)
        return _report(
            repo=repo,
            app_id=app_id,
            scenario=scenario,
            claims=claims,
            package_record=None,
            browser_meta=browser_meta,
            trace=trace,
        )

    node = resolve_node_executable()
    claims.append(
        make_claim(
            "environment.node",
            "PASS" if node else "SMOKE",
            {"nodeExecutable": node, "reason": None if node else "Node executable was not resolved."},
            where="main_computer/mcel_node_runtime.py",
        )
    )
    has_playwright = _playwright_available() if playwright_available is None else playwright_available
    claims.append(
        make_claim(
            "environment.playwright-python",
            "PASS" if has_playwright else "SMOKE",
            {
                "available": has_playwright,
                "installHint": None if has_playwright else PLAYWRIGHT_INSTALL_HINT,
            },
            where="main_computer/mcel_dev_loop.py",
        )
    )
    _log("environment-checked", _status_from_claims(claims), repo, started)

    package_claims, package_record = _package_claims(repo, app_id)
    claims.extend(package_claims)
    if (app_id, scenario) in SEMANTIC_SCENARIOS:
        claims.append(_semantic_declared_intent_claim(repo, app_id, scenario))
    else:
        claims.append(_calculator_declared_intent_claim(repo))
    claims.append(_plugin_asset_claim(repo))
    _log("package-and-plugin-checked", _status_from_claims(claims), repo / "mcel_apps" / app_id, started)

    browser_claim_ids = (
        SEMANTIC_BROWSER_CLAIM_IDS
        if (app_id, scenario) in SEMANTIC_SCENARIOS
        else BROWSER_CLAIM_IDS
    )
    static_failed = any(claim["status"] == "FAIL" for claim in claims)
    if static_failed:
        claims.extend(
            _browser_smoke_claims(
                "Static environment/package/plugin gate failed before browser scenario.",
                where="main_computer/mcel_dev_loop.py",
                claim_ids=browser_claim_ids,
            )
        )
    elif not has_playwright:
        claims.extend(
            _browser_smoke_claims(
                "Playwright Python package is unavailable in this environment.",
                where="main_computer/mcel_dev_loop.py",
                claim_ids=browser_claim_ids,
            )
        )
    else:
        try:
            if browser_runner is not None:
                browser_result = browser_runner(repo, headed=headed)
            elif (app_id, scenario) in SEMANTIC_SCENARIOS:
                browser_result = _run_semantic_browser_scenario(
                    repo, app_id=app_id, scenario=scenario, headed=headed
                )
            else:
                browser_result = _run_calculator_browser_scenario(repo, headed=headed)
        except BrowserUnavailable as exc:
            claims.extend(
                _browser_smoke_claims(
                    str(exc), where="main_computer/mcel_dev_loop.py", claim_ids=browser_claim_ids
                )
            )
        except Exception as exc:
            claims.append(
                make_claim(
                    "browser.scenario-executed",
                    "FAIL",
                    {"error": f"{type(exc).__name__}: {exc}"},
                    where="main_computer/mcel_dev_loop.py",
                )
            )
            claims.extend(
                _browser_smoke_claims(
                    "Browser scenario raised before a complete claim ledger was produced.",
                    where="main_computer/mcel_dev_loop.py",
                    claim_ids=browser_claim_ids,
                )
            )
        else:
            browser_meta = dict(browser_result.get("browser") or browser_meta)
            trace = dict(browser_result.get("trace") or {})
            claims.extend(dict(claim) for claim in browser_result.get("claims") or [])

    status = _status_from_claims(claims)
    _log("dev-loop-complete", status, repo, started)
    return _report(
        repo=repo,
        app_id=app_id,
        scenario=scenario,
        claims=claims,
        package_record=package_record,
        browser_meta=browser_meta,
        trace=trace,
    )


def _report(
    *,
    repo: Path,
    app_id: str,
    scenario: str,
    claims: Sequence[Mapping[str, Any]],
    package_record: Mapping[str, Any] | None,
    browser_meta: Mapping[str, Any],
    trace: Mapping[str, Any],
) -> dict[str, Any]:
    status = _status_from_claims(claims)
    counts = {
        claim_status: sum(1 for claim in claims if claim.get("status") == claim_status)
        for claim_status in ("PASS", "FAIL", "SMOKE")
    }
    return {
        "schema": REPORT_SCHEMA,
        "runner": RUNNER_VERSION,
        "generatedAt": _utc_now(),
        "status": status,
        "ok": status == "pass",
        "exitCode": exit_code_for_status(status),
        "appId": app_id,
        "scenario": scenario,
        "repoRoot": str(repo),
        "package": package_record,
        "browser": dict(browser_meta),
        "claimCounts": counts,
        "claims": [dict(claim) for claim in claims],
        "trace": dict(trace),
        "proofBoundary": (
            "Backend dev-loop scenario evidence only. SMOKE is unproven, FAIL names a broken "
            "claim, and PASS does not by itself certify semantic-runtime-proven status."
        ),
    }


def _render_human(report: Mapping[str, Any]) -> str:
    lines = [
        RUNNER_VERSION,
        f"status: {report.get('status')}",
        f"app: {report.get('appId')}",
        f"scenario: {report.get('scenario')}",
        f"claims: {report.get('claimCounts')}",
    ]
    for claim in report.get("claims") or []:
        lines.append(f"{claim.get('status')} {claim.get('id')} where={claim.get('where')}")
    lines.append(f"proof_boundary: {report.get('proofBoundary')}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=repository_root())
    parser.add_argument("--app", default="calculator")
    parser.add_argument("--scenario", default="mode-switch")
    parser.add_argument("--headed", action="store_true", help="Run Chromium headed.")
    parser.add_argument("--json", action="store_true", help="Emit pure claim-ledger JSON on stdout.")
    args = parser.parse_args(argv)

    report = run_dev_loop(
        repo=args.repo_root,
        app_id=args.app,
        scenario=args.scenario,
        headed=args.headed,
    )
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_render_human(report))
    return int(report["exitCode"])


if __name__ == "__main__":
    raise SystemExit(main())
