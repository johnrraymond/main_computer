# GS04 — Closed-loop playability and strategic capability

## Objective

Freeze the intelligence recovered through GS03P6 and observe what it accomplishes in the unchanged Space Captain game. This is an operational research pilot, not a production-policy admission or a claim of superiority. It precedes further consequence-head training (GS03P7).

## Matched pilot

Five separate worlds, same new seed 62027001, heldout connected topology, same starting state, seat 0 experimental civilization, seat 1 institutional and seat 2 mobilization. Each has six institutional actors; rotating public actor schedule, all 18 actors act before each tick. Default two turns; extend the same sealed run with a larger `--turns` (up to 15). No extra affixes, parsing of model prose, generated text, scripted crisis switch, game-law edits, candidate pruning, or new gradient training.

- A: context-matched Wide from GS03P/P5/P6 (not the older affix-conditioned GS01 A).
- AB: equal midrank combination of A and B. B is the reranked mean of the three LoRA ridge rankings (pairwise against deterministic non-wait anchor, component probability, and trajectory). Use P5 stable top ties. Anchors follow the existing hash schedule, with a live decision ID derived from state digest and actor; anchor sensitivity remains a limitation.
- Exact: matched four-turn responsive expected utility arithmetic, using identical hypotheses and weights; not an oracle and not GS01 one-turn exact.
- Mobilization: unchanged authored control.
- Random: seeded uniform legal choice, one replicate.

## Frozen intelligence and evidence boundary

Read the completed P5 lineage and verified activation cache. Reconstruct the three ridge readouts using precisely the three original fit groups (28 rows including the pairwise reversals). Verify the reconstructed readouts against the original scalar fitting function and all P5 recorded A, B and AB selections before running. No fit on GS04 states or P6 fixtures. Load the exact prior Wide/LoRA model and verify its tensor, tokenizer, execution and head identities. Only LoRA is needed for A and AB; no base-model passes. Existing prompt construction computes forecast-derived mathematical labels as part of its implementation; live policies discard these labels, and never calculate real-state future truth. Exact control alone selects by forecast-derived arithmetic.

`sc08b_gs04.js` reconstructs the GS03 observation-only hypothetical projections, including the isolated one-tick and four-tick responsive trajectories. It does not compute the offline true-state counterfactual trajectories. Complete legal sets and state/observation hashes are passed to existing SC07AB authority. Forced sole legal action needs no inference. If any required hypothetical projection is unavailable, stop and report BLOCKED_PROJECTION; do not prune or substitute another strategy. Forecast continuation still uses authored institutional/mobilization responses and focal waits, not prediction by AB of its own subsequent decisions. The engine's legal-set authority remains the same as before.

## Execution and budget

Default 400 new backbone evaluations per invocation across learned worlds. Budget check happens before a complete decision; BUDGET_PAUSE means no partial decision is applied. Repeat the same command to resume. In-memory deduplication uses exact prompt strings with one frozen model identity; it is not a cross-invocation cache. Committed state and score receipts are hash-bound checkpoints after each action and tick. An interrupted, uncommitted action can require re-evaluation. Prior run directories are never changed except OS lock coordination. CPU stage executes three control worlds without loading the GPU model, after verifying prior cache and readout parity.

## Measurements

`summary-report.json` compares each world's completed-turn focal metrics (including population, fleet, capacity, technology, legitimacy, unrest, territory, pacts, routes, capital food and energy minimum, capital count minimum, orders by role and game event totals). Partial-turn outcomes are excluded from final completed-turn measurements; progress counters include committed actions. Detailed world reports and action checkpoints retain complete legal candidate scores and numeric authority receipts, prompt identities, token hashes, and component scores. Compare trends against the matched starting state; two turns are only an execution and initial behavior pilot. Extend before drawing sustained strategic conclusions. Do not infer survival competence merely from absence of attacks in the pilot. The single seed, seat and random replicate are not population evidence.

## Local verification

CPU tests execute all three controls for two turns under actual game laws. Stub-score tests exercise complete legal application, interruption/budget boundary, resume and extension. Projection parity against GS03 and synthetic ridge/blend parity are tested. Actual native model inference, Windows lineage verification against the user's local reports, and learned campaign performance require the user's run.
