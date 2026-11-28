# G1/G2-0129 — CUDA-first live full-dimensional inverse rewrite

Research only. No adapters, production write, G3 unlock, or access to the unused 0125 confirmation answers. Requires the installed 0124–0128 laboratories and their retained reports. Inherits the 0124 FP32 pinned original Qwen backbone and stage-2 fitting/preservation decks through the inspected 0125/0126/0127 interfaces; verifies the original state hash from 0126. Requires 0128 numerical PASS. The 0124 implementation and live Qwen/CUDA are not available in the patch-build environment: the live preflight is the acceptance gate, not the CPU fixture.

## Run
From nanojev:

```powershell
& $py -u -m tools.nanojev_gamer_v1_live_inverse_rewrite_0129 audit
& $py -u -m tools.nanojev_gamer_v1_live_inverse_rewrite_0129 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_live_inverse_rewrite_0129 probe --device cuda
& $py -u -m tools.nanojev_gamer_v1_live_inverse_rewrite_0129 run --device cuda
```

`run` automatically runs the preflight if absent. The same configuration reuses completed arms and checkpoint receipts. A different configuration requires a new sibling output directory whose name begins `g1-g2-live-inverse-rewrite-0129`. Default `--batch 2 --steps 6 --cg-steps 8 --radius .001 --max-radius .01 --snapshot cpu`. Batch counts cases (two answer-order sequences per choice/preservation case). GPU must be available for live runs, no silent CPU fallback. `--snapshot cuda` trades additional VRAM for faster restoration; accepted candidates and immutable original are still backed by host RAM. `--batch 1` reduces activation memory; `--batch 4` can improve GPU throughput if it fits. Example quick pilot (separate output):

```powershell
& $py -u -m tools.nanojev_gamer_v1_live_inverse_rewrite_0129 run --device cuda --arms output gram quadratic --steps 3 --cg-steps 4 --output ../runtime/reports/gamer-v1/g1-g2-live-inverse-rewrite-0129-pilot
```

If eager attention forward AD is unsupported by the installed stack, explicitly try `--jvp reverse` in a new output directory. Reverse-over-reverse exact JVP may consume substantially more memory. Neither option approximates the full Jacobian using a selected layer, low rank, or finite-difference JVP. Both are gated by actual model tests. CUDA OOM is a blocking result, not an automatic dtype downgrade. GPU timings, peak allocated/reserved bytes, CG residual, number of derivative calls and actual changed parameter counts are reported. Seven checkpoints are approximately 16.7 GB raw FP32 weights (plus serialization overhead); host snapshots can require several GB RAM. Completed arms are retained; partial arms restart from W0.

## Mathematics and measurements

Let z(W) be a vector of signed acquisition logit margins (both orders and canonical), individual correct teacher-forced answer-token log probabilities, preserved next-token reference log probabilities (12 original top tokens per order) and preservation margins, and optional layerwise poles. Acquisition targets raise margins to at least 2 and increase answer-token log probabilities by at most 1 toward -.1, without lowering existing values. Preservation target and pole target come from immutable W0. Teacher-forcing is a surrogate objective, not evidence of generated-answer acquisition. The teacher prompt asks for only the exact answer; existing historical generation and G1 evaluator remain the functional guards. The preservation log-prob sketch does not equal full-vocabulary KL; the latter remains independently measured by the inherited evaluator. Pole coordinates use four matched token positions per sequence: moment (hidden mean and RMS) and Gram (ten upper-triangle inner products divided by hidden width). Every hidden coordinate contributes at every returned hidden state (embedding and all transformer depths). Moment coordinates are basis-sensitive; Gram is invariant to orthogonal hidden-coordinate changes. Neither is a complete representation of network functionality.

Let S be fixed reference coordinate scaling. Each family is divided by sqrt(coordinate count); preservation has relative weight 2, pole coordinates additionally divide by max(|reference|,.5). These are explicit pilot choices, not optimized constants. M=S z. r=M*-M. Damped inverse:

    (J J^T + lambda I) u = r
    delta W = J^T u

J is the derivative of M over every unique parameter tensor, with tied weights handled by functional_call. VJP streams per batch into GPU gradients. JVP uses forward AD dual weights under no_grad; optional exact reverse-over-reverse backend. CG is budgeted, not assumed converged. Radius limits the realized proposal; line search tries 1, .5, .25, .125, accepting only actual residual contraction and functional guard. The damping is scaled by the current residual Rayleigh quotient and adapted with the actual/predicted gain ratio. For quadratic arm use central curvature C=(M(W+.25d)+M(W-.25d)-2M(W))/.25², solve for r-C/2, and compare against the ordinary inverse proposal from the same parent. Every rejected trial is retained. All arms recalculate at each accepted state. Fit guard checks prior and original exact generated answers and choices, original preservation decisions/KL and exposed G1. G1 is a hard guard, not a directly inverted metric in this pilot. FP32 rounding means eligible parameters need not all change.

Seven arms: gradient output control, one-shot inverse output, iterative output inverse, moment poles, Gram poles, both pole families, curvature-compensated both. Iteration limits are matched except the intentionally one-shot control; actual compute is not matched, particularly quadratic. Calls and elapsed times enable cost comparisons. The preflight uses one block of each kind on the entire model, checks adjoint and central finite differences, restoration, and an actual budgeted inverse that reduces the regularized linear objective. It does not certify convergence of the complete operator.

## Evidence and scope

Fit checkpoints are all locked before historical dev and fresh diagnostic evaluation. New fresh deck: six signed integer acquisition questions and nine fraction/comparison/language preservation questions. These inputs are authored in code, not a cryptographically blinded independent dataset; they are never passed to fitting or ranking and prompt collisions with fit/dev are refused. Historical dev and exposed G1 have been used in previous research, so cannot certify generalization. Fresh evaluation uses both choice orders, actual free generation and full next-token distribution KL. Final output records all per-arm behavioral results and correlations of pole displacement with fresh and historical preservation, including per-layer correlation. With seven related endpoints these are exploratory correlations only. No production promotion or confirmation access. Safe gain requires original historical preservation and behavioral gain, no original fresh correct decisions or answers lost and fresh preservation KL within bound; this is measured pilot safety only, not global preservation certification. Fresh gain is separately reported, not required for this pilot classification.

Reports: `../runtime/reports/gamer-v1/g1-g2-live-inverse-rewrite-0129/`: identity, reference-metrics (reference/target/scales and signed coordinate order), preflight, each arm fit/checkpoint/evaluation, fit-lock, result. Reference is restored after all arms. Report records per-coordinate signed residuals and per-layer pole drift, not just scalar loss.

## Build verification
CPU PyTorch fixture: tied-weight causal network (125 unique parameters); streamed VJP, exact forward/reverse JVP, adjoint, dense oracle, all-parameter rewrite, restoration, three-layer pole coordinates, preflight, all seven fit lifecycles, reference-coordinate lock and checkpoint reuse PASS. Fixture preflight adjoint relative error ~5.9e-8, finite-difference relative error ~9.85e-4, two CG iterations reduced the regularized linear objective to ~0.007 of initial. Live GPU and complete inherited 0124 integration unverified; no claim of measured Qwen speed or successful acquisition. CG budget may terminate before convergence, explicitly logged. The source is compiled and archive contains only repository-relative code/documentation.
