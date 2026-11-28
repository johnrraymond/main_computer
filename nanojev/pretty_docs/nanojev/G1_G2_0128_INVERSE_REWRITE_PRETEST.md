# G1/G2-0128 — Full-Dimensional Inverse Rewrite Pretest

## Mathematical contract

For immutable W0, fixed excitation X, and intended acquisition A*, define M(W) = [A(W), P(W), Phi(W;X)] and target t = [A*, P(W0), Phi(W0;X)]. Positive signed residual r = t - M(W). All metrics are differentiable real vectors. Block scaling S is applied to both metrics and targets (equal RMS weight for acquisition and preservation; total pole weight divided among pole blocks). The update solves

    min_d ||S J d - S r||² + lambda ||d||²
    d = K^T (K K^T + lambda I)^(-1) b
    K = S J, b = S r.

The code already packs scaled metrics, so its J and r are K and b. Matrix-free CG applies u -> J(J^T u) + lambda u via jvp and vjp; no dense Hessian/Jacobian is required for that solver. Damping >0 makes the dual system positive definite in exact arithmetic; actual linear residual is measured. The toy dense oracle is restricted to the 111-parameter fixture. For real models use matrix-free, consider output dimension, memory, numerical scaling, preconditioning and CG convergence. Full eligibility does not imply every direction or coordinate is observable or nonzero. Many solutions can satisfy incomplete metrics.

For d, directional curvature c = [M(W+h d)+M(W-h d)-2 M(W)]/h². The predicted change is alpha Jd + alpha² c/2. A compensatory candidate solves the same inverse system with b - c/2; this is a local approximation, not an exact second-order constrained optimizer. Candidates are bounded by a per-step trust radius and tested at alpha = 1, 1/2, 1/4, 1/8. Only strict fitting residual contraction is accepted. Recompute the Jacobian and residual after every commit. Retain all trial outcomes, prediction errors and contraction ratios. Original weights are hashed before and after. No held-out observations participate in selection; the current gates are numerical, not hard behavioral acceptance.

## Experiment

Deterministic float64 two-hidden-layer tanh network, 111 parameters, 3 acquisition inputs, 5 preservation inputs, 7 pole-excitation inputs, 20 separate preservation inputs and 3 nearby acquisition probes. Desired shifts at the latter are an explicit diagnostic assumption. Pole alternatives: per-coordinate mean and second moment of every hidden/output layer; and full-width sample Gram matrices in fixed excitation order. These are incomplete descriptions, not proofs of global preservation. A hidden-unit permutation control demonstrates why coordinate-dependent and invariant poles must be distinguished.

Seven arms: gradient output, one-shot inverse output, iterative inverse output, iterative inverse moments, iterative inverse Gram, iterative inverse both, quadratic compensated both. Same initial weights and fitting outputs. Default 24 iterations maximum; one-shot only one iteration. Curvature arm evaluates two candidates per scale, so not compute-matched. Default dense-fixture backend for speed, matrix-free backend optional. All comparisons of different metric configurations use common unscaled block/holdout measurements, not raw different-dimensional fitted residual norms. This is not a benchmark of generalization or solver scaling. No data or weights from live Qwen are used, no production changes, no sealed confirmation access.

## Local run (CPU)

From nanojev:

    & $py -u -m tools.nanojev_gamer_v1_inverse_rewrite_pretest_0128 selftest
    & $py -u -m tools.nanojev_gamer_v1_inverse_rewrite_pretest_0128 run

Optional slower full matrix-free run:

    & $py -u -m tools.nanojev_gamer_v1_inverse_rewrite_pretest_0128 run --backend matrix-free --output ../runtime/reports/gamer-v1/g1-g2-inverse-rewrite-pretest-0128-matrix-free

Output result.json is generated under ../runtime/reports/gamer-v1/g1-g2-inverse-rewrite-pretest-0128/ by default. Use different output paths for changed settings. No extra dependencies besides PyTorch. The default run passed locally with CPU PyTorch 2.10.0. The matrix-free solver passed linear and nonlinear dense-oracle comparisons; the optional full matrix-free bakeoff was not run to completion.

## Measured local results (default 24 iterations)

| Method | Fit acquisition max error | Fit preservation max error | Heldout preservation RMS |
|---|---:|---:|---:|
| Gradient | .068244 | .075196 | .053440 |
| One-shot inverse | .088691 | .039466 | .046044 |
| Iterative inverse output | 2.0644e-9 | 4.4113e-9 | .152887 |
| Iterative inverse moments | .00007803 | .00013266 | .143613 |
| Iterative inverse Gram | .00007654 | .00005936 | .110526 |
| Iterative inverse both | .00031822 | .00048766 | .112375 |
| Quadratic both | .00016921 | .00018743 | .108892 |

All arms change all 111 weights. Moment pole max error .00057347 in the moments arm. Gram max error .00250151 in the Gram arm. Both-pole linear and curvature arms did not attain the single-pole tolerance on all poles. Both-pole first-order candidate predictions average .00445551 error versus .00032592 for second-order predictions (same candidate observations). Quadratic-compensated arm uses more computation. The simple gradient arm has lower heldout disturbance but much poorer acquisition. No arm certified unseen preservation. The five numerical gates (immutable reference, nonlinear output reconstruction, joint moment reconstruction, all coordinates changed, accepted residual contracts) pass; eight numerical selftests pass. The arbitrary acquisition target need not be exactly compatible with every pole.

Next: integrate matrix-free operators with actual Qwen, test budgeted excitation/pole design and conditioning, constrain individual behavior with independently verified acceptance, measure residual interactions and compare on fixed held-out populations. Do not promote a model based on toy results.
