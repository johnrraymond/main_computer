# G1/G2 0138 — Wobble Verification Laboratory

## Research definition

The Wobble is the observed approximately period-two alternation of actual weight displacement, residual reduction, and targeted functional measurements during aggregate inverse reconstruction. The Polar Misalignment Hypothesis proposes that a distortion of the network's global representational geometry is responsible for that alternation. This is a working causal hypothesis, not an established identity between oscillation and geometry.

0138 measures the Wobble without modifying the mathematics of 0137. It does not perform polar alignment, choose a correction, change the production backbone, or score an independent holdout. The subsequent causal experiment should apply alignment once, resume the identical aggregate solver, watch for recurrence, and repeat the intervention against matched unaligned and nonpolar-displacement controls. Suppression, recurrence, and repeated suppression must be accompanied by measured changes in polar alignment; merely improving the loss is insufficient.

## Run after 0137 seals its iteration-100 endpoint

From the `nanojev` directory:

```powershell
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -u -m tools.nanojev_gamer_v1_wobble_verification_0138 audit --device cuda
& $py -u -m tools.nanojev_gamer_v1_wobble_verification_0138 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_wobble_verification_0138 run --device cuda
```

The audit requires a completed iteration-100 0137 result, not simply a console STEP 100. It validates the inherited 0136/0137 identity, complete checkpoint receipt chain, checkpoint and report hashes, and accepted-block history. If 0137 has not completed, `WAIT_FOR_0137_FINAL_REPORT` is expected. A different endpoint or changed source blocks the experiment rather than silently constructing an incompatible replay.

Default: original reference, checkpoint 30 and all ten-step checkpoints 40–100 surveyed; replay 90→100 using the unchanged 0137 function, same fitting deck, same target, original target-plan source, original radius, full parameter participation, Krylov width, first-feasible search, and same nonlinear guards. No wall-clock cutoff. There are 50 derivative pairs in the ten-step replay, plus forward-only diagnostics. Use `--start 80` on audit/run to replay 80→90 instead, with its own output identity/directory. This is particularly useful because the prior console records already showed a strong Wobble in that interval. Replaying a historical block is diagnostic, not extending the optimization beyond 100. If interrupted, rerunning starts the diagnostic replay again from the immutable source checkpoint; partial diagnostic files are not a continuation checkpoint.

The source directories and checkpoint bytes are read-only. Temporary in-memory parameter modifications reconstruct the historical trajectory. The original Qwen state is restored and verified in a `finally` block. The replay does not save a new model checkpoint. Full-weight directional measurement uses disk-backed arrays: 4 bytes per original parameter state plus 8 bytes per previous displacement, approximately 7.15 GB scratch, plus coordinate reports and a 2 GB preflight reserve. Scratch is removed on normal exit (abrupt process termination may leave scratch directories). GPU timing is not directly comparable to 0137: replay clock includes forward diagnostics and disk observation overhead. Individual observation seconds are reported separately.

## Measures

1. Original history: extract the actually selected trial and committed point for each accepted correction. Report odd/even means of actual weight L2, aggregate reduction, targeted residual and preservation KL; lag-one correlation and phase agreement; whole late trajectory (51 onward) and the replay block separately. Gaps do not form adjacent pairs. A descriptive Wobble flag requires at least seven adjacent accepted pairs, at least four steps per parity, odd/even mean displacement ratio ≥1.5 and phase agreement ≥80%. These cutoffs and the late interval were specified after the original observed phenomenon; they are not an independent confirmatory test or a p-value.
2. Full-weight geometry: for each replayed correction, stream all 596,049,920 FP32 parameters into disk-backed prior-weight storage and compute the actual displacement in FP64, not the proposed update. Record per-tensor and global L2, number changed, successive correction cosine and two-correction cancellation `1 - ||d_t+d_(t-1)||/(||d_t||+||d_(t-1)||)`. A negative cosine indicates opposition, not necessarily overcorrection. Cancellation alone is not evidence of opposition because non-collinear directions also reduce the norm of a sum. Compare the measured L2 to the solver's actual-displacement receipt.
3. Functional geometry: record the signed aggregate residual vector using the unchanged objective normalization, the targeted hinge vector, and the unclipped signed target margins relative to their thresholds. Count significant target crossings (both sides magnitude >1e-7), movement toward and away from targets, and consecutive increment cosine. Hinge zeros alone cannot establish crossings. All vectors retained in NPZ files in the runtime reports directory.
4. Polar geometry: two fixed excitation banks — the inherited fitting preservation sequences (both orderings) and 16 separately authored diagnostic prompts, never used for optimization. At four deterministic token positions per sequence (start, one-third, two-thirds, final), retain every hidden coordinate in every emitted hidden-state layer. Compare with the immutable original backbone. Measure reference-normalized signed activation displacement, anchor angles, centroid angles, reference-scaled mean/RMS moment differences, and full excitation Gram drift. Four leading original centered-excitation axes per layer are defined by the original Gram eigenvectors (rank threshold; fewer if rank deficient). Hold their excitation coefficients fixed, compare the resulting current axes to original axes, and record axis angles and signed axis differences. Unlike Gram drift, coordinate-anchored axes detect an orthogonal rotation of hidden coordinates. Fixed axes avoid arbitrary eigenvector sign changes between checkpoints. These are observable proxies for global polar alignment, not a claim of a unique physical pole or a complete measurement of the model on every input.
5. Association: consecutive functional and polar increment cosine, per-bank and per-family displacement by odd/even phase, prior polar drift versus next weight magnitude correlation, and movement correlation. Separate banks prevent a purely fitting-bank observation from masquerading as broader geometry evidence. These are descriptive associations on a short, serially dependent trajectory. A negative cosine, phase locking, or association supports a follow-up intervention but cannot establish causality.

## Replay qualification

Compare every replayed accepted step with the immutable original recorded step: common and targeted residuals and KL within inherited replay tolerance, alpha and fitting accuracy exact, weight norm within 2% (absolute floor 1e-8), plus final fitting counts and guard. Report exact endpoint state SHA-256 equality separately. If endpoint hash differs but measured trajectory passes, observations describe a functionally matched replay, not direct per-step measurements of the original run. If trajectory diverges, report `REPLAY_DIVERGED_DIAGNOSTIC_ONLY`; do not interpret replay geometry as original trajectory evidence. Replay qualification is not a recovery certificate. Neither the 0137 fresh cohort nor 0125 confirmation is scored or optimized by this experiment.

## Reports

Default output: `runtime/reports/gamer-v1/g1-g2-wobble-verification-0138-090/`.

- `identity.json`: immutable source identity and diagnostic configuration.
- `reference.json`: original state and polar measurement layout.
- `survey-*.npz`, `replay-*.npz`: retained hidden anchors and signed output measurements.
- `observations-progress.json`, `observations.json`: layer measurements, actual displacement and directional relationships at each observation.
- `replay.json`: original/replay comparison, solver receipt, endpoint hash match and qualification.
- `result.json`: original and replay Wobble scores, geometric associations, source restoration and output hashes. No claim of polar causality, production promotion, or functional certification.

A CPU-only log reader is also available, without Qwen/checkpoints:

```powershell
& $py -u -m tools.nanojev_gamer_v1_wobble_verification_0138 logs --log C:\path\to\0137-console.txt
```

Repeat `--log` for additional excerpts from the same run. Conflicting duplicate steps are rejected. Reports are written to `runtime/reports/gamer-v1/g1-g2-wobble-verification-0138-logs/` by default.

## Evidence already available (before 0138 live run)

The console excerpts ending at steps 57 and 92 supply 28 accepted steps from the late phase: 51–57 and 72–92. Across those observed steps, 14 odd and 14 even, the mean actual weight L2 is 0.000130638588 versus 0.0000428010112, ratio 3.05223134. All 26 available adjacent pairs have the expected weight and targeted-residual phase. Lag-one weight magnitude correlation is -0.97469850. Odd mean aggregate contraction is 0.8108983%, even mean 0.9862895%. Odd mean targeted residual 8.11876109, even 8.12321294. This is an observed Wobble in scalar measurements, not a measured angle between weight vectors. The missing steps 58–71 were not interpolated. The overall residual continues decreasing; fitting accuracy remains 88.89% in the supplied data.

Local verification: Python compilation, import of actual inherited 0137 and corrected 0135 modules, CPU synthetic fixtures (flat control, period-two detection, actual displacement, exactly opposed updates, zero reference, rotation distinguished from Gram invariance, signed crossing and end-to-end observer artifacts), and the original console-log reader all passed. Full live CUDA Qwen replay has not been run in the patch-building environment. The iteration-100 result was not available there. No outcome of 0138 live is asserted.

## Overnight launcher update

Apply this replacement before starting 0138 (not while 0138 is active). It leaves the 0137 source and report directory untouched. From nanojev, in another PowerShell window:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\run_wobble_0138_overnight.ps1
```

The launcher polls the running 0137 Python module and prints the most recent evaluation file each minute. It waits for that process to exit and requires the final result file; missing result after exit is a failure, not a reason to start a concurrent GPU run. The 0138 audit then verifies the full source identity, report and receipt chain. Audit, CUDA synthetic selftest, and live run execute sequentially, stopping on any nonzero exit. There is no time cutoff. The launcher assumes 0137 was launched using the documented `python -m ... run` command and that Win32_Process command lines are readable.

0138 now emits named stages and a 60-second heartbeat during audit and live execution, including checkpoint verification, original evaluation, polar readouts, replay inverse solves, full-weight tracing and evidence finalization. The heartbeat means the process is responsive enough to emit it; it does not prove a GPU operation is advancing. No numerical solver or measurement changes. The source hash changes, so do not reuse a partially executed older 0138 output directory with the replacement. The default 90→100 replay remains unchanged. CPU fixture and compilation checked; Windows launcher and live CUDA replay require local execution.

## CUDA memory-pressure repair (0138A)

The live run on December 1 verified all seven 0137 checkpoints, passed its CUDA synthetic selftest, reproduced the entire checkpoint survey, and exactly reproduced the original step-91 residual (0.13339066648943165), targeted residual (8.119934535196563), KL (0.000400180336422059), actual weight displacement (0.00011805346415841218), and changed-coordinate count (269796643). The step-91 polar measurement completed. During step 92, forward AD failed with CUDA out-of-memory; the subsequent original-reference restoration also failed. This is a failed diagnostic execution, not evidence against the polar hypothesis. No successive live weight cosine was measured. The sealed 0137 source files were read-only; the failed process's temporary in-memory model was not successfully restored. The next audit revalidates all source receipts.

This replacement removes the full-file NumPy memory mappings (about 7.15 GB of scratch) in favor of unbuffered chunked disk reads/writes. Actual FP32 parameter states and FP64 differences, chunk boundaries, per-tensor and global accumulation, and every weight remain unchanged. The scratch disk allowance is unchanged; OS filesystem cache may still use memory but the full scratch arrays are no longer mapped into the process. Unreferenced allocations are collected and the CUDA allocator cache released after each observation. The new MEMORY event reports allocated/reserved/free/total CUDA bytes, not total host pressure or a guarantee of available shared memory. On failed replay the exception's completed frames are cleared before attempting restoration, and a restoration failure is reported without replacing the original exception. The successful path still verifies restoration and the original replay criteria. No change to 0137, its solver, radius, dtype, derivative count or source checkpoints. The root cause of the memory failure remains a hypothesis (shared memory pressure and/or transient allocator pressure); live success is not guaranteed by CPU tests.

Apply only once 0138 has exited. Preserve the incomplete directory before restarting because the source hash changes. From nanojev:

```powershell
$root = '..\runtime\reports\gamer-v1'
$name = 'g1-g2-wobble-verification-0138-090'
$old = Join-Path $root $name
if (Test-Path -LiteralPath $old) {
    if (Test-Path -LiteralPath (Join-Path $old 'result.json')) { throw 'Completed 0138 result exists; do not archive blindly.' }
    Rename-Item -LiteralPath $old -NewName "$name-oom-$(Get-Date -Format yyyyMMdd-HHmmss)"
}
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\run_wobble_0138_overnight.ps1
```

Replay starts anew from sealed step 90. Do not start 0139 concurrently; it requires a completed qualified 0138 report. 0139 imports the repaired WeightTrace and Observer automatically. CPU fixtures additionally verify multi-tensor, multi-chunk trace equivalence to direct FP64 differences and cosines, exact file sizes and zero updates. Live CUDA repair and Windows launcher are not tested in the packaging environment.
