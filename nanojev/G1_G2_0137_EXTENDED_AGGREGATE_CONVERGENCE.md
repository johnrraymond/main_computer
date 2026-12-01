# G1–G2 0137 — Extended aggregate inverse convergence

Research only. Continue the locked 0136 L2 aggregate checkpoint at cumulative step 30, not the 0133 initial checkpoint. Do not promote, train an adapter, modify production, unlock G3 or open the older 0125 confirmation cohort.

## Run from nanojev/

```powershell
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -u -m tools.nanojev_gamer_v1_extended_aggregate_convergence_0137 audit --device cuda
& $py -u -m tools.nanojev_gamer_v1_extended_aggregate_convergence_0137 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_extended_aggregate_convergence_0137 run --device cuda
```

The default run extends the exact locked endpoint by up to 70 attempted iterations, to 100 cumulative. Use the same run command after interruption. Completed ten-step blocks are verified and reused; an unfinished block is recomputed from the previous locked checkpoint. No wall-clock cutoff. The unchanged 0136 guard/stall/tolerance policy still applies; a stall or objective tolerance may terminate early. The optional `--through` must be a multiple of ten above 30; a different target is a different immutable run identity and requires a different `--output` directory under the reports root with the 0137 prefix. Do not use a shorter run and then reuse its fresh evaluation as confirmation for a longer run.

## Input and outputs

Requires the complete original 0136 report directory `runtime/reports/gamer-v1/g1-g2-objective-factorial-0136-116dc70d78b1`, particularly `identity.json`, `result.json`, `fit-lock.json`, and `arms/0.01-precise/r000-s1362026/{receipt.json,fit.json,student.pt,evaluation.json}`. Retain inherited 0133 and earlier source and report assets. Audit validates the inherited identity chain, known report content digest and fit-lock file hash, source hashes, nominated row, final metrics, and checkpoint receipt/hash. Live setup also verifies the reconstructed original measurement targets and step-30 state and fitting results. Do not replace the retained student with freshly trained weights.

Default output `runtime/reports/gamer-v1/g1-g2-extended-aggregate-convergence-0137/`. Seven checkpoints at attempted steps 40, 50, 60, 70, 80, 90, 100, or a terminal early-stop checkpoint inside the current block directory. Each has fit history, state and file hashes, and a chained receipt. Checkpoint numbering is by attempted iteration, not number accepted. On interruption at most one unfinished block repeats. Raw FP32 weights occupy about 2.384 GB per checkpoint; reserve about 19.1 GB plus existing assets, temporary files and reports. Audit reports available disk space. The previous checkpoints are never modified.

`trajectory.json` records original 0136 trajectory and continued residual, fitting retention, KL, targeted diagnostic, elapsed optimizer seconds and derivative pairs. Block logs use cumulative step numbers, local block timers/pair counts, and `CHECKPOINT_LOCKED` includes cumulative pair counts and elapsed optimizer seconds since step 30. The timing excludes restart/checkpoint/setup overhead; `session_seconds` records current process elapsed time. The original 0136 time series remains separate. All trial histories (accepted and rejected) are retained. No automatic deletion of evidence.

`fit-lock.json` commits the endpoint before evaluation. `fresh-deck.json` commits 96 authored prompts (48 arithmetic, 48 preservation) at run start. No fresh inference until the fit lock. Post-lock evaluation compares original, raw 1% damaged, 0133 recovered, step-30 and final states. The same predetermined cohort is used for all five. Report both original-to-damage and step-30-to-final recovery denominators, strict both-order diagnostics, exact free generation, newly lost answers and KL. Zero damaged cases is uninformative, not a pass. The fresh deck is procedurally withheld from optimization, not encrypted or a new independently replicated result. No candidate selection using holdouts. Historical G1 safety remains visible and full certification remains false.

## Fixed numerical configuration

- Same pinned FP32 Qwen backbone and 596,049,920 eligible parameters; same fit measurements and scaling as 0136.
- Aggregate precise channels: choice, gold-token margin, preservation. Four Krylov products plus at most one verification pair per attempted step. At most 350 additional derivative pairs (500 cumulative).
- Radius 0.0005, same first-feasible line search and 0.1 KL ceiling, full participation, no linearized hard constraints or polar objective.
- Protect original-correct fitting identities retained by the previous accepted state. No change to the 0136 accuracy definition. Targeted diagnostic plan stays tied to the original 0133 parent and is not a correction objective.
- Time measured only; no deadline. Stop on the existing numerical tolerance, existing three-stale-iteration policy, or the cumulative iteration limit. Do not infer a mathematical optimum from a finite run or a repeated blocked direction.

## Local validation

The code was syntax-compiled and CPU self-tested against the unmodified 0136 solver on a differentiable fixture. A six-iteration direct run and two three-iteration blocks separated by a real disk checkpoint reload produced identical weight-state hashes, final fitting counts, residual and derivative counts. Checkpoint tampering was rejected, the fresh deck was unique and balanced, and the original fixture weights were restored. Live CUDA execution, local report-chain audit and actual Qwen convergence have not been run in the patch-building environment. Run the commands above on the existing workstation.
