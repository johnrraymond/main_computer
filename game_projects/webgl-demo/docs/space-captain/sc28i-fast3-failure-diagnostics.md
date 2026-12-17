# SC28I — Fast-3 live gameplay failure diagnostics

## Evidence and scope

SC28H direct browser acceptance mounted and completed the scripted three-round game. The live Fast-3 attempt produced completed recommendations for all six Union and all six League institutions; the League military had zero neural requests on that specific decision. The last printed start was the Directorate ruler. The reported browser wait was 6,030,000 ms. The original host did not persist the underlying command exception, so neither a GPU failure nor a planner defect is established by those messages.

SC28I corrects the diagnostic contract, not the model or game law. A failed command terminates the intelligent browser acceptance rather than waiting for an impossible successful revision. The host records the actor, polity, turn, revision, legal-state hash (when known), execution stage and exception in `world/failure.json`, and retains the failure in the final `world/report.json`. The worker emits a full traceback to stderr and `world/advisers/failure.json` for caught exceptions, with substage (legal, mathematical plan, neural selection, authority validation, forecast projection, captain preference, or advice journal). `world/progress.json` identifies the current host stage. The browser report includes the failure and last progress, and attempts a failure screenshot. The existing per-adviser timeout remains unchanged; no scripted fallback is introduced.

## Probe an existing failed run without replaying its computation

From repository root, with the same NanoJev environment:

```powershell
$world = 'runtime/reports/space-captain/SC28E-play/run-20261214T081443Z-731007100/intelligent-functional/world'
python -u -m game_projects.space_captain.tools.mcel_space_captain_adviser_probe `
    --world $world --turns 1 `
    --nanojev-python ..\NanoJev\.venv\Scripts\python.exe
```

The original functional test used a one-round horizon. The probe verifies the initial state, legal keys, native receipts, and full recorded prefix; it restores prior NPC veto bindings from committed records. It then calculates only the next uncommitted actor's advice, using the original seed, horizon, mode, calibration evidence and adviser identity. It never commits an order or modifies the source run. The probe records new evidence under `runtime/reports/space-captain/SC28E-play/SC28I-probe/`. If identity or replay evidence differs, it fails rather than approximating. A successful isolated decision does not prove the original failure was transient; preceding GPU workload/residency is not recreated.

A full rerun remains the end-to-end gate:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke `
    --play-test --advisers fast-3 `
    --nanojev-python ..\NanoJev\.venv\Scripts\python.exe
```

## Verification

Host failure persistence, replayable prefix, immediate error termination, page error handling, successful completion predicate and existing authority regressions passed (10 tests). Scripted browser functional acceptance passed through the explicit test bridge. The isolated Fast-3 probe and full GPU acceptance have not been executed in the container. No changes to Fast-3 precision, sampling, mathematical planner, native law, captain authority, or production admission.
