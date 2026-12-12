# NJHE05E10 — independent batch throughput and bootstrap profile

E9 demonstrated valid stage fusion but did not meet the performance gate;
its batch test was skipped because there was no qualified fusion. E10 does
not rerun any fusion. It uses the qualified E8 canonical square circuit via
E9's source-pinned control and same-key two-request packing. E8 evidence is
re-admitted from its original session; no requirement for an E9 fusion pass.

## Default experiment

1. Measure actual native FP32 single and batch-two attention on the same
   post-head-normalization/RoPE Q/K/V fixtures and validate both batch orders.
2. In a fresh disposable 2048/2048 register context, execute one cold
   single request, two warm singles (0, 1), then two warm batches (0/1, 1/0).
   Four lanes per distinct input; 32768 slots, eight lanes, four tokens per
   request. Preserve canonical residency, cache integrity and fresh ciphertexts.
3. Repeat the same workload with main registers fixed at 2048 and bootstrap
   registers 1536 and 3072. These are experimental compiler profiles, not
   previously admitted configurations. Each profile uses an independent
   context/container and its own compiled artifacts. If batch qualification
   fails, the profile experiment instead uses a fresh matched single-request
   control, unless a disk/cleanup guard or explicit batch-only selection stops it.
4. Compare bootstrap-bearing stage compute time, load time, actual warm wall
   time and throughput. Capture host GPU temperature, clocks, utilization,
   power, memory and P-state by request/stage/phase when supported. Log raw
   samples and aggregate ranges. No clock, power or driver changes.

The mathematical circuit and 13 bootstrap calls are unchanged: this is an
experiment on *cost per bootstrap*, not a new polynomial or a bootstrap-count
reduction. The stage-cost/13 figure includes other arithmetic and transfers;
it is not isolated kernel timing. A faster profile must reduce bootstrap-
bearing worker time by at least 10% and not regress wall time for every
matched request/order. Cross-context timing noise can still affect results;
confirm a selected profile before broader admission. Compilation, allocation
or numerical failure leaves the qualified 2048/2048 baseline intact.

The batch-two correctness gate requires both orders, the unchanged full-slot
and per-request 1% relative L2 and .999 cosine checks, 13 bootstraps, 15 warm
loads, 3 actual resident reuses, same context and no intermediate decryptions.
Batch-two throughput passes only if both warm batch executions are faster
than the sum of the two warm singles. Maximum confirmed batch means numerical
admission at the tested size, not necessarily a throughput win. Two is the
layout's physical limit, not a global model batch maximum. Native batch
comparison uses actual measured native batch latency, not native serial sums.
No claim about multiple cryptographic principals or production security.

## Run

From NanoJev: `docker\njhe05e10\run.ps1`.
For only independent batch qualification: `docker\njhe05e10\run.ps1 -BatchOnly`.
Optional profiles: `docker\njhe05e10\run.ps1 -Profiles 1024,4096`.
The default two profiles are 1536 and 3072. The prior E2 profile bakeoff did
not test those exact profiles. Do not extrapolate any performance.

Reports: `runtime/reports/nanojev-he/NJHE05E10/resume-*/report.json`,
`native-batch.json`, `session_*/session.json`, `session_*/run.log`,
`session_*/gpu-samples.jsonl`. Top-level `PASS_BATCH_THROUGHPUT` denotes batch
throughput only; `bootstrap_profile_status` separately reports whether a
profile qualifies (`PASS_BOOTSTRAP_PROFILE_SPEED`). All live GPU results are
unverified until run. No full transformer block/backbone, no production
modifications, no Docker rebuild or changes to the qualified checkout.

Tests: `python -m pytest -q --confcutdir=tests tests/test_nanojev_he05e10_throughput.py`.

## Subsequent roadmap decision (2026-12-11)

E11A (four-request packing density) and E11B (stage-major resident batch
scheduling) are deferred to the wider encrypted KV-caching architecture.
The retained design and future acceptance requirements are documented in
[NJHE05E11A/B](../../pretty_docs/nanojev/NJHE05E11AB_DEFERRED_ENCRYPTED_KV_CACHE_ARCHITECTURE.md).
Proceed directly to E11C bootstrap-count reduction; do not block it on
packing or scheduling. The proposed mechanisms are not live-qualified.
