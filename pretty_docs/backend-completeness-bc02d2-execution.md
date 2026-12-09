# BC02D2 — Incumbent execution identity and lifecycle

## Objective and scope

Build on BC02A/B/C/D, not on another scheduler. This tranche binds ten endpoint contracts to native Conductor scheduling and script execution in the isolated loopback contract service. The existing `ConductorService.submit`, `ConductorService.run_due`, native subprocess worker, native state file and native script catalog supply the functional mechanism. No existing production route, scheduler, controller or financial authority is changed. The accepted BC02D surface is preserved; BC02D2 extends it in a separate disposable harness.

The workload is one server-owned pinned Python fixture. It appends a real increment to a private effect log, writes three bytes (`abc`) to a private output file, and prints `42`. No client code, arguments, environment overrides, external destinations, credentials, paid work or arbitrary project execution are accepted. The fixture approval reference is not a production permission or credential. The exact mock-era JobSpec dialect is retained for this narrow fixture. The script timeout is five seconds; CPU/memory/disk isolation is not certified by this fixture. No Docker is required.

## Execution identity and authority

- SQLite in the disposable execution root reserves the `(principal, intention)` pair and immutable request fingerprint before native scheduling. The idempotency header identifies the intention; changed endpoint/payload under the same scoped intention is a conflict. A native job is attached to the durable reservation by its private root and request fingerprint. No existing production journal is used or modified.
- Each intention has a private native Conductor directory, a pinned script, native job state and independent effect/artifact evidence. A fresh adapter instance opens the same durable journal. IDs and read authority are principal scoped.
- A durable dispatch claim is committed before invoking the incumbent scheduler. Multiple adapter dispatchers cannot launch the same claimed intention. A process death between claim and launch deliberately sacrifices liveness rather than guessing that no effect occurred.
- The owner-only P07 call exercises `ConductorService.run_due`. The acceptance harness may instead invoke that same mechanism in a separate process with an explicit controlled clock. Public callers cannot set the clock, fault-inject, tick the scheduler or supply execution roots. The harness is not a permanent scheduler service. No promise of autonomous recurring execution is made.
- A native terminal success is insufficient on its own: the fixture receipt requires one native attempt, actual exit code zero, expected stdout, exactly one observed increment and exact output bytes. The receipt is committed only once; reads verify it against native state and bytes. It is explicitly non-admissible for production and is not a Stable Hub settlement receipt.
- E12 reconciles an independently completed native job after the disposable dispatcher dies before adapter receipt publication. It cannot resume arbitrary interrupted computation. The test kills the **dispatch process after the native script and native worker have completed**, not the running script. Uncertain, running or incomplete native work is not automatically replayed. A stale expected version is refused. No claim of generalized exactly-once external effects, running-job recovery, or automatic retry.

## Bound endpoints

| Contract | Functional binding and acceptance |
|---|---|
| E01 | Submit native scheduled script, close initiating HTTP service, execute in independent dispatcher, reconnect and observe same intention and one real effect. |
| E02 | Schedule native one-shot work, run a separate scheduler process before the due time, replace it and run after due; verify zero then one effect. |
| E12 | Dispatcher exits after verified native completion but before adapter receipt publication; fresh client reconciles once, without replay. |
| E13 | Inspect queued and terminal versions and retained native event history; deny another principal. Native running/uncertain status is reported conservatively as reconciling. |
| E16 | Concurrent submissions through two independent HTTP adapters, conflicting payload refusal, dispatcher loss around receipt commit, independently read immutable receipt. |
| E17 | Execute fixed pinned Python fixture via native script execution and verify stdout, exit code and output SHA-256. |
| S01 | List principal-scoped native job handles after API replacement; no list mutation. |
| S02 | List persisted one-shot schedules after scheduler/API replacement; verify due time. |
| P06 | Execute pinned fixture script with fixture approval, reject altered script identity. |
| P07 | Internal fixture principal invokes the existing scheduler; ordinary application principal denied. |

## Remaining execution contracts

| Contracts | Required next mechanism or reconciliation |
|---|---|
| E03, E04 | Recurrence and durable trigger/subscription semantics; incumbent scheduler capability analysis required. |
| E05, E06, E07 | Dependency-aware workflows, bounded concurrency and remote partition ownership. |
| E08, E09 | Cooperative checkpoint and true resume; stopping/restarting is not resume. |
| E10, E11 | Actual queued/running cancellation, terminal-state protection, retry classification and attempt policy. |
| E15 | Actual authorized Worker/SLH/SEH delegation, including existing paid-work gates. |
| S03, S04 | Versioned schedule modification and retirement without deleting existing job evidence. |
| S05 | Resumable event cursor and delivery contract. |
| S22 | Actual internal effect-commit authority; no fabricated settlement or public bridge. |
| P03–P05 | Real approval ownership and governed Conductor DNS/secret/SSL execution. |

Production authorization, dispatcher admission, current source reconciliation, durable general intent identity and arbitrary workload resource enforcement remain open. Do not mount these fixtures in the production dispatcher. Binding acceptance is independent of production admission.

## Run

From the Main Computer repository root, after applying BC02A/B/C/D and this patch:

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_backend_completeness_bc02b.py `
    tests/test_backend_completeness_bc02c.py `
    tests/test_backend_completeness_bc02d.py `
    tests/test_backend_completeness_bc02d2.py `
    --junitxml=runtime/reports/backend-discovery/BC02D2-unit.xml
python -u -m tools.backend_completeness_bc02d2 qualify --admit-disposable
```

`catalog` without qualification only enumerates bindings. Qualification reruns prior isolated BC02D drivers as well as all ten new scenarios, preserving the full 192-endpoint accounting. E114 remains blocked until managed availability and freshness are verified. Evidence is retained under `runtime/reports/backend-discovery/BC02D2`; prior driver evidence remains under BC02D. `BC02C --mode live --driver tools.backend_completeness_bc02d2_driver:create_driver --admit-disposable` may also be used for selected endpoints. A successful qualification exit indicates no executed driver failures, not all mandatory contracts accepted.

## Verified baseline

December 6 source export plus accepted BC02A/B/C/D patch files: 673 combined regression tests passed (658 retained + 15 new), ten new isolated live scenarios passed, ten prior isolated native scenarios passed. Three prior Game Editor cases are blocked by the missing game runtime in the export; the user's complete checkout previously passed them. Expected aggregate on that checkout, if those results reproduce: 24 defined bindings, 23 isolated live passes, 165 mandatory blocked, four conditional deferred, zero production bindings. Actual local catalog: 20 live passes, 168 mandatory blocked, four conditional deferred. No new service deployed.
