# NJAD01B2 — High-Fidelity Compression Frontier

## Research status — 2026-12-16

**FAILED_OBJECTIVE — SUSPENDED.** See the [NJAD01 research closeout](NJAD01_RESEARCH_CLOSEOUT.md) for the final disposition and evidence. The 19-candidate sweep found no non-control candidate passing the restricted fidelity gate. Native control: 512/512; identity-only: 498/512 (97.265625%); best factorized affine: 499/512 (97.4609375%). The equivalent native restricted donor was 707,321,856 bytes. The near-identity score exposes the weakness of this proxy as a measure of useful expert computation. Historical instructions below are preserved for reproducibility, not an active research plan.

## Objective

Minimize installed model size and inference cost subject to retaining at least
99% of the donor's measured engineering intelligence. The desired **complete
model** budgets are 7, 6.5, 6, 5.5, 5, 4.5 and 4 decimal GB. These are research
objectives, not achieved sizes or measured quality thresholds for a complete model.

NJAD01B demonstrated 124/128 top-1 matches at full hidden width in a two-layer
fixed-expert residual subgraph, and a sharp collapse when reducing width. Its
4.09 GB FP32 payload was mostly dequantized vocabulary tables. The corresponding
native restricted donor weights were much smaller. This experiment keeps the
hidden width intact and separates table encoding, affine approximation, operator
precision, factor rank and calibration correction. It tests the residual branch
rather than quantizing the identity connection.

## Run

From the Main Computer repository root, after applying NJAD01A and NJAD01B:

```powershell
python -u nanojev/docker/njad01a/host.py
```

Default: 4,096 calibration IDs, 512 disjoint holdout IDs, first two supported
layers, expert 0, original hidden width, 99% observed restricted top-1 gate.
The sweep streams the entire vocabulary; 512 holdout tokens and 19 candidates
make this heavier than the previous smoke test. For a shorter diagnostic only:

```powershell
python -u nanojev/docker/njad01a/host.py --holdout 128
```

The previous rank sweep is available with `--legacy-frontier`, the original
pilot with `--pilot`. `--layers`, `--expert`, `--seed`, `--factor-ranks`,
`--target-gb`, `--fidelity-threshold`, `--holdout` and `--calibration` allow
controlled variations. No extra model download or production changes.

## Mathematics and candidates

Compute the original two-expert nonlinear residual chain in its original hidden
coordinates. Derive the analytic tangent at a calibration-only reference and
fuse the affine operators. Express the result as `x + x @ D + b` with `D=A-I`,
so the identity is exact. Test:

- Exact nonlinear native reference and identity-only controls.
- Dense affine residual coefficients at FP32, FP16, INT8, INT6, INT4, with native
  GGUF embeddings and output head retained. Bias remains FP32.
- Calibration-only full-width affine correction at FP32.
- Balanced SVD factors of `D` at ranks 64, 256, 512, in FP16 and INT8.
- FP32, FP16, INT8, INT6, INT4 vocabulary table representations with a fixed
  FP32 affine residual. Tied tables counted once where applicable.

Integer encoding is a simulated symmetric round-trip with 64-coefficient groups,
one FP32 scale per group and signed quantization codes. Storage includes packed
codes, row-end padding and scales; it is not a serialized file measurement. No
new multi-GB artifacts are created. The native table case uses the actual donor
quantization and byte counts. Candidate precision round-trips are evaluated in
FP32; this is not a native inference speed benchmark.

## Reports

`runtime/reports/nanojev-ad/NJAD01B2/run-*/` contains `report.json`,
`frontier.csv`, `target_budgets.csv`, `frontier_agreement.svg`, `frontier_error.svg`.
Reports track the completed vocabulary rows during execution. The CSV records
observed top-1 agreement and match counts, a descriptive 95% Wilson lower bound,
relative logit RMSE, hidden RMSE, identity baseline comparison, encoded candidate
payload, and equivalent restricted-scope compression. The 99% gate is observed
agreement, not a statistical claim about general intelligence. It is possible
for all non-control candidates to fail. `PASS_RESTRICTED_HIGH_FIDELITY_MEASURED`
means the experiment ran, not that the gate was met.

`target_budgets.csv` records the best measured restricted candidate passing the
observed threshold and improving hidden RMSE over identity, if any. It reports
the remaining budget and necessary compression of the untested primary bytes.
The inventory groups original tensor bytes by component. This is accounting
only, not an executable substitution or a complete-model size projection. The
full-model quality and speed fields remain null; no candidate is certified as
meeting a full-model budget.

## Next evidence

The current experiment excludes attention, recurrent state, expert routing and
other experts, normalization, hyperconnections and per-layer embeddings. It
uses isolated vocabulary tokens, not contextual activations. Expand the weight
coverage and build contextual autoregressive execution before claiming complete
model compression. Full-model admission needs actual installed bytes, measured
latency and memory, and a disjoint engineering qualification battery against the
installed donor. Use independent confirmation inputs for any selected candidate.
