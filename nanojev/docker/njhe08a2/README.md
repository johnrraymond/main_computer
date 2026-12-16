# NJHE08A2 — stage-separated RtF recovery on the exact SC26A smoke input

Only HERA128f and Rubato128S are rerun. NJHE08A1's AES recovery/latency evidence is retained, never rerun. Bind the original completed NJHE08A1 report, NJHE08A wire and smoke receipts, exact canonical token payload and each failed candidate's recorded upstream commit. No different input, no synthetic benchmark, no model execution or gameplay changes. The default PowerShell prior-report path is the operator's supplied NJHE08A1 run. Override with `-PriorReport` if needed; use `-Technique hera` or `rubato` to run individually. Missing commits or drift are explicit blockers, not permission to silently use upstream HEAD.

## Recovery change

The former adapter builds both FV and CKKS conversion infrastructure before it begins requester encoding or worker arithmetic. Keep the same published full-slot upstream profiles, but generate FV rotation keys only, perform FV keystream/subtraction, release the FV evaluator, matrices, encrypted key and buffers, collect garbage and release unused pages, then allocate CKKS rotation keys and half-bootstrapper for the same secret key and level-zero ciphertext. This retains the same conversion arithmetic and payload layout; it trades potentially more setup work for lower peak resident memory. No measured improvement until live. The secret and clear payload are still in the same lab process, not a deployed trust boundary. Keys are not cached across trials. The reported worker arithmetic time excludes deferred provisioning; separately report inclusive conversion wall time. Neither is a measured resident multi-request service.

The upstream parameter tables use N=65536 for both original profiles. Report Q limb count, special-prime count, residual limb count, exact payload slot occupancy and next-power-of-two slot requirement. Minimum payload capacity is not a proof of minimum cryptographically secure ring/modulus. No security downgrades, manual modulus truncation, or arbitrary smaller rings. Sparse-slot layouts require a different verified transform/matrix schedule; do not silently use one. If a single phase exceeds the cap, report that allocation frontier instead of increasing RAM or claiming the entire cipher family is impossible.

## Limits and results

- 12 GiB Docker hard memory limit; 9 GiB Go soft heap/runtime limit; early stop at observed 11.5 GiB cgroup peak. The Go limit is a GC target, not a guarantee of allocation success. Sample cgroup memory every two seconds. Record Go heap/system bytes at stage transitions; distinguish Docker OOMKilled, cgroup oom_kill and operator guard. A killed child can leave Docker OOMKilled false.
- Default 60 s cumulative worker-stage screen, 180 s cumulative setup-stage screen (including requester packing/release), 600 s total wall cap including checkout/build. These are explicitly provisional liveness cutoffs, not a user-approved game latency SLA; override with `-WorkerSeconds`, `-SetupSeconds`, `-TotalSeconds`. Stage timing from host log arrival is approximate. `-PlanOnly` verifies fixture/commit binding without Docker.
- Print stage boundaries and five-second heartbeat; retain logs, parameter inventory, phase timing, observed peak, and Docker exit state under `runtime/reports/nanojev-he/NJHE08A2`. Remove only unique test containers and temporary fixture/key staging. No prune or other host change. Preserve the 12 GiB free disk guard in NJHE08A1 trial.
- Reuse original payload recovery validation (all bytes, tolerance, ingress 10x). No authenticated production protocol, no embedding lookup, no Cerium bridge, no actual HE response wire measurement, no security audit. `PASS_PAYLOAD_RECOVERY_ONLY` is still only recovery. No game-scale extrapolation or private ingress admission.

## Run

```powershell
docker\njhe08a2\run.ps1 -Python $py
```

Upstream references: https://github.com/KAIST-CryptLab/RtF-Transciphering/blob/master/ckks_fv/rtf_params.go and `RtF_bench_test.go`. The live runner pins the exact original candidate commit, not the current master URL. Authoring environment cannot reach GitHub to compile the Go adapter; gofmt, shell syntax, Python tests only. The first live run is required to establish compatibility and actual allocation reduction.
