# SC15D — Objective and shared-prefix refactor

Scope: one matched B01 historical diagnostic, not a production bundle planner.
SC15A–C must already be applied. SC13B and SC15C result archives are pinned.

## Changes

- SupplyObjective separates target/resource/coverage from the proposed route
  realization. A cheap optimistic fixed-state single-path energy bound uses
  the SC14B nominal flow inputs, four-unit route limit and one-unit energy fee.
  Reject only the examined path if even its optimistic maximum cannot meet the
  objective. Other installed incoming routes, blockades, unsupported resources
  and missing evidence yield UNKNOWN rather than an exclusion. An upper bound
  that meets demand is not a physical feasibility proof. No universal search or
  rejection of all alternative realizations is implied.
- Shared prefix adapter instruments the pinned SC14B trace at the second actor
  slot, preserving state, trace, order history, extrema, transaction tracking,
  values, vectors and flow evidence. The key includes the entire hypothesis,
  actor, root key, variant, hypothesis index and initial capital identities.
  The snapshot is deserialized per continuation; request-local cache is bounded
  to 32 entries. No change to game law, forecast horizon, choice policy or scores.
- The existing SC15C scoring entrypoint accepts an optional transient formatter;
  the default remains unchanged. The compact experiment preserves the scalar
  question and panels. Unknown reversal cost is marked ?, not zero. Context
  includes objective, nominal progress, remaining cost and prospective utility.
- Replay the previous forced lifecycle using the existing SC15C game/executor
  replay. Do not authorize the inadequate path anew for strategic execution.
  The old bundle is forecast only in an explicitly separated matched benchmark.

## Qualification

The smoke checks pinned source and law identity, recorded checkpoint hashes,
initial atomic plan parity, exact equality of all forecast outputs and receipts
against the original SC15C records, shared/unshared matched timings, actual reused
orders/ticks, model call count and nominal objective progress. The model is loaded
once. The old long prompt results are historical controls; normal and compact
readouts are performed in the same invocation. No neural policy cutover.

Expected historical initial prefix: 17 orders per hypothesis; 34 reused order
executions and two ticks if the atomic finalist is retained. These are acceptance
expectations, not measured live savings. Interruption shares the wait-root prefix
between stop and defer. Compare both total process and internal atomic/pair time;
initial shared caching costs must be included. Benchmark deliberately runs both
arms, so total harness time is not deployment overhead. Model loading and replay
are accounted separately.

Run from nanojev:

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC15D-$stamp"
python -u -m tools.nanojev_sc15d_smoke --math "$env:USERPROFILE\Downloads\SC13B-20261209-170148.zip" --sc15c "$env:USERPROFILE\Downloads\SC15C-20261209-201929.zip" --root "$base"
```

`--math-only` is a preliminary check (no compact neural inference); use a fresh
output directory on each run. Default runs model and replay. `--skip-replay`
explicitly leaves replay unqualified. Preserve failure.json and partial records.

Offline: 21 tests passed with the two historical fixtures and a synthetic law
fixture executing actual source instrumentation; no live game law or frozen
weights available in the packaging environment. The full parity check is a live
acceptance gate. Persistent objective-driven alternative path discovery, dynamic
replanning, verified physical completion and the other six bundle applications
remain unqualified. Actual reversal cost remains unmeasured.
