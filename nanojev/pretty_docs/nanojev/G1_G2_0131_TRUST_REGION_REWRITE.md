# G1/G2-0131 — Trust-region optimal inverse reconstruction

## Objective

The live 0130 output-space experiment verified a scaled MINRES correction with 7.6986% fitting residual reduction and KL 0.0002196009, versus 0.7004% and KL 0.04025519 for gradient, at radius 0.001. The better correction was still the radial clipping of an unrestricted solve; its verified dual relative residual was 0.77366. Strongly damped raw MINRES obtained dual residual 0.17147. Neither reached 0.1. 0131 tests the permitted correction directly, not a more accurate solution of an irrelevant unrestricted dual system. These are fitting results, not functional certification.

Let r = M* - M(W0), J = DM(W0), K = JJ^T. Build three metric-space Krylov bases: raw output, row-scaled output, and joint output-plus-poles. All products return the full metric response, even for output-space basis construction. Their union U gives full-dimensional weight directions D = J^T U and measured metric responses Y = K U. No dense weight-space Jacobian or direction matrix is stored. G = U^T Y = D^T D. Symmetrize G, reject excessive asymmetry or materially negative eigenvalues, remove numerically dependent directions (relative eigenvalue cutoff 1e-8), and form B with B^T G B = I on the retained space. Define d = J^T U B z. For a selected metric family mask H, solve

    minimize ||H(Y B z - r)||^2 subject to ||z|| <= rho.

SVD and scalar secular bisection solve the reduced trust-region problem; active and inactive constraints and KKT stationarity are checked. The optimum is in the retained subspace, not a proof of optimality over all 596 million independent dimensions. All original backbone parameters participate in J^T; no adapters or layer mask. Neither nonzero changes in every weight nor preservation outside the measurement battery is guaranteed.

## Matched bakeoff

All ten arms start from the original pinned FP32 Qwen. Four 0130 controls (gradient, raw Galerkin factor 1, scaled MINRES factor 0.1, raw MINRES factor 100); two same-subspace unrestricted least-squares radial controls (output and joint); four direct trust solves (output, moments, Gram, both). The direct output and joint arms must weakly dominate their corresponding same-subspace radial controls in predicted objective at each radius. Output/pole families share exactly the same retained subspace. All metrics use the inherited 0129 target and scale. The moments and Gram measurements cover every returned hidden layer, with all hidden dimensions contributing; they are not injective descriptions of the network.

Default radii 0.00025, 0.0005, 0.001: 30 projected candidates. Default live verification is at the prespecified 0.001 radius only (ten candidates). At most 26 shared full-network kernel products (3 x 8 + 2 scale probes); up to ten independent J^T/J checks, and ten replay VJPs for post-lock evaluations. No selection from dev results. Other radii are predicted, not live verified unless run in a separate output directory with --verify-radius. Full pole products are more expensive than output-only products. Baseline controls reproduce the 0130 method and default settings, not bit-identical historical products (the full operator includes pole coordinates). Reduced algebra uses CPU FP64; model and derivative products use CUDA FP32.

Every live candidate independently recomputes the full Jd, checks projected-vs-verified discrepancy and weight norm, measures realized FP32 movement and signed pole residuals, and tests a fixed backtracking sequence 1, 1/2, 1/4 under the inherited fit-only guards. Candidate norms cannot exceed the radius beyond a 1% FP32 tolerance; reported scale and actual movement permit auditing. A smaller accepted backtrack is not a matched full-radius result. All candidates restore the immutable original; no sequential acquisition. All fit outcomes locked before diagnostics; selected weights replayed from small locked dual vectors. Exact state hash mismatch blocks evaluation instead of silently evaluating another checkpoint. The historical dev and 0129 diagnostic deck may already be exposed; no independent confirmation claimed, 0125 confirmation untouched. Records are resumable at rankings, fit and evaluation boundaries, not within basis construction. No full checkpoint writes and no production changes.

## Commands (from nanojev)

    & $py -u -m tools.nanojev_gamer_v1_trust_region_rewrite_0131 audit
    & $py -u -m tools.nanojev_gamer_v1_trust_region_rewrite_0131 selftest --device cuda
    & $py -u -m tools.nanojev_gamer_v1_trust_region_rewrite_0131 run --device cuda

Requires the unchanged 0129 and 0130 sources and completed default 0130 result, rankings, reference, and inherited parent evidence. Output: ../runtime/reports/gamer-v1/g1-g2-trust-region-rewrite-0131. For less activation memory use --batch 1 and a new --output under the same report root with the prescribed prefix. Do not run alongside another GPU experiment on the 6 GB GPU.

## Local verification

CPU tests passed: independent normal-equation dense oracle, active/inactive radius, same-subspace radial dominance, duplicate basis rank handling, nonlinear streamed JVP/VJP, full response reuse, all ten arms accepted on a synthetic 32-parameter fixture, independent prediction checks, exact replay and restoration. Actual Qwen/CUDA and integrated historical-report lifecycle not tested locally; those are operator-side acceptance. No guarantee of speedup or new functional acquisition. Main goal: actual constrained residual reduction, KL and individual functional retention, pole tradeoffs, numerical prediction quality, and held-out diagnostic outcomes. Dual residual is not the acceptance criterion for the new constrained primal problem.
