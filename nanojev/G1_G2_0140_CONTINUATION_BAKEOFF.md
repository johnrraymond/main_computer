# G1/G2 0140 — Continued aggregate reconstruction and guarded intervention bakeoff

0139 completed with `NO_QUALIFIED_POLAR_INTERVENTION`. All nine trials were rejected, only three distinct trial outcomes were obtained, and the parent was restored. The intervention was not admissible; the causal conjecture was not tested. 0140 does not require polar alignment to succeed before training resumes.

## Run

Extract the patch at the Main Computer repository root; paths start with `nanojev/`. No inherited source or report is changed. In the existing NanoJev environment:

```powershell
cd C:\Users\subsi\main_computer\nanojev
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -m pytest -q tests/test_nanojev_continuation_bakeoff_0140.py
& $py -u -m tools.nanojev_gamer_v1_continuation_bakeoff_0140 audit --device cuda
& $py -u -m tools.nanojev_gamer_v1_continuation_bakeoff_0140 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_continuation_bakeoff_0140 run --device cuda
```

Use the same `run` command to resume. Default output is `../runtime/reports/gamer-v1/g1-g2-continuation-bakeoff-0140`. Audit checks the actual inherited 0136–0139 source identities and receipts, the 0139 rejection, and checkpoint 100's state hash. The live setup verifies frozen original targets and the 0136 target-plan coordinates against sealed evidence. This patch assumes the installed inherited source matches the supplied repository export. It cannot validate your local reports or CUDA model until run there.

## Control and branch policy

The unchanged 0137 aggregate objective, full-dimensional inverse, radius 0.0005, four Krylov iterations, first-feasible nonlinear line search, fitting guards and stale-state behavior are preserved. The control runs first from checkpoint 100 through 200 in ten-step windows (maximum 500 derivative pairs). If the inherited solver stalls or converges, record its actual stopping step. Do not force 100 more steps. Each committed window uses the existing 0139 diagnostic observer and 0137 immutable checkpoint receipt mechanism. All weights, functional coordinates, signed margins and both polar banks are observed. The diagnostic bank cannot affect optimization or candidate nomination.

After the control run, screen interventions from each control checkpoint with a complete following control window: 100, 110, ..., 190. Starting from sealed states makes the tests matched, and means failed candidates cannot interrupt control training. One best admissible candidate per window runs the identical ordinary solver for ten steps; an extension of ten more steps is permitted only if the first window shows phase-invariant Wobble suppression by the inherited 0139 criterion, positive aggregate contraction, no worse endpoint residual and no lower fitting accuracy than the matched control, and a second control window exists. All branches remain separate. A rejected candidate cannot affect the control. Unexpected execution errors are not scientific rejection; rerun from the locked receipts after resolving the error. If no candidates qualify, all control evidence is retained and the experiment still completes.

## Screening mathematics

Use the 0139 signed fixed-axis operator on the fitting preservation bank, scaled by the current axis error and aggregate residual. One shared, whitened reduced basis is constructed from at most four streamed Jacobian/adjoint products (polar residual, functional leakage, largest layer residual, then Krylov direction). All eligible weights participate; effective rank is limited. Do not construct a full Jacobian. Solve the following reduced alternatives:

- `null_space`: optimize polar residual using the numerical null space of the reduced functional Jacobian. No reduced null space is an informative rejection, not proof that the full network has no null space.
- `constrained`: reduce polar residual subject to a normalized functional displacement bound of 0.008 and weight-radius bound of 0.0005.
- `hierarchical`: restrict the reduced search to low functional-leakage singular directions, then solve the constrained polar problem. This is a low-leakage subspace implementation, not proof of global lexicographic optimality.
- `paired`: first attempt a half-radius constrained correction and admit it only if the ordinary geometry and fitting checks pass; relinearize and attempt a second half-radius constrained correction. The final state must improve the first correction and meet the original-parent cumulative guards. This is a relinearized paired intervention; actual cancellation of the training Wobble must be measured in continuation, not presumed.
- `layer_selective`: optimize the three layers with the greatest fitting-axis residual energy; require a real global fitting-axis improvement, not merely an improvement on the selected layers.

The historical 0139 trials are the failed reference; no repeat of their three nonbinding radii. Candidate reduced solves share the basis, but each viable proposal has an independent streamed adjoint/JVP verification. The paired candidate alone may construct a second basis. Up to 14 JVP and 14 VJP calls per checkpoint screen. Proposed linear axis gain must meet the inherited 0.1% minimum; actual trials are evaluated in descending scale 1, 0.5, 0.25 from the same parent (or the locked first half for the paired second half). A trial must satisfy the original 0139 nonlinear functional displacement, residual, anchor, KL, fitting-identity and full-displacement bounds. The displacement radius applies to the whole intervention. No held-out outcomes are used. Rank candidates by realized axis gain, then lower functional displacement and lower actual weight displacement. Save only the highest ranked qualifying candidate; rejected and superseded trial statistics remain in the screen report. The fixed-axis diagnostic bank is independently measured after nomination.

## Evidence and cost

Each screen has `screen.json` and a sealed receipt. Each control/branch window has `fit.json`, a full checkpoint and diagnostic observations/coordinates. Branch effect includes phase-invariant normalized and absolute Wobble amplitudes, fit contraction, residuals and time. A branch that stalls does not qualify as suppression. Additional cost comparators use the first ordinary control attempt meeting or exceeding the actual screening-plus-branch derivative cost, if that attempt exists before step 200. These are fitting-trajectory comparators, not new independently scored checkpoints. Count the entire bakeoff screening cost, not just the winning solve.

Endpoint identities are locked before a new 32-case deck and historical safety are evaluated. Compare parent, final control, branch endpoints and corresponding control endpoints; compare each matched independent score both to original and directly to matched control. Historical G1 and fitting/development/fresh safety are measured after lock. The previously exposed 0137/0139 and formal 0125 confirmation cohorts are not used for candidate selection; 0125 confirmation remains unused. None of the results certify the model or modify production.

Storage: retained full checkpoints may reach 39 (10 control, 10 nominated, 10 first branch, 9 extensions), approximately 93 GB at 2.38 GB per full checkpoint, plus diagnostic evidence and about 7.15 GB temporary tracing scratch. Each new block checks for four checkpoint sizes plus 2 GB free; each new screen checks for five checkpoint sizes plus 2 GB free. If storage runs low, execution stops explicitly; previously locked checkpoints can be reused after freeing space outside the evidence directory. Actual disk needs depend on the number of admitted branches and checkpoint sizes. No wall-time limit. Heartbeats prove process liveness only. A rerun validates receipts and reuses completed blocks; unfinished screens/blocks repeat from their parent. All final assets, including checkpoints, are hashed. Completed result reuse rechecks asset hashes.

Local verification: five CPU tests cover reduced feasibility and null-space refusal, a real toy-model streamed derivative screen and exact rollback/reload, phase-aware extension refusal, cost comparison and tamper detection. The inherited 0139 CPU self-test and new CPU self-test passed. Live Qwen CUDA, actual 0137–0139 on-disk evidence, and the full continuation have not been executed in the preparation environment.
