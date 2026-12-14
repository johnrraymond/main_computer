# SC27M: matched games, not another inference bakeoff

Requires SC27L applied and the completed SC27G1 frozen reference/precheck receipts. Default comparison: original FP32 legacy singleton full 90 samples; original-prompt FP16 autocast gather width 16 full 90; same FP16 engine with W=120,100,80 (54). FP16 selected from SC27L for its 8.26 requests/s including tokenization and low neutral error, not as a newly qualified production method. The faster measured neutral-only BF16 efficient-attention configuration is an explicit alternate (`--engine bf16`, width 8); earlier directed BF16 errors preclude assuming equivalence. No prompt compression or adaptive sampling.

All arms retain both orientations, three intervention levels, three temporal channels, the frozen donor, phase activation, mathematical planner, strategic and execution stages, game law and security eligibility. Full sampling uses the existing temporal evaluator; reduced sampling uses the SC27J subset evaluator. All worlds begin from the same exact state and seed and replay under native law. They run serially on a single resident model to avoid GPU/CPU contention; one reference trajectory is reused in both comparisons. Trajectory distance is descriptive, not a win score. Compare final states, capital continuity, action differences, first divergence, actual inference and total game speed, not numerical identity alone. No production or whitelist changes, training, calibration or automatic admission.

Run from nanojev: `python -m tools.nanojev_sc27m_matched_games --run`. Default 3 rounds, one new seed, 4 candidate pairs per stage; `--turns 1` for quick smoke. Optional `--seeds 62028416 62028417 62028418`. Reports: runtime/reports/space-captain/SC27M-matched-games. Without --run prints exact configuration. Requires GPU for live execution. Focused tests verify configurations and comparison accounting; no GPU campaign claimed.

## SC27M1: measured closeout and operating decision (2026-12-13)

Status: `MATCHED_COMPLETE`; matched-game behavioral equivalence demonstrated within the measured scope. This is a retained experimental qualification, not production admission or a claim of universal equivalence.

### Decision

- **Fast-3 is the preferred default for subsequent experimental campaigns:** original prompts, FP16 autocast, gather readout, default attention, requested batch width 16, W = [120%, 100%, 80%]. Use 54 logical inferences per candidate pair.
- **Fast-5 is the higher-resolution alternative:** same engine and batch width, W = [120%, 110%, 100%, 90%, 80%], 90 logical inferences per pair.
- **Reference-5 remains the scientific control:** original FP32 legacy singleton, five scales, 90 logical inferences per pair. Retain the existing reference rather than replacing or discarding it.

All three retain both question orientations, negative/neutral/positive interventions, all three temporal channels (phase, short, long), the frozen donor, mathematical planner, and combined strategic and execution judgment. No prompt compression, adaptive reasoning, new training or recalibration is required. Do not reopen a broad inference optimization screen merely because more experimental configurations exist. Revisit these decisions when materially new behavioral evidence or operational constraints warrant it.

This documents the campaign selection policy; it does not change any executable defaults, alter the faculty whitelist, or authorize production cutover.

### Retained evidence

One directed scenario, seed `62028416`, 3 rounds, pair limit 4 per stage, 48 sampled candidate pairs per world, 57 native replay transitions per world. All three worlds began from the same initial state and seed. The comparison was serial with a resident model, not concurrent GPU execution.

| Measurement | Reference-5 | Fast-5 | Fast-3 |
|---|---:|---:|---:|
| Total game seconds | 2,208.55 | 521.34 | 338.54 |
| Neural inference seconds | 1,911.19 | 419.67 | 251.27 |
| Planning seconds | 269.98 | 92.48 | 82.02 |
| Reasoning seconds (includes inference) | 1,937.76 | 428.41 | 256.13 |
| Logical model requests | 4,320 | 4,320 | 2,592 |
| Physical backbone forwards | 4,320 | 286 | 175 |
| Logical requests/sec (inference only) | 2.26 | 10.29 | 10.32 |
| Sampled pairs | 48 | 48 | 48 |
| Neural overrides | 7 | 7 | 7 |
| Native replay transitions | 57 | 57 | 57 |
| Capital loss checkpoints | 0 | 0 | 0 |

| Comparison | Different actions | Mean / max / final trajectory distance | Inference-time speedup | Total game speedup |
|---|---:|---|---:|---:|
| reference-5 vs fast-5 | 0 | 0 / 0 / 0 | 4.55x | 4.24x |
| reference-5 vs fast-3 | 0 | 0 / 0 / 0 | 7.61x | 6.52x |
| fast-5 vs fast-3 | 0 | 0 / 0 / 0 | 1.67x | 1.54x |

All three comparisons recorded no first state divergence and no first same-state action divergence. All three final civilization summaries were identical, all retained capital continuously, and all recorded seven overrides. Fast-3 eliminated 40% of logical requests relative to Fast-5. Relative to Reference-5, Fast-3 reduced observed total game time by 84.7% and measured neural inference time by 86.9%, without changing a single observed decision. At five scales, the computational engine alone achieved a measured 4.55x inference-time speedup with the same request count. Fast-3's additional gain comes from reduced sampling, not a corresponding increase in per-request throughput.

### Interpretation and limits

Behavioral equality is the relevant outcome for this matched game: numerical equality of every neural probability is neither claimed nor required. Three scales retain the center and both endpoints of the perturbation interval and therefore preserve the ability to sample sensitivity; they omit the two intermediate measurements. This is evidence of sufficiency in the measured campaign, not proof that the omitted scales can never change a decision. One seed and three rounds do not establish generalization across scenarios or longer campaigns. Total game timing includes planning and other overhead; the large difference in recorded planning time means that the entire 6.52x end-to-end speedup must not be attributed solely to neural execution. Record both inference and total timings in subsequent campaigns. Retain the full reference as a comparison oracle and the higher-resolution alternative as an available configuration. The next priority is running useful experimental campaigns with Fast-3, not another open-ended speed bakeoff.

### Provenance

- Report schema: `nanojev.sc27m.matched-games.v1`; status `MATCHED_COMPLETE`.
- Uploaded report copy: `Pasted text(20261213-173541).txt`; SHA-256 `ca1df5e435d02355b3b4201b54dd1b79718cf682f4a4e9cb5f343bd71a4d79a3` (exact uploaded bytes).
- Runtime report family: `runtime/reports/space-captain/SC27M-matched-games/`; original run-directory name was not supplied in the report.
- Frozen SC27 scheduling reference SHA-256: `ad528d30a8212c75c61ffdbed8f5d74f610a2efb90a6cb95abae1fb4fb68af3b`.
- Matched initial-state SHA-256: `4370606534dc5fc7f850572952aa3f7a87166274424104962657abd87584c197`.
- Matched-game runner SHA-256: `b63f740cba4b8d5791a2d9e466d4e8a0c2f9af575e1915aab03cbfb6e54db595`.
- Neural ladder SHA-256: `d8e07cc7410c8985d774d5aaa595b0fe28c076176faefaf41412c92e21a9b6b1`.
- Inference components SHA-256: `b9100c3c6031f157e29eeaa3caf556890d02ff5cae1a2b6decce6db1103d34cc`.
- `productionAdmitted=false`; `trainingSteps=0`; `calibrationCalls=0`.
