# GS04B3D1 — Informative representation repair

## Problem and experimental boundary

GS04B3 completed 884 frozen-model calls on four archived commerce positions (221 legal candidates) alongside 24 CPU positions (1,226 legal candidates). The geometric scalar, geometric pairwise and bottleneck probability targets were tied in every matched position, for both forecast and privileged truth. The additive trajectory reference remained informative in four positions, with mathematical pair accuracy 0.9147654209 and Wide pair accuracy 0.5003841340 against the exact continuation target. The previous direct mathematical utility comparator achieved 0.1559166667 strategic regret against AB 1.8786666667 across 24 positions; this is a retrospective result, not policy admission.

The old product becomes zero if any faculty is zero, and the old minimum becomes zero if any faculty is zero. Terminal collapse and integer rounding may therefore conceal differences. The new preflight measures actual terminal zeros by faculty, fraction of hypotheses/candidates with any zero, old geometric and minimum zero frequencies, and the original and repaired target discrimination. The report, rather than the hypothesis, establishes the mechanism on the archived deck.

No law, gameplay, saved model, fitted head, AB baseline, production objective, existing source file or historical report is modified. This is an additive retrospective experiment, not independent qualification or a production policy change.

## Repaired mathematical representations

Use the same seven normalized faculties and the same four observation-derived forecast checkpoints as B3D. Let x_i be a faculty in [0,1]. Retain the original formulas as separate controls. New experimental functions:

- Shifted geometric mean: G(x) = exp(mean(log(x_i + 0.05))) - 0.05. It remains monotone, equals zero for the all-zero vector, equals one for the all-one vector, and no single exhausted faculty annihilates all information. The shift is fixed before examining the archive; it is not a survival floor or an empirical fit.
- Weakest-first score: sort the seven faculties in ascending order, then compute the normalized weighted sum with weights 2^(-rank), rank 0 through 6. This concentrates judgment on deficient capabilities while preserving distinctions among remaining capabilities even when a weakest faculty is zero. It is a softened bottleneck measure, not the original minimum.
- Both are represented by rounded integer panels from 0 to 1000 and evaluated over both hypotheses and all four ticks. The mathematical objective uses the mean of these panels, divided by ten for a 0..100 scale. Geometric-scalar questions ask the mean of the eight integer values; geometric-pairwise and bottleneck-probability questions ask the fraction of eight corresponding comparisons against the original reference action that favor the candidate (tie=one half). The mathematical reference uses exactly the prompted values. These fractions are not calibrated probabilities of a real event.
- Additive trajectory retains the original prompt and arithmetic exactly. Existing utility, additive, trajectory and minimax objectives are unchanged. The original geometric and bottleneck choices appear under `archived-B3C-original-math-*` because the unchanged assessment engine prefixes all historical score arms that way; these two specific controls are the B3D formulas, not B3C learned policies.

New geometric and bottleneck prompts omit action names: the numerical question has no dependency on action identity. Identical prompt strings can reuse a single frozen feature while all legal candidates retain a score. The unchanged trajectory question retains its original format and is evaluated again as part of the matched complementary-head capture; old matched results are retained separately. The transferred LoRA readout remains an experimental fixed combination, not a new trained specialist.

## Preflight and bounded examination

Inspect every archived commerce position and every legal candidate on CPU. For each of four probes, require at least 10% of all unordered candidate pairs to have distinct reference answers (using the existing numerical tie tolerance), and require variation among candidates other than the reference. Report total and informative pairs, fraction, range and distinct values. This prevents an apparent signal from a single reference-only difference. Exact continuation labels and neural scores are not used for eligibility or position selection. The original examination remains auditable.

Select exactly two fully informative positions per universe, maximizing overlap with B3D's four matched positions first, then the sum of minimum per-position discrimination, then minimizing the conservative call ceiling. All candidate orders remain legal and represented in each selected position. The maximum prepared call ceiling is 884, computed as the sum of per-position unique prompt counts; the global unique count may be smaller. This conservatively accounts for restarting between sealed completed captures without an in-memory feature cache. An interruption during an uncommitted capture may repeat those uncommitted calls; they are not included in committed counts. No artificial manual budget pauses. If a balanced four-position examination cannot meet the gate and ceiling, report BLOCKED_NONINFORMATIVE_EXAM and perform zero GPU calls rather than weaken the gate or cherry-pick using outcomes. The CPU results and detailed diagnostics remain available.

Reuse the B3D assessment machinery: existing AB, math-only objectives, math+neural, AB+math+neural, Wide, LoRA, learned seed-separated integration and shuffled-information controls. The two retrospective seeds are correlated within themselves; each matched fold has only two fit positions. Old B3D aggregate results and old/new outcome summaries restricted to the overlapping positions are reported separately. These comparisons remain conditional on authored continuations, not independent gameplay results. No architecture is automatically admitted.

## Reproducibility

Parent B3C plan: `66a74895ff7a679180c2278dbb42695de79ed790e305147543093248c8b1ac80`.
Previous B3D plan: `b9c69297ac5e47aeb35033b9dd824b1f62862d38107c0c298f89c9c7bf302c4e`.

The runner checks the parent and preceding plan, source hashes, sealed assessments, archived traces, candidate order, original utility parity, model identity, observation identity and adapter layout. `plan.json` seals the gate diagnostics, selected cases, repair parameters and prompt digest before inference. `cpu-assessment.json`, `capture/`, `matched-assessment.json` and `summary-report.json` reside under the new report root. `--stage prepare` is optional CPU-only preparation; the default invocation prepares and runs automatically. A blocked report returns exit code 2, with no inference. Existing source reports are not overwritten.

## Verification and limits

Seven focused tests passed against the exported laboratory and the existing extracted experiment modules (13.76 s). They cover zero collapse, monotonicity, arithmetic equivalence, discrimination gate, deterministic balanced selection, conservative ceiling, fake capture adapter, actual game-law traces, truth isolation, unchanged original trajectory and seed-separated fitting. The combined regression run printed thirteen passing test indicators before its timeout; it is not certified as complete. Actual archived position selection, model lineage verification in the user installation and CUDA execution remain untested here because the original sealed position receipts and checkpoint are not present. The numerical repair is verified on controlled fixtures, not claimed to have passed the full archived discrimination gate yet.
