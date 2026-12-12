# NJHE05E11C1 — Global refresh scheduling

E11C's local arithmetic rewrites failed to beat the qualified 13-bootstrap Coarse3 kernel. Its ledger demonstrated that fewer operations can induce more independent refreshes. E11A and E11B remain deferred to the wider encrypted KV-cache architecture. No production changes.

## Public metadata planner

The model uses the observed scale-56 contract: ciphertext multiplication consumes three levels after admitting both operands at level 6; public multiplication and lifted reduction consume one level after admitting at level 4; shifts preserve level, sums align at the lower level; an actual refresh restores level 17. The per-stage refresh cache shares refreshes for the same symbolic value, not merely for equal level or equal numerical value. Stage boundaries reset that cache. The model is an abstraction of the observed backend, not a proof of arbitrary CKKS schedules.

The planner searches the eight exp/normalization stages jointly using dynamic programming over the carried probability ciphertext's output level. It varies explicit refresh placement at public-domain-bounded input, squared probability, normalized-coordinate and memoized power sites, plus the already tested affine fusion. The remaining ten score/packing/context stages keep their existing circuit, requiring zero bootstraps. Carry final probability at level >=10. The actual Coarse3 polynomials, original score packing, key/prime parameters, divisor 8 and 2048/2048 register profile remain unchanged. No raw-basis rewrites, no secret-dependent scheduling, no intermediate decryption. Search is finite and restricted to enumerated sites, not an unrestricted mathematical optimum.

The supplied E11C report was checked locally: all four controls and six executed fused/early-refresh alternatives reproduce their per-stage level and bootstrap trajectories. Accuracy failures in the latter are used only as metadata evidence. The planner evaluated 4,008 transitions and produced two distinct 10-bootstrap schedules. First candidate refreshes the packed exponential input once before it fans out, then refreshes the initial normalization input early so that the existing square schedule can resume. Second candidate changes downstream placement. Neither is live-qualified. A prediction is not a measurement.

## Run

From `nanojev`, after applying the patch:

```powershell
docker\njhe05e11c1\run.ps1
```

For metadata search alone:

```powershell
docker\njhe05e11c1\run.ps1 -PlanOnly
```

`-LedgerReport` optionally selects the exact E11C `report.json` (otherwise latest E11C resume report). `-PriorReport` retains the existing E4 evidence selector. Only schedules predicted below 13 bootstraps are submitted to the GPU. `-AllCandidates` screens all distinct admitted schedules instead of stopping after the first qualifying screening pair. Uses existing read-only image/volume, disposable isolated network-disabled containers, disk/time/memory guards, atomic telemetry, and preserved logs.

## Acceptance

`PASS_SYMBOLIC_SCHEDULE` means model calibration and search only. On live execution, each planned stage's output level and actual refresh count must match the prediction **before that stage is compiled**; divergence stops the trial with its frontier. Final report must reproduce the full trajectory and contain the reconciled operation ledger, successful all-slot probability/context/carried-V checks, relative L2 <=1%, cosine >=0.999, unchanged public approximations, and zero intermediate decryptions. Both fixtures must pass, then independently confirm using new keys and ciphertexts. Each worker computation must be <=90% of its matching E11C control median, admitted from exact historical per-trial JSON with source, plan, image, native GPU, fixture identity checks. This is a historical speed comparison, not a randomized contemporaneous benchmark; no warm or resident performance claim. No change to cryptographic parameters. Security remains unaudited.

`PASS_GLOBAL_REFRESH_SCHEDULE` admits only isolated attention. A successful schedule remains to be integrated into warm/resident and batch-two paths and subsequently the continuous block/backbone. `FRONTIER_GLOBAL_REFRESH` or `FRONTIER_BOOTSTRAP_CONFIRMATION` retains failed evidence without promotion. Reports under `runtime/reports/nanojev-he/NJHE05E11C1/resume-*/report.json`.
