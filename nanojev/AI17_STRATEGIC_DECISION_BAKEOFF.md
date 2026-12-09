# AI17 — Space Captain strategic decision qualification

## Objective and boundary

Reverse the research direction: measure useful decision capabilities for the game, not abstract benchmark gains in isolation. The first executable campaign measures three-way strategic intent selection under explicitly stated captain preferences, uncertain external behavior, expected/worst-case decision rules and (for the evidence cases) Bayesian belief revision. It compares real elapsed time and decision accuracy. No model publishes a game order. The game remains authoritative over legal actions and outcomes.

Source anchors from the supplied snapshots:

- `main_computer/strategic_ai_definition.py`: `game.strategicAI.definition.v8` and state v8; actors, goals, actions, observations, beliefs, memories, proposals, commitments, cooperation, opportunity state, communication and outcomes.
- `main_computer/tactical_ai_service.py`: tactical-v6 model receipt and pairwise decision contract.
- `pretty_docs/nanojev/captain_jacket_matrix_database_v1.md`: independent jacket and observation; provisional utility labels, AB/BA pairing, explicit boarding constraints. Historical boarding deployment/recall/abandon durations are 30/24/12 s; direct withdrawal unavailable while deployed commitments remain unresolved.
- `pretty_docs/nanojev/GAMER_V1_V33_LEARNED_GAME_DECISION_SHADOW.md` and V34: V33 pooled-text DEV failed (47/90); V34 structured-input supervised decision head achieved 389/390 DEV in source/optimizer tests, not certified live holdout. Asymmetric and non-reversing controls matter.
- `pretty_docs/nanojev/GAMER_V1_V42_OOD_DEV_AUDIT.md`: familiar-surface success is not independent surface generalization.
- `pretty_docs/nanojev/GAMER_V1_BACKBONE_RESEARCH_CURRENT.md`: multilayer evidence can help but adapters/S/R have caused retention losses. No automatic production rewrite.
- `AI16_PREFUNK_ADDRESSING_EXPERIMENT.md` and completed AI16 report: fixed thinking strings + learned addressing; reuse exact saved token IDs, insertion position and provenance, rather than assume augmentation transfers to the new decision domain.

The supplied NanoJev export does not contain the current game project tree, its real strategic runtime, or the operator's model weights. This first campaign is a **synthetic, game-shaped decision qualification**, not closed-loop gameplay acceptance. The ten action contexts derive from game contract areas; they share an explicit utility comparison structure, except evidence adds a Bayesian update. Numerical projected outcomes are hypothetical, not outputs of the actual game physics/simulation. The benchmark measures recovery of a stipulated objective, not a universal strategic optimum. It does not certify unrestricted interpretation of evidence, strategic planning over sequences, dynamic politics, or model-generated future predictions. The next game acceptance must construct candidate futures from real game state and measure downstream outcomes under independent policies.

## Default deck and arms

| Split | Groups/family | Presentations | Count |
|---|---:|---:|---:|
| Train | 20 | 2 counterfactual states x 2 option orders | 800 |
| Dev | 5 | same | 200 |
| Test | 10 | same, new surface format | 400 |
| Expanded grounded training | 100 additional | same | 4,000 |

Ten families: engagement, boarding, navigation, negotiation, cooperation, evidence, campaign opportunity, resource allocation, commitment, goal selection. Independent raw outcomes across partitions and groups. Within each group one change to belief or captain priorities, half of groups reverse the optimal action, half retain it (odd counts round up to reversals). Candidate positions are shuffled and rotated. The test shares known decision families; it is not a test of entirely novel game laws. Teacher values are computed only for training labels, baseline and scoring. The exact-teacher control is intentionally reported: if a decision has an exact, cheap analytic solution, the game should use it rather than unnecessarily spend inference on it.

Arms:

1. Constant position, random and exact deterministic teacher controls.
2. Learned structured shared candidate MLP: raw preferences, probabilities/likelihoods, risk rule and conditional projected consequences. No computed utility, sign or answer supplied. Expanded arm trains on 4,800 presentations instead of 800; choose epoch and arm by DEV.
3. Pinned Qwen3 bare native vocabulary constrained next-token A/B/C. Not a free-generation test. Reported timings include tokenization and forward inference, not model startup or game runtime dispatch.
4. Newly trained text-only multilayer readout (mid/final token and final sequence mean); structured + text hybrid head. No changes to original backbone. These are experimental head implementations, not previously certified checkpoint identities.
5. Existing AI16 bank (eight strings plus null). Train addressing on 160 balanced training presentations, compare null/random/global/nearest/ridge. Seal selections before measuring independent augmented outputs; full oracle sweep reports attainable ceiling, never a selectable policy. Cached model observations are identity-bound and atomic.
6. `--wide`: actual native AI16 Wide checkpoint with exact historical adapter identity. Three scalar utility questions per strategic decision; rank raw outputs. Also report numeric MAE. Does not retrain the existing numerical checkpoint. Load sequentially with Qwen to avoid holding both models in memory.
7. `--adapt-backbone`: if no unstructured text/native/prefunk arm clears DEV gates, train a separate rank-8 Qwen q/v LoRA adapter on a balanced 160 training presentations, two epochs, DEV selection. Frozen base; never merge. Small historical AI16 native-generation preservation witness (8 math + 8 game); no regression of any previously correct witness and at least one correct base witness required for adapter selection. Original decoder logits checked after unload. This is a controlled, experimental adapter arm, not a claim that earlier adapter training established success for this strategic task. No full-backbone update; historical failures do not justify that.
8. `--clef-url http://127.0.0.1:<port>/captain/evaluate`: existing live tactical-v6 adapter, already prepared and idle, actual checkpoint identity from `/health`, three comparisons per decision. Synthetic non-dispatch controls only; no game actions. Its request schema is grounded in the prior service source, but must be verified on the operator's installed adapter; no fake result if unavailable. Optional because actual running port/credentials are not present in archive.

## Gates and output

Predeclared proposed gate: >=90% exact decisions overall, >=80% every family, >=90% canonical option-order consistency, >=70% four-presentation counterfactual groups fully correct, no invalid output, p95 <=5 seconds (configurable `--deadline-ms`). Report p50/p95/p99/max, deadline misses, accuracy, mean regret, group-level bootstrap paired accuracy delta vs constant, training seconds and epoch. The gate applies to the DEV-selected candidate on TEST, not a candidate chosen retrospectively on TEST. A PASS is synthetic-decision qualification only. Every compared arm's independent result remains visible. All labels are conditional on the supplied objective, not hidden ground truth about a real actor's intent.

The exact control uses the same teacher as labels; its 100% accuracy is by construction, not an AI result. It is a legitimate latency and architecture comparison only for explicitly calculable tasks. Timings are warmed sequential operations; no concurrency or game-frame guarantee. Cached feature timings are included in learned text/hybrid decisions; learned prefunk counts both the original question pass and selected augmented pass plus selector. CPU recommended during current GPU training. Do not compare local benchmark timing directly with another machine's hardware.

## Run

Apply repo-relative ZIP from `C:\Users\subsi\main_computer` with `python new_patch.py "$env:USERPROFILE\Downloads\AI17-strategic-decision-bakeoff-patch.zip"`. Then:

```powershell
cd nanojev
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -m pytest -q tests/test_nanojev_ai17_strategic_bakeoff.py
& $py -u -m tools.nanojev_ai17_strategic_bakeoff --device cpu --threads 4 --wide --adapt-backbone
```

Add `--clef-url` only with the actual prepared adapter URL (the game Tactical AI status has `adapter.healthUrl`; replace its trailing `/health` with `/captain/evaluate`). Do not send requests while an existing game battle owns the adapter. A quick separate training/control run: `--structured-only` (no Qwen, native Wide or LoRA). `--plan-only` writes the corpus/config without inference; same flags without `--plan-only` resume. `--no-prefunk` disables bank evaluation; Wide/adaptation still need historical AI16 receipts. `--grounded-groups 0` disables expanded supervised arm. The default `--ai16-plan` is the completed campaign's exact path; override only to use another explicit AI16 plan.

Reports: `runtime/reports/nanojev_ai17_strategic/<configuration hash>/report.json`. Default seed 17041226 was not scored locally. Identical arguments resume the same directory. Completed heads, per-cell model observations, selected adapter and selection/prediction locks are retained. An interrupted *incomplete fit* may restart that arm from its seeded initialization; completed arms are restored. No two concurrent writers. Any unavailable requested arm blocks before holdout scoring (unless a live request returns invalid, which is measured as a failed decision). Changing experimental flags or source version creates a distinct run. Do not tune to a scored test deck. Use new seeds for further confirmation.

## Local validation

Seven automated tests: independent group balance and order controls, Bayesian teacher and raw feature inputs, gate/regret/timing, cache integrity, supervised fit + resume, mocked full frozen-head/prefunk path, requested-model blocker before holdout. Native Qwen/Wide/CLEF/LoRA branches were not run with real model weights here. The current game tree and active checkpoint files are not supplied. Real hardware, timing, memory, and adapter compatibility therefore require the operator run.

A local development run with seed 1702028 (not the operator default) used 800 / 4,800 train presentations and 400 independent test presentations. Small head 332/400 (83%); expanded head 374/400 (93.5%), p95 0.316 ms, 87% complete counterfactual groups, 100% order consistency. Exact deterministic teacher 400/400 by construction, p95 0.0136 ms. DEV selected expanded; it passed the stated synthetic gate on that local CPU. Those local results are not NanoJev backbone results or measured game trajectories. The separate local seed is now exposed and should not be reused as blind confirmation.
