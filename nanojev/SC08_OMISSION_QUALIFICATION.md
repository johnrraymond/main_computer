# SC08 — Targeted nomination omission qualification

## Decision

Keep V3 screening plus the 75/25 original-seven-capability composition as the shared reference. Retain the uncovered-runway substitution as an opt-in Current-game candidate: it has better resource outcomes at this seed but smaller fleets and slightly lower production. The Restructured trial is mixed, not an overall improvement. Do not automatically deploy it to either game. No game laws, prior planner files, deep forecasts, dominance filter, neural policy or weights changed.

## Causal diagnosis

Use both revision 03 archived campaigns, same seed 62027015, and the preceding verified screening details (144 positions, 3,288 legal alternatives). Reconstruct all 156 law transitions and regenerate counterfactual outcome labels. The original screening diagnostic matched V3 root scores, nominations and tensors; for each of the 12 focus positions this diagnostic repeats root score and nomination parity. An opportunity here is a legal alternative improving capital population at the end of a fully legal fixed recorded suffix. This is not proof of optimal adaptive play. Thirty alternatives meet that definition, 25 were not nominated, five were nominated but not chosen, zero were eliminated by dominance. Each of the 25 omitted alternatives was deep-examined individually, added to the original finalist set for diagnostic comparison under the already qualified 75/25 composition. All 30 passed dominance in their respective augmented sets. Ten of the 25 would win their augmented-set comparison; fifteen would not. Four of the eight positions with no originally nominated good alternative had at least one such winning probe (Current step 30; Restructured steps 42, 54, 66). This is an intentionally hindsight-directed diagnostic, not a deployable oracle or a same-budget policy test. Individual winner counts do not imply all ten can be selected in one campaign. Deep probes use the original observation-based hypotheses and existing transition laws, not the recorded future as input. Some alternatives that improve a fixed suffix fail the shallow or deep prospective forecasts; this does not by itself prove a forecast error, because the hypothetical continuation policy differs from the recorded suffix.

Specific example: Current step 30, turn 3 commerce, the first two nominees address fabricator energy. The selected local runway is 0.04167, whereas capital food runway is 0.05729. An alternative shipment improves capital food runway to 0.1875, but is omitted. It wins when added to the deep finalist set. Across the other focus positions several omitted food alternatives improve a different local runway, while some have poor prospective scores even after deep examination. The original nomination favors the single weakest improvable runway and includes a separate sustained-capabilities slot. The dominance filter is not a demonstrated cause of these population omissions.

## Targeted comparison

Use the existing root forecasts, local runway panel, and seven-capability composition. Compare exactly two one-slot changes against V3: (1) `uncovered-runway`, substitute the non-conditional sustained-capabilities slot only if some improvable local runway receives no improvement over wait from any original nominee; choose the weakest such runway, maximize its robust mean coverage, tie-break by the existing 75/25 root composition and stable action index; (2) `aligned-sustained`, replace the same slot if another non-conditional action has a strictly better 75/25 root score. Keep all other nominations, including every conditional nominee, and wait. The first rule is not a new capability metric: it reuses V3 local runway. It may remove a different useful alternative; retention of all individual opportunities is not guaranteed.

| Method | Changed positions | Next macro recall | Final macro recall | Final capital population | Conditional positions | Deep slots |
|---|---:|---:|---:|---:|---:|---:|
| V3 | 0 | 66.19% | 66.27% | 4/12 | 23/23 | 585 |
| Uncovered runway | 17 | 70.24% | 68.79% | 5/12 | 23/23 | 585 |
| Aligned sustained | 10 | 65.09% | 67.92% | 5/12 | 23/23 | 585 |

Macro recall is the mean of recall across metrics with opportunities, separately for next-tick and final outcomes; these are the same metrics and comparability rules used by SC08_SCREENING_QUALIFICATION.md. The uncovered-runway rule was selected for the two prospective trials because it improves both recall measures without losing conditional-position coverage or reducing population opportunity recall. This is selection on historical data, not independent qualification. It changes a maximum of one existing nomination, does not increase the live finalist budget, and introduces no extra neural inference.

## Executed gameplay

Two complete six-turn math-only runs, matching the previous V3 + 75/25 controls, seed 62027015. Six focused tests passed. Verified all 156 new checkpoints using the sealed store; independently reconstructed all 312 control and challenger transitions against the game law, checked recorded control composition arithmetic. The earlier control runner source hash differs from the currently delivered version as previously disclosed; its exact historical runner source identity is not certified. Root forecast parity, equal per-state finalist count, unchanged dominance and 75/25 selection verified for the new experiment. The campaigns resumed from sealed checkpoints after an interrupted launcher call. No GPU calls.

| Measurement | Current reference | Current targeted | Restructured reference | Restructured targeted |
|---|---:|---:|---:|---:|
| Population | 120 | 120 | 125 | 125 |
| Population lost | 0 | 0 | 0 | 0 |
| Births | 0 | 0 | 5 | 5 |
| Shortages | 9 | 5 | 1 | 2 |
| Production | 443 | 440 | 450 | 448 |
| Capacity | 14 | 15 | 15 | 15 |
| Fleet | 31 | 27 | 33 | 31 |
| Recruits | 20 | 14 | 20 | 18 |
| Attrition | 3 | 1 | 1 | 1 |
| Technology per polity | 3 | 3 | 3 | 3 |
| Agreements | 0 | 0 | 1 | 1 |
| Completed trade | 0 | 0 | 0 | 0 |
| Invalid orders | 0 | 0 | 0 | 0 |
| Union final capital food | 3 | 7 | 0 | 4 |
| Union final capital energy | 7 | 7 | 4 | 3 |
| Deep candidates | 297 | 293 | 297 | 297 |

The rule substituted one nominee in 8 Current and 6 Restructured positions, with the substituted order actually selected in 2 and 1 positions respectively. In Current, the selected substitutions were a recurring food route from system 2 to capital 3 on turn 3 and another from system 1 to capital 3 on turn 6. In Restructured, turn 6 selected a food shipment from system 2 to capital 3. This is concrete evidence of a functioning correction, not blanket proof of superior military competence. Current food reserves improved without sacrificing capital energy; fleet count decreased despite lower attrition because recruitment declined. Restructured food rose but energy fell slightly and shortage events increased. No international trade completed. Different campaign states lead to different baseline per-state candidate counts, so aggregate deep counts need not be equal in divergent live trajectories. The experiment remains one seed and six turns. No claim of generalization, long-run sustainability or qualified neural integration.

## Reproduce (optional)

Requires the preceding V3 trade, existing composition qualification, and candidate screening qualification patches. From nanojev:

```
python -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_omission.py
python -m tools.nanojev_sc08b_screening --archive <revision-03-recording.zip>
python -m tools.nanojev_sc08b_omission_diagnostic --archive <revision-03-recording.zip> --details <screening-diagnostic/decision-details.json> --root ../runtime/reports/space-captain-sc08b/SC08-omission-diagnostic-01
python -m tools.nanojev_sc08b_omission_trial --version current --method uncovered-runway --headless
python -m tools.nanojev_sc08b_omission_trial --version restructured --method uncovered-runway --headless
```

Omit `--headless` for existing UI; use `--replay` with matching method and root for saved playback. Sealed historical sources are not overwritten. The experiment has already been executed; no user rerun required. Reports in `runtime/reports/space-captain-sc08b/SC08-omission-qualification-01` document the actual local results. Continue by examining the residual forecast/composition failures and the demonstrated food/energy and fleet recruitment tradeoffs, not by inventing a new objective or widening the search.
