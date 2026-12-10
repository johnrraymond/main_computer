# SC08 — Existing intelligence composition qualification

## Scope

No new neural evaluations, training, objective families, transition laws, or tactical restrictions. This diagnostic compares the existing D1/D2 shifted-geometric, weakest-first, mean additive trajectory and minimax blend using the 22-component V3 path and the original seven-capability adapter. These are historical experimental mechanisms, not universally validated objectives. Root evaluations and deeper coordinated finalists are not interchangeable. No fitted weights or future information are used to select orders.

## Reproduce

From `nanojev`, run `python -m tools.nanojev_sc08b_composition_diagnostic`. It reads the existing `SC08-transform-current-sim-03` and `SC08-transform-restructured-sim-03` directories under `runtime/reports/space-captain-sc08b`. Alternatively use `--archive PATH` with the uploaded audit ZIP. The default output is `SC08-composition-diagnostic-01/summary-report.json` and `decision-details.json` under the same reports directory. Inputs are read-only. The exact `lab.js`, experimental transformation law, V3 planner, smoke adapter and D2 composition source hashes must match. The existing seven-capability adapter is checked against archived neural input panels wherever those panels were recorded. The diagnostic does not claim to reproduce model scores or verify every historical source dependency; the older locally exported competitive wrapper differs from the campaign's recorded wrapper. Both variants' complete state transitions and legal order lists are independently reconstructed.

Run the tests: `python -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_composition_diagnostic.py`.

## Retrospective results

Both variants: 144 decision positions, 156 independently reconstructed transitions, 3,288 legal alternatives; 3,237 can be compared through the next economic tick and 2,406 through the last economic tick. An alternative that changes subsequent legal orders is not a failure: the fixed continuation is no longer comparable. Metrics compare each counterfactual to the recorded outcome at the corresponding horizon; they are not cumulative campaign improvements. Global production, population-loss and shortage counters are campaign-wide; fleet, capital, technology, capacity and other state measures refer to the acting polity.

Each scope screens 62 choices (60 fixed compositions plus baseline controls), including component-only scores, equal blends, and 25/50/75 percent existing-utility blends in raw or rank space. These yield 51 distinct selections across positions for the V3 deeper representation, 58 for the V3 shallow all-order representation, and 46 for the original seven-capability deeper representation. The deeper screens use the same recorded eligible finalists; the root-only screen is a diagnostic, not a production replacement for deep search. All parameters are fixed, not fitted; all policies are examined against all available decision positions in a single shared starting seed.

### Root cause

At Current-game step 42 (Union turn 4 commerce), the recorded ore route and the alternative food route were both eligible deep finalists. The food route forecast retains 30/29 capital population at the end of the two four-tick hypotheses, versus 27/26 for the recorded ore route. Yet none of the 62 deeper V3 compositions selects the food route. V3's minimum stock sufficiency and minimum runway can remain zero even when one important system's dependency is addressed; the weakest-first operation on a larger vector is a different objective, not merely an implementation of the previous seven-capability objective. The original adapter explicitly retains capital population, food and energy coverage, retention, capacity, military, and fleet.

| Score | Ore route | Food route |
|---|---:|---:|
| V3 scalar | .58156161 | .56849598 |
| Original7 geometric | .5835 | .708375 |
| Original7 bottleneck | .3635 | .510875 |
| Original7 trajectory | .72948 | .80043 |
| Original7 minimax | .7114 | .7238 |
| 75/25 composition | .58541370 | .59783992 |

At step 54 (turn 5 commerce), V3 prefers wait (.59799635) over the domestic food route (.58591080). The 75/25 composition instead prefers the route (.60091707) over wait (.59662372). At both steps the route improves population by one through the next tick. At step 42 the later civic order at step 76 is no longer legal, so the final continuation is not comparable. At step 54 the alternative preserves one additional capital population through turn 6 and reduces shortage events by four relative to the recorded campaign. Accepting the food trade also preserves one additional person through turn 6; the route is selected for its forecast sustained benefit, not because it is a special-case rule.

Pure original-seven scores also address the two examples but change more than 100 of 144 decisions and degrade recorded-continuation technology/production/shortage measures in several comparisons. We therefore nominate the fixed 75% V3 scalar + 25% equal average of the four original-seven raw feature scores as a modest trial, not a universal winner. It changes 25 decisions vs the recorded policy, compared with 23 changes from removing the neural correction alone. For the common next-tick set of 143 positions, the math-only control vs recorded sums of single-order differences are 0 capital population and -1 shortage; 75/25 gives +2 and -4 respectively, with no change in production, capacity or technology. For the common final-tick set of 134 positions, those sums are 0 capital population/-2 shortages/+1 production/-1 capacity for math-only versus +1/-7/+3/-2 for 75/25. Both preserve technology on that common set. These sums describe separate substitutions, not the outcome of a simultaneous rollout. Some other capability metrics regress. Across all 135 comparable trial final continuations, mean capital energy is -0.074 and capacity -0.015 relative to the recorded decision; nine selected alternatives have no comparable full continuation.

Of the 12 decision positions with at least one legal full-suffix population-improving alternative, only four have one in the eligible deep finalists (Current 3/5, Restructured 1/7). This remaining screening weakness cannot be fixed by a final-stage composition alone. Do not mistake an excluded alternative for a bad order. No admission criterion was established by the single historical campaign.

## Opt-in live trial

`tools.nanojev_sc08b_composition_trial` retains the V3 planner and exact existing transitions. It is math-only for both arms. Its sole selection difference is the 75/25 score over eligible finalists. The `--control` arm uses the original V3 raw score. Recorded trial component arrays and scores are checked on replay, and each plan binds the trial/diagnostic and existing runtime sources. No overwrite of V3 roots, no model locks, no GPU. It deliberately does not reintroduce Wide until the mathematical correction is evaluated. The selected-plan forecast and existing game/replay presentation are retained. Without `--headless`, the command serves the live game; `--replay` serves the matching recording without inference. Default campaign length six turns, seed 62027015, width four. Use different roots for different seeds/lengths.

```powershell
foreach ($version in @('current','restructured')) {
    & $py -u -m tools.nanojev_sc08b_composition_trial --version $version --headless --control
    if ($LASTEXITCODE -ne 0) { throw "Control failed: $version" }
    & $py -u -m tools.nanojev_sc08b_composition_trial --version $version --headless
    if ($LASTEXITCODE -ne 0) { throw "Trial failed: $version" }
}
```

Each headless command returns after the committed campaign completes. Reproduce a visual recording with `& $py -u -m tools.nanojev_sc08b_composition_trial --version current --replay` (add `--control` for its control). Reports remain under `runtime/reports/space-captain-sc08b/SC08-composition-{variant}-{control|75-25}-01`. Both variants must be qualified through actual adaptive play before a live policy is replaced.

## Actual six-turn mathematical gameplay comparison

All four campaigns completed, 312 committed checkpoints verified by the existing sealed replay reader, zero model calls and zero invalid orders. Same seed, width four, both civilizations use the selected arm. No scripted intervention or adaptive-policy fitting. This is an actual new sequence of decisions, not a sum of retrospective substitutions.

| Outcome | Current V3 control | Current 75/25 | Restructured V3 control | Restructured 75/25 |
|---|---:|---:|---:|---:|
| Population | 117 | 120 | 124 | 125 |
| Population lost | 3 | 0 | 1 | 0 |
| Population born | 0 | 0 | 5 | 5 |
| Shortages | 7 | 9 | 3 | 1 |
| Production | 448 | 443 | 448 | 450 |
| Fleet | 28 | 31 | 33 | 33 |
| Fleet attrition | 0 | 3 | 1 | 1 |
| Capacity | 15 | 14 | 14 | 15 |
| Technology | 3/3 | 3/3 | 3/3 | 3/3 |
| Agreements | 0 | 0 | 1 | 1 |
| Completed trades | 0 | 0 | 0 | 0 |

The candidate prevents all observed population losses in both matched campaigns. Current law has more shortages, lower production and capacity, and more fleet attrition; Restructured improves both shortage and population outcomes with no observed reduction in aggregate production, capacity, fleet or technology. This does not establish long-run sustainability, trade competence, or independent seed generalization. Candidate remains opt-in. The final packaged change also corrects the inherited headless server-completion banner (uses the same base simulation worker without the replay-server announcement); six focused tests passed after this console-only edit. Browser UI and GPU acceptance are not part of this math-only trial.
