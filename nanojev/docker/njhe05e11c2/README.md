# NJHE05E11C2 — Joint arithmetic and global refresh scheduling

The supplied E11C1 status is `PASS_GLOBAL_REFRESH_SCHEDULE`. The selected qualified 10-bootstrap circuit is the comparison authority; require the actual report and its four exact trial JSON records before GPU comparison. Do not compare against the obsolete 13-bootstrap control for incremental speed acceptance. E11A and E11B remain deferred to the wider encrypted KV-cache architecture.

## Search

Reuse the E11C1 metadata transfer model and calibrate against the four original E11C controls and six fused/early-refresh trajectories. Search over the complete eight-stage exponential/normalization chain, with unchanged score packing and context consumers. Enumerate normalized and fused denominator coordinates, Estrin, memoized balanced powers, even/odd polynomial decomposition, and up to three explicit refresh sites per stage. Candidate arithmetic and metadata simulation share one implementation. The search minimizes bootstraps first, then counted ciphertext multiplications and public scales, then explicit refresh choices. Keep up to three distinct arithmetic/level trajectories per boundary level. The exact minimum is only for this finite search with its modeled level transfer and permitted sites; it is not an unrestricted CKKS minimum. Raw power-basis rewrites are excluded because of prior numerical failures and potential large-domain refreshes.

The original Coarse3 policy has a predicted minimum of 10 bootstraps in the expanded search (24,663 valid stage transitions). A second policy changes **only the final reciprocal from degree nine to degree seven** on the same [.225,1.103] interval (22,683 valid stage transitions). Its analytic relative reciprocal residual bound is 0.000829055958758248, compared with 0.00011829663721019404 for the original degree nine. All intermediate domain invariants are checked. Six squaring rounds, score bound, cryptographic parameters, 32768 slots, four tokens, fresh keys, terminal-only decryption and numerical thresholds are unchanged. The new approximation is not identical to Coarse3. It is a separately tested approximation candidate, not a new qualified production policy.

Three retained schedules predict nine bootstraps (one in each of exp_mask, initial and square0..4, two in square5). They differ in their normalization arithmetic and level trajectory. Plaintext full-slot tests compare against the new approximation and the exact native reference. Five hundred seeded synthetic full-score-domain stress cases have observed maximum absolute probability error 0.000829055088; this is not live ciphertext accuracy or a proof for every possible input. On the real Qwen fixtures the same original public approximation gate (<=0.001) is required before encrypted execution, and the existing terminal all-slot and native context checks are unchanged.

## Run

From `nanojev`:

```powershell
docker\njhe05e11c2\run.ps1
```

`-PlanOnly` performs source, E11C ledger calibration, C1 baseline metadata admission and symbolic search; no GPU execution. `-BaselineReport` selects the exact passing E11C1 report; otherwise the latest E11C1 resume report is required to be qualified. `-LedgerReport` selects the E11C ledger report and `-PriorReport` selects E4 prior evidence. `-AllCandidates` screens all admitted schedules rather than stopping at the first passing pair.

## Acceptance and limits

Only schedules with predicted bootstrap count below ten enter the GPU runner. The real DSL output levels and refresh count must match the predicted trajectory before compiling each planned stage; otherwise stop at the divergent stage. All 18 stages, the reconciled ledger, exact source and fixture identities, register profiles 2048/2048, no intermediate decryptions, final probability level >=10, original 1% context/slot relative L2 and 0.999 cosine thresholds, and existing public approximation threshold remain mandatory. Screen both fixtures and independently confirm the winner on both with fresh contexts. Each of those four trials must have fewer than ten actual bootstraps and worker computation <=90% of the corresponding admitted E11C1 fixture median. Historical baseline is source/plan/image/GPU/fixture matched, not contemporaneous. No warm or resident speed claim.

`PASS_JOINT_BOOTSTRAP_REDUCTION` is an isolated-attention qualification. No numerical threshold relaxation, production changes, key/prime changes, full-block execution, full-backbone percentages, or security audit. `FRONTIER_JOINT_REFRESH` or `FRONTIER_BOOTSTRAP_CONFIRMATION` retains evidence without promotion. A lack of symbolic gain stops before GPU execution. Reports: `runtime/reports/nanojev-he/NJHE05E11C2/resume-*/report.json`.

After a pass, compare the new schedule against fresh controls if necessary to resolve timing variance, then requalify the resident and batch-two variants before continuous-block integration. A five-bootstrap target remains open; nine is the predicted frontier of this search.
