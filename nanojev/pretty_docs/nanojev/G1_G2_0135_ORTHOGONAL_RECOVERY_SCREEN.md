# G1/G2-0135 — Two-level orthogonal recovery screening

Research only. This experiment continues the 0133 recovery investigation and the 0134 matched continuation. It starts from the immutable 0133 partially reconstructed checkpoints, not from an unverified 0134 endpoint. It does not require 0134 to complete, overwrite prior reports, use the locked 0125 confirmation cohort, or modify production. No original weights or perturbation vectors are passed into the optimization routine. The coordinator uses the original network only to verify the locked target, establish the measurement baseline, and replay evaluation states.

## Experimental factors

| Factor | Low (0) | High (1) |
| --- | --- | --- |
| magnitude | trust-radius 0.0005 | trust-radius 0.005 |
| inverse | gradient Cauchy direction | inverse trust-region direction |
| participation | 25% Bernoulli update eligibility | 100% eligibility |
| hard | weighted preservation objective plus nonlinear guard | same objective and guard plus hard linearized canonical margin inequalities |
| poles | output-only (choice, gold-token margins, preservation) | same plus calibrated moment/Gram coordinates |
| line_search | local estimate, first feasible backtracking trial | extended scalar sweep, prefer higher functional recovery then lower residual |
| adaptive | fixed maximum step radius | adaptive radius, bounded by max-radius |

Magnitude is a trust-region cap, not a fixed scalar learning rate. Both methods may choose an interior step. Extended search samples multipliers of the local step (default 1, 2, 4, 1/2, 1/4, 1/8, 1/16, 1/64, 1/256, clipped to the radius); it is not a proof of global line-search optimality. `hard=high, inverse=low` projects a Cauchy gradient step into the feasible reduced space. `hard=high, inverse=high` solves the reduced constrained least-squares objective. The hard constraint factor acts only on differentiable choice and preservation canonical margins; all other metrics are checked by the common nonlinear guard or endpoint evaluation. Pole coordinates use the 0132 calibration, not hard global-pole constraints.

For a protected scaled signed margin m > 0 the proposed first-order correction must satisfy s (J d)_i >= -0.9 m. The sign s orients the raw canonical margin to the baseline-correct direction. The signed reference choice is already oriented, and the original preservation target supplies the sign for raw preservation margins. Zero is feasible. The reduced search uses the residual and up to two endangered coordinate normals in inverse mode, or a gradient and up to two normals in gradient mode. Remaining directions use the measured kernel. Every protected margin is included in the inequalities, not only those used as basis seeds. Solve the radius-normalized reduced problem using SciPy SLSQP, check feasibility independently, and refuse a failed solve. No claim of full-space constrained optimality or exact nonlinear constraint satisfaction is made. Nonlinear functional guards remain authoritative.

For participation below one, generate a fixed Bernoulli mask M per correction using the specified seed plus the correction index. The mask is regenerated identically for each VJP in that solve, including the independent final VJP. The inverse operator is J M J^T, so the mask changes the actual inverse calculation; it is not applied after an unmasked inverse has been computed. The next correction uses a different mask. No neurons are disabled during inference. This is update participation, not ordinary activation dropout, and it does not reduce the cost of full-network differentiation. The realized number of changed weights is recorded and differs from mask eligibility because gradients and FP32 increments can be zero.

## Design and aliasing

Use the configurable binary Walsh orthogonal arrays L4, L8, L16, L32 or `full` (2^k combinations for k active factors). L4 defaults to the first three unfixed factors; L8 and larger to all seven unfixed factors. Inactive/unfixed factors are low. `--fixed factor=high` fixes a factor without using a column. `--factors` explicitly chooses the active columns in order. Fixed factors cannot also be active. A larger array with fewer active factors can contain duplicate treatment rows; these are retained as repeated executions. Orthogonality and pairwise balance are checked programmatically. L8 is saturated: seven main effects are confounded with two-factor interactions. L16/L32 use odd-parity column assignments, separating main effects from two-factor effects, but some interactions remain aliased. The design records the exact alias groups. Do not treat screening contrasts as causal estimates of isolated hyperparameters. Use the results to narrow the next matrix and confirm combinations under independent seeds and parent damage realizations. No automatic post-hoc selection of heldout results.

## Time objective

At time t let A(t) be the macro-average fraction of original-correct fitting identities currently correct, over nonempty channels: symmetrized historical choice, exact historical free answer, strict generation, marked-answer diagnostic, and historical preservation. The original-correct count is the denominator for each channel; newly correct identities outside the original-correct set are separately reported, not credited as recovery. Marked answers are not equivalent to strict generation. Channels can overlap in identity and are not independent observations. Empty channels are excluded, not scored as 100%. Every accepted step records channel counts, missing identity lists, other gains, KL, and elapsed wall time. An additional marked-answer retention guard is applied uniformly to all treatments. The prior 0133 damage-aware guard protects surviving and already restored original identities; when the starting KL is outside the final budget, it permits non-worsening KL until recovery reaches the ceiling. G1 is evaluated at the endpoints against the original baseline, not differentiated or checked at each inner step.

The score is Q_T = (1/T) integral_0^T A(t) dt, using a zero-order hold: an accepted correction becomes available only after its full nonlinear checks and commit. The unchanged parent provides a constant control. Common unweighted residual and per-channel AUC are secondary measures. The time window includes building the row objectives, derivative calls, trial scoring and accepted commits; shared model loading, parent measurement, final replay/evaluation and checkpoint writes are outside the window. The time cap is cooperative: a long in-flight operation can overrun. A fully validated, synchronized in-budget candidate is committed immediately as the step incumbent. Extended line search may replace it only with a better in-budget candidate that also retains the original-correct identities already recovered by the incumbent. All scalar trials use the same step parent. On timeout or search completion, replay the last committed incumbent if a speculative trial displaced it; administrative replay does not create a new trajectory point or backdate a new result. A candidate first validated after the deadline is recorded as LATE_TRIAL_NO_CREDIT and does not change the endpoint or either ranking accuracy metric. Late trial measurements are retained in the fit history, not as additional full-weight checkpoints. Once an incumbent exists, the most recent trial duration is used to avoid launching another likely-late speculative trial (TIME_BUDGET_FORECAST); this is a planning heuristic, not a runtime guarantee. The cap is not a hard OS timeout. All arms have the same maximum derivative-pair allowance and time horizon; actual costs differ. Inverse spends up to krylov+1 pairs per correction, gradient generally one (more for hard constraints). The default two inverse rounds allow ten pairs per arm; gradient can use up to ten steps. The high line-search arm can cost more evaluation time; that cost is intentionally charged. Fitting trajectories, not withheld trajectories, are used for selection. Rank eligible rows by Q_T, then final recovery accuracy, then common residual, then row index. No nomination if the row fails to improve either the AUC/final accuracy pair over unchanged. Record every row, all seed replicates and descriptive high-minus-low contrasts by parent. Independent confirmation and eventual convergence are separate later experiments.

## Usage (PowerShell from nanojev)

```powershell
& $py -u -m tools.nanojev_gamer_v1_orthogonal_recovery_0135 design
& $py -u -m tools.nanojev_gamer_v1_orthogonal_recovery_0135 audit
& $py -u -m tools.nanojev_gamer_v1_orthogonal_recovery_0135 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_orthogonal_recovery_0135 run --device cuda
```

Default: L8, 1% parent, one mask seed, 1200-second per-row optimizer window, two inverse rounds, four Krylov products per round, 80 maximum derivative pairs total, eight retained full-weight endpoints (~19.1 GB decimal). The window sum is 9600 seconds, not an end-to-end run time bound. The other parent can be run independently with the exact same controls:

```powershell
& $py -u -m tools.nanojev_gamer_v1_orthogonal_recovery_0135 run --device cuda --parents 0.03-precise
```

Smaller exploratory screen (different objective horizon, not directly comparable to the default time AUC):

```powershell
& $py -u -m tools.nanojev_gamer_v1_orthogonal_recovery_0135 run --device cuda --array L4 --steps 1 --seconds 900
```

Refine a particular set of factors:

```powershell
& $py -u -m tools.nanojev_gamer_v1_orthogonal_recovery_0135 design --array L4 --factors magnitude inverse participation --fixed hard=high poles=low
& $py -u -m tools.nanojev_gamer_v1_orthogonal_recovery_0135 run --device cuda --array L16 --low-radius 0.0002 --high-radius 0.002 --low-participation 0.1 --high-participation 0.75 --mask-seeds 1352026 1352028
```

Use identical arguments for audit and run when customizing. `--parents 0.01-precise 0.03-precise` runs both; `--mask-seeds` repeats rows; `--order-seed` controls randomized execution order; `--steps`, `--krylov`, `--seconds`, `--max-radius`, `--max-kl`, `--long-budget`, `--pole-cap`, and `--extended-alphas` are adjustable. The numeric low/high radius and participation values are configurable. Categorical levels are explicit; use `--fixed` to choose one. `--output` can be provided under the report root, with prefix `g1-g2-orthogonal-recovery-0135`. By default the folder is suffixed by the experiment identity hash, so configurations do not collide. Re-run exactly the same command to reuse completed rows; interrupted rows restart from their locked parent. A changed source/configuration cannot silently reuse an old output. Hard-constraint rows require SciPy in the active Python environment; audit checks import availability. This patch assumes the existing 0124–0134 research modules and 0133 retained assets are installed. No manual report downloads.

## Endpoint diagnostic and record

The run validates both original model identity and inherited 0133 checkpoint/target/fit-lock receipts. The optimizer sees the same target measurements, fitting deck and initial parent for all rows. All checkpoint receipts and fitting rankings are locked before historical development, 0133 fresh, or 28 new 0135 prompts are evaluated. New prompt identity and exact text collisions are checked against known earlier decks. These are diagnostic cohorts, not a formal blind third-party test; the 0125 confirmation remains untouched. For both damage and continuation comparisons, report recovered and newly lost identities. Full diagnostic pass requires the 0133 historical primary gate, full marked-answer restoration, no new fresh losses and full recoverable fresh functionality including both-order choice, KL within budget, and G1 restored. A zero damage denominator is not evidence of recovery. Exact-generation damage and recovery are recorded separately: a baseline with no exact successes cannot prove exact-generation recovery. `ORTHOGONAL_SCREEN_COMPLETE` is completion of a screen, not certification.

Artifacts under runtime/reports/gamer-v1/g1-g2-orthogonal-recovery-0135-<identity>: identity, execution-order, fit-ranking, fit-lock, original/damage/parent evaluations, per-row fit/evaluation/receipt/checkpoint, result. All prior reports remain intact. Retain the parent and row checkpoints for follow-up. Local CPU fixture verifies balanced arrays and aliases, fixed factors, time integration/deadline, feasible reduced constrained solve, mask determinism and masked-kernel energy, marked-answer guard, eight-row optimizer lifecycle and exact restoration. Actual live Qwen/CUDA, Windows performance and availability of the inherited runtime assets are not verified locally.


## 0135 time-budget correction (revision B)

The original live L8 row r003-s1352026 (25% participation, inverse, poles, extended search, high radius) produced a feasible alpha=1 candidate with measured weighted residual ratio 0.8718088504425251 and KL 0.007714375052120641. The later trial and deadline caused the original transaction to roll back, leaving common residual 0.8626146088077987 after 1327.735 seconds for a 1200-second budget. The source confirmed the failure mechanism: both the final time check and BudgetEnd handler discarded a previously feasible selection. The 12.82% decrease was in the row's weighted objective, not necessarily the common residual or functional accuracy. The original run cannot establish the candidate's exact completion time because it did not log that timestamp.

The corrected source emits COMMIT as soon as the synchronized candidate is accepted, TRIAL with ready_seconds, within_budget, feasibility and acceptance, and SEARCH_CUTOFF when a predicted overrun prevents another trial. Trial receipts distinguish superseded commits from endpoint_selected. An in-budget committed candidate survives a later timeout. Late candidates, even if numerically superior, are not ranked as successful on-time outcomes. The time AUC is the best accepted incumbent's availability trajectory, not the fraction of time the experimental model is physically at the incumbent during speculative testing.

The integrated deterministic-clock CPU regression exercises the actual optimization loop with a 10-second horizon: first candidate committed at 4s, subsequent feasible trial at 11s, later numerically better candidate at 11s, first feasible candidate only at 11s, and forecast stop at 6s with 4s remaining. It verifies exact selected-weight replay, endpoint/trajectory agreement, and the time-normalized accuracy credit using a synthetic marked-answer recovery. Existing eight-row and constraint fixtures still pass. Local CUDA/live Qwen execution remains unverified. The time cap remains cooperative, and replay/cleanup/final evaluation can extend wall-clock duration. The revision intentionally changes the search policy and source identity; do not mix old and corrected rows. Keep the old report folder and use the new default identity-derived folder, not an explicit old --output. The L8 matrix, low/high values, parents, masks, pair budget and 1200-second default horizon are unchanged.
