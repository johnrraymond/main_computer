# NJHE05E9 — stage fusion and shared bootstrap work

E8 passed canonical GPU reuse, with 15 resident-path loads, 13 bootstrap
calls and 130.84 s median warm wall time. Loading, not compilation, remains
a major cost. E9 preserves the accepted Coarse3 policy and E8's strict
canonical identity and same-key cache guards. No production modifications,
new Docker image, CUDA changes, key export or cross-context caching.

## Candidates

| Variant | Physical stages | Distinct main programs / warm loads | Fusion |
|---|---:|---:|---|
| control | 18 | 15 | E8 resident baseline |
| edges | 10 | 7 | Four score calculations + packing; four context calculations + sum |
| tail | 9 | 6 | Edges plus square4 and square5 |
| norm | 17 | 14 | Only square4 and square5 (independent fallback) |
| deep | 8 | 5 | Tail plus exp_mask and initial |

Each fused region is compiled as a single main program. Where it contains
multiple bootstrap calls, Cerium's existing callable bootstrap function is
used within that program rather than loading a distinct main/boot program
at each former stage boundary. This is not a new independent bootstrap
loader; sharing GPU allocations across dissimilar compiled main programs
is deliberately not attempted. The E8 four-square canonical group remains
intact, with exact level-6 input/output and one bootstrap per square.
A changed modulus-level contract blocks a candidate. Larger circuits may
fail compile, run out of memory, or change bootstrap scheduling. Do not
infer speed from physical stage counts. All fused circuits must pass actual
GPU execution and the unchanged terminal relative L2 <= 1%, cosine >= .999,
probability, context and V slot differentials. No intermediate decryption.
At most 13 bootstraps; control must exercise exactly 13.

## Execution

From the NanoJev directory run `docker\njhe05e9\run.ps1`. It verifies the
exact E8 session report, re-evaluates that report's acceptance, pins E8
source files, and uses the existing model fixture preparation and qualified
Cerium image. A fresh resident control session runs first; each candidate
runs in its own disposable container and key context. Each session has one
cold request and four warm requests (two per fixture). Timing is compared
between fresh control and candidate sessions, not to a historical cold run.
The two repeats on each fixture must each improve wall time by >=10% over
the matched control median, and median load time must also improve >=10%.
Both actual load count and numerical gates must pass. Timing comparisons
across independent sessions may still reflect thermal/system variability.

Auto mode first tries `tail`, then `norm`, then `edges` if prior candidates
fail qualification; it stops at the first accepted candidate. `-Variant deep`
selects the aggressive experiment (explicit because it can alter canonical
square ingress levels). `-Variant edges`, `-Variant tail` and `-Variant norm`
select individual experiments. Under 60 s is a separate target flag, not an
admission claim. The existing disk reserve, 18g container limit, one GPU and
per-stage/session time budgets remain; no concurrent GPU programs beyond
the existing E8 single-program residency. Each candidate is disposable.

## Separate two-request packing experiment

After a fusion winner, the runner opens a separate session using that
variant. It warms the artifact cache on a single request, measures two
single warm requests, and executes two batch-2 requests (fixture order 0/1
and 1/0). The two inputs share one key context; the first four lanes hold
one request and the second four hold another instead of duplicating it.
Independent lane groups share the same fixed public operations. It compares
all 32768 slots and each request independently against its native reference.
The two batched evaluations must both pass numerical, cache, residency and
fresh-ciphertext gates. Batch throughput is compared against executing both
requests separately in the same session. Native batch comparison uses the
sum of matching native single-request times, not a measured native batch.
Batch status is independent of the single-request fusion status. Two is the
physical lane limit for this layout, not a proven global model batch limit.
No multi-key or multi-user security claim. `-SkipBatch` skips this session;
`-BatchControl` runs the batch experiment on the accepted E8 control if no
fusion candidate qualifies. A failed batch cannot silently qualify batch 2.

Reports: `runtime/reports/nanojev-he/NJHE05E9/resume-*/report.json`,
`session_*/session.json`, `session_*/run.log`, native fixture/timing evidence.
Main target `PASS_STAGE_FUSION`; separate `PASS_TWO_REQUEST_PACKING`.
Unverified on real CUDA until this runner is executed. No full transformer
block/backbone execution or cryptographic security audit.

Local tests: `python -m pytest -q --confcutdir=tests tests/test_nanojev_he05e9_fusion.py`.
