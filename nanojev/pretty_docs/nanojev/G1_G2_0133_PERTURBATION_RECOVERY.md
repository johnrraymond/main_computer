# G1/G2-0133 — Controlled Perturbation and Functional Recovery

Research only. No production changes, no G3 unlock, no use of the sealed 0125 confirmation cohort. Requires the already installed 0129–0132 sources and prior certified research receipts (through 0131); neither 0132 attempt needs to finish. The earlier negative attempts remain intact.

## Purpose

0132 spent its computation trying to manufacture a qualified reference by constrained gradient updates. 0133 removes this optimization phase entirely. A known attainable destination is the original Qwen3-0.6B checkpoint. Recovery is not novel acquisition; even full recovery on the measured cohorts cannot establish unrestricted capability preservation or arbitrary acquisition.

## Run from nanojev

```powershell
& $py -u -m tools.nanojev_gamer_v1_perturbation_recovery_0133 audit
& $py -u -m tools.nanojev_gamer_v1_perturbation_recovery_0133 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_perturbation_recovery_0133 run --device cuda
```

Default output `../runtime/reports/gamer-v1/g1-g2-perturbation-recovery-0133/`. Defaults: batch 2, five damage magnitudes, recover first two qualified levels, precise coordinates only, four inverse steps per level, four Krylov products per step, initial radius 0.003, maximum radius 0.025, final historical KL ceiling 0.1. Maximum 32 kernel products plus independent direction verification, inference, and scoring. Up to two full FP32 student checkpoints (~4.77 GB decimal). For a shorter run use `--recover-levels 1 --output ../runtime/reports/gamer-v1/g1-g2-perturbation-recovery-0133-single`. For pole ablation use `--modes coarse precise calibrated` with a different output suffix. Additional modes multiply the reconstruction budget. Do not run concurrently with another CUDA experiment on the 6 GB GPU. CPU rollback snapshots conserve VRAM but need system RAM. Existing completed arm receipts are verified and reused; the inexpensive relative-to-solver damage screen is replayed. No within-arm resume.

## Damage and selection

All eligible tensors are perturbed directly with a deterministic Gaussian realization, chunked to bound temporary memory. Each coordinate is modified by noise with standard deviation `level * max(RMS(tensor), 1e-6)`. Levels 0.01, 0.03, 0.10, 0.20, 0.40 are relative to each tensor's own RMS, NOT the L2 trust radius used for correction. Actual FP32 changed coordinates and L2 are recorded. Every level starts from the original checkpoint, with the same noise realization scaled to different levels. Selection is the first two ascending levels with at least one previously correct fitting choice, historical free answer, or strict generated answer lost. No optimizer, gradient or preservation gate is used for manufacturing damage. No held-out scoring controls selection. If no qualifying damage is found, return BLOCKED_NO_MEASURABLE_FIT_DAMAGE.

The coordinator retains the original snapshot for damage replay and final restoration. Reconstruction receives the current damaged weights, original fitting measurements and fitting correctness receipts, never an original parameter tensor or the damage vector. The deterministic damage seed is used only by the coordinator. This is software data-flow isolation, not adversarial process sandboxing; the seed and original model are not cryptographically inaccessible to a malicious implementation. The optimizer does not call the damage or restore-original routines.

## Reconstruction

The 0132 measurement system is reused unchanged. The default precise mode targets signed choice margins, gold-token margins (including termination where available), and preservation coordinates. Optional coarse mode uses log probabilities; calibrated mode also includes moment and Gram poles scaled by observed damage. These are soft metric weights, not hard pole constraints. The matrix-free operator constructs a small Krylov basis and solves the radius-constrained least-squares problem via the 0131 weight geometry. Independently recompute the actual Jacobian response before applying each direction; record prediction error, residual contraction, trust-region KKT receipt and actual changed FP32 weights. The line search tests 1, 1/2, 1/4, 1/8 of each direction. Reject a step if it loses an intact or previously recovered original fitting answer or preservation decision. Unlike 0132, a damaged state above the final KL threshold is allowed to improve incrementally: the interim ceiling is max(previous KL, 0.1). Final acceptance retains the original threshold and historical G1 safety guard. The optimizer does not use development/fresh outcomes or original weight displacement. G1 is checked at baseline and final evaluation, not used as a per-step gate; it can be damaged and recovery can fail.

## Scoring

After ALL selected student checkpoints and receipts are locked, replay the original and damaged sources and score each reconstructed endpoint. Report identities of lost/recovered/newly lost cases, not merely counts. Fitting and held-out historical choices, historical free answers, and strict generated answers are primary channels; counts are measurement events, not unique prompts across channels. Longer answers explicitly marked correct are separately diagnostic; they are not counted as exact generation. A new 16-prompt arithmetic deck is used for fresh generation; existing historical development is withheld from the 0133 optimizer but has been exposed in earlier experiments. The 0125 confirmation remains unused.

A passing arm must have actual baseline-correct primary decisions lost on fit AND held-out cases and recover all those decisions, lose no intact original primary decisions and pass the original historical safety battery (including G1 and KL). PASS_CONTROLLED_CHOICE_RECOVERY distinguishes recovery supported only by held-out choice losses from PASS_CONTROLLED_GENERATION_RECOVERY, which requires at least one held-out exact generation loss recovered as well. Neither establishes novel acquisition. The report includes all partial recovery and marked-answer results even if the gate fails. If a source has no held-out damage there is no transfer proof. No changes are promoted. The original state hash is checked after restoration.

## Local verification

CPU fixture passed deterministic full-coordinate damage and replay, nonlinear measurement-only inverse recovery (final residual about 1.32% of damaged residual), identity-based scoring, damage-aware guard, checkpoint save/replay and exact restoration. The real Qwen/CUDA path and full research receipt chain cannot be executed in the local CPU-only environment. Random perturbation may damage capabilities in directions not recoverable with the sampled measurement subspace or step budget; a negative result is not proof of impossibility. CUDA memory may still oversubscribe on 6 GB. Do not interpret numerical residual contraction alone as functional success.
