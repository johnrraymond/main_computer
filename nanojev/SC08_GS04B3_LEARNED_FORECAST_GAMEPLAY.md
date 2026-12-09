# GS04B3 — Frozen learned-forecast gameplay pilot

## Objective

Test whether the strong conditional decision performance of GS04B2B translates into actual civilization-wide capabilities. See `SC08_GS04B2_INTELLIGENCE_COMPOSITION_FINDINGS.md` for evidence and limitations. This is a controlled pilot, not policy admission or a substitute for independent survival qualification.

## Matched worlds

Use two fresh heldout seeds 62027011 and 62027012. For each seed run a separate AB world and a learned-forecast world, both from turn zero, same initial state, focal seat 0, existing institutional opponent at seat 1 and mobilization opponent at seat 2. Use all 18 actors, rotating order and unchanged GS04 game laws. Two turns initially; extend the identical four worlds to six, then up to fifteen if warranted. Interleave completed turns across the four worlds. Retain action and tick checkpoints; no policy switch midgame.

All focal institutions execute the same AB numerical path. In the experimental world only industry and military multi-action decisions receive the frozen GS04B2B forecast coordinator. Other focal roles remain AB by design. A forced action needs no inference. No new laws, decision scripts, head training, legal candidate pruning, or affixes. Incomplete forecasts stop the experimental world rather than silently changing policy. Use the full candidate set; no access to conditional replay truth in gameplay selection. Reuse exact matching AB records from baseline worlds, validated against the existing prompt set and observation. The original GPU capture identity is required.

## Frozen policy provenance

Reconstruct the nine coefficients from the eight original development positions and sealed GS04B/B1 evidence. Require parity with the GS04B2B report and the documented coefficient vector, and reproduce all eight historical learned-forecast selections, scores and regrets (seven optimal; mean 0.027083333333335347). No fitting on new games. The forecast bridge is the unchanged GS04B1 observation-only hypothesis implementation. Existing AB on CUDA; domain arithmetic and linear synthesis are CPU operations. There is no additional neural advice prompt in the winning architecture.

## Evaluation

Report final and per-turn focal territory, population, fleet, capacity, effective capacity, inventory and stocks, credits, legitimacy, unrest, technology, damage, pacts, routes, and capital measurements; world event counters are distinguished from focal totals. The world report preserves each action's underlying AB scores, forecast inputs and selected policy when applicable. Report advisor decisions and the number that changed AB's preferred action, actual model calls and archive reuse. Compare only turns completed by both worlds in a seed. Do not optimize a single aggregate power score after observing results. Report trade-offs, including survival and economic/military capability. A difference in territory acquired is not proof of long-term strategic superiority. Do not claim a direct causal effect of a particular order from unmatched later states.

## Operational use

Apply this additive ZIP with `new_patch.py` from main_computer. The new module is `tools.nanojev_sc08b_gs04b3`. It uses existing GS04, GS04A1, GS04A2, GS04B/B1/B2A/B2B code and existing source reports. Arguments: `--prior`, `--p4`, `--p3`, `--p2`, `--p1`, `--screen`, `--parent`, `--gs03`, `--gs04`, `--gs04b`, `--gs04b1`, `--gs04b2a`, `--gs04b2b`, `--root`, `--turns 2`, `--max-new-calls 800`, `--stage run`. All source report directories and output root must be disjoint. A prepare-only stage validates ancestry, reconstructs historical parity and seals starts without GPU execution. Resume with identical arguments on BUDGET_PAUSE; if next full action set costs more than the invocation budget, increase budget explicitly (max 4000). Do not split legal action sets. Extend by raising `--turns` only. Existing source reports are not modified except transient existing lock handling. Output `summary-report.json`, `worlds/<seed>-<policy>/report.json`, sealed checkpoints, and diagnostic failure or blocked-projection reports as applicable.

## Local verification and limitations

Dedicated and existing advisor/gameplay orchestration tests: 36 passed. New tests verify the exact forecast input transform, actual exported laboratory forecast execution on fresh seeds with authored prefixes, scoped decision authority, full-set budget pause, checkpoint recovery and matched completed-turn accounting. The original GS04 implementation and local CUDA model/checkpoint data are not present in the testing checkout; native integration, exact historical replay parity and new neural gameplay remain to be verified on the user's machine. No actual gameplay results are asserted by this patch. This pilot deliberately does not extrapolate learned role-specific coefficients to the ruler, civic, intelligence or commerce institutions.
