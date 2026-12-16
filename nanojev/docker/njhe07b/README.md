# NJHE07B — deterministic modulus-chain reference

## Governing objective

Compute the exact minimum initial RNS level budget for a **fixed lowered arithmetic graph**, with no bootstraps. Build-time analysis is not runtime inference. No new model calls, Docker launches, encryption, GPU execution, model weights, training, bootstrap schedule searches, or production changes. Do not substitute a four-token graph for full SC26A.

For each ciphertext, `depth` is the number of consumed RNS limbs along its longest dependency path. A public multiplication consumes one, a ciphertext product consumes three under the existing nominal scale-56 adapter (two rescale limbs plus one scale correction), and the qualified lifted rotation/reduction consumes one where applicable. Additions align to the lesser remaining level. The longest path rather than the total operation count controls chain depth. Each operator imposes an input level constraint; stage output floor is three, and the existing packed attention handoff retains its level-ten contract. The minimum common initial level is the maximum of `consumed_depth + required_remaining_level` over every constraint. One fewer limb violates a recorded constraint. This is exact for the stated level-transfer model, not a universal minimum over alternative arithmetic circuits or a proof of numerical accuracy at extreme moduli.

## Run

From `main_computer/nanojev` after applying the repository-relative patch:

```powershell
docker\njhe07b\run.ps1 -Python $py
```

The runner finds the retained NJHE03 accepted four-token compiler plan and its receipt, NJHE06A passing head battery, and NJHE05E11C1 qualified attention schedule. It also uses the E11C2 numerical candidates if a report is present. Override selection with `-Plan`, `-HeadReport`, `-ScheduleReport`, and `-JointReport`. The input plan digest, source bindings, full historical schedule, stage transfer receipts, and zero-refresh operation metadata are checked. Line endings are normalized only for source identity; actual input report bytes are hashed. A source change is a blocker rather than an implicit transfer of qualification.

Outputs: `runtime/reports/nanojev-he/NJHE07B/run-*/report.json`, one `CHAIN` line per circuit. A successful static reference returns exit 0 and `static_reference_status=PASS_RETAINED_GRAPH_DEPTH`. The overall `FRONTIER_SC26A_LONG_PROMPT_CHAIN` is intentional: the full SC26A requester contract does not exist yet. A blocked analysis returns nonzero. There is no `PASS_FULL_SC26A` path, and no request parameter file is emitted from incomplete evidence.

## Actual retained evidence replay (packaging environment)

The source-bound four-token plan is `814fedb13032f92011e374a6f2f37e70ddd44ae02c88406014cb10b7e7c3612d`. E11C1 and E11C2 receipts and all 180 native SC26A readouts were supplied by the operator. The 3,890 recorded non-refresh operation checks agree with the level-transfer rules. Cached refreshes and their ancestors are excluded even when their incremental bootstrap count is zero.

| Fixed arithmetic scope | Initial level | Nominal modulus bits (28 bits/limb) |
|---|---:|---:|
| Original NJHE05 four-token 365-node backbone + public SC26A last-token shift + selected vocabulary projection | 16,018 | 448,504 |
| Corrected NJHE05E first block, 353 stages | 318 | 8,904 |
| E11C1 global_1 packed attention, unchanged arithmetic with refreshes removed | 131 | 3,668 |
| E11C2 global_joint_0 packed attention | 130 | 3,640 |
| E11C2 global_joint_1 packed attention | 131 | 3,668 |
| E11C2 global_joint_2 packed attention | 129 | 3,612 |
| SC26A selected vocabulary projection only | 4 | 112 |

Original full-backbone row is a historical reference, not a qualified corrected engine: the old raw rotation path failed numerical diagnostics. The corrected first-block row is the actual existing first-block lowering, but it never completed live full-block qualification. Packed attention rows are isolated post-Q/K normalization and RoPE, not complete blocks. Head row is a derived minimum under the adapter floor; live head proof used level 12, not level four. No extrapolation of 318 × 28 is used. No numerical execution with the newly derived initial levels is implied.

## Parameter feasibility

The pinned Cerium `benchmarks/bootstrap_32K/primes.py` (commit `6b487041f69bcd04fb2138b8be87635ddeb128d6`, Apache-2.0) is the prime bank used by NJHE05 `Backend`. It contains 64 primes, all 28-bit. This is an upper bound on data-prime capacity, not proof that all 64 may be data primes. The static runner also enumerates **all** primes q congruent to 1 modulo 2N for N=65536 and q below 2^28: 244, of which 124 are 28-bit. This is a deterministic candidate-count bound; changing prime bit widths would change the scale contract, and special/key-switch primes further constrain feasibility. A 318- or 16,018-limb chain cannot be represented even using every such prime. The 129–131-limb attention candidates exceed both the existing bank and the total number of exactly 28-bit NTT primes at this ring size.

The report calculates exact data modulus bit length for a prefix that fits the pinned table and nominal modulus bits for the unsupported configurations. It records nominal packed payload and uint32 RNS storage for a two-polynomial ciphertext at the existing ring. The 16,018-limb row would require 7.82 GiB for one two-polynomial uint32 RNS payload alone if such a chain existed at this ring. No working memory, evaluation keys, special primes, alignment or model weights are included. This is a representation estimate, not a realizable allocation or a claim of security. Do not generate a larger chain, ring or keys without a compatible parameter selection and security estimate; no security level is asserted. A larger ring at the same 28-bit prime width does not increase the available NTT prime count.

## Full SC26A frontier and handoff

NJHE06A readouts use 12 actual sequence lengths from 399 to 862 tokens. The existing four-token attention normalization polynomial has a denominator interval tied to at most four visible keys. The squared probability sum can reach 1/n for n keys; for 862 keys this is about 0.00116 rather than 0.25. Applying the existing policy unchanged would be an unqualified approximation. The complete fixed full-length corrected lowering is not present. Full-vocabulary mass is a research diagnostic, not an operational decision prerequisite. Therefore the report deliberately leaves `full_prompt_chain` and `requester_specification` null. First run [NJHE07B1](../njhe07b1/README.md) to establish the decision-only workload and terminal A/B contract; then freeze only its required long-prompt arithmetic, public polynomial domains/degrees and residual intervention, and perform the same deterministic level analysis. Do not select an empirical bootstrap schedule to conceal missing arithmetic. Once the mathematical reference is fixed, NJHE07C may compare supported shorter-chain/refresh schedules using initialization separated from resident inference; no bakeoff is part of NJHE07B. Existing numerical qualification and prior performance receipts are retained unchanged.
