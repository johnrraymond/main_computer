# GS04A2 — Complementary intelligence in autonomous government

## Research record and objective

GS04 completed two turns in seed 62027001. The AB civilization captured one system, retained it through turn two, increased territory 4→5, population 60→70, capacity 4→5 and inventory 183→275. Fleet went 7→6→8; legitimacy 65→73; unrest 15→0. Technology and pacts remained zero. This is a gameplay witness, not evidence of sustained superiority. GS04A evaluated six archived decisions using observation-only institutional history. AB's mean conditional replay regret was 1.019, AB2's 0.734; AB2 missed the sole territorial acquisition opportunity. No position had an avoidable capital loss.

GS04A1 completed 92 new forwards (192 worst-case before exact prompt deduplication). On the three targeted archived positions, AB=1.843, AB2=1.056, AB3=1.948, AB4=0.270, exact forecast arithmetic=0.812. AB5=4.747 on the two-position compact matched subset; AB4=0.345 on that subset. AB4 retained the conquest decision and selected the diplomatic offer and food shipment that reduced conditional replay regret. All six cached positions: AB4=0.33222222222222203, three optimal choices, zero missed territorial opportunities (one informative), versus AB=1.019. The six positions were retrospective and correlated within the same seed, and the proposed AB4 architecture was selected using them; no survival or generalization claim follows. In GS04A/GS04A1 the territory metric compares minimum territorial holdings between counterfactuals, so the military example is a missed acquisition, not an observed loss of existing territory.

The governing question is whether keeping the original judgment alongside the history-informed judgment produces a more capable civilization in actual gameplay. Freeze the architecture now; do not optimize its weights on the archived decisions.

## Matched worlds and policy

Four distinct worlds, not a four-civilization game:

| World | Seed | Focal policy |
|---|---:|---|
| original-AB | 62027001 | AB (import first two turns) |
| original-AB4 | 62027001 | AB4 from turn zero |
| fresh-AB | 62027002 | AB from turn zero |
| fresh-AB4 | 62027002 | AB4 from turn zero |

Same heldout scenario generator, seat zero, opponents institutional (seat 1) and mobilization (seat 2), eighteen actors per complete turn. Verify the exact starting state for each pair. The fresh seed is fixed before gameplay; it is an additional world under the same generator, not a distribution of independent settings. Original AB prefix is exactly the first 38 sealed checkpoints (36 actions, two ticks) and its initial state; copy into a separate sealed output root after validating source lineage and action receipts. Never alter GS04, GS04A or GS04A1 evidence. Extend the copied baseline under AB if target exceeds two turns. AB4 is never a mid-campaign policy switch.

AB4 = 0.25 R(Wide original) + 0.25 R(Wide AB2 history) + 0.50 R(B). Use the exact GS04A1 retained function including its stable tie handling. No reranking of an intermediate Wide blend. B remains the original LoRA combined readout; preserve its original inputs, anchor selection and fitting lineage. When there is no preceding own institution in the current turn, AB4 is exactly AB. A sole legal action needs no inference. With preceding own institutions, reuse the GS04A observation-history and AB2 prompt constructors exactly; reset at each tick. Prior frames may include actions with no observable changes; their role/order is public and the same AB2 representation is used. No opponent private action keys, hidden enemy data, actual future labels, new gradient training, affixes, generated prose parsing, pruning, or scripted policy interventions.

The legal-set authority, application and tick come from the existing GS04 engine. Conditional projections retain the GS04 observation hypotheses and authored response-policy assumptions. GS04A1 verification uses offline replay labels only to validate historical reports; only numeric readouts and prompt/input identities are imported into live scoring. Exact input and score parity are required for archived baseline reuse. Context reuse additionally requires matching observable history. Fresh AB's committed baseline scores can be reused for AB4 when the entire state, actor, anchor, observations and prompts match. No use of selected action as an input to a subsequent forecast.

## Execution and resumability

`tools.nanojev_sc08b_gs04a2` uses the existing eight GS03 lineage roots plus GS04, GS04A and GS04A1. Output root is separate. `--stage prepare` verifies lineage and creates the four matched starts without native inference. `--stage run --turns 2 --max-new-calls 800` performs the pilot; default 400 new forwards per invocation, configurable up to 4000. Before an entire learned decision, calculate exact new prompt cost for both passes, preflight native token lengths, and pause before any inference if the decision cannot fit. Never truncate the prompt or a legal set. Budget is shared across worlds per invocation, not a bound on total campaign forwards. Repeat identical command on BUDGET_PAUSE; if one full legal decision is larger than the chosen budget, raise the per-invocation budget explicitly. If required projections are unavailable, record BLOCKED_PROJECTION rather than silently choosing another policy. If context exceeds the existing model limit, fail without executing the decision. Uncommitted interrupted calls may be repeated.

Run order: original AB (already imported through turn two), original AB4, fresh AB, fresh AB4. All complete action/tick checkpoints are sealed and hash-chained. Use the same root for extension with `--turns 6`, and only extend further after reviewing evidence (maximum 15). The plan fixes seeds, source hashes and scoring architecture, not the requested stopping turn or per-invocation budget. Existing output checkpoints cannot be rewritten to lower target turns. Source locks prevent concurrent modification; finish active source runs before starting. The report records historical imported model calls separately from newly committed calls and counts logical distinct prompts within each decision to distinguish cache savings from architectural cost.

## Evaluation

Use `summary-report.json` (per-world `report.json` and detailed checkpoints available below `worlds/`). It contains initial and completed-turn metrics, trajectories, orders by institutional role, resource and capital-local measurements and matched AB4-minus-AB differences at the largest completed turn common to each pair. Partial actions are retained in receipts, but not scored as a completed turn. The `worldMetrics` event totals cover all civilizations; do not attribute them to the focal seat without examining the underlying action receipts.

Compare acquisition and retention, fleet, population, capacity, technology, food and energy, capital preservation, legitimacy/unrest, agreements and trade. Compare the causal sequence of institutional decisions as well as aggregates. No claim of strategic coordination solely from growth or an isolated favorable score. Evaluate costs and exposure: AB4 needs extra history-informed Wide evaluations on decisions that have history, but exact caches and identical prompt strings reduce new calls. Imported historical call totals and current-run call totals are not matched timing measurements.

If AB4 performs materially better over matched completed turns in both worlds, extend to six turns before considering GS04B (prospective complementary sequences). If AB4 regresses, inspect actual observable histories and score changes, especially military/diplomatic decisions, before additional prompt or training changes. Two seeds and one seat against fixed opponents cannot establish strategic superiority or capital-loss competence. Do not automatically promote a policy or fit weights based on this pilot.

## Verification scope

Six new local orchestration tests and seven retained GS04A1 numerical tests passed using synthetic authority and substitute scores. Actual uploaded GS04A and GS04A1 reports independently reproduced the three target AB4 score vectors and selections and the six-position AB4 aggregate (0.33222222222222203, 3 optimal, 0 missed territorial opportunities). The complete patched GS04/GS04A source checkout and user's local model/report directories are not available in this execution environment. The actual game-engine integration, native model lineage, full context-length checks and live campaign results require the user's run. The new module imports existing GS04, GS04A and GS04A1 instead of altering their files. The ZIP adds only the runner, tests and this document.
