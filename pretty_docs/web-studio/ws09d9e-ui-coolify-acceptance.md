# WS09D9E — Functional UI-to-Coolify publication

WS09D9C was accepted by the operator (13 passed, five real isolated Docker publications). WS09D9D2 was accepted by the operator (11 passed, including actual browser controls with simulated Coolify inventory). Consolidate the remaining browser publication pathway and live composition qualification into this functional gate. This does not replace earlier failure-path tests or assert full native application retirement.

## Scope

The test creates a new `ws09d9e-<random>` website with prepared, disposable private source files. The real generated Web Studio semantic application is opened in Chromium using the existing browser harness, with the established fetch-to-project-route bridge. Actual runtime checkboxes, route editors, controller/placement selectors, save, plan, publish and reconcile form buttons are used. The bridge executes the real route handlers against the real repository. No live controller response, canonical publication, Compose specification, deployment, receipt or public HTTPS observation is substituted in the live case. The test does not qualify HTTP session/authentication or the hosted parent shell: the browser transport is the existing in-process bridge.

The live gate reads the existing Mother registration and explicitly selected server/project/environment. Only an environment named `website-harness` is admitted. No controller registration, SSH, host commands, new credentials, fallback deployment, existing website mutation, or automatic retry of a deployment write. Local fixture source preparation and verified fixture stop are harness operations, not UI publication bypasses.

| Revision | Runtime configuration via UI | Independent checks |
| --- | --- | --- |
| 0 | FastAPI | Health, POST echo, parameterized route, managed Directus and seed content |
| 1 | FastAPI, Express, worker | Both APIs, worker completes calls to both APIs, remove seed route |
| 2 | Express, worker | FastAPI route inaccessible; worker entry changed to call Express only |
| 3 | Express | Worker retired |
| 4 | No application runtimes | Static application backend, existing CMS still serves content |

Each revision requires a new receipt, exact HTTPS release and source-digest readiness evidence, unchanged website resource UUID and owner, domain/placement and unchanged managed CMS/volume declaration digest. Controller component inventory must show active components running and any retained retired records stopped/exited/dead. Private source and undeclared API paths must remain inaccessible. The worker's one-shot program returns only after the designated API requests succeed; its canonical readiness witness consequently tests actual completion rather than mere container presence. A controller inventory is not independent Docker host inspection; physical container/volume IDs are not certified by this API-only test.

The fixture uses a fresh privately networked managed Directus/SQLite service and named database/uploads volumes. A fixed test-only FastAPI seed endpoint is declared solely for revision zero. It requires a random per-fixture challenge and the **disposable CMS's own** generated admin password, retrieved only after exact resource ownership and canonical Compose verification. The request uses verified pinned HTTPS, and the action can only create the fixed published and draft posts in an empty disposable CMS. No generic CMS proxy, no admin token returned, no credentials in reports. An invalid challenge must be refused before seeding. The seed route is removed via the UI on the next revision. The same published post ID and body must survive all five revisions; the draft must remain publicly inaccessible. This verifies logical database persistence, not actual upload bytes or physical volume identity. Earlier WS09D9C independently verified storage using local Docker. No production code or credentials are modified.

## Operator acceptance

Reuse the five explicit D3/D5 placement variables: `MCEL_WS09D3_CONTROLLER_ID`, `MCEL_WS09D3_NETWORK`, `MCEL_WS09D3_SERVER_UUID`, `MCEL_WS09D3_PROJECT_UUID`, `MCEL_WS09D3_ENVIRONMENT_UUID`. Values must identify the existing registered controller and dedicated website-harness environment, not an incumbent website. The preflight derives a unique sslip.io HTTPS domain for the selected server and validates its placement. Missing variables refuse the run. Existing `tools.web_studio_ws09d2a discover` can inspect registered placement without making deployment changes.

```powershell
$env:MCEL_WS09D9E_LIVE = "1"
python -m pytest -q -s --confcutdir=tests `
    tests/test_mcel_web_studio_ws09d9e.py `
    --junitxml=runtime/reports/web-studio/WS09D9E-ui-coolify.xml
```

Without the explicit live opt-in, the offline regression exercises five UI-driven publications and an unresolved receipt's observation-only reconciliation using controlled Coolify responses; the live test is skipped. That offline result is not live certification. With the opt-in, all collected tests must pass and `WS09D9E PASS_UI_COOLIFY_PUBLICATION` must be emitted. The live report is `runtime/reports/web-studio/WS09D9E/<run>/report.json` with stage, revision, receipts, component states and content identity evidence. It does not contain credentials or Compose declarations.

On success the exact owned workload is stopped using the registered API and observed stopped; volume deletion, service deletion and pruning are not performed. The fixture and receipts remain for inspection. On failure retain the exact report/site and durable publishing receipts; do not replay a publication or launch another fixture to conceal an uncertain deployment. No automatic destructive cleanup occurs after a failed or uncertain operation. Inspect/reconcile the recorded receipt first.

Historical pre-acceptance status superseded: the operator passed live Coolify operation through E1. See [closure and verified receipts](ws09d9-closure.md). Local/dev composed publication, hosted session/authentication, independent external CMS topology and all remaining native retirement gates are not certified by WS09D9E.

## E1 — Fresh runtime observations and guarded continuation

The shared semantic runtime considers derived observations stale after 60 seconds. The original live run verified revision zero but timed out waiting for the next runtime-save control. A fresh browser session restored the control without changing the saved configuration. The harness now uses the existing Inspect runtime button before editing each revision. The offline regression advances the test page's clock by 61 seconds, observes the disabled control despite unchanged runtime evidence, and verifies that a fresh inspection permits the remaining UI publications. No renderer, runtime policy, publisher, controller, or application code is changed.

To continue a failed run at a fully verified revision boundary, set `MCEL_WS09D9E_RESUME` to the exact 16-character report directory ID and run the live test again. Resume admits only a failed report at `ui_configuration` with an exact completed prefix, no additional receipts, unchanged saved placement and artifacts, verified incumbent ownership and CMS identity, and matching persistent content. It re-observes the incumbent before the next configuration write. It does not recreate the fixture, replay its initial publication, or seed its CMS again. A partially saved configuration or uncertain publication requires review rather than automatic resume. Clear this environment variable before any intentionally new run.

## Operator closure — 2026-12-09

Initial revision 0 verified, then E1 resumed the same resource at revision 1. All five revisions verified; final `PASS_UI_COOLIFY_PUBLICATION` and `3 passed in 960.57s`. See [closure](ws09d9-closure.md) for exact receipt IDs and report paths. No new live run required for this tranche.
