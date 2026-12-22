# Stable Hub Lab — local operator runbook

**Scope:** Windows 11 development workstation, a three-Hub local smoke cluster, and the separate Stable/Experimental FoundationDB crash lab. **No Mainnet/Testnet deployment, Coolify mutation, or on-chain payment is part of this procedure.** Run commands from the `main_computer` repository root, with the intended Python virtual environment active.

## The two labs are different

| Tool | Purpose | Processes / ports | Database |
| --- | --- | --- | --- |
| `python -m tools.stable_hub_lab.run_lab` | Start/check the three Stable smoke Hubs; run Worker-cycle regressions, integrated market, WebSocket, credit, and payout tests | **8870**, **8871**, **8872** by default | `.foundationdb/docker.cluster`, namespace `main-computer-hub-smoke` |
| `python -m tools.hub_crash_lab.run_lab` | Inject crashes into disposable Stable and Experimental Hub processes; verify committed/rolled-back FDB records | Stable **18870–18872**, Experimental **18970–18972** by default | Same local FDB *cluster file*, but a fresh **isolated namespace per trial** |

The smoke-cluster server and the smoke-cluster verifier are **two processes in two terminals**. `--verify-stress` does **not** start the Hubs. The crash lab starts and stops *its own* isolated Hub child processes; do not aim it at live Hubs.

## Preconditions and isolation

1. Open a terminal in the `main_computer` repository root. Activate the project's normal `.venv`; run commands from the repository root.
2. Ensure local FoundationDB is reachable using `.foundationdb/docker.cluster` and the Python FoundationDB client is installed. The smoke cluster expects FDB to exist; the crash runner can start/reuse the **known local Docker FDB coordinator** when its cluster file has the supported `docker:docker@127.0.0.1:<port>` format. Neither lab should reset an existing database. Do not substitute a production FDB cluster file.
3. Keep the development Hubs off ports **8870–8872**. If Main Computer itself is needed, start it with the supported switch:

   ```powershell
   .\start.bat --no-dev-hub
   ```

   The switch suppresses Main Computer's managed development Hub startup. It does **not** start the Stable Hub Lab. It does not deliberately tear down Docker Compose stacks. Do not run ordinary `start.bat` while the smoke cluster is using those ports.
4. Run the Stable smoke stress and crash fault campaigns **sequentially**, not simultaneously. They use separate HTTP ports and FDB namespaces but share a local FDB coordinator and machine resources. Start each phase with clean, identifiable Hub processes; never terminate an unknown process or delete FDB data to clear a port conflict.

### Optional: validate topology without starting anything

```powershell
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --validate-only
```

The checked-in topology describes `main-computer-smoke-hub`, namespace `main-computer-hub-smoke`, three `smoke-hub*` identities, and loopback ports **8870–8872**. It is intentionally **not** the `main-computer-dev-stable-hub` cluster.

## Identity contract compatibility for Patch 1 and Patch 2

Every Stable Hub must publish `contract.execution_authorization =
"durable-authorization-v1"` in `GET /api/hub/v1/hub-identity`. This is
separate from the WebSocket `hub.auth.accepted.execution_protocol` field:
the former is what the lab uses to reject an old or mixed cluster **before**
submitting requests. Missing identity metadata can make a newly launched,
protocol-capable test Hub look like a pre-Patch-1 Hub. Do not disable the
compatibility gate to bypass that failure; correct the advertised contract and
restart the smoke Hub processes after installing the change.

The regression `test_stable_hub_identity_advertises_durable_execution_protocol`
checks both the contract function and every generated Hub identity document.
Its failure must block local assurance. This identity-contract repair does not
change credit settlement or the Patch 2 recovery algorithm.

## Patch 2 — recover accepted work after an owner-Hub process dies

Patch 2 starts a survivor recovery loop on each running Stable Hub (15-second
scan cadence by default). Worker keepalives update a durable heartbeat; the
reconciler considers a live generation only after at least 90 seconds without
a heartbeat, then **rechecks the exact connection ID, lease epoch, cluster,
market generation, and hold ownership inside one FoundationDB transaction**.
It closes the expired owner/market entry, marks unfinished sessions failed,
and releases only verified unearned holds together. Committed charges and
Worker earnings are never refunded. `worker.pong` and terminal credit settlement
reject a fenced generation. Already-closed owners with still-open accepted
sessions are retried after a failed cleanup transaction.

A missing/ambiguous hold, a changed generation, or a database outage **must not**
result in a speculative refund. The next scan retries. The time-based lease
is a failure detector, not a mathematical proof of process death: prolonged
heartbeat loss or clock skew can make an otherwise functioning remote Worker
appear dead. Operational deployments must monitor heartbeat health and size
the timeout accordingly; it is deliberately much longer than the 10-second
Worker keepalive. Local server-start environment overrides:
`MAIN_COMPUTER_STABLE_HUB_RECOVERY_LEASE_SECONDS` (minimum 30 seconds, default 90)
and `MAIN_COMPUTER_STABLE_HUB_RECOVERY_INTERVAL_SECONDS` (minimum 5 seconds,
default 15). Every process in the cluster must be restarted after applying
the patch.

**First:** run the read-only/local regression gate:

```powershell
python -m pytest -q tests/test_stable_hub_crash_recovery.py tests/test_stable_hub_crash_recovery_lab_contract.py
python -m tools.stable_hub_lab.run_lab --verify-pathway-local --pathway-timeout 600
```

**Then run actual OS process-death testing in an isolated local namespace:**

```powershell
python -m tools.stable_hub_lab.crash_recovery --topology deploy/hub-topology/smoke-topology.json --timeout 110
```

This command launches three **new** local Hub processes with unused ports and
an unpredictable FDB namespace, establishes an authenticated accepted session
and a real durable held credit, force-kills **only the newly spawned Worker-owner
Hub process**, then waits for a different surviving Hub to detect and reconcile
its abandoned hold. It checks that the session failed, the hold was released
exactly once, the requester balance returned to its pre-reservation amount,
and no charge or earning was produced. It cleans up all child processes and
disposable wallet private-key files. **Never direct this command at Mainnet,
Testnet, or an existing smoke cluster.** It refuses non-loopback/non-smoke
input. Full execution requires your local FoundationDB cluster and Python
client; the offline regressions alone do not certify OS process death.

Output: `STABLE_HUB_CRASH_RECOVERY_PASS` or a failing exit code. Each run saves
its identity, logs and `report.json` beneath
`runtime/reports/stable-hub-crash-recovery/<run-id>/`. The report contains no
wallet private keys. If a process fails before recording a durable hold, that
run is not a valid recovery test and must be investigated, not counted PASS.

**Re-certification:** after the isolated process-death PASS, restart your
existing three-Hub smoke cluster and rerun `--verify-worker-cycle` and
`--verify-stress --verify-stress-runs 25`. This patch does **not** certify
actual Testnet deployment, bridge transactions, on-chain payout, or prolonged
network partitions; those require separate evidence.

## Part A — Stable Hub smoke and integrated stress

### Terminal 1: start the cluster and leave it running

```powershell
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --serve-cluster --check-after-start --startup-timeout 60
```

Do **not** close Terminal 1 after it says `Stable Hub cluster running. Press Ctrl+C to stop.` That process supervises all three smoke Hub child processes. `--check-after-start` verifies their identities and health before declaring the cluster ready.

**Required startup proof** (all three must succeed):

```text
Stable Hub cluster check: ok
  smoke-hub1 http://127.0.0.1:8870: ok cluster=main-computer-smoke-hub namespace=main-computer-hub-smoke ...
  smoke-hub2 http://127.0.0.1:8871: ok cluster=main-computer-smoke-hub namespace=main-computer-hub-smoke ...
  smoke-hub3 http://127.0.0.1:8872: ok cluster=main-computer-smoke-hub namespace=main-computer-hub-smoke ...
Stable Hub cluster running. Press Ctrl+C to stop.
```

### Terminal 2: independently verify the correct Hubs

```powershell
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --check-cluster --startup-timeout 60
```

Before sending test traffic, confirm **all three** report `ok`, the right `smoke-hub1/2/3` identities, and `main-computer-smoke-hub`. A successful HTTP `/health` response from a *different* Hub is **not** an acceptable result.

### Terminal 2: run 25 integrated stress iterations

```powershell
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --verify-stress --verify-stress-runs 25
```

**Live stress progress (October 27, 2026).** `--verify-stress` now prints
`STRESS_PROGRESS` messages to stderr immediately, rather than staying silent
until the complete campaign returns. Each iteration reports `run=N/25`, the
active phase, and elapsed seconds. A heartbeat (default every **5 seconds**)
prints `STILL_WAITING` with both phase and total elapsed time even when the
main thread is blocked inside FoundationDB-backed Hub HTTP operations, a
Worker WebSocket read, or payout settlement. A completed iteration prints
`PASS` or `FAIL` with its last phase and elapsed time; failure diagnostics
also include the exact iteration and phase. The final summary and assertions
are unchanged. These messages are diagnostic, **not** success evidence.

For more frequent progress and an optional capture to a local file:

```powershell
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --verify-stress --verify-stress-runs 25 --stress-progress-interval 2 2>&1 | Tee-Object -FilePath .\stable-hub-stress-progress.log
```

Use `--quiet-stress-progress` to suppress the live stream. `--json` keeps stdout
pure JSON and suppresses progress messages. The watcher changes **no** Hub
business logic, request deadlines, socket timeouts, or FDB transactions; it
only explains which step is waiting. `STILL_WAITING` is not proof of a deadlock.
If it repeats at one phase, preserve the lines and check the owner Hub's server
log before modifying timeouts or retrying a potentially billable operation.

The command exercises integrated market eligibility/rejection, Worker reconnection, session acceptance/completion/failure, reservations, charges, Worker earnings, and the lab's ledger invariants. It uses test actors and the smoke database namespace, **not** Captain's production/Testnet credit balance.

**Market isolation after the October 26 Worker-cycle regression:** Each stress
iteration generates a unique `stable_stress_*` capability, and **each connection
generation within that iteration** additionally has a distinct `*_first` or
`*_reconnect` capability. Its signed Worker offer advertises both the run and
generation capabilities. Every Captain request requires the appropriate pair,
including the deliberately underpriced rejection probe after reconnect. On authentication,
the lab checks the Hub's echoed connection ID, wallet account, price, and
capabilities. Every accepted `hub.work.offer` must carry this exact request ID,
scenario capability, and the Hub-issued connection ID for the socket that
received it. This prevents an older, cheaper `python`/`echo` Worker left in the
durable smoke market from silently satisfying the test. Generation isolation
also prevents work intended for the reconnected socket from selecting an older
same-run socket whose close transaction has not yet committed. It does **not**
weaken market eligibility or prove that a crashed Hub will retire orphan leases.

The local regression `test_integrated_stress_isolated_from_stale_cheaper_market_worker`
creates a lower-priced **live directory record with no socket** and verifies
that the new stress session still executes using its own authenticated Worker.
The complementary regression
`test_integrated_stress_reconnect_cannot_select_retiring_same_run_socket`
freezes closure of the first connection and makes its still-live directory
entry cheaper than the new connection. The original run-only isolation fails
this test (wrong connection selected, Worker offer times out); generation
isolation passes while retaining the Hub's ownership restrictions. Both tests
are part of `--verify-worker-cycle-local` as well as the integrated stress suite.
On a successful stress campaign, require the additional proof
`reconnect generation market isolation: yes`.

**Pass criterion:** `Stable Hub integrated market stress runs: ok`, `Runs: 25/25 ok`, `all runs ok: yes`, `long-running stable golden path: yes`, and **zero invariant violations**. A successful 25-run campaign has produced an illustrative aggregate of 100 requests, 75 accepted sessions, 50 completed, 25 failed, 75 holds, 50 charges, and 50 Worker earnings. The exact counts depend on the implemented workload; use the tool's PASS and invariants as the authoritative gate.

For machine-readable evidence, append `--json`. Do not treat a failed prerequisite or an incomplete run as 25 successful iterations.

### October 2026 Worker functional-test regression gate

The browser-connected Testnet Worker functional test passed after discovering **two
independent failure classes**: an outdated 1.024-credit offer excluded the Worker
from a request capped at 1 credit (`worker_not_live`, HTTP 409), and a Captain
with 0.976 available credits could not reserve 1.024 credits (HTTP 402). The
Worker's successful 0.512-credit ACK cycle subsequently proved real execution.
Stable Hub Lab must preserve *all* of those distinctions rather than accepting
"WebSocket connected" as proof that paid work can proceed.

**Run the targeted offline regressions first (no smoke Hubs required):**

```powershell
python -m tools.stable_hub_lab.run_lab --verify-worker-cycle-local
```

This runs the in-memory Hub HTTP/WebSocket market refresh,
price-ceiling rejection, successful completion, and disconnect-refund scenario;
the separate HTTP **402** insufficient-funds scenario (0.976 available versus
1.024 required) with no hold/charge/earning; the non-loopback/Testnet
fail-closed guard; and the atomic FoundationDB-store fault-injection regression
for Worker disconnect. Require `Stable Hub Worker cycle local regressions: ok`
and all listed regression cases passing. The injected crash test checks rollback before commit through
an FDB-compatible test store; it is **not** an operating-system process kill.

**Then, with the smoke cluster still running in Terminal 1, run the live local
Hub campaign from Terminal 2:**

```powershell
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --verify-worker-cycle --startup-timeout 20
```

`--verify-worker-cycle` automatically re-runs its local regression gate
before sending any smoke-cluster traffic. A failed preflight prevents the live
campaign. It connects an actual WebSocket Worker and authenticated requester to
the **local** Hub network, using throwaway development wallets and a unique
market capability to avoid matching another Worker. It exercises, in order:

1. Hub acknowledgment of the original **1.024**-credit ring-3 offer; HTTP **409**
   for a 1-credit maximum, with no credit movement.
2. Graceful Worker closure waits for `hub.worker.closed` only **after** the
   owner/market closure transaction has committed. The same wallet then
   registers a fresh authenticated connection with a **different Hub-issued
   connection ID**, acknowledging the new **0.512**-credit offer.
3. HTTP **409** for an intentionally too-low 0.5-credit maximum; no credit
   movement. This proves price matching is a constraint, not a liveness test.
4. An exactly priced **0.512**-credit Captain request: offer on the correct
   Worker's socket, matching request/session/run IDs, successful Worker result,
   exactly one charged hold and one Worker earning.
5. A second accepted request deliberately abandoned by sending `worker.close`.
   Before closing the TCP socket, the harness requires `hub.worker.closed` for
   the exact connection with `settled_sessions=1`. Only then does it require
   terminal failure, released hold, **no second charge or earning**, zero
   additional held credits, and the same available/spent totals as immediately
   after successful work. A deferred database cleanup returns an error instead
   of a false commit acknowledgment; actual process death is certified
   separately by the isolated crash-recovery lab.

The CLI prints a proof item per condition. **Every proof must be `yes`** and the
summary must say `Stable Hub Worker cycle regressions: ok`. Capture the JSON
result for review by adding `--json`; it includes request/session IDs and the
before/after account amounts. This campaign can expend **0.512 development
credits per invocation** and return 0.512 held credits for the abandoned
request. It does not spend or bridge real Testnet credits. It **refuses**
non-loopback Hub URLs or Testnet/Mainnet topology; never point it at deployed
Hubs. It requires at least 1.024 available *local dev credits* to exercise both
acceptances concurrently; a new local dev account receives the normal dev
starting balance when its first request is accepted. It does not auto-fund a
previously depleted lab wallet. If funds are insufficient, rotate to a new
throwaway **local dev** wallet rather than modifying the credit ledger.

These are independent from the existing 25-run `--verify-stress` campaign:
that stress exercises payout claim, settlement, bridge idempotency, reconnect
handoff, and general accounting; the new campaign specifically catches the
price/connection-registration, 402/409 distinction, and disconnect-held-credit
regressions uncovered by the browser Worker. **Run both**, not one instead of
the other.

### After the stress run

Keep Terminal 1 up only while additional **smoke-cluster** checks are needed. Stop it with **Ctrl+C** when finished and confirm its children exit. Do not mistake a subsequent `connection refused` for a regression if the cluster has intentionally been stopped.

## Part B — FoundationDB crash/failover campaign

Run this phase when the smoke stress phase is finished. The crash runner checks the Stable source fingerprint and runs its baseline tests, then launches **lab-owned** Hub processes on different ports with isolated FDB namespaces. It deliberately kills those processes; do not point it at deployed services. Its local-only policy refuses non-loopback addresses and unexpected port occupants. The supported local Docker FDB coordinator may be started/reused, never reset.

Each command below runs against the local `.foundationdb/docker.cluster` file. Execute **one command at a time**. A PASS in one mode does not certify another mode.

### 1. Baseline regression gate

```powershell
python -m tools.hub_crash_lab.run_lab --hub both --mode baseline --cluster-file .foundationdb/docker.cluster
```

Expect `Stable/Experimental crash lab: PASS` and `phase: baseline`. This also runs automatically as a preflight for other modes.

### 2. Restart durability: 10 rounds per lane

```powershell
python -m tools.hub_crash_lab.run_lab --hub both --mode restart --rounds 10 --cluster-file .foundationdb/docker.cluster
```

Verifies completed-session accounting is preserved over process restarts. This is **after completion**, not a crash during an unfinished Worker result.

### 3. Post-commit/in-flight fault injection: both hold and charge

```powershell
python -m tools.hub_crash_lab.run_lab --hub both --mode inflight --fault both --rounds 10 --cluster-file .foundationdb/docker.cluster
```

`--fault both` exercises **reserve** and **charge** for each selected Hub lane. The crash occurs after the target FDB commit but before the handler responds. Expect PASS in each lane/fault entry; committed financial records must survive exactly once.

### 4. Precommit rollback: both hold and charge

```powershell
python -m tools.hub_crash_lab.run_lab --hub both --mode precommit --fault both --rounds 10 --cluster-file .foundationdb/docker.cluster
```

The process is killed while the transaction is still active. The interrupted hold/charge and earnings must **not** appear as committed records after restart.

### 5. Claim and batch settlement idempotency

```powershell
python -m tools.hub_crash_lab.run_lab --hub both --mode settlement --fault both --rounds 10 --cluster-file .foundationdb/docker.cluster
```

**Important:** Settlement requires `--fault claim`, `--fault batch`, or `--fault both`. Omitting it uses the generic default `charge` and fails **before** running settlement tests with `Settlement mode needs --fault claim, batch or both`. This is a command/configuration failure, **not** a payout failure. Successful settlement-fault runs verify durable, idempotent claim/batch obligations, **not an on-chain payout**.

### 6. Surviving-Hub failover

```powershell
python -m tools.hub_crash_lab.run_lab --hub both --mode failover --fault charge --rounds 10 --cluster-file .foundationdb/docker.cluster
```

After a charge commits, a peer Hub must read that record while the owner is still dead. The lab then restarts the owner and checks preservation. Optionally rerun with `--fault both` to include **reserve**; the Experimental legacy hold-list endpoint is unavailable, so reserve verification there uses direct FDB evidence rather than the same peer HTTP proof.

**PASS condition for each crash command:** `Stable/Experimental crash lab: PASS` and PASS for the requested Stable and Experimental lanes/faults. A partially completed round or a healthy restart alone is insufficient. If a mode fails, preserve its evidence and fix that failure before moving on to deployment decisions.

### Locate evidence

- Latest crash summary: `runtime/hub-crash-lab/last-run.json` (**overwritten** by each mode).
- Detailed per-run evidence: `runtime/hub-crash-lab/<run_id>/` (logs, trial markers, event reports, isolated topologies).
- Stable smoke verification results: displayed by `--verify-stress`, or available as JSON with `--json`. Keep the console output or save JSON before changing the test environment.
- Supporting implementation: `tools/stable_hub_lab/run_lab.py`, `tools/hub_crash_lab/run_lab.py` and `tools/hub_crash_lab/README.md`.

## Known failures and what to do

| Symptom | Meaning | Safe response |
| --- | --- | --- |
| `WinError 10061` posting to `127.0.0.1:8870` | `--verify-stress` connected to no listening Hub | Start `--serve-cluster` in **Terminal 1**, leave it running, check identities from Terminal 2, then rerun. |
| `smoke-hub2` identifies as `dev-hub1` / `main-computer-dev-stable-hub` | Another development Hub owns the expected port | Do not mix clusters. Start Main Computer with `--no-dev-hub`, stop only **known managed processes**, and restart/check the smoke cluster. Do not delete FDB data. |
| All three `/health` requests time out | Smoke Hubs are unavailable or unresponsive (not proof of an accounting regression) | Stop concurrent heavy lab workloads, inspect Terminal 1, then cleanly restart the **smoke lab** and rerun `--check-cluster`. |
| `bad_wallet_address` or `Paid overflow needs a valid connected wallet address...` during MSK test | Validation reached a route or implementation that rejected its request; previously observed with wrong-Hub routing | Check each Hub's `/api/hub/v1/hub-identity` via `--check-cluster` **before** changing wallet tests. If all identities pass and error persists, investigate the MSK handler. |
| `Settlement mode needs --fault claim, batch or both` | Incorrect CLI arguments; settlement did not run | Rerun with `--fault both`. |
| Crash lab port already occupied | A lab fault-injection port is not isolated | Identify the occupying process. Do not kill arbitrary processes; let the runner refuse instead of mixing services. |
| `worker_not_live` (409) while Worker socket is connected | The market may have a stale offer, insufficient ring/capability, or a price ceiling below the advertised amount | Run `--verify-worker-cycle`; inspect authenticated `hub.auth.accepted.market` **and** the Hub-issued connection ID, not just WebSocket state. |
| `worker_owner_not_local` (409), `worker live session closed before accepting work`, during 25-run stress | A market lease was selected, but its live socket did not accept the offer. The selected connection may be another run's stale Worker or the retiring first connection from this run. | Compare the expected connection ID printed by the harness with `owner.connection_id` in the 409 response. If different, check both run and connection-generation capabilities (`*_first` versus `*_reconnect`), and require `reconnect generation market isolation: yes`. If they match, investigate actual live-socket lifecycle in Terminal 1, not the market isolation. Never weaken ownership checks. |
| `requester_funds_unavailable` (402) with an eligible Worker | Funds cannot be reserved even though market selection succeeded | Run `--verify-worker-cycle-local` for the insufficient-credit gate. Inspect actual available/held/spent records; do not refund without session evidence or raise an external bridge cap. |
| Worker reconnects but Hub echoes the previous offer | New UI settings were not republished at authenticated registration | Require the old/new price and distinct connection IDs in `--verify-worker-cycle`; fix publication/registration, not Captain price by guess. |
| Closed Worker still has an unfinished held-credit reservation | Disconnect settlement is missing, delayed, or failed | Require the abandoned-session terminal failure and released hold in `--verify-worker-cycle`, plus atomic precommit rollback in the local gate. |
| Offer acceptance 409 or 504 on stress reconnect | If expected and selected connection IDs differ, an old connection was eligible; if they match, the intended Worker or dispatch path failed | First compare the exact IDs, Hub, market generation, and elapsed time. The harness has separate dispatch deadlines and generation-specific capabilities. Examine socket termination logs when the IDs match; do not change timers based on mismatched IDs. |
| Stress PASS but accounting fix still uncertain | Golden-path tests may not cover a new crash boundary | Add an explicit crash injection at that boundary; do not overstate certification. |

## What a green lab does—and does not—certify

**Stress deadline regression (October 2026):** the integration harness formerly reused `--startup-timeout` (default 10 seconds) as both the Captain POST timeout and the Worker WebSocket offer-read timeout. That is not a valid bound for the full remote Hub selection/dispatch/offer handshake, and was equal to the Hub's own 10-second worker-acceptance window. A slow FDB operation could make the *test client* close first, yielding HTTP 409 `worker_owner_not_local`. The stress client now uses at least 30 seconds or three times the setup timeout for the dispatch/read and HTTP POST phases, checks for early Hub refusals every 250 milliseconds, and records `work.offer.received` elapsed time and the exact Hub-issued connection ID. The console summary now displays the longest offer wait, and an unsuccessful 25-run campaign identifies the failed run number. The in-memory delayed-selection regression forces dispatch past the shorter setup deadline without spending any Testnet credits. This prevents a lab-induced socket closure; it does **not** exempt any real Hub socket-lifecycle error from investigation. If a 409 persists, compare the failure's connection ID and elapsed time with the owner Hub's `worker live-session ended` log reason.

**Reconnect-generation regression (October 26, run 18/25):** the stress
harness originally created one unique capability for a whole iteration but
reused it on both Worker connections. The first connection is closed and a new
connection opens on another Hub. Because closing its owner/market records is
asynchronous with respect to the test client, the old connection can remain
listed as `live` while the new request is submitted. With equal capabilities,
the deterministic market may select the older connection, then fail during
offer acceptance. This is a different mechanism from the dispatch deadline.
The lab now uses two capabilities per generation and verifies the correct
generation on every offer. The local regression deliberately holds the first
close transaction and discounts its old market price to deterministically
reproduce the original misrouting, without touching the durable smoke ledger.
It certifies the **lab's traffic isolation**, not guaranteed crash recovery of
old leases. Repeated unretired records would still require Hub cleanup work.

**Green Worker-cycle regression gate** supports the explicit offer/price refresh, market rejection, successful paid work, ordinary disconnect refund, and local precommit rollback checks listed above. It does **not** emulate browser wallet/RPC/MSK signing UX, assert deployed Hub version, or reconcile real Testnet credits. **Green smoke stress** supports normal integrated routing, market selection, session accounting, payout invariants, and Worker reconnection under the tested traffic. **Green crash modes** support only their listed commit/rollback/restart/failover boundaries, with the proof in each report.

**October 2026 disconnect/credit-hold change (current source):** `close_worker_connection_and_settle` now uses **one shared-store atomic transaction** to close the Worker owner and market record, fail unfinished accepted sessions, and release their unearned credit holds. `test_worker_close_and_hold_release_are_one_fdb_commit_with_crash_rollback` injects an exception after the transaction's writes but **before commit**, verifies no partial owner closure/hold release persisted, then verifies one committed cleanup and idempotent repetition. The new `--verify-worker-cycle` network campaign also observes an unfinished accepted session's release on ordinary WebSocket closure.

**Remaining limit:** the current crash lab modes do not inject a real process kill during this *specific* disconnect transaction, nor prove that a Hub killed **before it can begin any disconnect cleanup** will recover the orphaned live-session lease and release its hold after restart/failover. That is a separate recovery gate. Do not infer it from either the atomic unit test or 25/25 normal stress. A future process-kill scenario must use lab-owned Hubs/FDB namespace, distinguish precommit rollback from postcommit idempotence, and require terminal session/account reconciliation after restart without double charge or earning.

Finally, these local labs do **not** reconcile legacy Testnet credit holds, mutate a deployed Coolify Hub, certify cross-Hub takeover of unfinished Worker execution, or broadcast blockchain settlements. Deployment and existing-ledger repair require separate authorized procedures.

## Quick command checklist

1. If running the Main Computer app, use `.\start.bat --no-dev-hub`.
2. **Terminal 1:** `--serve-cluster --check-after-start --startup-timeout 60`; leave running.
3. **Terminal 2:** `--check-cluster --startup-timeout 60`; require all three smoke identities.
4. **Terminal 2:** `--verify-worker-cycle-local`; require every test pass (seven in the updated gate), then `--verify-worker-cycle --startup-timeout 20`; require every named proof and successful economic cleanup.
5. **Terminal 2:** `--verify-stress --verify-stress-runs 25`; require 25/25 and zero invariant violations.
6. Stop smoke-cluster processes cleanly; run `baseline`, `restart`, `inflight --fault both`, `precommit --fault both`, `settlement --fault both`, `failover --fault charge` sequentially in the crash lab.
7. Review `last-run.json`, preserve per-run evidence, and verify **newly introduced fault boundaries** separately before deployment.

## Whole-path assurance gate and remaining blockers (October 27, 2026)

The functional browser pass and 25/25 smoke stress campaign do **not** certify every
Hub transition. Run the broader offline battery to check the existing MSK,
transport, market, handoff, execution, credit, settlement, and crash-harness
test suites before claiming broader regression readiness:

```powershell
python -m tools.stable_hub_lab.run_lab --verify-pathway-local --pathway-timeout 600
```

Each text-mode lane now prints `running` followed by `pass` or `fail`
as it finishes; if a suite stalls, the last printed lane identifies which
subprocess to investigate. JSON output remains machine-readable without
progress lines.

An initial October 27 assurance run exposed legacy-test mismatches (client
Worker ID versus Hub-issued `conn_*`, old hold transaction names, and timeout
retry expectations) plus an omitted helper in an AST-extracted WebSocket test.
The updated tests preserve authenticated connection binding and exact-charge
checks. The insufficient-funds scenario is intentionally named
`rejects_after_acceptance`: today's Hub checks the hold after Worker acceptance,
not before the offer. **No unpaid-execution prevention is certified.**

This gate fails closed for any failing, missing or timed-out lane. It always
reports `full_pathway_certified: false`: accepted-session owner-process death,
fast Worker terminal results before the durable paid acceptance record,
and work beginning before the credit hold are **not yet hardened and certified**.
Consult `pretty_docs/stable-hub-pathway-assurance.md` for the evidence matrix,
the required process-kill and protocol-order tests, and the order of follow-up
repairs. Do not describe an offline green gate as a Testnet or on-chain payout
pass, and do not automatically refund a stale hold without durable proof.


## Patch 1 (October 27, 2026): Durable execution authorization

The Stable Hub Worker work-cycle contract now uses two stages. This is a
**coordinated Hub + Worker protocol change**, not a harness-only patch.

1. On `worker.auth`, the Worker must advertise
   `execution_protocol: durable-authorization-v1`. Older Workers are rejected
   with `worker_execution_protocol_unsupported` rather than being allowed to
   compute before payment. The Hub confirms its protocol in `hub.auth.accepted`.
2. `hub.work.offer` is now **preparation only**. It identifies the request,
   run and session, sets `execution_authorization_required: true`, and contains
   only `work: {execution_authorization_pending: true}`. The actual task payload
   is deliberately withheld from the preparation frame.
3. `worker.work.accepted` confirms willingness; it **does not** permit
   execution. Worker runtime stages the offer, with no local executor thread,
   streamed output, or side effects.
4. The owner Hub atomically creates the payment hold and accepted-session
   record in FoundationDB. Failed reservations, including HTTP 402, never
   release the task or send execution authorization. A nontransactional local
   test store uses explicit hold release if acceptance recording fails.
5. Only after that transaction completes does the owner Hub send
   `hub.work.authorized` containing the exact session, request and run IDs and
   full task payload. The authenticated Worker checks these fields against its
   pending offer, rejects duplicate/mismatched authorization, and then begins
   computation. The Hub also verifies that this same WebSocket received the
   authorization before accepting terminal messages.
6. Terminal success/failure remains idempotent and controls charging or
   releasing the original hold. If the authorization send fails, the Hub
   retires the connection and attempts atomic hold/session cleanup.

**Proofs added:** deferred computation without authorization; wrong/duplicate
authorization; close-before-authorization; premature result without an accepted
session and no charge; failed credit reservation with no authorization;
session-record failure with hold release; cross-Hub handoff; and concurrent
local stress where multiple preparations and authorizations can interleave.

Run:

```powershell
python -m pytest -q tests/test_worker_live_session_local_ai_execution.py tests/test_stable_hub_hardening.py
python -m tools.stable_hub_lab.run_lab --verify-worker-cycle-local
python -m tools.stable_hub_lab.run_lab --verify-pathway-local --pathway-timeout 600
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --verify-worker-cycle
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --verify-stress --verify-stress-runs 25
```

**Deployment sequencing:** Update both the Stable Hub servers and Worker app
from the same patch before repeating the live browser acceptance. Restart all
running Hub services and the local app server; old Worker WebSockets must
reconnect. Do not rerun the paid Testnet work cycle until the local gate and
smoke cluster pass. The experimental EXP Hub has an independent pre-reservation
path and retains its existing offer behavior; its client is intentionally
allowed to use that already-funded legacy contract.

**Still not certified:** crash of the owning Hub after the hold commit but
before cleanup; repeated FoundationDB cleanup failure; deployed-version
parity and on-chain settlement. Those are Patch 2 and deployment-certification
responsibilities. Passing this patch does not establish full pathway
certification.

**Graceful disconnect close-commit acknowledgment (October 27):** The lab no
longer sends `worker.close` and immediately tears down TCP before determining
whether the Hub received and committed cleanup. Stable Hub responds with
`hub.worker.closed` only after the atomic owner/market closure and release of
unearned holds commit. The acknowledgment includes the Hub-issued
`connection_id` and number of sessions settled. The harness requires zero for
the old-price socket and exactly one for the deliberately abandoned session.
An unmatched generation or FoundationDB cleanup error is not certified as a
normal disconnect. `test_graceful_worker_close_ack_waits_for_durable_cleanup`
blocks the cleanup before commit and proves no acknowledgment is emitted early.
This handshake is optional for other clients that disconnect abruptly; it does
not replace Patch 2's lease-expiration recovery or its destructive process-kill
proof. An intermittent `session never became failed` before this change does
not, by itself, demonstrate a permanent stranded hold; after this change the
missing commit acknowledgment is reported explicitly rather than hidden by
continuation polling. Restart all smoke Hubs after applying the protocol-side
change.


## Ring 3 economic trust model — deterministic offline experiment

```powershell
python -m tools.stable_hub_lab.run_lab --ring3-trust-model
python -m tools.stable_hub_lab.ring3_trust_model --json
python -m pytest -q --confcutdir=tests tests/test_stable_hub_lab_ring3_trust_model.py
```

No Hub startup, wallets, database, model inference, network or chain operations
are required. The standalone module also works without Hub dependencies.
Reports go to `runtime/reports/stable-hub-lab/ring3-trust-model/<content-sha256>/report.json`;
identical inputs yield identical report contents. `PASS_MODEL` means only that
all deterministic fixture assertions passed, not that real Hubs or the bridge
implement these mechanisms. The experiment is a separate mode; do not combine
it with live lab flags.

The modeled purchasing Agent can report distrust of an account bound to a
specific work receipt. The modeled shared Hub state blocks withdrawals across
Hub labels and account keys, retains pending payouts, and rejects new work
while under investigation. Ring 0 alone adjudicates. A verified correct result
clears the case and earns reputation and credits; a verified incorrect result
is invalid work, not automatically fraud. An independently established false
execution claim confiscates the simulated bridge balance once and suspends the
account. Outstanding assignments are reserved until adjudication; the model
refunds the reserved payout for invalid/fraudulent work and does not pay a
suspended account. Clearing one investigation cannot release another hold.
Unknown evidence leads to abstention and an unresolved hold, even if every
reviewer agrees. Self-review and duplicate-account reviews do not count.

The premium experiment uses a capped integer function of verified key history
and current bridge collateral, bounded by the requested payout. Collateral is
economic exposure, not truth, competence, or Ring 0 authority. The model
conserves credits across bridge balances, reserved payout, requester budget,
withdrawals and confiscation. The full-balance pre-settlement withdrawal lock,
full confiscation, refund rules and premium are provisional lab policies, not
production decisions.

Independent execution observations and the exact-answer predicate are host-owned
fixtures. No claim is made that live model execution can be independently
observed, that real signatures or shared FDB accounting are enforced, or that
arbitrary Byzantine populations can be detected. The actual evidence protocol,
review/appeal deadlines, bridge accounting integration and authority boundaries
remain open. A majority vote is never sufficient to confiscate credits.

### WEC02 — persistent Byzantine economic population

```powershell
python -u -m tools.stable_hub_lab.run_lab --ring3-trust-population
python -u -m tools.stable_hub_lab.ring3_trust_population --rounds 1000 --seeds 62028417 62028418 62028419 --sweep
python -u -m tools.stable_hub_lab.ring3_trust_population --audit-pct 0
python -u -m tools.stable_hub_lab.ring3_trust_population --audit-pct 100 --hostile-pct 90
python -u -m tools.stable_hub_lab.ring3_trust_population --audit-pct 100 --evidence-pct 0
python -m pytest -q --confcutdir=tests tests/test_stable_hub_lab_ring3_trust_model.py tests/test_stable_hub_lab_ring3_trust_population.py
```

WEC02 requires WEC01. It reuses its in-memory account hold, key history,
quote, withdrawal, adjudication, confiscation and conservation machinery.
One demand per tick; persistent balances, key histories and cases within each
run. Audit selection occurs after submission; reviewed jobs are held for the
configured delay. A case with unavailable independent evidence remains held.
Unaudited work is paid without verified reputation; withdrawn earnings cannot
be recovered in this model. Every audited job incurs synthetic audit and
review resource costs (reported separately from the conserved credit ledger).
A bad answer after honest execution does not imply fraud. Correct-looking
fraud can pass output review. Colluding reviewers can falsely accuse or
endorse, but cannot adjudicate. A failed economic strategy is a measurement,
not a simulator assertion failure.

The default is 20 accounts, 25% hostile, 10% audit, 100% conclusive evidence
when audited, 1,000 demand ticks, 100 initial collateral per account, base
payout 10, requested premium 5, execution cost 6, audit cost 10, review cost 1,
three-tick audit delay, 20% exploration and 20% hostile withdrawal probability.
Hostile accounts alternate between always-cheating and intermittent types;
intermittent cheating probability defaults to 50%. The honest incapable
subset produces incorrect results with 50% probability. Population shares
are rounded down to whole accounts. The WEC01 premium is additionally capped
at half base payout. `--help` lists the adjustable parameters. The sweep
covers seven hostile shares (0,10,25,33,50,67,90), six audit rates
(1,5,10,25,50,100), uniform/base-price control and provisional trust selection.
Use separate zero-audit control. One report contains all selected seeds and
policies. Every nonzero hostile-share run also runs a paired counterfactual
with execution fraud disabled but the same population, reviewer behavior,
withdrawal rule, costs and seed. Trajectories can diverge; this measures a
population-level intervention, not a unilateral deviation or a causal effect
of collateral alone. The uniform control changes both selection and pricing.

`honest_advantage` compares mean net wealth across different actor groups;
`paired_honest_counterfactual.honest_gain` compares the hostile cohort with its
own no-execution-fraud counterfactual. Net wealth counts frozen principal and
withdrawn credits, excludes pending earnings, and subtracts starting capital
and modeled execution cost. Liquid wealth excludes frozen principal. Reports
include per-account detection latency (ticks since first fraudulent job),
undetected actors, fraudulent payouts, withdrawals, blocked work, unresolved
holds, collateral confiscations and audit resource costs. Reports are under
`runtime/reports/stable-hub-lab/ring3-trust-population/<content-sha256>/report.json`.
`PASS_MODEL` means accounting and fixture safety assertions hold; it does not
mean honesty is profitable, all fraud is detected, or production is secure.

No real evidence acquisition, delayed post-settlement dispute recovery,
paid verifier settlement, Sybil-resistant identity, real Hub/bridge mutation,
collateral calibration or production authorization is implemented. Evidence
availability is a seeded variable; available fixture evidence is assumed
correct. These limitations are essential to interpreting Byzantine results.

### WEC03 — collateralized exposure and verification bakeoff

Requires WEC01 and WEC02. The canonical offline entry point runs six policy
variants with the default seed. The WEC02 baseline calls the unchanged
`run_population` function, not a reimplementation.

```powershell
python -u -m tools.stable_hub_lab.run_lab --ring3-trust-exposure
python -u -m tools.stable_hub_lab.ring3_trust_exposure --rounds 1000 --seeds 62028417 62028418 62028419 --sweep
python -u -m tools.stable_hub_lab.ring3_trust_exposure --rounds 10000 --hostile-pct 90 --audit-pct 10 --policies baseline combined
python -u -m tools.stable_hub_lab.ring3_trust_exposure --rounds 1000 --audit-pct 100 --evidence-pct 0 --policies baseline combined
python -u -m tools.stable_hub_lab.ring3_trust_exposure --rounds 1000 --hostile-pct 90 --policies combined --individual --betrayal
python -m pytest -q --confcutdir=tests tests/test_stable_hub_lab_ring3_trust_model.py tests/test_stable_hub_lab_ring3_trust_population.py tests/test_stable_hub_lab_ring3_trust_exposure.py
```

Policies: `baseline` (WEC02), `reserved` (account-wide exposure reservation,
scoped audit), `matured` (reserved plus deferred unaudited settlement),
`adaptive` (reserved plus exposure-pressure audits and retries), `qualified`
(adaptive plus qualification assignments), and `combined` (qualified plus
maturation). The baseline-to-reserved comparison changes ordinary audit scope
as well as reservation; this is not a clean single-variable causal estimate.
The remaining variants allow incremental comparisons. The sweep runs four
hostile shares (0,25,50,90), four random audit rates (1,5,10,25), and six
policies per seed. Separate zero-audit, full-audit, evidence-outage and betrayal
controls are available. `--help` lists the parameters.

Default experimental assumptions: two credits reserved per credit of payout,
30-tick risk window, ten-tick unaudited payout maturity for maturity variants,
10% qualification assignment rate, two independent evidence attempts, and
five verified jobs before a hostile key is eligible to betray in the optional
betrayal experiment. These are not production settings. Qualification uses
observable audit/assignment counts, not hidden actor roles. Ordinary audit
selection follows submission; pressure audits revisit outstanding risk,
including previously paid receipts. No verified reputation is earned merely
by waiting for maturity. Retrospective evidence records carry zero payout to
prevent a second payment. Expiry releases only unaudited risk and does not
establish execution correctness. There is no retrospective check after expiry.
An unresolved selected audit retains exposure and any unpaid compensation;
ordinary evidence unavailability does not freeze the whole account. A
conclusive independent contradiction triggers an account-wide hold before Ring
0 adjudication. Votes alone do not authorize confiscation. WEC01 confiscates
the remaining bridge balance on proven fraud; WEC03 cancels other outstanding
unpaid jobs on suspension. The hold and verdict occur in the same simulated
tick when conclusive evidence arrives. No live authority or appeal protocol is
modeled. Collateral is shared across keys and Hubs in the fixture; it is an
encumbrance within bridge balance, never an additional balance. Withdrawals
cannot consume reserved collateral. At every demand tick the active risk
records must reconcile to the reservations and the WEC01 credit ledger.

`fraud_paid` is gross historical payout, not necessarily withdrawn proceeds.
`uncovered_fraud_payout_bound` sums the positive per-account difference between
gross fraudulent payout and confiscated credits. It measures monetary coverage
only, not exact clawback, restitution, or harm; unavailable for WEC02 baseline.
`--individual` reruns each hostile account separately with execution fraud
disabled while holding the other modeled behavioral rules fixed (not available
for baseline). `--betrayal` enables delayed dishonesty after verified history
and omits the baseline, which lacks that control. Net wealth excludes pending
payouts and includes reserved principal; final active risk is reported rather
than artificially matured after the experiment. Audit costs charge scheduled
attempts, even if cancelled after suspension; modeled external costs are not
ledger debits. The report includes expired exposure, blocked withdrawals,
retrospective audit counts, account-level outcomes, and outstanding reservations.
A complete independent-evidence outage eventually exhausts available economic
capacity; scoped audits mitigate immediate paralysis but do not solve it.

Reports: `runtime/reports/stable-hub-lab/ring3-trust-exposure/<sha256>/report.json`.
`PASS_MODEL` asserts deterministic accounting and safety conditions only. All
execution truth remains host-owned synthetic evidence. No production bridge,
worker, settlement, network, verification authority, or identity changes.

## WEC04A — Mock completion verification cascade

`python -u -m tools.stable_hub_lab.run_lab --ring3-verification-cascade`

Standalone: `python -u -m tools.stable_hub_lab.ring3_verification_cascade --rounds 1000 --seeds 62028417 62028418 62028419 --sweep`

This is an offline experimental instrument, not a production verification or
settlement mechanism. WEC01–03 remain unchanged. Each synthetic completion has
an evaluator-only label (valid, incorrect, incomplete, contradictory, integrity,
unsupported or execution). The routing policy receives no label. Mock adapters
use labels to generate assumed detection signals; no real text is classified.

The `Verifier.inspect(Completion) -> Observation` protocol is interchangeable.
`EvidenceProvider.verify(Completion) -> Evidence` is a separate trusted fixture
boundary. Model scores cannot grant authority or clear previous suspicion. Any
critical item must be independently verified; evidence unavailability defers it.
An unverified low-risk result is advisory only. No account can be confiscated by
model judgment. The lab does not yet enforce advisory isolation in a real Agent.

Compare sentinel-only, selective cascade, all-model screening, and verify-all.
Shadow execution evaluates all models on all fixtures and records per-class and
joint flag patterns separately from operational cost. Configure correlation,
evidence availability, random audits and deeper screening via CLI. The
`--profiles` option accepts a JSON array of three entries in stage order, each
with `name`, `recall` (six probabilities in the order printed by DIMENSIONS:
incorrect, incomplete, contradictory, integrity, unsupported, execution),
`false_alarm`, `abstain`, and integer `cost`. Default probabilities and costs
are hypotheses only. Evidence is modeled as perfectly correct when available.
`--hostile-pct` is improper completion prevalence, not hostile account fraction.

Reports: `runtime/reports/stable-hub-lab/ring3-verification-cascade/<hash>/report.json`.
`PASS_MODEL` means accounting and authority-boundary checks passed under the
fixture assumptions; advisory misses are measured explicitly and do not count
as proof of security. WEC04A does not integrate this decision into the economic
ledger or production Agent. Model-independent downstream containment remains a
separate qualification requirement.

## WEC04B — Adaptive mock verification cascade

`python -u -m tools.stable_hub_lab.run_lab --ring3-verification-adaptive`

Standalone: `python -u -m tools.stable_hub_lab.ring3_verification_adaptive --rounds 1000 --seeds 62028417 62028418 62028419 --sweep`

WEC04A remains the unchanged control. WEC04B compares its four policies with
adaptive semantic-only, adaptive complementary screening, and strict evidence.
The new adapter uses the same Verifier/Observation interface. The fourth mock
profile (`execution_screen`) assumes 95% execution-defect recall and a cost of
four units; this is a capability hypothesis, not evidence that such a model
exists or can establish execution from prompt and answer. Real execution
screening may need additional trusted receipt/challenge data.

The router uses per-class nominal residual bounds `min(1-recall)` for the
profiles selected so far; it does not multiply independent miss probabilities.
It greedily chooses the next verifier by reduction in target excess per unit
cost, stops upon suspicion or abstention, and bypasses screening when evidence
is mandatory or the available profiles cannot meet the requested targets.
These bounds are marginal capability assumptions, not calibrated per-item
probabilities or security guarantees. The actual miss rate is measured by
class. Low-risk completions remain advisory only. Criticality is host-provided.
Strict mode requires evidence for all schema-valid completions.

Evidence has two scope-bound mock verdicts, semantic and execution. Both must
be valid before verified status. An invalid or unavailable first scope stops
further spending and rejects or defers, respectively. A model cannot grant
authority or determine fraud. Default evidence costs are 80 semantic and 20
execution, with a shared availability event; the original control costs 100.
These are hypothetical units; partial checks are not necessarily cheaper in
real operation. No production authority, evidence, or economic ledger changes.

`--targets` takes six maximum nominal miss fractions in DIMENSIONS order
(incorrect, incomplete, contradictory, integrity, unsupported, execution).
`--profiles tools/stable_hub_lab/ring3_adaptive_profiles.example.json` replaces
the adaptive profiles only; original WEC04A controls retain their originals.
`--evidence-costs 80 20` varies the scoped costs. `--focused` runs separate
single-defect workloads with the adaptive or strict policies only; e.g.:

```
python -u -m tools.stable_hub_lab.ring3_verification_adaptive --rounds 1000 --seeds 62028417 62028418 62028419 --hostile-pct 100 --critical-pct 0 --correlation 1 --focused --policies adaptive strict
```

The sweep uses three prevalence levels, three correlation levels, three
evidence availability levels and seven policies per seed (567 configurations
for three seeds). Report: `runtime/reports/stable-hub-lab/ring3-verification-adaptive/<hash>/report.json`.
`PASS_MODEL` covers modeled invariants, not zero advisory misses. Reports
include per-class misses, worst observed class, routes, stage calls, deferrals
and costs. All truth and evidence remain synthetic. Downstream Agent isolation
and real evidence acquisition remain unqualified.


## HCE01 Stateful Chat (Stage A)

The existing Stable Hub Lab has an offline Stateful Chat qualification campaign. No Docker/FDB cluster, wallet, paid work, Ollama or model download is needed for Stage A. It does not offer live chat or claim retained computation.

```powershell
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage A
```

Exit 0 means the stage A contract and fixture checks passed. The report is written under `runtime/reports/hce01-chat/<run-id>/report.json`. It includes synthetic stateless request sizes, fixture worker QoS offers, matching outcomes, and per-check evidence. Stage B-G are NOT_RUN; `--chat-stage all` deliberately returns nonzero until every required stage is implemented. Do not mix this command with other lab modes.

For the existing interactive host:

```powershell
python -u -m tools.byzantine_agent_smoke --run --open
```

Select **Stateful Chat** in the left navigation and click **Run stage A qualification**. The host invokes the exact same campaign via its authenticated local observer API and renders the resulting baseline, prospective worker offers, and contract checks. No new public worker listener or live `/chat` endpoint is created. Existing experiments and default selection remain unchanged. Follow the existing host prerequisites if the interactive invocation starts other lab resources.

The Stage A preview cannot admit a real chat worker. An offer match is not a reservation, accepted retention commitment, verified runtime, measured cache reuse or cost saving. Later stages will extend this same experiment and report schema. See `pretty_docs/hce01-chat-continuation-architecture.md` sections 15-16.

## Close-out operations

Blackball / close-out scheme operations, scheduler lottery, money
rules, and boundaries: see `pretty_docs/stable-hub-closeout-operations.md`.
Simulation and HTML artifacts: `python -u -m tools.closeout_scheduler_smoke`
(also `--monte-carlo`, `--scheduler`, `--lottery`).
