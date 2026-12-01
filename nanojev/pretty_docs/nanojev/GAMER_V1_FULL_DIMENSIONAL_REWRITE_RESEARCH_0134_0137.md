# NanoJEV Gamer V1 — Continuation and first post-plateau recovery, 0134–0137

Research record | 2026-11-30 | Research only; no production promotion or G3 unlock

This is an additive continuation of `GAMER_V1_FULL_DIMENSIONAL_REWRITE_RESEARCH_0124_0133.md` and its evidence record. The previous experimental verdicts remain immutable. 0137 is a prospective protocol, not a completed result.

## The milestone

0136 provides a controlled observation that prolonging aggregate inverse reconstruction can restore additional discrete functionality after an extended plateau. In the L2 comparison, both inverse arms began at the same retained 0133 1% precise checkpoint. Only the reconstruction objective differed. The aggregate arm accepted 30 consecutive corrections, reduced its measured aggregate residual from 0.8626146088077987 to 0.26135685745616655 (69.7018% reduction), and restored one additional originally correct fitting preservation decision at correction 8. The macro-average retention score of the nonempty original-correct fitting channels rose from 87.5556% to 88.8889%; this is not overall task accuracy. It also restored two additional originally correct historical development cases. The latter identities were outside the fitting objective but are historically exposed, not a new independent confirmation cohort.

The targeted arm reduced its own three-coordinate hinge residual by 7.21%, while increasing the common aggregate residual by 56.15% and fitting preservation KL by 291.32%. It gained no fitting or historical held-out recovery and stopped under the current guard and retry policy. This is not proof that all targeted optimizers fail.

| Measure | Shared start | Aggregate endpoint | Targeted endpoint |
|---|---:|---:|---:|
| Common residual | 0.8626146088 | 0.2613568575 | 1.3469427630 |
| Fitting KL | 0.0069329086 | 0.0011457053 | 0.0271296949 |
| Targeted hinge residual | 8.1189979597 | 8.1149067530 | 7.5337664655 |
| Macro fitting retention | 87.5556% | 88.8889% | 87.5556% |
| Fit preservation | 24/25 | 25/25 | 24/25 |
| Historical dev choices | 7/9 | 9/9 | 7/9 |
| Historical dev preservation | 23/25 | 25/25 | 23/25 |
| New historical dev cases recovered | — | 2 | 0 |
| Derivative pairs | — | 150 | 20 |
| Accepted iterations | — | 30 | 2 |
| Attempted iterations | — | 30 | 5 |
| Termination | — | STEP_LIMIT | STALLED |

The same two case identities occur in dev choice and preservation channels; do not double-count them. Against the original 1% perturbed state, aggregate reconstruction now recovers all three historically damaged dev choices and all five historically damaged dev preservation cases. Only two of these dev cases were additional gains over the 0133 starting checkpoint. Historical marked-answer recovery is incomplete; original strict generation had no correct examples in the tested math subset, so zero recovered strict-generation cases is not evidence of successful recovery or failure on an informative denominator.

## Experimental sequence

- 0134 compared continuation from retained 0133 endpoints. For the 1% parent, the common residual fell by 10.86% with Cauchy gradient descent, 34.96% with aggregate inverse, and 35.71% with pole-augmented inverse under the same derivative-pair allowance. This is an observed numerical advantage, not an equal-wall-clock accuracy result, nor proof against an optimally configured SGD or Adam-family optimizer.
- 0135 used two-level orthogonal screening. All eight endpoints had the same primary fitting retention score, despite differences in residuals. No certified recovery arm. The original time-budget policy was corrected, then the run was allowed to finish; time is a dependent variable, not a reason to censor otherwise useful optimization. Main effects in saturated L8 are aliased with interactions.
- 0136 separated the aggregate objective from the targeted hinge objective, tested direction and radius factors, then extended the low-radius inverse-only L2 comparison to 30 iterations. The aggregate arm's first six iterations reproduced the earlier short run. The longer run reveals a discrete accuracy improvement at iteration 8 rather than a permanent accuracy floor.

## Numerical interpretation

With original functional coordinates t and fixed scales S, the common residual is r=S(t−M(W)); J=D(SM)(W). The aggregate solver seeks a trust-region-constrained least-squares correction in a small Krylov weight-space subspace. All independent parameters remain eligible; not every parameter must change. The targeted hinge selects only three coordinates corresponding to two missing fitting cases, including gold-token margins that are not exact free-generation guarantees. Its lower loss is not directly comparable to the aggregate norm. On the common residual the aggregate arm is decisively better in this finite run.

For ordinary full-batch gradient descent on half the squared norm, the local residual evolves as (I−ηJJᵀ)r. A damped exact inverse would instead contract as λ(JJᵀ+λI)⁻¹r under the local linear model. Our actual solver uses a finite Krylov basis and a radius constraint, not an unrestricted exact inverse. Hence numerical advantages remain empirical at scale. Inversion and pole measurements address different problems: conditioning and observability. Zero residual implies matched measured coordinates, not automatically correct generation, complete semantic equivalence, or unseen accuracy.

The aggregate residual reductions in the successive ten-step intervals were 50.4202%, 26.7258%, and 16.6010%. Step 30 still reduced the residual by 1.8776%. The contraction rate is declining, so a constant geometric extrapolation from the first six steps is not supported. The endpoint is budget-limited, not demonstrated to be a convergence floor. Retain the sequence and measure marginal contraction rather than infer a floor from wall time.

## Boundaries of the positive result

0136 status `OBJECTIVE_FACTORIAL_COMPLETE`; no passing arms. Aggregate historical safety still reports `g1_regression`. Its new fresh cohort had zero originally correct primary decisions lost by the original damage, so the primary recovery denominator was zero; symmetrized mathematical choice count remained 15 and preservation choice count 4. Exact generation recovery was also uninformative. The stricter both-order diagnostic was 3 correct at original baseline, 1 at damaged state (a different, damage-created correct case), and 0 at aggregate endpoint. This is adverse evidence, not a success. New fresh mean KL was 0.2924048744, above the historical 0.1 budget. Previously intact historical primary choices were retained, but general preservation is not established.

A novel cohort with actual damaged cases, a matched extended gradient control and independent replication are needed before claiming generalizable recovery superiority. The result is positive evidence for post-plateau recovery on historical development cases, not proof of new capability acquisition, exact semantic transfer, or publishable novelty. The historical G1 reader must remain a separate preservation instrument. Do not promote a checkpoint or unlock G3.

## Literature connection and next questions

The method is related to Gauss–Newton nonlinear least squares and Krylov trust-region algorithms; the original research contribution, if established, is the integration of precise functional specifications, full-dimensional correction, compensatory preservation and independent recovery/acquisition. Related reading: Jacot et al., Neural Tangent Kernel (2018), https://arxiv.org/abs/1806.07572; Kornblith et al., Similarity of Neural Network Representations Revisited (2019), https://proceedings.mlr.press/v97/kornblith19a.html; Tung and Mori, Similarity-Preserving Knowledge Distillation (2019), https://openaccess.thecvf.com/content_ICCV_2019/html/Tung_Similarity-Preserving_Knowledge_Distillation_ICCV_2019_paper.html; AlphaEdit, https://arxiv.org/abs/2410.02355; Sotoudeh and Thakur, Provable Repair of Deep Neural Networks, https://arxiv.org/abs/2104.04413; Power et al., Grokking, https://arxiv.org/abs/2201.02177. These are related methods, not claims of equivalence or verified novelty. The current fitting plateau is not grokking in its usual sense of delayed generalization after fitting mastery.

0137 continues the aggregate arm from step 30 to cumulative step 100 with identical objective, solver, radius, and guards. It records ten-step checkpoints and seals a fixed 96-case cohort before the run, withholding model evaluation until the endpoint lock. This cohort has balanced signed-arithmetic and preservation prompts; it is not screened on damage or corrected outcomes, so informative damage is not guaranteed. No poles, new acquisition, or optimization of the new cohort. If numerical convergence remains active at step 100, preserve the result and decide on further continuation without calling that budget a floor. If stalled, characterize the residual spectrum, then compare poles and explicit preservation-compatible directions at the same retained parent. No post-hoc adjustment on the sealed cohort. An independent replication and an extended gradient control remain separate future experiments.
