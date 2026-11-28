# G1/G2-0130 — Inverse Solver Quality Laboratory

## Question

0129 established live exact forward/reverse AD across 596,049,920 original FP32 Qwen parameters. The actual output-system solve with eight CG iterations reported a dual relative residual of 5.462720649599735. The original gradient arm reduced its fit residual from 2.2428972721099854 to 1.9472631216049194 after six accepted steps; the one-shot inverse reached 2.2268338203430176 after one. Both reported zero fit free acquisitions. The unequal step and product counts prevent a direct algorithmic superiority claim. CG Euclidean residual is not necessarily monotone, so the large dual residual is an investigation trigger, not proof of divergence or a wrong direction. The 0129 preflight had a different smaller system and RHS.

## Mathematical control

For original residual r and K=JJ^T, solve (K+lambda I)u=r and rewrite by J^T u. Use the original 0129 metric targets, scales and full-dimensional streamed operator unchanged. Initial lambda equals max(1e-8, 0.001 * (r^T K r)/(r^T r)) by default, the same rule as 0129 up to numerical differences. Sweep lambda factors 0.1, 1, 10, 100. Record original-coordinate dual residual, primal residual, regularized objective, predicted correction norm and trust-clipped objective on a common baseline lambda; do not select purely by dual residual (strong damping alone can shrink it).

Two shared Krylov bases: raw K and S K S where S is positive diagonal block scaling. Estimate row RMS of K from two seeded Rademacher products, pool by block and metric family, use clipped inverse square-root RMS. This is a noisy block-scale estimator, not exact diagonal/Jacobian whitening. Scaling changes the search coordinates, not the original objective. For each basis Q, U=S Q, Y=K U, B=Y+lambda U. Compare the Galerkin solution of sym(U^T B)c=U^T r (equivalent to exact-arithmetic CG on the transformed SPD system) and projected minimum-residual least squares min ||B c-r|| (SVD on the small CPU matrix). The latter minimizes the original dual residual in the chosen subspace, not the primal objective. Neither is a claim of exact inverse convergence. Reorthogonalization and metric-space FP64 limit Krylov roundoff. Full model derivative products remain FP32 CUDA. Ritz eigenvalues and condition ratios describe sampled subspaces only; they are not global condition estimates. Record asymmetry, orthogonality, prefix convergence, and all 16 candidates plus gradient control. At default budget 8+8+2=18 full K products, reused for damping and solver choices; scaled arm has two extra scale-probe products and hence not identical total compute. Gradient requires only the initial direction; not a matched wall-clock comparison.

## One-step physical verification

Prelock gradient, raw factor-1 Galerkin and the best predicted scaled and alternative raw candidates by common trust-clipped objective (up to four). Each gets an independent K u recomputation, weight norm and predicted-versus-actual response checks. Apply trial steps at fixed initial radius 0.001, with 1, 0.5, 0.25 backtracking from the immutable original. Accept for reporting only if measured residual contracts and existing 0129 fitting preservation/G1/previous correct choice/free guards pass. Restore after every candidate. Final report highlights independently measured dual relative residual <=0.1 (diagnostic target, not sufficient for acceptance), improvement over raw control, and guarded actual contraction versus gradient and raw. No multi-step training, no production checkpoint, no dev-based selection, no use of sealed confirmation, no certification. The output-only system is default to isolate the observed fault; --groups both includes all 0129 moment and Gram coordinates for a separate experiment. No changes to 0129 files or reports. The installed 0129 source is checked against the operator's audited SHA256.

## Execution

From nanojev, with the existing Python environment and 0125–0129 installed:

    & $py -u -m tools.nanojev_gamer_v1_inverse_solver_quality_0130 audit
    & $py -u -m tools.nanojev_gamer_v1_inverse_solver_quality_0130 selftest --device cuda
    & $py -u -m tools.nanojev_gamer_v1_inverse_solver_quality_0130 run --device cuda

For poles, separate output:

    & $py -u -m tools.nanojev_gamer_v1_inverse_solver_quality_0130 run --device cuda --groups both --output ../runtime/reports/gamer-v1/g1-g2-inverse-solver-quality-0130-poles

Default batch 2 matches 0129. CPU rollback, no explicit dense full Jacobian, one full direction at a time. The same live AD operator can oversubscribe 6 GB VRAM; no guaranteed speedup per product. If needed, use --batch 1 and a distinct --output under the research root; do not run both live experiments concurrently. All outputs generated under runtime/reports/gamer-v1/g1-g2-inverse-solver-quality-0130. Projected ranking and selected metric-space dual vectors are locked before physical verification. Completed ranking and verification stages can be reused; interruption during basis construction restarts that stage. Reports are not model weights. No need for 17 GB checkpoint storage.

## Verification boundary

CPU selftest exercised explicit ill-conditioned dense oracle, transformed system equivalence, finite-budget CG equivalence, projected residual solver, shared product counting, actual streamed nonlinear JVP/VJP, independent K product verification and exact restoration. The live CUDA/Qwen integration, ranking/verification resumption on real data, and numerical benefit on the original problem remain to be tested by operator. This patch deliberately retains the 0129 operator unchanged and only adds the solver diagnostic laboratory.
