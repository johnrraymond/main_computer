# SC25 / SC26A — Persistent 20× precheck cache

This application change retains the [SC25B calibration mechanism](SC25B_TEMPORAL_SMOKE.md), [SC26A execution smoke](SC26A_EXECUTION_SMOKE.md) and [Play / Replay](SC26A_PLAY_UI.md) authority. It removes repeated execution of the same passed three-round precheck. It neither caches gameplay decisions nor changes the mathematical or neural decision law. No training, production admission, or new qualification.

## Usage

The existing command remains unchanged:

```powershell
& $py -u -m tools.nanojev_sc26a_play --smoke-routing
```

The shared `tools.nanojev_sc25_game_smoke.execute` entry point is used by the SC25 game smoke, SC26A execution smoke and SC26A Play / Replay. All three therefore share this cache. The standalone historical SC25B experiment is intentionally unchanged. The first run under a new identity executes the original 20× precheck and its three-round mathematical control; subsequent matching runs reuse both. The already-admitted native reader still loads the pinned model; cached precheck reuse does not waive model identity/admission or gameplay inference. The full-duration matched mathematical control still runs for each game.

A passed precheck is cached independently of the requested target. Changing the requested percentages or tolerance re-runs the current quadratic inversion against the cached raw observations without additional precheck model calls. The original target-feasibility check and the original precheck gate are mandatory on every game start. Cached evidence is not a new independent observation. Changes to duration, mode, existing positive/negative/neutral arms, manual institution selection or gameplay comparison budget do not alter the existing three-round precheck and so do not by themselves invalidate it.

## Evidence identity and invalidation

The cache is stored in `runtime/reports/space-captain/SC25-precheck-cache/<key>/<generation>/`. The SHA-256 key binds:

- Seed, scenario, three precheck rounds, width four, the fixed reference gain, five dial weights, reference row and full existing precheck design.
- The admitted model revision and tokenizer signature, device/dtype and torch identity; relevant Python/platform, package, CPU thread/precision settings, CUDA device identity/settings and Node version.
- Native game law hashes, mathematical source hashes, the precheck/sampling/prompt/modulation/reader/campaign source hashes and cache implementation identity.

The current fixed shim/prompt definitions are source-bound. If future editable shims, donors or other prompt inputs are added, their actual effective content must become part of the precheck identity and producer before they can use this cache. The current cache does not implement custom prompts. The pinned model revision and tokenizer signature are the established model identity contract; this is not a bytewise audit of all checkpoint tensors or a guarantee of deterministic hardware execution. An unidentified runtime bypasses the cache and executes the original precheck; an inadmissible model still fails the existing loader.

A cache generation stores complete original precheck result and control objects, initial state, raw sampling artifacts and native replay directories. Publication occurs only after the original live gate passes, matching initial states are verified, and the evidence file manifest is complete. SHA-256 verifies each stored file, the result object and copied receipts before reuse. The existing gate is evaluated again on cached evidence. Missing/corrupt/incompatible entries cause a fresh precheck; no failed result is cached. The full-duration matched control's initial state is compared with the cached initial state before configured gameplay. The cache is trusted local research storage, not a signed remote attestation. Atomic publication selects a complete immutable generation; concurrent cache misses may independently execute the precheck. Prior generations are retained, not deleted. Run-local evidence copies keep replay paths valid independently of later cache cleanup.

## Accounting and refresh

Console output identifies `SC25 GAME PRECHECK CACHE HIT ... calls 0` or a miss and the actual call count. In each `report.json`, `precheck.cache` records status, key, generation and publication or miss reason; `precheck.modelCalls` is the actual current-run cost and `precheck.evidenceModelCalls` is the original evidence cost (274). Total model-call accounting includes current execution only. The existing Play / Replay UI continues to show gate status; no separate cache configuration screen is needed or introduced. The plan's upper-bound call estimate remains conservative for cache misses.

To force a new precheck for a selected identity, set the following environment variable before launching, then clear it when done:

```powershell
$env:NANOJEV_SC25_PRECHECK_REFRESH = '1'
& $py -u -m tools.nanojev_sc26a_play --smoke-routing
# After exiting:
Remove-Item Env:NANOJEV_SC25_PRECHECK_REFRESH
```

Forced refresh retires the active pointer (retaining all original evidence), executes the original precheck and publishes a new generation only if it passes. A failed refresh cannot reactivate the retired pointer. Uncached earlier reports are not automatically imported: they lack the new runtime binding and cache evidence manifest. The first launch with this patch therefore needs one fresh precheck.

## Verification

The shared game runner was reconstructed from the preceding delivered source and matched the live SC26A source hash `823b8aa7cddedae4e0a1c3e0d440eb14d2abe7ab096b330fe51cdb05e86e6666` before modification. Twelve focused tests passed, including the actual patched shared orchestrator with a simulated native/reader/calibration boundary, persistent hit/miss, target change with zero precheck calls, unreachable-target blocking on hit, changed identity, corruption/missing evidence, forced refresh and write failure. The current source export does not include the later SC25B and SC26A files or underlying native game implementation, so native/GPU and direct browser verification must occur in the operator checkout. No live inference was performed here.

```powershell
& $py -m pytest -q --confcutdir=tests tests/test_sc25_precheck_cache.py
```
