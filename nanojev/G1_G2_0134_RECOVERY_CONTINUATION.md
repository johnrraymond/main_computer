# G1/G2-0134 — Residual Recovery Continuation Bakeoff

Research only. No production changes, no G3 unlock, no use of the sealed 0125 confirmation battery. This is the first implementation step of Phase I, not a claim of complete recovery or novel acquisition.

## Purpose and retained parents

0133 produced partial functional recovery but neither arm passed. The 1% source recovered one of one fitting historical choices, one of three development choices, and two of three marked-answer events across development/fresh. The 3% source recovered one of two fitting choices and none of two development choices. Both retained G1/preservation deficits. The 1% and 3% sources are now immutable parent checkpoints, verified against their original 0133 receipts and original state hashes. No damage manufacturing, teacher training, or parent mutation is required for fitting. The original network and original damage are replayed by the coordinator for baseline scoring, never supplied as weight-space targets to the solver. All 596,049,920 original backbone parameters remain eligible for corrections.

## Run from nanojev

```powershell
& $py -u -m tools.nanojev_gamer_v1_recovery_continuation_0134 audit
& $py -u -m tools.nanojev_gamer_v1_recovery_continuation_0134 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_recovery_continuation_0134 run --device cuda
```

Requires the installed 0129–0133 sources, inherited research receipts, and the original 0133 run at `../runtime/reports/gamer-v1/g1-g2-perturbation-recovery-0133`. Audit checks the reported 0133 run identity, fit-lock hash, both endpoint receipts/state hashes, target and checkpoint file hashes, inherited source chain and original batch size. Missing/mismatched assets fail closed. Keep batch 2 to retain the exact locked coordinate layout. Output defaults to `../runtime/reports/gamer-v1/g1-g2-recovery-continuation-0134/`. A separate output suffix is required for changed arguments. Completed fitting arms can resume; there is no within-arm resume. Completed result reuse verifies endpoint and evaluation receipts. Do not run concurrent GPU campaigns on the 6 GB device.

## Matched experimental arms

Each of two parents receives the same six interventions, all starting from its locked checkpoint:

* unchanged — no correction; remeasure and reuse parent state, no duplicate checkpoint.
* gradient — Cauchy gradient step in the precise objective, clipped to the trust radius, with the same line search and guards.
* inverse — 0133 precise residual direction and the 0131 reduced trust-region solve.
* targeted — inverse with fixed parent-specific weights for the unresolved fitting cases and large individual residuals. Map historical case IDs to signed choice margins (both option orders), gold-token positions, and preservation log probabilities/margins. Multiply coordinates belonging to unresolved baseline-correct cases by 4 by default; additionally scale each coordinate by 1 + min(3, |r_i| / max(RMS(r_block), 1e-7))/3. Marked-answer losses can prioritize gold-token coordinates, but are not exact generation success.
* poles — precise inverse plus moment and Gram families, normalized using the 0132 observed parent-to-original residual calibration, capped at 1000. These are soft weighted coordinates, not hard constraints or validated global invariants.
* combined — both targeted weighting and calibrated poles.

The target measurements are read from the actual 0133 locked target, checked against the reconstructed original metric coordinates with FP32 tolerance. All arms are scored in the same unweighted (inherited family-scaled) precise coordinate space, even when optimized with different weights. Weighted objectives are reported separately. Original poles, logp, margins and preservation residuals are measured for every accepted correction. Target weighting is fixed at the parent for each arm; it is not recomputed using any development/fresh information.

The original 0133 correction budget was four steps of four Krylov kernel products per arm. Default continuation allows four inverse steps of up to four products plus one independent JVP/VJP verification pair each; the gradient arm may perform up to 20 gradient steps with one pair each. All active arms have a ceiling of 20 derivative pairs per parent; actual calls and wall time are retained. Pole arms cost more per pair; this is a matched operator-call ceiling, not identical runtime or total FLOPs. Each arm starts at radius .003 and may grow to .025. Radius changes reflect realized versus predicted reduction; failed steps backtrack and reduce the radius. Three consecutive failures stop an arm. This can produce unequal realized costs. At most 200 derivative pairs across the default 10 active arms, plus evaluation and measurement passes; approximately 23.84 GB decimal for 10 new full FP32 checkpoints. The unchanged control requires no new model checkpoint.

To run a shorter separately identified campaign on the 1% parent:

```powershell
& $py -u -m tools.nanojev_gamer_v1_recovery_continuation_0134 run `
    --device cuda --parents 0.01-precise --steps 2 `
    --output ../runtime/reports/gamer-v1/g1-g2-recovery-continuation-0134-first
```

This is a separate exploratory run; do not silently treat its exposed new-fresh outcomes as new blind results in a later run using the same deck. The default complete campaign locks all twelve endpoints before new-fresh scoring.

## Preservation and recovery gates

Each trial must decrease its own fitting objective and preserve every baseline-correct historical choice, free answer, strict answer and preservation decision that remains intact or was recovered at the current parent. Above the KL ceiling, do not worsen prior KL; the final historical ceiling remains .1. Marked answer correctness is a separate diagnostic, not an intermediate hard gate. G1 is checked at original baseline and final endpoint, not used in fitting. A G1 regression fails final acceptance. Each trial records predicted and realized residual ratios, coordinate-family norms, actual FP32 movement, original-case identity losses, solver diagnostics, memory, and derivative calls. The accepted path length and final signed residual are retained. The optimizer receives current parameters and original functional target coordinates only; original snapshot and perturbation generator belong to the coordinator, not its update calculation. This is data-flow isolation rather than a malicious-code security sandbox.

The historical fit and development battery and the 0133 fresh deck are rescored for continuity. They are exposed research diagnostics, not blind confirmation. The new deck contains 28 cases (16 signed arithmetic, 8 integer comparisons, 4 location recall), distinct from the inherited historical/0129/0132/0133 prompts; deck is fixed before optimization and never evaluated during fitting. New-fresh choices use the historical symmetrized option margin, with strict both-order correctness and exact generated answer accuracy reported separately. New-fresh KL is measured relative to the original output distributions in both option orders. Recovery uses explicit case identities relative both to the damaged source and the continuation parent. A new correct answer cannot substitute for an unrecovered original answer. The counts are measurement events, not necessarily distinct prompts across channels.

A passing arm requires the original 0133 historical acceptance, actual baseline-correct new-fresh damage, recovery of all new-fresh primary losses, zero new primary losses, no unresolved baseline-correct strict both-order choices, and new-fresh mean KL <= .1. Exact-generation recovery remains a separate count, and cannot be claimed where baseline exact generation had no damage. If the new deck has no damage, there is no new-fresh recovery proof. `PASS_CONTINUATION_RECOVERY_DIAGNOSTIC` is not certification; successful methods still need independent perturbation seeds and new prompts. If no arm passes, `COMPLETE_RECOVERY_NOT_ESTABLISHED` preserves the partial evidence and all failure flags.

## Decision after 0134

Compare unchanged, gradient, inverse, targeted, poles and combined within each parent, not pooled across different damage severities. Inspect additional recovered/lost identities, common residual, G1 flags, KL, pole changes and compute. If inverse continuation improves fitting but not unseen recovery, expand the excitation deck. If targeted correction recovers specific remaining failures without collateral damage, retain it. If calibrated poles improve withheld recovery at comparable acquisition and budget, proceed to matched pole isolation and calibration. If all methods stagnate, inspect the remaining reachable subspace and constraints. Only after complete recovery on a meaningful new deck should independent-seed replication be attempted; no automatic novel acquisition or promotion. The 0125 confirmation remains sealed throughout.

## Verification and limitations

Local CPU fixture passed weighted matrix-free trust reconstruction, Cauchy gradient, parent/original restoration, identity-based fresh scoring, unique fresh IDs, and the actual six-arm optimization loop using mocked functional scoring with a small nonlinear network. All tests use the same inherited operators. The real CUDA/Qwen path, exact 0133 receipt files, full checkpoints and actual functional battery are not available in the local CPU environment. Audit and CUDA selftest are required on the user's machine. The experiment does not guarantee recovery, does not expand the fitting excitation battery yet, and does not implement later independent-seed replication. The fixed 0133 checkpoints and research evidence are not bundled or rewritten.
