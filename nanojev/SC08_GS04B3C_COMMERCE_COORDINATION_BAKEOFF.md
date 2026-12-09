# GS04B3C — Commerce coordination bakeoff

## Experimental premise

GS04B3A audited 144 focal decisions and 2,225 legal candidates in four completed six-turn games. Commerce accounted for 215 of 247 reserve-improving alternatives, five of seven immediate population opportunity positions, and 201 of 236 authored four-tick population-improving alternatives. All fourteen immediate population-improving alternatives were ranked below the selected action. The corresponding reconstructed forecasts favored population in all fourteen cases. These are conditional counterfactuals, not independent preventable deaths.

GS04B3B evaluated 663 frozen Wide prompts at four turn-three commerce positions. Its AB baseline utility/population regret was 2.1445/1.75. AB plus forecast scalar yielded 1.644/0.5; forecast scalar alone 2.181/0, and forecast trajectory alone 2.969/0. AB plus Wide blend yielded 2.9925/0.75. Forecast scalar/probability/trajectory mean pair accuracies were 0.9384/0.9632/0.9232; Wide 0.6677/0.4407/0.5051. Forecast trajectory preserved more capital population in three of four matched recorded suffixes but reduced immediate capital energy on average. Aggregate utility improvement was not replicated in both seeds. This motivates coordination of mathematical information, not another backbone prompt screen.

## Scope and authority

- All 24 commerce positions, 1,226 legal candidates: six turns in each of AB and learned-forecast worlds for seeds 62027011 and 62027012. No pruning. Existing captured AB scores are retained. The existing 663 specialist captures are verified and their historical decision results reproduced, not re-inferred.
- The original GS04B3, GS04B3A and GS04B3B plan identities, source hashes, receipts and laws are checked before use. Each trajectory must reproduce the earlier one- and four-tick forecast and exact replay checkpoints, including original objective vectors and minimum territory/capital ownership. Source reports are read only.
- The new bridge instruments each of four projected ticks using existing observation-only hypothesis construction, existing institutional/mobilization continuation and unchanged lab transitions. No emergency action, rule change, new neural head, training or extra GPU evaluation. Every sealed position is restartable after interruption; no artificial per-invocation budget.

## Logistics representation

For each owned system and food/energy resource, use the exported production recipes, damage-adjusted capacity, fleet energy maintenance, capital food consumption and project energy demand to calculate nominal full-operation demand and production. These are nominal quantities, not observed realized production or consumption. Coverage = stock / nominal demand, bounded at 8 (zero demand is treated as maximum coverage). Deficit = max(0, demand - stock). Distribution is represented by the sum of local deficits, not a deficit against aggregate stocks. The full trace records stocks, nominal demand and production, local population and fleets, and the original strategic metrics. Net stock flow is (stock at tick 4 - stock before root order) / 4; it includes all actual effects of the conditional rollout and is not a separately measured import/export decomposition. A bounded runway estimate uses end stock divided by the magnitude of a negative net flow, capped at 8; it is not a guarantee of future endurance. Nominal local balance = nominal production - nominal demand. Context consists of four continuous inverse-coverage measures (capital food and energy, mean system food and energy), and two bounded predicted depletion-pressure measures for AB's preferred action. No binary crisis classifier.

All candidate features are relative midranks within the complete legal set. Two observation-only hypotheses are averaged; exact real-state replay is privileged and reserved for targets and explicitly labeled controls. The original AB input is retained. Population, fleet, coverage, deficits, net change, runway, balance, distribution and trajectory features are separate. The multidomain variant adds existing military, economic and strategic utility forecasts and minimum ownership metrics.

## Bakeoff

| Arm | Definition |
|---|---|
| AB | Unchanged recorded decision scores |
| Fixed population | Historical AB plus 0.5 centered forecast population rank |
| Fixed logistics | AB plus 0.5 centered equal-rank logistics blend |
| Learned linear | AB plus six terminal logistics features, learned ridge coefficients |
| Learned contextual | Linear features plus continuous scarcity/depletion interactions |
| Learned trajectory | Contextual features plus ten trajectory/logistics rate features |
| Learned multidomain | Trajectory features plus five existing strategic/military/economic/ownership features |

Each learned arm is fit twice: original utility-rank target; experimental joint target (0.5 utility rank + 0.5 mean of population, fleet, food and energy coverage ranks). This is an explicit target bakeoff, not a new game-law utility or imposed policy priority. Ridge regularization 0.1, equal total weight per decision position. Coefficients may be signed; no assumed positive sign or forced order. For each held-out universe seed fit on the other seed's twelve positions, with both matched worlds grouped together. Report coefficients and both held-out groups; never fit on the held-out seed. Controls: exact-replay feature arms, shuffled-training arms, and 32 jointly shuffled inference permutations per candidate per position. Exact arms are diagnostic only. Shuffling preserves association among specialist features while breaking their relation to action identity; AB and context remain unchanged.

Measure original utility regret and population regret independently, plus terminal food, energy, fleet, capital and territory outcomes, and separate recorded-suffix counterfactuals. Report all suffix incompatibilities; do not repair illegal later orders. The gate is deliberately conservative: lower mean utility and population regret, no worse seed on either, utility better than matched shuffled inference, no new avoidable ownership loss, all recorded suffixes comparable, no worse suffix population case, and nonnegative mean suffix food and energy changes. Among passing deployable arms choose lowest utility regret, then population regret, then name. A failed gate leaves no selected candidate. No production admission. All passing/failed metrics remain available for review; the gate is an experimental selection choice, not game law.

## Execution

Apply through main_computer/new_patch.py. From nanojev run `python -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_gs04b3c.py` with the existing interpreter. Then run `python -u -m tools.nanojev_sc08b_gs04b3c --gs04b <GS04B-focused-advisors-01> --gs04b3 <GS04B3-learned-forecast-gameplay-01> --gs04b3a <GS04B3A-logistics-audit-01> --gs04b3b <GS04B3B-logistics-advisor-01> --root <GS04B3C-commerce-coordination-01>`. One invocation completes all positions unless interrupted or an actual error occurs. Sealed per-position trajectories are retained in positions/, features in cases.json, full sealed assessment in assessment.json, and readable status in summary-report.json. Source plans and results must be the exact completed research runs; a different source is intentionally refused.

## Qualification boundary

The two seeds and matched campaigns have already been examined. Crossfit avoids direct within-seed fitting leakage but is retrospective and has only two independent seed groups. Selecting an arm from crossfit is itself development. If the gate passes, coefficients are refit on all 24 development positions and frozen for the subsequent separate qualification experiment. Fresh seeds 62027013–62027016 and commerce turn 3 are predeclared in the plan; no fresh run or gameplay admission occurs in this patch. The fresh qualification harness must preserve AB and all legal candidates, use the same feature transform and evaluate the frozen candidate without fitting to exam outcomes. Native GPU inference will be necessary for fresh AB scores; run the entire prepared finite qualification in one invocation. A fresh gate should precede matched gameplay. The original game checkpoints and model weights are never modified.

Local focused tests exercise actual exported laboratory law with controlled fixture states, source checkpoint parity, hidden foreign stock isolation, no truth in nonprivileged inputs, crossfit, shuffle controls, rank ties and outcome equivalence. Full user archive receipt validation and actual bakeoff are not locally executed, because the live archived run directories are on the user's machine. The broader regression invocation timed out after thirteen passing tests; it is not claimed as a completed suite.
