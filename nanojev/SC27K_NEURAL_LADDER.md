# SC27K / M7 — Isolated neural reasoning ladder

Objective: discover the incremental cost and evolutionary effects of neural techniques with the mathematical planner, native law, initial state, seed, opponent policy, actor schedule and pair limit held fixed. No changes to mathematical planner, model training, donor, calibration or production admission. Do not interpret trajectory distance as competence or assume convergence.

Apply after SC27J, SC27I and their existing dependencies. Run from NanoJev:

```
python -u -m tools.nanojev_sc27k_neural_ladder --run
```

The default runs the screen and all rungs, one native round each. `--screen-only` runs only the neutral speed screen. `--through 1` runs the math control, singleton and batch worlds; `--through N` runs the ladder through the indicated zero-based neural rung. `--turns 3` covers beginning/middle/endgame. `--pairs 4` is the default maximum eligible challenger pairs per decision stage, needed to make real batching possible. `--repeats 2` is the default screen replication. A one-round smoke may have fewer available challengers and covers only the beginning phase. No unmeasured values are fabricated and no padding duplicates are introduced to increase measured throughput.

## Screen

Read verified SC27G1 evidence (including the pinned FP32 model/runtime identity and donor). Use 18 distinct W=100 neutral requests from the three retained contexts (three channels, two orientations). First time singleton execution of FP32, TF32, FP16 autocast, FP16 weight storage, BF16 autocast, BF16 weight storage. Each configuration loads the original pinned weights afresh. Then measure widths 2, 4, 8, 16 only on the fastest valid singleton engine. Report the fastest measured multirow batch, even if it is slower than the singleton, and flag that fact. If every multirow width is blocked, width one is retained and no batching improvement is asserted. Report raw unamplified neutral shift error and choice-mass error, preference changes, physical batches, peak allocated VRAM and measured throughput, including precision-context overhead but excluding one-time tokenization and warmup. The selected engine is a speed-first diagnostic, not a numerical or strategic qualification. The two separate stages avoid another large factorial grid.

## Neural rungs (zero-based)

| Rung | Technique added | Logical measurements/pair |
|---|---|---:|
| 0 | Neutral, one orientation, phase prompt, W=100 | 1 |
| 1 | Batched independent requests, same precision and semantics | 1 |
| 2 | Reversed orientation, average oriented logit margins | 2 |
| 3 | Plus/minus directional samples | 6 |
| 4 | Shared-prefix directional triplets | 6 |
| 5 | W=120/100/80 | 18 |
| 6 | All five W values | 30 |
| 7 | Short temporal channel | 60 |
| 8 | Long temporal channel | 90 |
| 9 | Separate execution-parameter stage | 90 per sampled pair |

Rung 0 uses the existing bounded neutral modulation of the mathematical probability, not an invented fake positive/negative contrast. No intervention until rung 3. Reduced sampling composes only the observed channels and W values. The full configuration uses the original SC25B evaluator. Every decision passes the original eligibility/security checks. Each profile retains its exact requests and derived decisions. Rung 4 changes actual physical grouping to one shared-prefix triplet; it does not claim multi-triplet batching. The screen covers the single-call method, not its subsequent amplified directional fidelity.

The mathematical control and rung 0 run as two independent resident worlds concurrently; later rungs start from the identical seed/state and reuse previously completed comparison trajectories instead of simulating them twice. Each reports actual logical inference calls, full backbone invocations, suffix replays, observed batch widths, model/encoding/planner/native times, full states, decisions, native replay, distance relative to preceding rung and mathematical control. Batch-size differences that are not exercised by native candidate availability are disclosed in `liveBatchCoverage`; `neuralCoverage` identifies vacuous comparisons. `--through` selects an initial prefix of the ladder, not a resumable arbitrary stage. Partial artifacts are retained on error. Reports: `runtime/reports/space-captain/SC27K-neural-ladder/run-*/report.json`.

No claim that the fastest neutral engine will remain the fastest or most competent once all mechanisms are added. This smoke answers that empirically. Test command: `python -m pytest -q tests/test_sc27k_neural_ladder.py tests/test_sc27j_trajectory_smoke.py`. GPU live execution not verified on the build container.

## SC27L — expanded computational speed screen

SC27L supersedes the narrow speed screen above; the M7 ladder and mathematical authority remain unchanged. This cumulative replacement can be applied after SC27J, whether or not SC27K has already been applied. The entry point remains `tools.nanojev_sc27k_neural_ladder`.

The screen executes 18 distinct retained W=100 neutral prompts (three contexts, two orientations, three channels), not repeated copies within a physical batch. The initial **live game rung** still uses one neutral, forward-orientation, phase-channel invocation at W=100 per candidate pair. The screen's repeated passes measure throughput, not intelligence or calibration.

1. All six original precision modes × batch widths 1, 2, 4, 8, 16. Independent fastest singleton and multirow selections.
2. One-factor contrasts: legacy full projection, vector selection, gather, length bucketing, direct eager tensor execution, per-layer prefix/suffix autocast or TF32, forced math/Flash/efficient/cuDNN SDPA, compact prose and records, persistent exact-prefix KV cache (common-prefix and up-to-64-token variants), CUDA graphs, fullgraph `torch.compile`/Inductor, native Triton vocabulary reduction. Use singleton and a bounded baseline batch width rather than a full Cartesian product. Measure limited recompositions of component winners, not predicted speed.
3. Test all three signed levels on the chosen batched engine; if unavailable, explicitly record a blocked probe and test the next measured candidate. Actual branch tests use 54 retained W=100 rows (18 complete signed triplets); width denotes number of independent triplets, not logical requests. Each neutral batch supplies prefix activation and real per-layer suffix argument templates; a single 2N suffix batch evaluates the +/- interventions. Screen each precision at one triplet and sweep the fastest two plus the matched directed configuration at widths 2, 4, 8, 16.
4. Start the game with the fastest valid measured singleton. Introduce true batched execution, paired orientations, signed interventions, branch execution, then scale/channel/selection increments. Record exact executor specs and flag changes in comparison records. If fastest singleton, batch, direction or branch use different configurations, those trajectory comparisons are **composite** changes, not isolated causal effects. The retained screen provides matched computational contrasts. No output cache or synthetic readout is allowed.

KV entries are bounded, keyed by exact prefix token IDs, and scoped to the executor and frozen model. Deep-copy and batch-expand the retained cache before consuming the actual suffix; check that prefix length remains intact. The report distinguishes hits, misses, distinct-prompt reuse, reused tokens and physical backbone invocations. Graph capture is bounded to two resident padded shapes; setup, subsequent capture, compilation and warmup costs are recorded rather than silently removed from timed requests. `torch.compile` requests fullgraph execution with Inductor and does not deliberately fall back to eager. The standalone Triton kernels preserve full-vocabulary choice mass and both answer logits. This is new Triton reduction code, **not** the recovered original hand-written NanoJev kernel. Unsupported CUDA, Triton, SDPA, cache or compiler contracts are explicit BLOCKED cells.

The original trained DecisionModel attention head and historical Triton implementation are not supplied, and the old five-candidate task has no common signed strategic readout contract. Do not select it as a current engine. `--run --historical-only` delegates to the SC27I historical reproduction, using the existing original localhost service and original `unit_ai_test.json` request; it records available original sources separately. Optional `--historical-root` and `--historical-request` override the historical paths. No training or service installation is performed.

Commands from `nanojev` using the existing interpreter:

```powershell
& $py -u -m tools.nanojev_sc27k_neural_ladder --run --screen-only
# Use the completed report path printed by the screen; don't repeat the screen.
& $py -u -m tools.nanojev_sc27k_neural_ladder --run --screen-report "C:\path\to\SC27L-neural-ladder\run-...\report.json"
# Or screen and full game ladder in one invocation:
& $py -u -m tools.nanojev_sc27k_neural_ladder --run
```

`--skip-compile` explicitly records compile as skipped/blocked if the operator does not want to incur compiler setup. GPU compilation can be much more expensive than eager inference. `--repeats 1` is the quickest screen, `--through 1` limits the game to the first two neural rungs. The report is written under `runtime/reports/space-captain/SC27L-neural-ladder`; per-cell rows and receipts are retained, and reuse verifies source, reference and selected-cell hashes. Raw probability errors/reversals are diagnostic, not the 5 pp aggregate strategic test; no production or whitelist admission, no recalibration/training, and no guarantee of trajectory competence. GPU-specific code paths need live validation on the target system.

Local verification: 14 focused tests passed, 1 CUDA-only Triton test skipped. CPU tests cover actual tensor execution, mixed-length multi-triplet branching, exact-prefix causal cache copy and reuse, selection orchestration, and existing prompt/ladder contracts. No claim of CUDA performance or Qwen cache/graph/compiler compatibility is made from these CPU tests.
