# GS04B3B — Focused logistical intelligence

## Research basis

The completed GS04B3A audit (plan `e2131d30eb867b107ee760feb8dac44b543c9a76a277d0b6aa3ea8627f437b7c`) reexamined 144 focal decisions, 2,225 legal candidates and 24 matched turns. There were 14 immediate population-improving counterfactual alternatives in seven positions, all ranked below the executed action; the observation-based forecasts recognized the population improvement in all 14, but the existing strategic objective favored eight and the economic objective seven. Four-tick conditional forecasts recognized 228 of 236 population-improving alternatives. Commerce accounted for 215 of 247 componentwise reserve-improving alternatives, five of seven immediate population-opportunity positions, and 201 of 236 authored four-tick population-improving alternatives. These are correlated alternatives, not independent avoided deaths. Thirty-five recorded suffix alternatives were blocked by a subsequently illegal recorded order; do not assume those counterfactuals would fail under adaptive play.

The evidence supports examining commerce before expanding the architecture. Existing forecast and decision machinery remain unchanged. Better logistics intelligence must inform, rather than replace, decision-level intelligence. A stock in the wrong system cannot necessarily pay a local production, maintenance or consumption cost. Trade route counts and aggregate inventory alone are not measures of successful logistics.

## Screen

Use all four commerce positions at turn three in the completed matched GS04B3 campaigns, worlds 62027011 and 62027012 under AB and learned forecast. Turn three was chosen retrospectively near the observed onset of population losses. This is a development screen, not an independent qualification. No position or action is removed according to neural scores. Source plan, report, checkpoint chain, audit plan, replay receipt, observation hash, model identity and complete legal action sets are checked. Sources are read only, output is separate. All original institutions and policies are preserved; this is not gameplay.

For each candidate use the original two observation-based hypothetical trajectories at ticks 1 and 4. The numerical inputs are capital population, local food and local energy stocks. The archived AB choice is the reference. Compare three frozen Wide representations:

- Scalar: mean terminal population across hypotheses.
- Probability: fraction of terminal component comparisons favoring candidate over AB reference (ties count one half).
- Trajectory: fraction of component comparisons favoring candidate across hypotheses and checkpoints (ties count one half).

These probabilities are comparative fractions, not calibrated event probabilities. Food and energy are compared separately without adding raw unlike units. This screen uses reserve stocks and population outcomes, not a new full production/consumption model, demand-normalized sufficiency score, fleet-maintenance objective, or manually authored shipping policy. Fleet and territory consequences are reported separately. Production and consumption are already executed within the forecast law, but explicit rate probes would be a subsequent experiment. No exact replay or recorded suffix results are inserted into prompts.

Use existing Wide readout, no fitting or new neural weights. Compare individual modes and their equal-rank blend, standalone and with AB's centered rank plus 0.5 times centered advice rank (same residual convention used earlier). Matched mathematical forecast arithmetic, exact conditional targets (privileged offline), AB and constant specialist baselines, and 32 deterministic shuffled blend controls are included. Fixed residual weight is a diagnostic, not an admission claim; it is retained rather than tuned on these cases. The previous learned military/industry coordinator is not extrapolated to commerce.

For each arm retain selected legal key, scores, existing utility regret, terminal capital population regret, food and energy, capital and total fleet, territory, and avoidable capital and territorial loss flags. Compare selected actions also under the original recorded suffix wherever legal. Report population improvements and regressions separately. The recorded suffix is a one-action substitution with all later orders held fixed; the four-tick exact replay is conditional on the authored continuation. Neither is a live campaign or an oracle of actual future behavior. No forced emergency orders, no pruning or rule changes, no admission. Examine advisor competence and decision value separately. If the screen is promising, lock a representation and then qualify on untouched seeds, including population and survival opportunities, before fitting or changing gameplay policy.

## Execution

Apply the repository-relative patch using `new_patch.py`. Invoke `tools.nanojev_sc08b_gs04b3b` with the existing GS03 through GS04 roots, GS04B fit root, completed GS04B3 gameplay and GS04B3A audit roots and separate output root. `--stage prepare` verifies sources and seals the experiment without loading CUDA; `--stage run` evaluates frozen native CUDA scores. Each invocation is capped at 400 new backbone calls. Complete case/representation blocks are committed atomically, and an identical command resumes. The total bound is computed from actual legal action sets, not assumed. All candidates for a representation are scored before that representation is committed. Reports are saved under the selected runtime/reports root. No manual JSON exports are needed.

## Local verification limits

The tests use the available exported laboratory law, including an actual controlled food-shortage replay and a legal food shipment that prevents the loss. Neural captures use a substitute readout locally. Actual archived receipt parity and CUDA execution are verified by the user's run, not claimed from local tests.
