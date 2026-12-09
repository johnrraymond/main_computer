# GS03A — Run 1: Unconditioned mathematical intelligence recovery

## Governing objective

Recover and characterize general mathematical competence before reintroducing affixes. Do not optimize a personality, remove meaningful game mechanics, substitute scripted strategies, or parse generated prose. All numerical head inputs are frozen model activations of the original question; exact labels and the game authority are offline teachers/controls only. No production model, checkpoint, game law or historical experiment is changed. Run 1 compares extraction and head training; Run 2 addresses remaining representation/LoRA weaknesses; Run 3 performs fresh independent strategic qualification.

## Corpus and controls

* Original certified Gamer V1 corpus, verified against the exact dataset hash in GS01's head identity. Original training and development splits retain their assignments; original test is regression only.
* Ten independent exact-rational mathematical families (arithmetic, signed difference, zero line, magnitude, comparison, probability, ratio, weighted aggregation, temporal and composition). Default 60 train, 20 development and 34 examination matched groups per family, three questions per group plus operand-reversal checks for signed differences and zero line. Distinct new templates and numeric regimes across splits. Repeated within-split prompts share capture; counts and prompt overlaps are reported.
* Fresh source-native AI15 scalar questions (up to eight per family/complexity/split), excluding historical and prior AI16 survey/confirmation prompts. Non-scalar targets and unrepresentable values are reported as exclusions, not coerced into arbitrary numerical encodings.
* Six fresh certified cases per each of the 146 supported game objectives: two train, two development, two examination. Existing game generators and independent oracle/table certification remain authoritative. These are fresh operands in known objective families, not proof of generalization to wholly new games. Exact prompt exclusion across splits and against the old corpus and AI16.
* Thirty-six additional archived strategic positions, six in each GS01 scenario. Use institutional and mobilization worlds, six institutional roles across the two worlds. Three scenarios fit, one development, two examination. Each position preserves every legal order, using the GS03 compact-responsive question and authoritative four-turn responsive outcomes. The nine original GS03 test positions are historical regression, never training or development. All forecasts and rollouts use unchanged GS03/game laws. Different worlds/scenarios share map topology. The responsive outcome is conditional on the declared continuation policy, not a certain future. Exact projected arithmetic and expected random regret/loss are controls; hidden-state consequences never enter the question.

## Matched training and extraction arms

Use the existing GS01-native Wide model and strict identity admission. Preserve the exact LoRA/adapter and existing Wide head. Compare the loaded LoRA against the same base model with its adapter disabled (same precision and tokenizer). Capture the final last-token and mean-token activations and hidden_states[9] last-token and mean-token activations; concatenate layer-nine mean and final last for an additional readout. No generation, conditioning or token truncation. Select a representation by train-fitted ridge on development only, keeping the final-token control. The expensive historical expanded 100-token representation and additional historical backbones are deferred, not silently treated as failures.

* Frozen native Wide reference, per-family scores.
* Continued existing Wide weights versus fresh Wide with identical architecture, final-token features, same new curriculum, sampling and optimizer. Continued weights use a new optimizer rather than the historical optimizer state.
* Revised Wide learning objective (signed-log numeric target, pairwise differences, sign and zero penalties), fresh and continued. Same final-token representation and matched sampling.
* Fresh Wide on development-selected extraction (if different from final-token).
* Separate three-class sign/zero and magnitude networks, with direct numerical composition.
* Pairwise score-difference head, no fabricated absolute numerical value. Difference of two candidate scores is antisymmetric by construction.
* Joint scalar, polarity, magnitude and comparative objective.
* Ridge and cosine nearest-neighbor geometric readout controls; within-position centered ridge fitted to projected arithmetic and authoritative responsive outcomes (GS03 reference).
* Strategic outcome regression and eight-dimensional consequence prediction (capital retention, territory, population, fleet, effective capacity, technology, food and energy). Distinguish outcome learning from computing the projected arithmetic. Consequence prediction has per-metric error and informative-position ranking, not a hard-coded universal preference.

The training data are shared across compatible arms. Family/population-balanced grouped sampling reduces domination by large game populations or commerce candidate counts. This is not a proof of complete sign-balance or of causal identification for every architecture/extraction interaction. Record each family and subgroup rather than optimizing solely for aggregate score. The continued/fresh and original/revised Wide comparisons are matched. Ridge-based feature screening is a bounded design, not an exhaustive Cartesian search across layers and architectures.

## Evaluation and persistence

Default checkpoints at 0, 100, 300, 600, 1000 and 2000 optimizer steps. Selection uses development only: population- and family-macro numeric, balanced-sign and pairwise errors, or the appropriate task-specific rank, outcome or consequence criterion. Final selected state is tested on the new examination and original regression sets. Report MAE, normalized MAE, within tolerance, strict and balanced sign, zero within 0.05, exact numeric tolerance, pair ordering, whole triplets, reversal consistency, per-game/family outcomes, strategic regret, avoidable capital/territory losses, controls, model capture counts, training parameters, session times and storage. A pairwise score or centered readout is not a calibrated answer. All new exam results become diagnostic evidence, not a virgin Run 3 qualification corpus. Single-seed results are screening evidence; repeat leading comparisons on additional seeds later.

Prepare is CPU-only. The plan, dataset and source receipts are immutable for a run. Features are stored in atomic, hashed 32-prompt chunks for each representation source; native call counts distinguish live and reused work. Model tensor fingerprints, tokenizer, context, exact prompt identities and source fingerprints bind the cache. Repeating the same command resumes cached captures and optimizer checkpoints. Latest training bundles contain both latest and best development-selected state; the best checkpoint is also exported. At most the latest and selected bundles are retained per arm, with a 4 GiB disk reserve. This stage makes no automatic production promotion, deletes no historical artifacts and does not change OS/model settings. No silent fallback to a different model, truncation, or partially ranked game position is allowed. A context, projection, memory or source failure is reported in `failure.json`.

## Run

From the Main Computer repository root, apply the ZIP via `new_patch.py`; then run from `nanojev` with the existing native Python environment:

```powershell
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_gs03a.py
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -u -m tools.nanojev_sc08b_gs03a --campaigns "$base\GS01-bakeoff-01" --gs03 "$base\GS03-baseline-01" --root "$base\GS03A-recovery-01" --stage prepare
& $py -u -m tools.nanojev_sc08b_gs03a --campaigns "$base\GS01-bakeoff-01" --gs03 "$base\GS03-baseline-01" --root "$base\GS03A-recovery-01" --stage run
```

`--stage capture` is optional to stop after frozen activation capture. Repeat `--stage run` to resume without modifying the sealed budget. `--groups TRAIN DEV EXAM`, `--steps`, `--batch-groups`, and `--seed` may be set before preparation of a **new** root; do not change an existing plan. Prepare reports the exact unique prompt count and two-pass native evaluation upper bound before GPU usage. Return `prepare-report.json` and, after training, `report.json`; `capture-report.json` provides extraction timings and `partial-report.json` is available as individual arms complete. Prior completed GS01/GS03 records and the native retained checkpoint are required.

Local CPU tests exercise generated labels, split leakage, all 146 certified game generators, actual JS game forecasts, frozen extraction contract with a test model, real PyTorch gradient training for every head type, optimizer resume, and the prior GS03 tests. Live GPU capture, full archived corpus preparation and full head training are not certified by these CPU tests. No backbone changes in Run 1.

## Live evidence and subsequent research direction (2026-12-08)

The original large deck was interrupted and GS03A1 completed the reduced screen. Subsequent GS03P–P3 evidence motivates prompt restructuring and complementary coordination before broad representation training. See the consolidated findings for actual results, limitations, and revised next experiment. The original three-run research structure and preservation constraints remain; this is a sequencing refinement, not a new production policy.

[Consolidated GS03 intelligence research findings](SC08_GS03_INTELLIGENCE_RESEARCH_FINDINGS.md).
