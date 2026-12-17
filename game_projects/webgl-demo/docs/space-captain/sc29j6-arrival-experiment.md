# SC29J6 — Emergent arrival encounter experiment

## Research question

Can plausible arrivals built from interacting objectives, scarce resources and autonomous counterpart actions produce executable, consequential choices without neural scenario authorship? Does a neural proposer improve the yield or diversity at the same proposal budget? This is the first bounded experiment toward the [arrival encounter problem space](arrival-encounter-problem-space.md), not an implementation of the complete Holodeck.

## Scope and source boundary

The runner starts native Origins v2 universes and forks each selected legal opening travel order from the same initial state. The native captain observation supplies the destination, clock, observed graph and arrival fuel. Return fuel is calculated over observed routes to observed friendly supply locations. Ten distinct legal routes are sampled reproducibly per seed. No hidden destination information enters the proposer; the native source state is not modified by evaluation. The simulated arrival is a hypothesis, not a prediction of the live game.

Origins does not currently establish independent inhabited frontier civilizations in these opening observations. Settlement presence, population, cargo, local stocks, diplomatic threshold, counterpart presence and counterpart objectives are explicitly synthetic experimental variables. A proposed independent civilization is rejected if the destination is already surveyed. The experiment is a sandbox for the minimal missing laws, not a second live universe. It does not add native diplomatic orders, local physical movement, tactical combat, native rival travel, or first-person rendering.

A context contains the same bounded resource profile for B, C and D. Each candidate composes six dimensions: inhabited settlement, counterpart type (none, cooperative or competitive), shortage, hazard, discovery and objective (trade, alliance, relief, survey or joint task). Compatible compounds include competition for port access during a shortage, a joint emergency response, and an exploration race. Not every composition involves a crisis. The player can trade, offer terms, aid, repair, survey, cooperate, wait or withdraw when legal. The counterpart acts on its own response policy, even after the player withdraws. The local authority has an acceptance threshold and evaluates the rival's relationship. A successful agreement grants access to actual limited local fuel inventory; a rival agreement blocks the focal captain's trade. This is a deliberately simplified model of authority and exclusive port access, not a general diplomatic system or a claim about actual alliance probabilities.

The horizon is three local decision ticks. The focal captain acts first within each tick, then the rival, then local food consumption and hazard losses. An absent focal captain cannot act. Every transition checks nonnegative resource balances and conservation of fuel and supplies. Supplies are abstract units that can be transferred as food or consumed by repair/joint work. Local people can be lost through unresolved hazards or hunger. The rival follows a deterministic policy, not a learned or independently optimized one. The sequence and thresholds are experimental assumptions; sensitivity to initiative order, objectives, population, thresholds and horizon is not yet qualified. A safe outcome means the captain has withdrawn using the observed route cost or has sufficient fuel for that observed return route; this is not evidence that the actual live return journey will succeed.

## Matched arms

| Arm | Candidate generation and selection |
| --- | --- |
| A | Existing native-observation navigation templates: one of damaged return, rescue diversion or compound navigation selected in rotation. A successful assistance request is not treated as a physical rescue. |
| B | Four mathematically compatible compositions, reproducibly sampled with distinct objectives where possible; evaluate all and select using the common viability/consequence heuristic. |
| C | First of four structured proposals from the configured local Worker/Ollama model; evaluate it without repair or selection. Invalid proposals are rejected, not silently corrected. |
| D | Same four neural proposals, no additional model call; validate and select using exactly the B heuristic. If no candidate qualifies, reject rather than fall back to mathematics. |

B and D have equal proposal budgets, although B screens for compatibility during composition whereas C/D may emit invalid candidates. A measures the existing baseline, not the same encounter law; do not interpret A-to-B yield differences as an accuracy improvement on identical tasks. C/D share one call and enable a within-context comparison of selection. The neural model may choose compositions only; it cannot invent effects, state changes or outcome judgments. The local Worker adapter uses the configured model and existing local provider, not a paid/distributed inference service. Neural arms are opt-in; no model outputs are fabricated when the provider is unavailable. A failed call is counted as an attempt and retained as a rejection; no silent fallback.

## Measures

- Viable: at least one legal trajectory satisfies the declared objective and retains return feasibility. In A, viability instead uses the existing navigation reserve test, excluding assistance-only cases.
- Consequential first decision: a successful trajectory exists and at least one legal first action makes success unreachable under the bounded law. This is a conservative formal proxy, not a human playability assessment.
- Diversity: unique composition signatures and distinct sets of terminal outcomes, objective family counts, and per-encounter distinct outcomes. Different resource profiles can produce different outcome signatures without genuinely different narratives; interpret accordingly.
- Agency: at least one trajectory in which a rival performs an action; rival alliance opportunity and focal alliance opportunity counted separately. Neither measure establishes sophisticated adversarial decision-making.
- Costs: native context generation, baseline generation, mathematical candidate evaluation, combined neural inference/evaluation, total wall time; proposal counts and selected trajectory state counts. B/D selected-case rankings prefer viable consequential scenarios with more distinct outcomes, using alliance possibility and rival action as tie-breakers. These are heuristics, not calibrated likelihood or training value.

Every selected mathematical encounter includes its initial state and all terminal trajectories. Nonselected mathematical candidates retain their proposal and evaluation summary, which can be regenerated using the recorded context and exact source. Neural candidates retain evaluation trajectories and the raw response, model identity and call error when applicable. The native navigation baseline retains its decision graph and complete/failed witness paths. These are prospective experimental trajectories, not training/evaluation splits or proof of a learned improvement.

## Run

From repository root, with the current native game authority and Node available:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_arrival_experiment --seeds 100 --contexts-per-seed 10
```

This runs A/B over 1,000 matched contexts and explicitly marks C/D skipped. Run a first local model comparison on 20 evenly spaced contexts with the same full seed and route sample:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_arrival_experiment --seeds 100 --contexts-per-seed 10 --neural --neural-contexts 20
```

For the full four-arm experiment replace `20` with `1000`. This requests 1,000 local Worker calls, not 2,000; it can be substantially slower than the mathematical run. The report separates the common neural subset from the entire A/B sample. Compare A/B/C/D on the paired subset, not unlike denominators. Run a small integration trial with `--seeds 2 --contexts-per-seed 2 --neural --neural-contexts 4` before requesting the full model sweep.

```powershell
python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests/test_mcel_space_captain_arrival_experiment.py game_projects/space_captain/tests/test_mcel_space_captain_preparation.py
```

The runner prints the report location and one line per completed seed, plus a periodic progress line while contexts complete. Evidence stays under `runtime/reports/space-captain/SC29J6-arrival-experiment/`: `report.json`, `comparisons.json`, and compressed `trajectories.jsonl.gz`. The report records source hashes, completion versus blockage, and no claims of native mechanics, model qualification, or measured preparation benefit. Model Worker logs are retained under the run directory if enabled. The experiment does not modify game startup, the Holodeck click path, the core Main Computer, or NanoJev.

## Next decision

Use the data to decide whether a small set of compositional causal laws is sufficient to produce worthwhile encounters, and whether model proposals contribute novel viable compositions. Inspect representative successful, failed and rival-winning trajectories; add native semantics only for the interactions shown to be useful. Before any player-facing admission, validate the actual native authority, persistent relationships, resource effects, response policies, uncertainty, and live versus rehearsal isolation. Measure preparation benefit separately against held-out future encounters. A successful generation count is not a proof of fun, general-purpose world generation or neural training value.
