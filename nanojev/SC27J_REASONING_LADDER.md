# SC27J — Native paired trajectory reasoning ladder

## Purpose

Measure the cost and evolutionary consequences of adding reasoning to the fastest bounded native scripted control. This is a research smoke, not a production admission, a calibration, or a new game law. The scripted control deliberately uses the existing cheap defensive native policy for subject actors; it does not promise the same objective or security competence as SC20. The opponents, seed, starting state, schedule, game law, and horizon are identical between arms. Divergence is descriptive, not a loss function or proof of intelligence.

## Execution

`python -u -m tools.nanojev_sc27j_trajectory_smoke --run --stage 0` runs two scripted worlds, no GPU. `--run` defaults to stages 0 and 1. `--run --stage N` executes just the selected pair; `--run --through N` executes the entire ladder through N. Without `--run`, prints the plan. Defaults: one full native round, seed 62028415, directed scenario, one sampled pair per expression stage, four neural CPU threads. Use `--turns 3` for beginning/middle/endgame on a longer smoke, or `--turns 8` for further evolution. One or two turns cannot cover all three phases. No arbitrary sleep or rendering; independent resident Node processes and two Python workers, no per-commit barrier. GPU inference, when enabled, shares one model and is serialized by a lock; paired wall time includes contention, per-world component timing is also recorded. Neither world sees the other's state. No hardware throughput claim from host-only smoke.

| Stage | A | B | Increment |
|---|---|---|---|
| 0 | script | script | repeatability control |
| 1 | script | math | SC20 relative planner |
| 2 | math | TF32 strategic, 3 scales | neural activity choice |
| 3 | TF32 strategic, 3 scales | TF32 combined, 3 scales | execution parameter choice |
| 4 | TF32 combined, 3 scales | TF32 combined, 5 scales | intermediate scales |
| 5 | TF32 combined, 5 scales | FP32 combined, 5 scales | full numerical precision reference |

Both orientations, all three intervention arms and all three temporal channels are retained at every neural rung. Three scales are the endpoints and center (120/100/80), not the earlier SC27I interior-only 110/100/90 approximation. This endpoint composition is a new live hypothesis. Full five-scale evaluation uses the original SC25 evaluator; reduced-scale evaluation averages only real measured signals. It does not fill absent measurements. TF32 is a candidate, not admitted. All neural rungs require source-bound SC27G1 precheck/calibration evidence and the pinned model/donor/runtime; no fallback, retraining or recalibration. Retained SC27H is the justification for TF32 rather than a repetition of the broad precision grid. FP16 is not part of this initial ladder. The first two rungs need no retained neural report or GPU.

## Native transport and evidence

The resident bridge delegates legal/apply/tick to the exact SC14B authority, start/opponents/view/synthesis to SC17L, and forecast to SC18; the existing SC20 relative composition and eligibility/security checks are retained. The runner does not alter existing hashed reference sources. Native replay executes outside gameplay timing and checks every receipt, state and tick. Every arm retains raw trajectory states in buffered JSONL (flush per round); model receipts and sampled contexts are retained when applicable. Stage completion is checkpointed in report.json. Partial stage files remain on failure; rerun only a selected stage in a new root. No claims of speed-optimal implementation; resident transport eliminates repeated process startup, but expensive planner operations and serialization remain.

The trajectory distance is a symmetric, normalized leaf-wise difference with equal weighting of core native state groups. Missing leaves count as differences. Ordered lists are compared by native position. Raw per-group differences include histories/ledger; the headline distance excludes histories and bookkeeping. Record first exact state divergence, first different action from identical pre-state, every action difference, mean/max/final distance and tick deltas of all polities. Full native state and strategic outcomes remain available for later distance functions. No English classifier, artificial win score, or forced equality of divergent outcomes. Larger distance is neither inherently good nor bad. One round is a smoke, not broad strategic qualification.

Reports: `runtime/reports/space-captain/SC27J-trajectory/run-*/report.json`; each stage has `comparison.json`, `A/` and `B/` evidence. Tests: `python -m pytest -q tests/test_sc27j_trajectory_smoke.py` from NanoJev. CPU/native live stage 0 and stage 1 tested in the assembled Dec 12 source snapshots; GPU stages are not live-tested in this environment.
