# SC15H — Integrated persistent production objectives

## Authority and scope

This is an opt-in forward integration of the SC15A–H research. It does not alter historical source files or native economic laws. SC14B and its historical recordings are hash-bound; changing them would invalidate prior evidence. `--bundles off` delegates directly to the original SC14B entry point. The new entry point uses the existing SC14B planner, four-tick observation-based response hypotheses, dominance, SC09 75/25 composition, SC11B wait-relative Wide scoring, SC15B receipt executor, SC15G recipe solver and native preview, SC15F evidence/batching, and the existing sealed checkpoint and session mechanisms.

One active production objective per commerce institution. Objective selection is deterministic nomination, not strategic authorization. The initial implementation covers domestic production-input routes only. It does not implement the other six authored bundle families. It does not control other institutions or assume foreign acceptance. The nominal solver's existing non-regression filter remains unchanged; native previews can nominate useful alternatives with recorded tradeoffs even when nominal search cannot establish improvement. Preview nomination is not an execution command.

## Bounds and computation

- One production target per review; search limited to three route stages to fit the existing four-tick forecast and optional one-slot deferral. Max 256 nominal evaluations, four hops, 16 beam width, 128 paths.
- Cache the exact nominal dependency inputs and legal-route vocabulary; update informational stocks on hits. No physical preview is reused from this cache. Physical previews are limited to two candidate sequences per review, six passive ticks in each of the two observation hypotheses, with a two-turn per-target cooldown. A changed state can invalidate nominal cache, without automatically invalidating the cooldown.
- Preserve at least one non-wait atomic deep slot and the wait reference. At most three valid objective forecasts compete for the existing width. Continue, redirect, defer, reverse and abandon are considered in bounded priority order; not every option is evaluated at every opportunity. A rejected virtual forecast does not reach scoring. The total deep frontier remains at most width+1; attempted invalid forecasts and native previews are additional work and are reported.
- Reuse the original SC14B trace by a tightly pinned, checked extension of the reserved root/successor-order selector. The rest of the original trace (including tick, policies, capability measurements and potential) is unchanged. No automatic adoption of the old backend non-regression authorization rule. Native preview hypotheses are observational, not actual hidden enemy stocks.
- A virtual label stays in scoring. Only its first real legal order is projected to the numerical execution authority. A selected undertaking persists the remaining ordered stages. Its next stage can execute without strategic reinference only when current legal orders, the observable material-change guard and available installation budget permit. Guard changes cause fresh evaluation; the guard is deliberately conservative and may limit savings. A declined atomic alternative can interrupt an undertaking without reversing installed work.
- Redirect replaces unfinished stages with renewed strategic authorization, preserving historical receipts. Defer preserves commitments. Abandon does not cancel routes. Explicit cancellation requires a legal order and verifies route removal. Prospective costs are calculated from existing four-tick mathematical forecasts and measured commerce credit changes in those forecasts, not arbitrary penalties. Unavailable comparisons are null. The reversal utility is relative to ordinary wait (responsive future policy), not a guarantee of the cost of reinstalling. Explicit abandonment is a conditional four-slot wait forecast; selecting it does not bind future independent strategic decisions.
- Compact intention encoding is opt-in shadow readout only. Actual selection uses original Wide prompts and activation gate. The shadow does not affect authorization. Unknown values remain explicit. This is a separate experimental compact production-intention encoding, not a claim that the frozen model understands it.
- Production completion requires SC15G's three-tick bounded output/reserve witness. This is not a proof of indefinite sustainability or non-displacement across the polity. Matched campaign controls are needed for net strategic benefit.
- Native preview uses in-process legal checks. Independent replay batches already committed action groups within a tick and checks each fresh legal vector and receipt. Unresolved strategic opportunities are never batched. SC15D shared-prefix caching is not enabled in this integration: its runtime advantage was unproven.

## Qualification order

Apply from main_computer with `python new_patch.py "$env:USERPROFILE\Downloads\nanojev_SC15H_integrated_bundle_intelligence.zip"`. SC15A–G and the prior SC13/14 patches are prerequisites.

Focused tests from nanojev:

```powershell
$env:SC15H_SC15C_ARCHIVE = "$env:USERPROFILE\Downloads\SC15C-20261209-201929.zip"
$env:SC15H_SC15F_ARCHIVE = "$env:USERPROFILE\Downloads\SC15F-20261209-235852.zip"
$env:SC15H_SC15G_ARCHIVE = "$env:USERPROFILE\Downloads\SC15G-20261210-002140.zip"
python -m pytest -q --confcutdir=tests tests/test_sc15h_integration.py
```

The optional archive tests skip explicitly if inputs are missing. The packaged offline report lists the actual qualification results. The archived native law fixture substitutes copies for unavailable live observation hypotheses; this establishes nomination wiring and cache parity, not live strategic judgment.

First run the two historical live commerce opportunities with mathematics only:

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC15H-smoke-$stamp"
python -u -m tools.nanojev_sc15h_acceptance `
  --historical-smoke "$env:USERPROFILE\Downloads\SC15G-20261210-002140.zip" `
  --neural-influence 0 --width 4 --root "$base"
```

This mode verifies the exact source archive and law hashes, fixes only the diagnostic production objective and initial state, compares the existing atomic planner and integrated planner, applies their integrated winner on an isolated state, and replays it. No override or mandatory bundle selection. No full campaign. `PASS_LIVE_PLANNER_SMOKE` means legal selection and replay worked; inspect `nominationObserved`, `validStrategicCandidates`, `autonomousBundleSelections` and the timings separately. No prior intention exists in these fixtures, so the shadow prompt is not exercised.

After smoke review, one exploratory campaign:

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC15H-math-$stamp"
python -u -m tools.nanojev_sc15h_acceptance `
  --bundles on --seed 62027017 --turns 12 --width 4 --neural-influence 0 --root "$base"
```

The same root can resume only with the same plan and sources; restoration replays already committed actions before continuing. `--verify --root "$base"` independently replays game and intention transitions without model reinference. Use a new root for each arm. The four matched controls are `--bundles off/on` crossed with `--neural-influence 0/5`. `--shadow-intention` only on the bundle arm, separately if desired. Width, seed, universe, turn count and model influence must match within comparisons. Model loads once per campaign. The control arm delegates directly to the existing SC14B runner and therefore uses its original summary schema.

Output under runtime/reports. Preserve `plan.json`, checkpoints, summary/failure records and original source bindings. Nominal savings alone do not demonstrate total runtime savings: record preview wall time, strategic decision time, model calls, extra branches, deterministic continuation count, and replay separately. A lack of autonomous selections is a valid experimental outcome, not a license to force a choice.

## Remaining qualification

The full game laboratory/planner dependencies and frozen model were absent from the packaging environment. The integration's live observation hypotheses, native responsive forecast equivalence, strategic authorization, dynamic guard hit rate, actual prompt behavior, sustained production, whole-campaign resume/replay, total runtime, and comparative advantage remain pending. The offline tests cover the added adapter and lifecycle, recorded mathematical rejection, archived native-law cache and nomination, and earlier regression suites. The archived preview fixture is not an independent live campaign. No production cutover is performed.
