# SC27 — Runtime-selectable AI scheduling bake-in

## Governing objective

Develop, characterize and retain multiple qualified AI scheduling policies, not a tournament that eliminates every policy except the fastest. Every qualified policy is intended to be selectable at game initialization and changeable at any time during play. A request to switch must not restart the campaign, reset the round, grant extra actions, alter intelligence/personality settings or discard committed work. Game progression (Rounds / Realtime / Pause) and pacing are independent of inference scheduling. The maximum game speed is the measured sustainable throughput of the selected configuration; at maximum the execution authority incurs no artificial pacing delay. A single fastest observation is not a sustainable-rate qualification.

Headless work precedes UI changes. Preserve the SC18/SC20 mathematical authority, SC26A conditional strategic/execution stages, SC25 paired five-scale and three-channel sampling, calibration, exact identity checks and native game legality. No new training, faculty qualification, production promotion, whitelist changes or deprecated inference substitution.

## SC27A — audit and measured sequential reference

The audit identifies existing code rather than implementing another game loop:

| Existing owner | Relevant contract |
|---|---|
| `tools/nanojev_sc19e_campaign.py` | Native rotating execution order, subject planner/scorer hooks, native opponent selection, committed records and deterministic replay. |
| `tools/nanojev_sc14b_experiment.py` | Validates the exact acted-prefix schedule `(offset + roundIndex) % 18`. Exactly 18 actions followed by one tick. Arbitrary first-ready execution would violate the current law. |
| `tools/nanojev_sc26a_execution_smoke.py` | Existing strategic activity selection followed by conditional same-activity execution. The second stage can depend on the first. |
| `tools/nanojev_sc25_game_smoke.py` | Model loading, precheck cache, inverse calibration, matched control, SC26-compatible scorer and replay receipts. |
| `tools/nanojev_sc25b_temporal_smoke.py` | One complete comparison uses 3 channels x 5 scales x 3 interventions x 2 option orders = 90 requests, excluding preparation/restoration. |
| `tools/nanojev_sc24_logit_pilot.py` | `Native.forward` expects batch size one, exact tokenizer boundary and final-real-token residual intervention; `prepare` performs two donor captures. |
| `tools/sc08b_runtime.py` | Existing masked, right-padded batch readout, for a Wide head. Useful implementation reference, not an interchangeable A/B comparator. |
| `tools/nanojev_register_online_neural.py` | Existing masked variable-length hidden-state extraction. Useful implementation reference, not a substitute for the SC25 A/B logits. |

Crucial boundary: in the current SC19E/SC25/SC26 campaign, polity 0 uses the SC20 mathematical planner (with optional SC26 neural expression). Polities 1 and 2 use native scenario-specific opponent policies, not the SC25 neural reader. Their 12 actions per round therefore make zero neural calls. SC27A measures them honestly. Rival/global neural batching requires an explicitly qualified rival decision-context and expression path; do not silently replace the opponents, generalize a polity-0 prompt to rivals, or compare new rival intelligence against the old native opponents as if the only change were scheduling.

### Implementation

The new `tools.nanojev_sc27a_schedule_bakeoff` entry point invokes the existing campaign. The optional `on_timing` hook records committed-action, tick, round, initialization and replay timings; it does not modify native receipts, actor order, scores or state. Existing `on_commit` HUD listeners remain independent. The SC25 wrapper forwards timing callbacks and optionally skips HTML replay publication while retaining raw native receipts. Its ordinary default behavior is unchanged.

The neural reference invokes the existing SC26 `combined` mode with the actual retained reader and shared precheck. The wrapper measures synchronized forward latency, donor preparation, restoration, and CUDA allocator memory. No new model or inference engine is introduced. Model load, calibration, precheck and matched-control stages are reported separately. The neural baseline uses all six subject institutions with plus/plus expression by default, one comparison per enabled stage, 33 pp beginning/middle and 51 pp endgame; the same SC26 per-institution switches, phase target and dial options are available.

The `frozenWorkload` index verifies the exact set of recorded (case, channel, scale, intervention, option ordering) requests against original prompt hashes and the timed forwards. It binds existing contexts, raw logits, donor direction, decisions and timing artifacts by SHA-256. The subsequent frozen-state batch experiment can consume those original contexts; it must not create replacement prompts. No sampled comparisons produce `NO_SAMPLED_PAIRS`, not evidence of batch parity.

### Operator commands (headless)

From the NanoJev directory, inspect the plan (no model loading or campaign):

```powershell
& $py -u -m tools.nanojev_sc27a_schedule_bakeoff
```

A bounded, GPU-free native reference smoke:

```powershell
& $py -u -m tools.nanojev_sc27a_schedule_bakeoff --run --mode math --turns 1
```

The actual initial neural reference (three rounds, matched math control automatically included):

```powershell
& $py -u -m tools.nanojev_sc27a_schedule_bakeoff --run --mode neural --smoke-routing --turns 3
```

For other configurations use `--help`. Example: `--institution military=off,minus` preserves SC26's independent arms. `--device cuda` is the default; no automatic CPU fallback. Model/revision admission and 3 GiB free-GPU-memory gate are unchanged. No HTML server, browser or HUD is started. Explicit `--smoke-routing` is still required for the neural research thirds/horizon route. A fresh precheck is required after the campaign-source fingerprint change; subsequent exact-identity runs can reuse the existing cache.

All evidence is written to a unique directory under repository-root `runtime/reports/space-captain/SC27A-scheduling/`:

- `benchmark-plan.json`: source hashes, scheduling candidates, settings and host.
- `benchmark-report.json`: measured status, stage durations, per-polity action/turn latency, round throughput, optional inference timing/memory, workload index and blockers.
- `math-timings.jsonl`, `combined-timings.jsonl`: monotonic nanosecond timing events joined to native committed receipts by step, actor and key.
- `combined-inference-timings.jsonl`: synchronized forward and donor-preparation timing observations (neural runs only).
- Existing `math/`, `combined/`, `report.json`, precheck and native replay artifacts. A blocked run preserves available evidence; run again into a new directory, rather than overwriting or pretending to resume interrupted GPU work.

### Measurement semantics

The round throughput is 18 committed actions divided by observed round wall time; ticks are separate, included in the round denominator. It excludes model load, precheck, native initialization, post-run replay verification and artificial pacing. Per-polity active-turn time sums its six action latencies; first-to-last elapsed time also includes any intervening actors due to rotation. Both are useful and must not be conflated. First-action latency is measured relative to native campaign start, and separately after initialization; loading and precheck durations are separate startup costs. Individual action time includes native legal decision generation, planning, scoring, validation, commitment and receipt logging. Planning/scoring are broad wall-time categories; inference timings separately isolate the retained reader. Telemetry and native receipt I/O occur on the measured path; use identical instrumentation across arms. CUDA memory is the PyTorch process allocator, not total device usage. Hardware profiles and sample counts must be retained; no single-round result proves sustainable game speed.

The report rejects missing/duplicate/out-of-order receipts, actor/key drift, changed action budgets, invalid clock accounting and misreported model calls. The sequential control is a reference, not a qualified alternative policy. `REFERENCE_COMPLETE` does not mean that any batching strategy or live switch is implemented.

## Remaining bake-in stages

| Stage | Deliverable / admission boundary |
|---|---|
| SC27B | Exact SC25 A/B batch adapter. Reuse existing masking and real-token indexing patterns; preserve prompt IDs, label IDs, model/donor identity, per-row level and last-real-token residual hook. Frozen sequential vs batch sizes 1, 2, 4, 8, 16, 32, 64, 128 (capacity-bounded); record numerical parity, paired margins, calibrated outputs and selected decisions, elapsed time and peak memory. Report OOM and divergence; no silent fallback. |
| SC27C | Common inference request/result and scheduling policy contract. Policies: sequential, institutional, civilization, rival, global, greedy. Batch compatible independent requests; second-stage conditional work is released only after its dependency resolves. Explicit rival-context admission before rival/global tests. Keep native commit order separate from preparation order. |
| SC27D | Matched headless live campaigns for all eligible policies. Same seeds, starting state, model/settings, action budgets and intelligence for every compared arm; measure preparation reuse, invalidation, wasted computation, valid commits per second and relative-power trajectories. Separate a scheduling-only comparison from any change of opponents. |
| SC27E | Runtime-switch qualification, all 30 directed transitions once the six policies are implemented. Exercise switches during inference, at commit, during a round, during player wait and during pause. Verify exact ownership and cancellation of outstanding work, no duplicate or extra actions, no world reset, native replay/invariants and knowledge isolation. |
| SC27F | Per-policy, per-hardware sustainable throughput and cold/warm startup characterization. Fastest means no artificial pacing delay, not guaranteed service at an arbitrarily selected fastest sample. Retain every qualified policy; do not select one permanent winner. |
| SC27G | Integrate selector at startup and in HUD. Game speed, Rounds/Realtime, pause and Fog of War remain independent. Runtime transition requests should take effect at a safe commit/queue boundary without restart. No HUD work in SC27A. |

Future scheduler transitions must preserve committed native state and actor budgets. A policy must own neither game state nor model weights. Each prepared request needs exact observation, candidate/anchor, intervention, model and dependency identity. A handoff may reuse only fully compatible results; stale work must be revalidated/recomputed. Native game law currently prohibits changing commit order, so any first-ready commit policy that changes order would be a separate game-law experiment rather than an invisible optimization. Scope scheduling policy selection to admission evidence, not nominal availability.

## SC27A patch verification

32 focused regression tests pass, covering native campaign timing/commit observer coexistence, receipt accounting, mocked nonzero and zero-target neural orchestration, exact frozen-workload indexing, existing SC25/SC26 campaign behavior and cache regressions. A real one-round mathematical campaign was also run using the supplied native game source and unchanged full SC20 relative planner; all 19 transitions replayed and its first tick state hash matched the archived SC26A baseline `ce64ad9504d56d5f0c10b5e7c5584d7b34f5103e5559d12606e57e14fc2fb957`. No live neural GPU qualification was performed in the patch environment; timings on the operator's RTX hardware remain to be measured. No scheduling policy other than the sequential reference is implemented in this phase.

## Consolidated SC27B–G implementation: authorized-stage scope

The follow-on patch implements `tools/sc27_scheduler.py` and `tools/nanojev_sc27_schedule_bakeoff.py`. It uses the existing native campaign, SC26 selector, precheck, calibration, reader and native commit authority. It does not introduce a second game scheduler or change native actor order. All candidate profiles remain independently selectable; the fastest batch size **within** each qualified policy is chosen for that policy, not a winning policy for the game.

| Phase | Implemented | Qualification limit |
|---|---|---|
| B | Real masked, variable-length tensor forwards, per-row signed residual intervention at the final real token, exact input/label binding, logical request accounting; frozen batch-size sweep 1–128. | Run on the target model/GPU. |
| C | Shared request/result dispatch; frozen grouping for all six policies. Live sequential, institutional, and greedy-ready-stage policies. | Civilization/rival/global live preparation requires native speculative-state authority; existing rivals have no neural requests. Greedy here sorts currently ready stage requests by length, not an asynchronous cross-actor queue. |
| D | Matched headless reference and candidate campaigns using the same seed, calibration, pair budget and execution law. | Only live-eligible policies; frozen cross-actor comparisons cannot prove live performance. |
| E | Latch scheduler changes at the next native action boundary; test directed switches at native boundaries within the candidate campaigns, plus targeted real inference handoff checks. | Six possible directed transitions among the three implemented live policies, not 30 across six. |
| F | Measure per-policy native turn/round throughput, forward throughput and peak CUDA allocation. Runtime speed 10–100% of observed active action computation; at 100% there is no artificial delay. | This is action-relative pacing, not a guarantee of exact whole-round throughput; manual response time and ticks remain distinct. |
| G | Setup and live HUD scheduler selection, independent speed setting, active/requested policy indicator and measured actions/s. | Unqualified entries disabled. Existing Rounds/Realtime, Fog and manual decision deadlines unchanged. |

### Run once on target hardware, then play

```powershell
cd nanojev
& $py -u -m tools.nanojev_sc27_schedule_bakeoff --run --smoke-routing
& $py -u -m tools.nanojev_sc26a_play --smoke-routing
```

Use `--batch-sizes 1 2 4 8` for a bounded sweep, or omit for all eight sizes. No-argument invocation displays the headless plan without loading a model. `--device cpu` is explicit, never an automatic CUDA fallback. The bounded benchmark starts from all 270 retained precheck prompts across three phases, times each unique ordered batch plan once, then compares identity, max absolute logits and choice mass (1e-5), calibrated probability and separation (0.01 percentage points), direction and selected-stage parity, then verifies complete native action keys/tick hashes and all directed switches for the candidate subset. Only batch sizes >1 with actual multi-row forwards can admit an alternative policy. Native replay and existing calibrated game checks remain mandatory. OOM/divergence is reported, not hidden by sequential fallback. Each candidate must be separately admitted; `SEQUENTIAL_ONLY` and `PARTIAL_SCOPE_QUALIFIED` are explicit outcomes, not full-scope completion.

Reports are under `runtime/reports/space-captain/SC27-scheduling/run-*/` with per-campaign `schedule-timings.json`, raw prompt and native receipts, and `schedule-report.json`. `latest-admission.json` in the parent directory is emitted only after successful candidate/switch checks. It binds the report SHA256, sources, model/runtime identity, native law and math sources; the HUD uses it and rechecks the live reader identity before any neural campaign. No local fixture or mock report is shipped as admission evidence. In a math-only game, batching has no neural workload to accelerate. Existing profiles become invalid when relevant sources/runtime change. A fresh precheck is required only when the existing precheck binding changes. The bounded runner and opt-in SC25 preparation/phase-routing hooks do not alter that binding.

The source audit is a substantive blocker for the full six-policy requirement. It is not solved by a larger tensor batch. Cross-actor speculative preparation would require a native, visibility-preserving preview/revalidation contract, and rival neural policies would require their own qualified decision-context pipeline. Neither is implemented or represented as working here. No full Qwen GPU run was performed in the patch environment.


## SC27B–G1 — Bounded, resumable benchmark

The original runner generated a complete three-round sequential neural campaign before trying any batch size, repeated equivalent frozen groupings, and paid for a further full switching campaign. The replacement starts from the passed SC25 precheck evidence. The actual calibrated row and donor direction are unchanged. Each of the three retained comparison contexts has all 90 requests (three channels, five scales, three interventions, two orderings). There is no reduction in per-comparison intelligence sampling.

1. Load the model once per invocation. Reuse the existing content-verified precheck cache; on a cache miss, execute the unchanged three-phase precheck. The new opt-in preparation callback stops the SC25 wrapper after successful calibration and avoids an unnecessary matched math campaign.
2. Verify the retained prompt hashes, complete 270-request coverage and regenerated donor direction hash. Time the shared singleton reference once. Sweep the requested batch sizes; exact ordered batch plans share a measurement, including civilization/global/institutional aliases on this limited sample. Greedy grouping stays within a ready stage, as in live play. Rival requests remain not applicable. Preserve the existing logit, mass, calibrated probability and direction tolerances. Stop an OOM policy's larger sizes; do not silently fall back.
3. Only if a multi-row batch passes parity, run the matched live sequential reference and one live campaign per eligible policy. Default **one round**, explicitly routed as beginning phase, with all 18 actions, economic tick, paired strategic/execution expression, native replay, eligibility and override checks. This is short-horizon qualification, not a long-campaign or all-phase live equivalence claim. `--turns 3` or greater requests the previous extended live horizon, not the fast default. The frozen sample still covers all three phases regardless of live horizon.
4. Exercise scheduler transitions at actual native rival-action boundaries in the candidate campaigns; subject decisions retain their assigned policy for comparable inference timing. Additionally exercise each admitted directed handoff with two real retained prompts and compare both logits and choice mass. This removes the separate full neural switching campaign. It is boundary and targeted inference qualification, not an exhaustive concurrent mid-forward stress test.
5. Atomically checkpoint completed forwards under `sweeps/<batch-plan-hash>/checkpoint.json`; report progress for multi-prompt batches and every ten singleton forwards. Elapsed inference measurements exclude checkpoint writes. Completed live campaigns are hash-verified before reuse; interrupted live campaigns restart that campaign in a new attempt directory, preserving the partial evidence. No native game-state checkpoint/resume is claimed. A resume validates sources, plan, hardware/runtime identity, calibration and retained precheck evidence before reusing results. An old pre-G1 run cannot be resumed with the new format, but its valid precheck cache can be reused. A rerun after interruption repeats model loading/donor setup and the small directed handoff checks, not completed forwards or campaigns.

Fast default (run from `nanojev`):

```powershell
& $py -u -m tools.nanojev_sc27_schedule_bakeoff --run --smoke-routing
```

For a smaller sweep, use `--batch-sizes 1 2 4 8` (singleton reference always measured). For continuation, use the exact run directory printed by `SC27 REPORT` (omit the final `schedule-report.json` filename), with the same non-default arguments as the interrupted invocation:

```powershell
& $py -u -m tools.nanojev_sc27_schedule_bakeoff --run --smoke-routing --resume "<run-directory>"
```

No HUD, native law, rival intelligence, or scheduler availability changes in this correction. Existing scheduler admission reports remain source-bound; a revised report must qualify batching on the actual hardware. The live candidate count may be zero if strict parity fails. Actual speedups are not claimed until measured.

Verification: 41 focused regression tests passed, including CPU tensor batching, the bounded run and profile with fixture inference, exact sweep aliasing, interruption/resume, retained precheck cache, native campaign hooks, and the original SC26 expression contracts. A separate real native one-round run with fixture inference completed 18 actions and one economic tick, with native replay verification. No live Qwen GPU qualification was performed in this environment.

## SC27H — Inference-level bottleneck bakeoff (headless)

The completed G1 report retained a 270-request FP32 reference at 4.965 requests/s. Institutional batch 2 measured 5.378 requests/s (+8.3%); batch 4 and 8 were slower. All tested directions and pair winners matched, but the original 1e-5 logit/mass and 0.01 percentage-point gate rejected all multi-row configurations. Those results are retained, not overwritten. The cause of poor throughput is not yet established.

SC27H is a diagnostic of the same SC25/SC26 intervention implementation, not a new intelligence method, native policy, training run, or scheduler admission. It reads the most recent compatible completed `SC27-scheduling/run-*/schedule-report.json`, verifies all retained precheck file hashes, model/runtime identity, prompt hashes, token IDs, label IDs and the layer-13 donor vector, then uses the cached evidence directly. Missing or changed evidence blocks; it never regenerates precheck or a game campaign. The earlier report and admission profile are read-only.

| Engine | Discriminating change |
|---|---|
| legacy | Original SC27G1 batch function; retained full measurements, narrow new controls at size 1/8. |
| vector | CPU tensor packing and one vectorized host readout; union-of-final-positions vocabulary projection retained. |
| gather | Same packing/readout; backbone only, gather each row's actual final token before one vocabulary projection per request. |
| bucket | Gather plus actual token-length grouping to reduce padded work. |
| branch | Identical prompt's neutral/plus/minus triplet: one neutral backbone pass records the post-layer-13 residual and actual suffix-call arguments; replay only the suffix on the two modified rows, normalize and project once for each of the three results. No mutable KV cache or speculative state. |

The branch path computes the prefix once per triplet (rather than three times) and processes the neutral suffix once and the two altered suffix rows in a single batched replay. This is not a claim of a 3x speedup, nor does it cache different prompt content. Unsupported suffix arguments, incomplete layer capture, or output drift are explicit failures. Neutral-only legacy/gather controls at size 1 and largest requested size distinguish ordinary model throughput from intervention-heavy measurements. Precision arms: FP32 (TF32 disabled), FP32 with TF32, FP16 and BF16; report actual settings and unsupported hardware. Separate fresh FP32 loads prevent irreversible lower-precision conversions from contaminating later arms. The exact retained donor direction is loaded without recomputing it.

The screen is 54 requests: W=100%, all three channels, both option orders, all three interventions, all three phases. It is a diagnostic screen, not full five-scale qualification. FP32 compares all optimized engines and the narrow legacy controls; other precisions compare gather/bucket and branch. The requested sizes default to 1,2,4,8,16; branch always has three logical requests (one neutral and two suffix branches). Full confirmation defaults to the fastest raw-compatible measured engine per precision plus a separate FP32 branch/nonbranch comparison (at most five full sweeps). If none meet screen bounds, the fastest diagnostic is still reported with its errors. `--full-all` confirms all measured screen cells; `--screen-only` omits all confirmations. Results preserve each measured arm, not just the fastest. Full confirmation uses all 270 original requests. Original admission gate is unchanged and reported alongside a **research-only** gate: exact input identity, finite outputs, max logit error <=0.05, choice mass error <=0.001, calibrated probability/separation error <=0.1 percentage points, unchanged direction and pair winner. These explicit diagnostic thresholds are not production acceptance and do not infer independent generalization from three contexts.

Reports contain per-cell elapsed time, requests/s, actual GPU peak allocation/reservation, raw error maxima, parity, prefix/suffix row counts, padded/real token counts, vocabulary positions and stage timings. GPU stage intervals use CUDA events; total wall time includes packing, model computation, host readout and synchronization, excludes checkpoint writes and warmup. Optimized paths use exact pretokenized prompts; legacy timing includes tokenization. Report the one-time full tokenization separately, and compare full measurements both with and without that cost against the historical reference. The `vector` vs `gather` comparison separates vocabulary projection from vectorization; `gather` vs `bucket` separates padding. These are diagnostic measurements, not GPU kernel utilization counters. Complete groups are atomically checkpointed; exact plan/source/reference/hardware binding is required for reuse. Interrupted cells resume at their next unfinished group (warmup can repeat). OOM and blocked configurations retain evidence; no hidden fallback. No new HUD integration or scheduler admission.

```powershell
cd nanojev
& $py -u -m tools.nanojev_sc27h_inference_bakeoff --run
```

To restrict the diagnostic to a small first pass, use `--precisions fp32 tf32 --batch-sizes 1 2 4 8 --screen-only` instead. To select a specific retained report, use `--reference <path-to-schedule-report.json>`. To resume an interrupted run, add `--resume <SC27H-run-directory>` and repeat the exact other options. Reports are in `runtime/reports/space-captain/SC27H-inference/run-*/report.json` with `cells/*/checkpoint.json` receipts. No precheck inference, native simulation, scheduler promotion or changes to prior caches. Actual Qwen CUDA measurement remains required on target hardware. Local CPU tensor fixtures exercise mixed lengths, post-block branching, vectorized readout and checkpoint recovery; they are not Qwen GPU evidence.

## SC27I — historical throughput recovery

See [SC27I_THROUGHPUT_RECOVERY.md](SC27I_THROUGHPUT_RECOVERY.md) for the controlled autocast, layer precision, attention kernel, prompt representation and sampling ablations. SC27H evidence is retained; no production admission or whitelist change follows.
