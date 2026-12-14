# MCEL Applications diagnostic integrations (opt-in)

The Applications host includes `mcel-diagnostic-plugins.js` early, before routing and application activation. It registers **seven independent adapters** but enables none by default. No remote scripts or reporting are enabled by this patch.

Browser console: `MCELDiagnosticPlugins.list()` returns adapter availability; `enable(id)`, `disable(id)`, `run(id)`, `findings()`, `clear()` and `configure(id, options)` are the public interfaces. Operations that require unloaded libraries return `unavailable` and emit a `plugin-start-failed` or `plugin-run-failed` warning. Findings emit `mcel-diagnostic-plugin-finding` events. Findings do not yet appear automatically in the existing E/W/G panel; a separate E/W/G integration is required and must preserve source severity and lifecycle.

## Integrations

- **axe-core**: bundle a licensed local axe browser build and expose `window.axe`; then `MCELDiagnosticPlugins.run('axe-core')`. Static accessibility audit.
- **rrweb**: bundle a compatible local recorder build exposing `window.rrweb.record` or `window.rrwebRecord.record`; `enable('rrweb')`; retrieve bounded in-memory events with `exportRecording('rrweb')`; `disable('rrweb')` stops recording. Inputs masked by default. Do not export event streams without authorization: session data can contain sensitive UI content.
- **Sentry**: initialize a locally reviewed SDK configuration with `window.Sentry.captureException` before enabling. This adapter emits browser error/rejection findings locally. The Sentry SDK's own initialization governs remote transmission. The adapter does **not** initialize remote telemetry.
- **Chrome performance**: supported in Chromium with `PerformanceObserver`; `enable('chrome-performance')`. Configurable `thresholdMs`, defaults to 200. Prefers `long-animation-frame` and falls back to `longtask`.
- **Lighthouse**: run with a trusted local Node/Chrome CLI against the local Applications URL, export Lighthouse JSON, then import it: `MCELDiagnosticPlugins.importAudit('lighthouse', reportObject)`. It cannot run in a page's JavaScript context.
- **webhint**: run with a trusted local Node CLI, export JSON hints, then `MCELDiagnosticPlugins.importAudit('webhint', messagesArray)`. It cannot run inside the page directly.
- **Microsoft Clarity**: requires separately installed, configured `window.clarity` and explicit `MCELDiagnosticPlugins.configure('clarity', {consentGranted:true})`. It is hosted telemetry. Disabling the adapter does not shut down the upstream Clarity SDK; reload a page without Clarity to fully stop collection.

## Contract, limitations, and safety

All findings contain `pluginId`, `code`, `severity`, `detail`, `timestamp`, and optional metadata. Evidence is bounded to 300 entries. Plugin failures are isolated. No CDN scripts, packages, remote endpoints, or API tokens are bundled; the browser adapters require compatible vendor SDK scripts to be installed locally. Webhint and Lighthouse adapters import reports only, not execute external audit commands. This is an adapter registry, **not** a claim that seven vendor engines have been installed or that every engine is capturing data.

Example: `await MCELDiagnosticPlugins.enable('chrome-performance'); MCELDiagnosticPlugins.findings()`.

The existing structural-churn E/W/G detector remains unchanged. Follow-up work should connect plugin findings to E/W/G and add application-state-aware no-op reconstruction verification with source-stack attribution.
