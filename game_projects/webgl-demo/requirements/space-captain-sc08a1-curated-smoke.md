# SC08A2 — Self-contained progressive smoke

SC08A2 supersedes SC08A1's manual solver-paste workflow. The default command runs all ten challenges serially, with no input prompts, external services, live component generation, or local-model inference. The previous `--paste` argument is a deprecated alias for this unattended offline smoke; it no longer reads stdin.

## Operation

Apply SC08A2 after SC08A and SC08A1. It retains SC07AB's authoritative game laws and the ten curated components. The smoke releases the components at game turns 4, 8, ..., 40, and finishes at turn 44. Prompts remain archived, but are not presented to an operator for answers. For each component, a bundled authored structural algorithm is frozen and tested on two unseen instances, against five bounded search controls and a separate feasibility witness. The authored algorithm is not live model output. Neither verifier nor witness is sent to any model. The candidate program cannot access these private implementations.

The ten components cover modular constraints, conservation, bipartite matching, graph coloring, exact reserve packaging, precedence, interval coverage, shortest paths, spanning trees, and nonlinear inverse relationships. Their algorithms use public laws and do not hardcode instance seeds or witness plans. Their success establishes a calibration baseline, not autonomous invention, learning, or generalization. Search receives the existing limited oracle; the structural solvers use public state and laws. This is not a matched end-to-end compute comparison or a proof that beam search is fundamentally unusable.

Each candidate must pass legal replay and independent verification on both instances before its associated existing institutional order may be authorized. The paired control timeline waits at these attachment points. Ordinary institutional policies continue. If a relevant order is not legal, the report records `BLOCKED_BY_GAME_AUTHORITY`; no order is invented or forced. This is a staged laboratory replay, not full integration of generated mechanics into the production galaxy.

## Run once

```powershell
cd "$env:USERPROFILE\main_computer"
python new_patch.py "$env:USERPROFILE\Downloads\SC08A2-self-contained-progressive-smoke-patch.zip"
cd nanojev
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -u -m tools.nanojev_sc08a_discovery_bakeoff
```

The default journal is `runtime/reports/space-captain-sc08a-curated/self-contained-v2/`. The old SC08A1 `default/` journal is left unchanged. Running the same command again resumes pending trials or reports completion without redoing completed trials. The journal retains source hashes, prompts, frozen algorithms, trial evidence, and consolidated report. A fresh `--run-dir` starts a separate experiment. No parallel workers are launched. Each trial has a two-second search/solver wall limit (replay separately measured), 192 oracle calls (768 for expanded beam), and 250,000 guest instruction limit. A run lock protects each journal. These are bounded trial budgets, not a guaranteed host CPU or overall wall-time cap.

For explicitly requested local model experiments, `--local --model <installed-tag>` continues to permit one bounded automatic request per invocation, with no stdin and no retries. It selects a separate default journal for that model. No model is chosen automatically. This optional mode is not the smoke workflow. The prior `--legacy-live` remains explicit opt-in only.

## Acceptance

```powershell
& $py -m pytest -q --confcutdir=tests tests/test_sc08a_curated.py tests/test_sc08a_discovery.py
```

The default test forbids stdin and network access, requires all ten completions, twenty successful authored-solver trials, one hundred search-control trials, the 44-turn timeline, and zero invalid game orders. It verifies resume without executing any new trials. Other tests retain the separate witness checks, one-request safeguards, and model mock tests. No live model inference is required.
