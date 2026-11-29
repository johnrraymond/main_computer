# NanoJEV Gamer V1 — Full-Dimensional Rewrite Research, 0124–0133

Research record | 2026-11-28 | Research only; no production promotion or G3 unlock

## 1. Executive conclusion

We have demonstrated a mechanism for computing full-dimensional neural-network corrections from functional measurements and have observed partial functional recovery on the real Qwen backbone. We have not demonstrated complete recovery, reliable novel acquisition, cumulative acquisition, or general preservation. The terminal 0133 verdict is `FUNCTIONAL_RECOVERY_NOT_ESTABLISHED`; retain this verdict unchanged.

The decisive new observation is that after a 1% tensor-relative random perturbation, four measurement-driven corrections restored one of one lost fitting choices, one of three lost development choices, and two of three lost withheld marked-answer cases. The correction did not receive the original parameter tensors or perturbation direction as solver inputs. Its final endpoint still failed the complete preservation and G1 gates. This is positive evidence for a local functional-reconstruction mechanism, not a certification of the central acquisition hypothesis.

The research has separated four problems that must not be conflated: (1) numerical solvability of the inverse; (2) prediction of actual nonlinear movement; (3) recovery or acquisition of discrete correct behavior; (4) preservation and transfer outside the fitting measurements. Progress on the first two is substantial. The third is partially demonstrated for recovery only; the fourth is incomplete.

## 2. Governing objective and historical context

The objective is to rewrite a complete network from functional specifications, with all independent parameters eligible, without losing existing measured capabilities. It is not to minimize a training loss at any cost, recover the exact original parameter vector, or require every eligible parameter to change. Numerical residuals are instruments; correct answers and preservation are acceptance criteria.

Earlier 0120–0123 work showed that the bare backbone has useful native semantic competence, historical adapters can disrupt it, and learned contextual readers did not solve fresh semantic binding. In 0122 the frozen bare reader achieved G1 F1 97.39% on its fresh graph cohort, but the strongest graph G2 reader reached only 33.08% F1; no arm reversed the fresh conditional pairs. In 0123 even the elementary one-pair learned binding gate failed while the native backbone answered both examples correctly. These are the antecedents, not new verification of those earlier experiments. Retain the previous research record through 0123 as its own historical source. G1 remains an exposed research comparator, not a universally certified capability.

Backbone: Qwen/Qwen3-0.6B, pinned revision `c1899de289a04d12100db370d81485cdf75e47ca`; 596,049,920 eligible parameters in the live FP32 rewrite path. No LoRA or layer restriction in the full-dimensional rewrite arms. The local live GPU is an RTX 3060 Laptop GPU with 6 GiB physical VRAM. The later laboratory uses eager attention, streamed VJP and forward-mode JVP; original snapshots stay on CPU by default. Numerical work may oversubscribe dedicated VRAM; no GPU throughput guarantee follows from successful execution.

## 3. Mathematical mechanism

Let W be the current independent weight vector; M(W) concatenate measured acquisition, preservation and global pole coordinates; t be their desired values; S be a block/coordinate scaling operator. Define r = S(t − M(W)) and J = D(SM)(W).

The regularized linearized reconstruction minimizes ||Jd − r||² + λ||d||². Its minimum-norm damped solution is d = Jᵀ(JJᵀ + λI)⁻¹r for λ > 0. The kernel K = JJᵀ is accessed matrix-free through JVP/VJP; no parameter-by-coordinate Jacobian is materialized. Recompute J and residuals after accepted nonlinear corrections. Reject a step that breaks the applicable measured guards, even if aggregate residual improves.

0129 initially solved the dual system with a short CG budget. 0130 reused Krylov bases across damping values and tested Galerkin and minimum-residual variants. 0131 solved the trust-region problem directly in a sampled weight-space correction subspace. Given metric-space basis U, D = JᵀU and G = UᵀKU, retain the positive numerical eigenspace of G and choose B with BᵀGB = I. Then solve

    minimize ||KUBz − r||² subject to ||z|| ≤ ρ
    d = JᵀUBz; W_next = W + d.

For a selected family use the corresponding rows of the common response matrix and the matching target. This is an optimum of the linearized objective in the retained subspace, not a global optimum in the nonlinear parameter space. All weights may participate even when the subspace is small. An active radius multiplier is not the original regularization constant; a tiny projected KKT residual is not evidence of functional success.

For preservation the intended future formulation is acquisition minimization subject to explicit per-family/per-behavior tolerances and a weight radius. The current 0133 precise arm uses soft aggregated choice, margin and preservation coordinates plus nonlinear guards; it does NOT implement hard pole constraints. Poles are functions of fixed excitation prompts and all returned hidden layers, using channel moments and sample Gram geometry. They are candidate observables, not established sufficient statistics of network functionality.

## 4. Experimental trajectory and negative evidence

| Experiment | Question | Outcome and boundary |
|---|---|---|
| 0124 | Can full-dimensional gradient, projected, directional and compensatory rewrites acquire new abilities? | All stage-1 elementary binding arms failed; signed-math stage-2 arms failed joint acquisition/preservation. Stages 3–4 not reached. Unrestricted and joint updates could improve answer counts but severely disturb preservation. |
| 0125 | What displacement radius permits a safe acquisition? | Small radii 0.001 and 0.0025 selected for further investigation. All eight trials failed joint selection; `NO_SAFE_IMPROVING_CANDIDATE`. Confirmation unused. |
| 0126 | Can we learn the quality and direction of corrections? | 264 correction attempts across seven arms; 12 selected corrections; no safe final candidate. Correlations do not establish causal preservation. |
| 0127 | Do derivatives, curvature and the historical correction atlas predict effective repair? | 96 candidates across four related parents, six directions and four signed displacements. Local directional predictions were useful, but safe acquisition retention was rare and atlas preservation prediction weak. No certification. |
| 0128 | Does the inverse method work on a known nonlinear fixture? | `PASS_NUMERICAL_PRETEST`; 111 parameters, eight selftests, five gates. Dense-fixture run, matrix-free oracle agreement; not a full-scale functional proof. |
| 0129 | Does full-scale matrix-free inversion run on CUDA? | Real Qwen preflight passed, gradient and one-shot controls executed. Eight-step CG poorly resolved; supplied live run is partial, not a completed seven-arm result. |
| 0130 | Can a better inverse direction be computed at the same radius? | `SOLVER_BAKEOFF_COMPLETE`; MINRES variants outperform the matched gradient and raw Galerkin corrections, but target dual residual 0.1 not reached. |
| 0131 | Is direct trust-region optimization better than radial clipping? | `TRUST_REGION_BAKEOFF_COMPLETE`; direct solves improve aggregate fitting residual, ten fitting guards pass, no safe acquisition arm. Pole families exert negligible effective influence. |
| 0132 | Can we reproduce an independently qualified successful reference? | Acquisition and gradient-induced-damage runs did not reach a qualified reference in supplied logs; both interrupted/replaced. Inverse reconstruction not evaluated in these runs. |
| 0133 | Can direct random damage be repaired from functional measurements alone? | `FUNCTIONAL_RECOVERY_NOT_ESTABLISHED`; partial fitting and withheld recovery, no full pass. Original restored; no production change. |

### 4.1 Compensation, correction quality and curvature (0124–0127)

0124 signed-math stage 2 showed the acquisition/preservation collision: the frozen control gave 5/10 correct choices and zero exact generation; joint optimization produced 9/10 choices and 5/10 generated answers but lost six preservation answers (mean KL approximately 3.99). These are diagnostic results, not certified new capabilities. 0125's one-step radius scan observed development KL approximately 0.00739 at 0.001, 0.04784 at 0.0025, and 0.84590 at 0.01. Greater acquisition pressure alone does not yield safe acquisition. The selected radii subsequently failed joint acceptance.

0126 recorded predicted and actual effects, direction alignment, participation and identity-level retention. Actual correction L2 versus development loss delta correlated +0.839 pooled and +0.880 within parent; L2 versus recovery −0.545 and −0.579. Acquisition-cosine versus free-answer retention had only eight observations from two parents; do not generalize it. Preserve rejected candidates, not just selected ones.

0127 found local curvature matters: in the A-final parent, along KL descent the first derivative was about −95.3 and directional curvature about 240,882, implying a local quadratic minimum around 0.000396. In B-final the corresponding minimum was about 0.000222. A larger step along an apparently good direction can worsen preservation. The atlas predicted development loss delta with MAE 0.02941 versus mean baseline 0.12226, but recovery MAE 1.70724 versus baseline 0.51086. Prediction of a loss change is not prediction of recovered correctness. Returning globally toward the original weights sometimes destroys acquired behavior; restoration and acquisition require distinct targets.

### 4.2 Numerical proof and full-scale engineering (0128–0130)

0128 fitted 111 weights in a small nonlinear network. Iterative output-only inverse reduced measured residual from 0.0945163 to 2.2513e−9 in eight steps; gradient control ended at 0.0658911 after 24. Output-only held-out preservation RMS was 0.152887; Gram-constrained was 0.110526; combined quadratic was 0.108892. Gradient control had smaller held-out preservation error (0.053440) but much worse acquisition error (0.053212 versus 0.004502 for output-only inverse). The poles therefore gave an interesting tradeoff, not proof of superior overall generalization. Combined-pole arms did not meet all individual pole tolerances. The default full fixture was dense, with small matrix-free equivalence tests; not an end-to-end matrix-free benchmark. Different arms optimize different objectives, so raw joint norms are not interchangeable.

0129 real-Qwen preflight: 596,049,920 eligible weights; adjoint relative error 1.10e−6, finite difference relative error 0.008946, exact restoration, 75.64 seconds. Preliminary regularized objective ratio 0.004998 after two products. The larger output-space solve was harder: eight-step CG relative residual 5.46272, one-shot nonlinear reduction 0.72%; gradient achieved 13.18% over six iterations. This is not a matched compute-budget comparison. Peak allocated/reserved memory exceeded physical VRAM; likely shared-memory paging, not a measured paging profile.

0130 used 18 shared kernel products for 16 inverse candidates and independently verified four corrections at radius 0.001. The following are actual guarded trials, not projected-only rankings:

| Correction | Actual residual reduction | Fitting KL | Verified dual residual |
|---|---:|---:|---:|
| Gradient | 0.7004% | 0.0402552 | n/a (not an inverse solve) |
| Raw Galerkin, factor 1 | 2.1685% | 0.000288707 | 2.357548 |
| Scaled MINRES, factor 0.1 | 7.6986% | 0.000219601 | 0.773658 |
| Raw MINRES, factor 100 | 6.8333% | 0.000107129 | 0.171470 |

All four fitting guards passed. Scaled MINRES gave approximately 11× gradient residual reduction at the same radius, with roughly 183× lower fitting KL. The predicted aggregate residual ratio and actual nonlinear ratio differed by approximately 0.000254 for that method; this does not imply every signed coordinate is equally accurate. The raw and scaled Ritz condition estimates were 3,538 and 4,710 respectively (sampled subspaces, not the full spectrum). The preconditioner did not improve this estimate. No candidate reached the 0.1 dual residual target. No proof of novel functional acquisition resulted. Runtime 2,895.266 s.

### 4.3 Direct trust-region optimization (0131)

26 shared products, 24 candidate basis columns, 18 retained numerical directions; six discarded. Three projected radii 0.00025, 0.0005 and 0.001; all ten arms actually evaluated only at radius 0.001. Direct KKT stationarity around 1e−15 in the reduced problem. Runtime 2,803.375 s. All ten fitting guards passed, and the three exposed G1 diagnostic cases were preserved in the direct arms. The archived report gives the following comparable output-residual and fresh KL results:

| Arm | Actual output reduction | Fitting KL | Fresh mean KL |
|---|---:|---:|---:|
| Gradient | 0.7003% | .04025539 | .01040295 |
| Raw Galerkin | 2.1685% | .00028860 | .00005074 |
| Scaled MINRES | 7.6986% | .00021956 | .00016420 |
| Strongly damped MINRES | 6.8328% | .00010714 | .00020334 |
| Same-subspace output radial | 4.5170% | .00005485 | .00012699 |
| Same-subspace joint radial | 5.0999% | .00006505 | .00016678 |
| Direct output | 11.3925% | .00198611 | .00141850 |
| Direct moments | 11.3925% | .00198625 | .00141839 |
| Direct Gram | 11.3924% | .00198623 | .00141832 |
| Direct both | 11.3924% | .00198619 | .00141845 |

Direct trust optimization gave about 2.52× same-subspace output radial reduction. It did so with higher measured disturbance than the radial or MINRES controls; passing a threshold is not equivalent to minimizing KL. The four direct arms were nearly identical because effective pole weights were very small. Including coordinates in a metric is insufficient to enforce their importance.

Raw (unscaled) pole RMS versus fresh mean KL correlations recalculated from the archive: Gram +0.82085 (10 arms), −0.70306 excluding gradient (9 arms); moments +0.64200, +0.08253 excluding gradient. Four near-identical direct arms and a single common parent make these non-independent observations. Do not confuse raw pole RMS with scaled fitting-family norms, which give different correlations. Pole predictive utility is unvalidated; test calibration and hard tolerances at matched acquisition gain. All arms had zero fresh strict/math-choice gains and `safe_gain_arms: []`.

### 4.4 Attainability and answer format (0132)

Gold-token margin m_t = logit(correct token) − max logit(competing token) identifies a greedy decoding threshold conditional on the gold prefix. Positive margins at every position including termination are useful targets; they are not substitutes for actual autoregressive generation under identical prompt/tokenization/stopping rules.

Baseline: zero strict exact answers at 20 or 128 tokens on reported development/fresh cases; 2 development and 12 fresh marked answers at 128 tokens. This reveals a possible presentation/scoring issue, not proof of reasoning competence on all tasks. The acquisition teacher produced zero exact fitting answers through step 8; accepted step 6 reached fitting KL .099543 against a .1 ceiling. Later proposed steps failed. The recovery teacher attempted to create controlled damage by gradient optimization; through the supplied step-9 trace it had not reached inverse recovery. Both runs were stopped or superseded; no terminal qualification or recovery result was supplied. Do not label these `BLOCKED_NO_QUALIFIED_REFERENCE` as observed terminal outcomes. The experimental failure was using another difficult optimization problem as a prerequisite for the inverse test.

## 5. 0133 — Direct perturbation and functional recovery

### Design

A fixed Gaussian noise realization was applied at five tensor-relative RMS levels to the FP32 backbone (with tensor RMS floor 1e−6). All independent parameters eligible. The same realization at each magnitude means levels are related, NOT independent replications. Selection used first ascending levels causing at least one fitting primary loss. Default precise mode: choice, gold-token margins and historical preservation; four trust steps, four Krylov products per step, initial radius .003, max .025, KL limit .1. The optimizer receives original functional targets and fitting reference scores, current damaged model and its derivatives. The coordinator retains original weights for replay/restoration and a committed perturbation seed; no original snapshot or perturbation vector is passed to `reconstruct`. This is procedural separation, not process-level isolation or adversarial proof of blindness. All endpoint receipts lock before development/fresh scoring. Historical development cases are exposed from prior research; they are withheld from this fit, not pristine confirmation cases. Fresh marked-answer cases separately withheld. The 0125 confirmation deck remains unused.

| Tensor-relative noise | Actual global L2 | Changed parameters | Fitting choice losses | Fitting KL |
|---:|---:|---:|---:|---:|
| 1% | 14.478968 | 596,048,313 | 1 | .112229 |
| 3% | 43.436906 | 596,049,338 | 2 | 2.777781 |
| 10% | 144.789685 | 596,049,697 | 2 | 10.735598 |
| 20% | 289.579369 | 596,049,778 | 4 | 13.392384 |
| 40% | 579.158738 | 596,049,821 | 2 | 14.200243 |

All five qualified on the fitting screen. Only 1% and 3% were reconstructed; do not infer recovery capability at other levels. Counts of lost baseline identities differ from net correct counts because damage can also cause unrelated gains.

### Numerical trajectory

| Step | 1% residual | 1% fitting KL | 3% residual | 3% fitting KL |
|---|---:|---:|---:|---:|
| Damaged source | 4.104852 | .112229 | 10.684019 | 2.777781 |
| 1 | 2.316018 | .037629 | 9.581685 | 2.339609 |
| 2 | 1.397018 | .018571 | 6.941711 | 1.426733 |
| 3 | 1.039275 | .013682 | 6.595750 | 1.346355 |
| 4 | ~.8626 | .006933 | 6.595750 (rejected) | 1.346355 |

1% endpoint ratio 0.2101451273 (78.9855% residual eliminated), 3% 0.6173472781 (38.2653%). Four 1% corrections accepted at full proposed alpha, three 3% accepted (alphas .5, 1, .125); last 3% step rejected at every tested alpha because it lost intact original fitting choices/preservation cases. The damage-aware guard protects surviving and already recovered original answers on fitting cases, permits KL up to max(.1, prior KL), and the final gate requires original preservation. It is not a guarantee on unseen prompts. The 1% fitting KL fell 93.82%. Its accepted L2 step lengths sum to .01156321, at most 0.07986% of the original damage L2 (a path-length upper bound on net correction displacement, not measured cosine or reversal of the noise). This supports alternative functional configurations in measured directions rather than weight restoration. Changed-weight counts per accepted step were roughly 403–424 million for the 1% arm. Eligibility is not equivalent to all coordinates moving measurably.

### Identity-level functional results

| Split / metric | 1% recovered / damaged | 3% recovered / damaged |
|---|---:|---:|
| Fitting historical choice | 1/1 | 1/2 |
| Development historical choice | 1/3 | 0/2 |
| Fitting marked answer (long) | 1/2 | 2/2 |
| Development marked answer (long) | 1/1 | 0/1 |
| Fresh marked answer (long) | 1/2 | 0/2 |
| Fitting preservation | 2/3 | 2/9 |
| Development preservation | 3/5 | 1/8 |
| Exact free or strict generation | 0/0 (not testable) | 0/0 (not testable) |

The 1% arm restored fitting choice `ddde9c02b4d65afeff0605e4` and development choice `770eb1a45ce4d6f6b914c76c`; development choices `c6c048c70c59c3141794c7fa` and `d7cc134fe678292dbcca5a7f` remained wrong. It restored development marked answer `d7cc134fe678292dbcca5a7f` and fresh marked answer `9273ca6e170a645fc9f3b4da`; fresh `52c4c747ea4974bd59b8841d` remained wrong. Thus marked generation and choice can disagree for the same case, and overlapping cases must not be double-counted as independent successes. 1% development choice counts were 9 → 6 → 7; fitting 6 → 5 → 6; fresh marked counts 14 → 12 → 13. The 0132 baseline fresh count of 12 belongs to a different deck. For 3%, fitting choice counts 6 → 6 → 8 conceal identity-level loss and unrelated gains: only one of two lost original choices recovered. Do not claim acquisition from those net counts.

Both arms had no additional recorded losses among surviving original answers in the report's scored sets. This does not mean complete preservation. The 1% arm failed `fit_lost_preservation`, `dev_lost_preservation`, `dev_baseline_choice_lost`, `g1_regression`. The 3% arm additionally failed `fit_kl`, `fit_baseline_choice_lost`, `dev_kl`. G1 regression relative to the original is not, from these summary files alone, proof that recovery caused new G1 damage compared with the perturbed source. Neither arm achieved complete recovery. Strict free-generation recovery was untested because no baseline exact cases were correct in these cohorts. Marked-answer recovery is a weaker diagnostic and should not be relabeled exact generation.

The local CUDA fixture passed all its reported tests; residual ratio 0.0078677447 (99.2132% eliminated). Live runtime 6,806.75 s; 32 basis products planned and executed. No matched gradient recovery or random correction control was run in 0133; therefore the result is within-parent evidence of partial recovery, not proof of inverse superiority for recovery. Only one noise seed was used. The default run did not include calibrated or coarse modes. The original state restored exactly; `production_modified: false`, `confirmation_accessed: false`, `certification: false`.

## 6. What the evidence supports and does not support

| Claim | Assessment |
|---|---|
| Full-dimensional local inverse can be computed on real Qwen/CUDA | Demonstrated |
| Measured local nonlinear residual effects can be predicted accurately | Demonstrated on several tested corrections; not universal |
| Direct trust solve improves same-subspace clipping at matched radius | Demonstrated on the 0131 fitting objective |
| Small functional corrections can recover some damage-induced losses | Observed in 0133, including withheld cases |
| Pole coordinates predict unseen functional preservation | Unestablished; correlation confounded and scaling weak |
| Complete mathematical or G1 recovery | Failed 0133 gate |
| Novel acquisition with preservation, cumulative acquisition | Unestablished |
| General or universal preservation of the original network | Unestablished and not inferable from finite probes |

## 7. Next research decision (proposed, not implemented)

Do not return to broad blind acquisition bakeoffs. Reuse the 1% reconstructed state and the damaged source as matched experimental parents. First establish whether incomplete restoration is due to a limited correction budget or insufficient functional measurements. Keep 0133's original fitting coordinates and guards immutable as a comparator. Continue a fixed additional number of steps, compare stronger per-case restoration constraints and calibrated poles, then compare a richer excitation battery. Use the same trust budget and report actual kernel/JVP/VJP counts, elapsed time, and accepted path length. Include matched no-repair and gradient recovery controls, with a random-direction control if economical. Do not select based on exposed development scores. Reuse product calculations for multiple tolerances where feasible.

If aggregate fitting residual becomes small while lost identities remain wrong, audit margins, generation trajectories, and missing coordinates before expanding the iteration budget. For poles, calibrate sensitivity and test explicit displacement budgets; compare against output-only at matched acquisition/recovery gain. Retain actual signed coordinate residuals, per-layer raw RMS, scaling and nonlinear prediction error. Evaluate conditional recovery of each lost case and prevent new losses among intact and already restored cases. Expand the battery of baseline-correct exact-generation cases before claiming generative recovery.

Replicate the winning methodology across independently drawn perturbations and a newly sealed evaluation deck; 0133 development and fresh cases are now exposed to the research team. Use the untouched confirmation deck only after selection is frozen under its original protocol. Do not relax complete-recovery, G1 or preservation gates to promote a partial success. A successful recovery replication would establish a bounded restoration mechanism; a separate demonstrated attainable acquisition target and cumulative preservation experiment are still required.

See `GAMER_V1_FULL_DIMENSIONAL_REWRITE_EVIDENCE_0124_0133.md` for source and retention details. This record supplements rather than replaces the earlier research record through 0123. No production code, models or experiment reports are changed by this documentation patch.
