# G1/G2 0139 — Polar Alignment and Wobble Recurrence

## Objective

Test whether a small, independently measured reduction in polar misalignment suppresses the Wobble when the existing aggregate reconstruction solver is resumed unchanged. Do not optimize against the Wobble or select an alignment from heldout scores. The Wobble is a period-two numerical phenomenon; the Polar Misalignment Hypothesis is a causal conjecture. A small partial alignment is not equivalent to complete restoration of the hidden-state geometry.

0137 ended at step 100: aggregate residual 0.12691289811781464, KL 0.0003693613179828449, fitting retention 88.8889%, 500 cumulative derivative pairs, STEP_LIMIT. Four previously correct independent channel decisions remained damaged relative to step 30; none was recovered during 0137. G1 regression remains. No functional certification. At the time this patch was prepared 0138 was still replaying steps 91–100. Its audit of steps 51–100 found a 2.8252505855675505 odd/even displacement ratio and perfect adjacent phase agreement. Its completed survey showed axis relative RMS at steps 30 and 100 respectively: fitting preservation 0.023156835893056206 and 0.02283336967687223; separate diagnostic excitations 0.02771977822220565 and 0.027612347505608908. These are persistent measured deviations, not proof of the cause of the Wobble. No final 0138 geometry or intervention outcome is presumed.

## Run after 0138 completes

Apply the ZIP at the Main Computer repository root. This patch is additive: 0137/0138 and their report directories are unchanged. From `nanojev`:

```powershell
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -u -m tools.nanojev_gamer_v1_polar_alignment_0139 audit --device cuda
& $py -u -m tools.nanojev_gamer_v1_polar_alignment_0139 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_polar_alignment_0139 run --device cuda
```

Audit requires the final, qualified 0138 replay at `g1-g2-wobble-verification-0138-090`, not just completion of a survey or a console heartbeat. It revalidates the actual installed sources, 0136/0137 receipts, 0137 evaluation assets, 0138 identity and diagnostic assets. `WAIT_FOR_0138_FINAL_REPORT` is expected while 0138 is running. `0138_REPLAY_NOT_QUALIFIED` blocks the experiment rather than treating divergent replay measurements as exact observations. The live run also checks the original weight hash, inherited fitting target, step-100 fitting state and 0138 step-100 measured pole values.

## Intervention mathematics

Use precisely the signed fixed-axis coordinates defined in 0138. For layer l, let X_l(W) contain all matched hidden anchor coordinates on the inherited fitting preservation bank. Let U_l contain the retained original excitation-axis coefficients. Define the fixed centered axis coordinate A_l(W) = U_l^T (X_l(W) - mean(X_l(W))) / ||A_l(W_original, unnormalized)||_F. Concatenate all layers and divide by sqrt(number of layers). The axis error norm is exactly the 0138 fixed-axis relative RMS, subject to FP32 arithmetic tolerance. The original reference axes, coefficients and layer normalization are fixed. All hidden coordinates participate; there are four matched token positions per sequence and up to four fixed axes per emitted layer. This is not a complete measurement of all hidden states on all inputs.

Let F be the unchanged 0137 functional coordinates, F* their original target, Wp the locked step-100 state, and rF = ||F(Wp)-F*||. Let rA = ||A(Wp)-A(W_original)||. The intervention objective is the joint residual

    [ (F(W)-F(Wp))/rF ; (A(W)-A(W_original))/rA ].

The functional component is anchored to the current state, not used to acquire further answers. The axis component points toward the original reference. The diagnostic bank of 16 prompts is excluded from the intervention objective and from its trial selection. The matrix-free Jacobian uses a streamed blockwise exact VJP and forward-mode JVP; fixed-axis contributions are summed across excitation blocks with the matching adjoint. No sampled parameter subsets, inference dropout, explicit full Jacobian or direct inversion of known damage. The existing full-dimensional Krylov trust-region proposal is reused with four basis iterations. All 596,049,920 parameters are eligible. Effective rank remains limited by the chosen Krylov subspace.

Search is predeclared: proposal radii 0.0005, 0.002, 0.005; trial scales 0.25, 0.5, 1 in ascending order per radius. First eligible trial commits. No more than 15 derivative pairs in alignment; no wall-time cutoff. Every trial is from the same step-100 parent. Eligibility requires:

- At least 0.1% relative reduction of fitting preservation axis RMS.
- Functional vector movement at most 1% of the remaining aggregate residual; aggregate residual increase at most 1%.
- Actual full-weight displacement within the trial radius; fitting anchor RMS increase at most 0.1%.
- Existing nonlinear fitting guards, no loss of any current scored fitting identity (including gains), and preservation KL at most 105% of the step-100 KL plus 1e-7.

These thresholds are design choices, not experimentally validated constants. All failed trials retained. If no safe trial meets the threshold, restore parent exactly, report NO_QUALIFIED_POLAR_INTERVENTION, and do not spend compute running an irrelevant continuation. That result does not refute the hypothesis. The separate diagnostic-axis gain is measured after selection; if less than 0.1%, the intervention is not qualified as broader axis realignment and a negative Wobble outcome is inconclusive. A successful small correction is not proof that all poles were restored.

## Matched continuation and recurrence

Two main arms begin at the same step-100 source, with or without the one accepted alignment. Both run the exact unchanged 0137 aggregate solver, same fitting deck, target, radius 0.0005, four Krylov iterations, all parameters eligible, first-feasible line search, nonlinear guards, ten-step windows 101–110 and 111–120. No polar objective in continuation. No automatic time cutoff. Existing solver tolerance/stall behavior remains. Report stopped/incomplete windows without pretending they demonstrate suppression. Carry stale state between complete windows. At every attempted correction record the actual full-weight direction, consecutive cosine, pair cancellation, signed residual crossings, fixed-axis coordinates, independent diagnostic and preservation polar movement. No holdout scoring during optimization.

The primary Wobble effect is a phase-invariant comparison: |odd mean L2 - even mean L2| / (odd mean L2 + even mean L2), and the corresponding absolute amplitude. A phase reversal is not a suppression. Both windows require ten accepted consecutive steps. The control must display normalized amplitude >=0.2 and phase agreement >=0.8 in either phase. Suppression is descriptive: both normalized and absolute amplitude at most half of the control. Recurrence is descriptive: first-window suppression followed by aligned second-window normalized amplitude at least 75% of its corresponding control, higher than the first aligned window, with phase agreement at least 80% in either phase. Compare residual contraction, actual direction evidence, polar displacement and cost, not just the Wobble statistic. A slower or stalled arm cannot establish useful suppression. Observe recurrence if it happens; absence of recurrence by step 120 is not proof it never returns.

In addition to equal continuation lengths, if both main arms complete step 120 and alignment made the aligned arm more expensive in derivative pairs by at most 15 pairs, continue the unaligned control for enough ordinary corrections to meet or exceed that difference (rounded up to a whole correction, at most three). This is a cost comparator, not a norm-matched random/nonpolar perturbation. It does not uniquely isolate the geometric mechanism. Wall-clock costs are measured, including forward diagnostic overhead; no time is truncated or equalized artificially. The next experiment, if warranted, should perform a second alignment after recurrence and add a norm-matched nonpolar perturbation control to distinguish orientation-specific causality from generic perturbation. No repeat alignment is silently introduced here.

## Endpoint evidence

Lock all selected arm endpoints before scoring. Evaluate the original and step-100 parent and final arms on a new fixed 32-case deck (16 signed math, 16 preservation); also rescore the exposed 0137 deck as a historical diagnostic, never as a new confirmation. Record per-identity symmetrized choice, both-order choice and exact-generation scores separately, original-correct recovery, losses relative to step 100 including other gains, and KL. Historical fitting/dev/fresh and G1 safety are evaluated on locked states. Do not select the intervention or any endpoint using these scores. The 0125 confirmation cohort remains unused. No production change, G3 unlock, certification or new acquisition claim.

Default runtime report directory: `runtime/reports/gamer-v1/g1-g2-polar-alignment-0139`. Contains alignment trial report, receipt and selected checkpoint (if any), per-arm checkpoint blocks with signed coordinate NPZ files and observations, `fit-lock.json`, evaluation files and final `result.json`. Alignment and completed blocks are restartable by rerunning the same command; unfinished blocks repeat from the preceding locked state. Diagnostic scratch uses approximately 7.15 GB temporary disk for all-weight tracing. Six retained full-weight checkpoints at most (alignment, two per main arm, optional extra control); the preflight requests 24 GB free, not a guarantee against an OS kill or a changed disk. Named stages and 60-second heartbeat inherited from 0138; heartbeat shows process liveness, not proof of GPU progress. Original in-memory state restored and verified in `finally`. Source checkpoint files never modified. Report hashes bind receipts, coordinates and evaluation artifacts; the reused report verifies actual retained checkpoint files.

## Verification and limitations

Local CPU: signed fixed-axis equivalence to the 0138 observer, zero original reference, streamed multi-block adjoint identity, finite-difference JVP, joint inverse descent, rollback, geometry and fitting guard refusal, phase reversal distinguished from suppression, 32 unique new deck IDs. Python compilation and ZIP integrity checked. Full live CUDA Qwen alignment, 0138 final qualification and 0139 recovery evidence are not available at preparation time; runtime audit and CUDA selftest required. No guaranteed alignment success, Wobble suppression, recurrence or accuracy gain. The intervention's primary metric measures four fixed axes per layer from a finite excitation bank rather than a unique full-network orientation.
