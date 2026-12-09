# G1/G2 0143 — Coupled continuation, 200–300

## Purpose

Continue the sealed 0140 common-functional reconstruction from step 200 (reported residual approximately 0.06732463355) through step 300. Test whether a first inverse transformation can be chosen for the quality of the recomputed second inverse, rather than forcing the magnitude ratio observed in 0141. The 0141 equal-path experiment established local scheduling sensitivity, not a universal optimal Wobble amplitude. 0143 deliberately permits differing movement paths and measures those paths rather than claiming they are matched.

## Admission and execution

The source archive contains only the new tool, tests, and this document. It expects the installed 0135–0141 research tools and the existing runtime evidence. It verifies 0140's identity and its ten sealed control block receipts/checkpoints, through 200, against the inherited 0137/0139 chain. A completed 0140 `result.json` is **not** required: its experimental screen failed after the control was sealed. Checkpoint 200 is loaded and its fit residual, capability counts, and KL are verified. No inherited code or checkpoint is modified. Do not run this concurrently with other large CUDA jobs. Audit is read-only; live admission requires CUDA and free VRAM.

From `main_computer/nanojev`, using the NanoJev interpreter:

```powershell
& $py -m pytest -q tests/test_nanojev_coupled_continuation_0143.py
& $py -u -m tools.nanojev_gamer_v1_coupled_continuation_0143 audit --device cuda
& $py -u -m tools.nanojev_gamer_v1_coupled_continuation_0143 run --device cuda
```

The same run command resumes sealed blocks and windows; an interrupted unsealed block/window is recomputed. Keep inherited and new receipts and checkpoints. Do not delete or manually edit them. `--no-extension` is an optional reduced-cost design, fixed before the first run and sealed into its identity (use a distinct `--output` under the reports root to change the design). Default is to extend local winners. The run is a research experiment, not production promotion.

## Control first

Use the unchanged 0137 row, seed, fit gates, first-feasible alpha policy and 0.0005 radius. The 0139 diagnostic wrapper records per-step weight and functional displacement and saves sealed 10-step blocks. Carry stale-state count across block boundaries. Complete the control before screening any speculative branch; if the inherited solver reaches its stall/tolerance/budget stop, report the actual endpoint instead of asserting completion. Maximum 500 derivative pairs. A sealed `control-complete.json` survives subsequent screening failures. Phase-independent descriptive Wobble is reported alongside inherited parity metrics; no parity is imposed.

## Paired bakeoff

From each control checkpoint 200, 210, …, 290 with a completed next control block, compare against the first two attempted control moves in that block. Rejected control work still counts. Each candidate starts at the same sealed checkpoint and computes two fresh inverse directions with the inherited Krylov budget (maximum five JVP/VJP pairs per move). First moves:

| Candidate | First trust radius | First alpha |
|---|---:|---:|
| paired_line_search | 0.0005 | 1 |
| paired_preparation | 0.0005 | 0.5 |
| paired_expanded | 0.001 | 1 |

A larger radius recomputes the constrained inverse; it is not forced weight motion. All first moves must preserve the fit gates and all currently retained case IDs; temporary common-residual deterioration is permitted within a branch. The second inverse is recomputed at the actual first endpoint, using the ordinary radius 0.0005. Scan alpha values 1, 0.75, 1.25, 0.5, 1.5, 0.25, capped at the actual radius, deduplicating equal candidates. Forward-only residual measurements rank the alternatives; the lowest-residual improving candidate that passes all guards is used. If the second move fails, restore the entire pair. No forced parity, equal-path scaling, polar intervention, or independent-data selection.

A nominee must use exactly ten JVPs and ten VJPs, improve over the actual two-attempt control endpoint, retain all control-correct IDs (including other gains), and have KL no higher than 1.01 times the control endpoint. Per-arm results include residual gain, measured path and net movement, gain per derivative pair, gain per wall second, gain per measured weight path, functional increment cosine, and targeted residual. First/second moves and line-search alternatives are recorded. The best qualifying endpoint by fit residual (then KL, then path length) is saved separately. Non-winners are not retained as weight checkpoints. Selection is local, not a claim of global optimum.

Default: extend the winner for eight ordinary continuation attempts in a separate branch, comparing its endpoint to the ten-step control and to the cost-matched control horizon. Preserve both the two-move winner and extended endpoint. Control is never replaced. With three candidates, maximum screening cost is 300 derivative pairs; maximum extension cost is 400. Default maximum total new derivative pairs: 1,200, including the 500 control pairs. The per-arm comparison matches the derivative budget, not movement or wall time. Conservative cost comparisons include all tested candidates, the two-attempt natural comparator, and extension cost where applicable. A cost horizon that extends beyond available control is marked `CONTROL_HORIZON_EXHAUSTED`, not extrapolated or counted as a win. Wall time includes measured work; control includes inherited observation overhead, so the reported time comparisons are descriptive rather than hardware-normalized. Forward line search costs are not counted as derivative pairs but are included in elapsed time.

## Independent evaluation

After the entire fit campaign is sealed, evaluate a new fixed 24-case deck (12 math, 12 preservation) on the frozen reference and all retained endpoints. Check exact prompt collision against prior fit, dev, preservation, diagnostic and experimental decks. Report mean full next-token KL relative to the reference on two answer orderings, RMS margin discrepancy from the reference, and discrete choice/free correctness. Compare completed extended endpoints with corresponding control checkpoints. The two-move winner is scored independently but the ordinary two-move control intermediate is not retained as a checkpoint. No independent outcome feeds candidate selection or continuation. These are finite-deck continuous functional discrepancies, not proof of complete functional equivalence or an unbiased estimate of arbitrary-input generalization. Confirmation data is not accessed.

## Outputs and capacity

All output lives under `runtime/reports/gamer-v1/g1-g2-coupled-continuation-0143/` by default. `identity.json` seals design/source, `control/step-*` contains block receipts, `control-complete.json` seals the control, `bakeoffs/from-*/` contains screened trials and local winner receipt, `branch-*/` contains extended endpoints, `fit-lock.json` seals every nominated endpoint before independent scoring, and `result.json` contains the full comparison with asset hashes. Each independent readout is also stored as JSON automatically. No manual export is needed.

Worst case: 30 new full checkpoints (10 control, 10 winners, 10 extensions), or 20 with `--no-extension`. Multiply the audit's `checkpoint_bytes` by that count; allow additional scratch, temporary checkpoint and report space (at least 4 checkpoint sizes plus 2 GB for a live block). Disk capacity is checked before new blocks/windows; lack of space fails closed without rewriting sealed receipts. The exact live GPU and the inherited runtime artifacts are not present in the patch test environment. CPU tests exercise actual inverse differentiation on a nonlinear toy model, rollback, comparison logic, receipt checks, and orchestration, not live Qwen convergence.
