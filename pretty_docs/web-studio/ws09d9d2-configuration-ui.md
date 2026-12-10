# WS09D9D2 — Runtime and Coolify configuration UI

Baseline: WS09D9C (operator-reported 13/13 including five actual Docker publications) plus the WS09D9D1 configuration conformity audit. This tranche implements controls; it does not perform a remote deployment.

## Changes

- `web_studio_publishing.inspect` adds a bounded public Mother controller inventory, registry status/generation and existing target lock/unresolved evidence. It uses the same verified Mother registry reader as Email; no credentials, controller URLs or raw registry document are returned. Registry failure is distinct from an empty registry and does not suppress saved target/receipt observation. No changes to the publisher execution, Coolify transport, SLH or Email.
- The existing semantic application owns the new `configure-runtimes` intent and its Boolean selection plus exact composition payload. The application-owned presentation binding supplies declaration rows (entry, base path, capability choices and explicit route rows), and the original semantic form dispatches through the existing port. No second writer or network client. Unchecking excludes the row and its routes from the saved composition; rechecking before saving restores the staged row. New selections require entry and base path, not silently manufactured defaults. Existing server validation remains authoritative for route/source admission. Advanced editing is reserved for incomplete legacy declarations; complete declarations use the runtime editor.
- The publishing workspace presents a controller dropdown keyed by network and controller ID, then server/project/environment options from existing discovery. Project changes clear environment; controller changes clear placement; failed or superseded discovery cannot populate placement. Saved target values are displayed by UUID until explicitly rediscovered. Unusable servers are omitted. Domain and CMS mode are independent fields. Existing immutable or unresolved targets remain locked; backend checks remain authoritative. No new controller registration, duplicate credential store or fallback.
- Selection/revision changes invalidate observed configuration and staged selections; explicit inspect/discard rehydrates saved values. Saving requires existing semantic admission and confirmation, does not create source, does not publish, and invalidates the previous publication plan. Existing plan/publish/reconcile intents remain in place. The binding is mounted and disposed by the existing Web Studio bootstrap.

## Acceptance

`tests/test_mcel_web_studio_ws09d9d2.py` exercises Mother projection (same controller name in distinct networks, disabled and SEH-owned exclusion, empty versus unavailable) and real browser controls connected to actual Web Studio routes and disposable website storage. External discovery and placement validation are protocol doubles; no Coolify write is performed. The browser test covers explicit entry/routes/capabilities, staged uncheck/recheck, dependent selectors, managed CMS target save, saved target restoration and site isolation.

Run from repo root:

```powershell
python -m pytest -q -s --confcutdir=tests tests/test_mcel_web_studio_ws09d9d2.py tests/test_mcel_web_studio_ws01.py tests/test_mcel_web_studio_ws09d8_cms_ui.py --junitxml=runtime/reports/web-studio/WS09D9D2-configuration-ui.xml
```

Implementation smoke and targeted regression: 11 passed (including the package source contract). A broader regression run reached 75% plus four tests without reported failures before the execution timeout; it did not complete and is not certified.

The operator passed the 11-test suite in 76.15 s. D3 was consolidated into E for the functional workflow; additional negative-path coverage remains bounded by existing tests, including failure and stale-response paths, immutable/unresolved receipt handling, legacy review, exact write counts, plan invalidation and lifecycle checks. E/E1 subsequently passed actual browser-to-Coolify functional publication/republication on a disposable placement and prepared private source; see [closure](ws09d9-closure.md). Do not infer live Coolify retirement behavior or local/dev runtime composition from this UI implementation. Native Website Builder retirement remains blocked.
