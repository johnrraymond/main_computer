# SC30D — Closed-loop counterfactual decision experiments

## Objective

Measure the causal effect of a single changed legal decision under adaptive play. Preserve the original SC29I engine, observation boundaries, mathematical captain and institutional policies, and all game mechanics. The SC29J no-new-order runner remains intact. No neural calls, new game rules, production admission, or game-design qualification.

## Protocol

Load a completed SC29I archive (native directory, run directory, or ZIP). Check archive digests, decision alignment, recorded source hashes, and the entire original native receipt chain. Save the exact pre-decision state of each chosen committed journal index. Each arm starts with that same state/hash. The control applies the recorded action; other arms apply a legal alternative or pass/wait. For captain forks the remainder of the current clock begins with the next captain, not the first captain. For institutional forks the current actor is consumed exactly once and the remaining institutions are processed in native order. Every later decision in every civilization is recomputed using SC29I from that branch's own observations, native legal actions, and own-economy forecasts. Observer-only metrics never enter the policy. Each endpoint is a completed clock including any due institutional round, before the next captain slot.

The historical-action control must reproduce the archived continuation exactly through the common horizon. If the requested horizon exceeds the original archive, the common prefix is verified and the extension is identified in the report. Each arm is independently replayed through the native authority and must reproduce every receipt and its final state/hash. A failure does not silently substitute waiting, a mock engine, or another policy.

Default captain alternatives are pass and, if available, the best distinct legal travel order in the recorded feasible ranking. `--all-captain-actions` instead tests every native legal captain order plus pass. Institutional alternatives follow SC29J's archived ranked and metric-improving alternatives. These are diagnostic samples, not estimates of a globally optimal policy. The design does not yet compare whole strategic doctrines or test uncommitted historical captain passes as fork points.

## Run

From the Main Computer repository root, with a matching SC29I archive:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_closed_loop `
    --source "$env:USERPROFILE\Downloads\SC29I-action-audit.zip" `
    --case-index 111 169 130 --horizons 8 16 32
```

The three indices are the central diagnostic cases documented in SC29J (energy route, rejected food shipment, emergency travel). They refer to that specific archive only. For other archives omit `--case-index` and use `--cases 1 --polity 0`, or select the indices from the existing SC29J decision audit. To generate a fresh matching archive:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_intelligence --seed 62028417 --clocks 64
```

Pass the directory containing that run's `report.json` as `--source`. No model weights or service deployment are required. The native laboratory must be present. A source hash mismatch blocks the experiment rather than permitting incomparable forks.

## Evidence

Output: `runtime/reports/space-captain/SC30D-closed-loop/run-*/`.

- `report.json`: scope, source identities, completed cases, verified transitions, and explicit failure or completion status.
- `case-plan.json`: fork indices and recorded decision evidence.
- `case-XXXX-arm-YY.json`: exact intervention, subsequent decisions and their policy evidence, native receipts, replay count, and per-clock outcomes for every civilization.
- `case-XXXX.json`: historical control verification, endpoint comparisons and alternative-minus-control deltas for population, fleet, capacity, territory, routes, surveyed systems, colonies, captain fuel, shortages and stocks.

An outcome difference is conditional on SC29I and the selected world; it does not by itself prove optimal play, balance, or strategic depth. A common control that diverges is a failed experiment, not evidence for a better strategy. The current tests exercise exact cursor continuation, a changed subsequent institutional decision, boundary-aligned endpoints, legal-order rejection, archive control mismatch, and replay using a protocol fixture. The supplied snapshots omit `game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js`; no native gameplay result has been claimed.
