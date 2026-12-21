# SID03 — Bounded-memory native SLH compilation

## Objective

The complete SLH Python entry lowers to Bend successfully. Monolithic Bend-to-C generation exhausts 20 GiB RAM plus 8 GiB swap before C is emitted. Increasing memory or stack allowances is not the SID03 solution.

Use the existing B03V pruning graph and B03V6 mailbox partitioner rather than a new compiler or linker. The new campaign is deliberately separate from the existing Stable Hub-specific qualification, and never starts or promotes the full service.

## Source-level evidence

A reconstructed current-source export generated 117,229 declarations (36,327,784 bytes). Conservative closure pruning retained 98,129 declarations (31,224,985 bytes) and removed 19,100 generated declarations unreachable from all named runtime roots. Quoted symbol references are conservatively retained; opaque native references cause rejection. Surviving declaration text, order, GC annotations and native companions must be unchanged. A separate capture-trim experiment removed 9,471 captures but only saved another 354,011 bytes; SID03 does not apply that transformation.

With the existing baseline 4,000-declaration packing target the pruned program yields 52 parts, 997 unique source-function owners, and 223,135 declarations across all parts including cloned helpers and bridge wrappers. The largest emitted part is the entry with 7,467 declarations, below the new hard ceiling of 8,000. All generated part bodies, owner/import inventories and assets passed the existing manifest verifier. Existing ordering adds 293 unsafe annotations for cyclic definitions; these are recorded by that verifier, not treated as proven safe. The plan is not native certification or a whole-service refinement proof.

## Execute

Run from the repository root using the already retained SLH B03D run:

```powershell
python -m pytest -q --confcutdir=tests tests/test_python3_to_bend2_sid03_bounded_native.py
python -u -m tools.python3_to_bend2.sid03_bounded_native `
    --run runtime/reports/python3_to_bend2_b03d/1797489744897151036-910eed6d
```

Append `--source-only` to emit and verify the plan without invoking Docker or a native compiler. All normal native commands use the existing certified Docker image, read-only source, no networking, 16 GiB container RAM limit, no additional container swap, and the existing larger checker stack. Native processes using the B03V6 budget runner stop at 12 GiB sampled aggregate memory plus swap; this can be lowered with `--budget-gib`. The container ceiling is a separate safeguard. Sampling is not a mathematical upper bound on instantaneous usage. The existing Lean witness is checked with its own timeout and outer container limit.

Preconditions include the flow codec, scheduler, concurrent mailbox, nested financial and injected FDB callback differential probes, a forced cross-part computational GC fixture requiring both actual collections and a completed remote call, and the existing Lean partition manifest witness. A failed prerequisite stops the campaign. The Stable Hub-specific Temporal entry guard is not applicable to this SLH executable and is not invoked.

The full build compiles each part serially using the existing verified V6 native object path, largest first, then links all parts and verifies that omitting an object fails. It never executes the SLH binary. The report directory is `runtime/reports/python3_to_bend2_sid03/run-*/`. After an interrupted or failed build use `--resume runtime/reports/python3_to_bend2_sid03/run-<id>` with the same `--run`; the existing object cache requires exact source, assets, toolchain, flags, image, object and generated-C hashes. Do not remove those receipts until the build is complete.

`SLH_PARTITION_PLAN_VERIFIED_NOT_NATIVE_CERTIFIED` means source planning only. `SLH_PARTITIONED_ELF_BUILT_NOT_CERTIFIED` means all scoped gates and the full link passed. Actual SLH Lab qualification, runtime performance, live FDB, TLS/worker sessions and semantic equivalence remain separate gates. No production or public promotion is performed.

## SID03A — Restore the compact-dependency native emitter

The first native SID03 run reproduced the 52-part plan, passed the flow codec,
scheduler and concurrent-mailbox positive and injected-failure controls, then
hit `NESTED_FINANCIAL PART_0_BEND_TO_C_MEMORY_BUDGET_STOP`. The financial fixture
has 4,973 original declarations, 12 oracle cases, 58 function owners, three
partitions and a 4,988-declaration largest partition. The sampled guard stopped
before container OOM (peak container memory 12,910,534,656 bytes; zero swap and
zero OOM kills). The full SLH build had not begun.

The initial SID03 driver used stock Bend for every stage, unlike the existing
B03V9B compact-dependency emitter campaign. Restore that existing transformation
with its original folding fuel (8192), monotone negative-fact tracking, compact
numeric dependency storage and GC policy; do not change Python lowering, the
financial fixture, the partition plan, or checker/Lean semantics. This is a
candidate fix for compiler memory scaling, not evidence that the financial
fixture or largest SLH partition fits in memory.

The compact emitter is reconstructed from the exact pinned Bend 2.0.40 source
and Bun 1.3.14 inventory already staged under
`runtime/reports/python3_to_bend2_b03v7/tool-source`. If this cache was removed,
run `python -u -m tools.python3_to_bend2.b03v7_bend_perf_smoke --prepare-only`
on the host before the SID03 retry. The container remains offline. Verify the
pinned source, runtime assets, copied compiler inventory and tool identity;
leave the checker, Base, Lean and effect sources byte-identical. No historical
Stable Hub service certificate is relabeled as SLH evidence.

After the original stock scheduler and concurrent-mailbox gates pass, re-emit
both monolithic C programs and both concurrent bridge-bearing partitions using
the compact emitter. Each must match the actual stock C SHA-256; the compact
ownership fact fixed point and C-written event must be observed. The duplicate
linear-ownership negative control must fail normally with the original
ownership error and emit no C. A timeout or memory stop does not count as a
passing negative control. The resulting scoped emitter receipt is checked
before binding the emitter to each subsequent manifest.

The existing nested financial differential (both the partitioned and monolithic
controls, all 12 Python oracle outputs, minimum pending count six and injected
failure), FDB callback, cross-part GC and full SLH build then use the compact
emitter. The full structural and Lean checks are unchanged. All native stages
retain the 12 GiB sampled guard, 16 GiB container limit and zero extra swap;
there is no fallback to stock for a failed new component. Exact recipe/hash
reuse of previously completed stock objects is still allowed. Compact objects
have separate compiler provenance. The compiler profile is retained in each
BEND_TO_C stderr log to distinguish load, checker, dependency traversal and
native emission resource failures on the next run.

Resume the first SID03 run with `--resume runtime/reports/python3_to_bend2_sid03/run-60c15ffcd6e54a61`.
The existing stock object cache can reuse matching small controls; all
qualification gates still run. Source-only planning does not require the tool
source cache. Native qualification remains outstanding until the user's
certified Docker run completes.

## SID03B — Complexity-weighted partition sizing

SID03A passed the fresh compact-emitter equality and ownership controls but
stopped in financial partition 0 during the third C-emission pass. Loading and
checking took less than one second each; the first two emission passes took
55.8 and 141.9 seconds respectively. The second pass re-emitted 5,381 of
5,408 units. Compact dependency arrays consumed only a few MB. The native
memory problem remains open; no change to compiler semantics is made here.

The financial fixture had five pinned owners (four in worker 1, one in worker
2); V6's legacy partial forced map put every unspecified function in entry
partition 0. SID03B reserves those owners and distributes the other 53 owners
into additional worker bins. It preserves the exact fixture, 12 Python oracle
outputs, monolithic native reference, minimum pending count of six and
injected failure test. The source plan has 11 parts instead of 3, with largest
generated part 1,243 instead of 4,988. The financial singleton's original
closure has 1,221 declarations and a cost of 7,432; entry also exceeds the
advisory cost target. Neither is silently labeled compliant with the target.

For the full service, SID03B expands the conservative generated-symbol pruning
class only to the compiler's `SOG.loop<digits>.gc_body` definitions (created by
`service_continuation_gc`). All other named runtime declarations, quoted
references and foreign-code constraints remain roots/guards. Surviving text,
order, native assets and GC annotations are checked as before. The reconstructed
SLH source retained 90,302 declarations, 952 source-function owners; 200
unreachable `.gc_body` definitions were removed along with dependent generated
continuations. No live GC checkpoint or retained function body is rewritten.

Sizing uses a deterministic union-closure packing policy sorted largest
estimated cost first. Per declaration charge: one unit, one per started 256
UTF-8 bytes, one per generated `case` arm, and one per IO binding. Target:
3,000 cost units and 1,000 original closure declarations. Imports are charged
conservatively as original definitions. Entry and pinned groups are reserved;
indivisible single-function closures above the target receive singleton bins.
These exceptions are recorded, not certified. The actual emitted program is
reparsed and measured (including bridge and dispatch wrappers); every original
body, owner, import and asset is checked by the existing V6 verifier. The full
8,000-generated-declaration hard ceiling and native memory guard still apply.
The sizing receipt `sid03-sizing.json` includes the source and assignment
hashes, per-part cost/bytes/count, and every oversize reason. The full receipt
is bound in the campaign report. Financial, FDB, GC and full SLH planning use
this policy; small stock qualification probes remain unchanged so that the
compact-emitter reference comparisons remain comparable.

The cost is a static proxy, not a measured memory predictor. More small parts
increase helper duplication, linking work and potential runtime evaluator
count; singleton closures and entry may still be too large. No changes to
Bend checking, fixed-point emission, 12 GiB stage guard, 16 GiB container
ceiling, or zero additional swap are made. SID03C must investigate retained
emitter memory. SID03D cost/capacity calibration is conditional on the
complete-build duration policy recorded below; it is not a prerequisite
to attempting the full build. A successful plan does not constitute an executable or service
qualification.

Apply SID03B on top of SID03A and resume using the same retained B03D run and
last SID03 report. Exact verified object recipes may be reused; changed
partition assignments/inputs cannot reuse stale objects. `--source-only`
is available to inspect the new plan without native compilation.

Measured complete reconstructed SLH plan: 377 parts, 5,770 largest generated
declarations (entry 4,056), 570,852 aggregate generated declarations, 331
recorded ordering-added unsafe annotations; 285 indivisible function closures
and the fixed entry exceed the advisory target. The retained source is
29,259,169 bytes. The original V6 structural verification passed. These are
source-level measurements only. The FDB fixture has 3 parts (largest 402)
and the GC fixture 8 parts (largest 946); both retain their required owner 1.
The financial monolithic reference is unchanged and may independently hit the
emission memory limit. The larger evaluator inventory and accumulated native
objects require later runtime/resource qualification. Do not claim bounded
native compilation from these static results.

## SID03C — First-pass term memory experiment

SID03B reached `FULL_PARTITIONED_BUILD`. The first/largest worker (part 1)
was stopped by the aggregate memory guard during its first emission pass;
its profile reported 5,810 reachable definitions and 5,792 initial units.
No cgroup OOM kill occurred. This is evidence for first-pass pressure, not
just accumulation between fixed-point passes. It is not yet evidence that
any specific cache is the dominant retaining root.

SID03C changes the isolated, hash-pinned emitter's five object-keyed term
memo tables (`teles`, `opens`, `uses`, `spines`, `ground`) to weak-key tables.
A live key retains its exact cached value, including pre-opened binder
identity; an unreachable key no longer pins temporary intermediate terms.
The transformation refuses unexpected declarations or accesses. It leaves
string-keyed literal steps, constant allocation, probe identities, emitted
segments, ownership facts, graph closure, folding fuel and all checker
sources unchanged. Do not clear these identity-bearing structures blindly.
Memory telemetry records cumulative read/hit/write counts per table, total
RSS/JS heap before and after collection, probe and literal counts, and pass
and unit progress. These are not per-cache retained-byte measurements.
Every 64 emitted units it samples and requests GC if RSS is at least 4 GiB;
collection is also requested at the original pass-boundary points. More
frequent GC may increase compile time. RSS need not immediately decrease
when the JS heap releases objects.

The existing four fresh stock C comparisons, fixed-point receipt, and
ownership-rejection control must all pass with the modified emitter before
it is admitted. The modified tool inventory changes the cache recipe:
previous optimized-emitter objects are not silently treated as equivalent.
Stock objects still follow the existing exact-hash cache policy.

For a fast falsification test of the latest blocker, use `--probe-part 1`
with the previous B03D source and `--resume` pointing to the SID03B run
that failed on that part. The probe checks the regenerated component's
recipe and retained inputs against the prior manifest, reruns the small
native controls, and freshly emits/compiles only that part. It does not
run the later financial, FDB, GC, Lean, full link or service gates. A
successful receipt is `SLH_COMPONENT_BUILT_NOT_LINKED_NOT_CERTIFIED`.
The ordinary command without `--probe-part` still requires every original
qualification. Resume it from a successful probe run to reuse the exact
matching component object. The full SLH source plan is still regenerated
and verified in both modes. The limits remain 12 GiB per stage, 16 GiB
container, no additional swap. Native efficacy remains unmeasured until
the Docker experiment; do not interpret the local synthetic TypeScript
controls as measurements of the real compiler's heap or proof correctness.

## SID03C result and complete-build duration policy (2026-12-17)

The actual previously blocked SLH partition 1 compiled successfully using
SID03C. The single-component campaign reported
`SLH_COMPONENT_BUILT_NOT_LINKED_NOT_CERTIFIED` and `COMMAND_PASS`, exit 0.
Peak container memory was 12,178,083,840 bytes (11.34 GiB), with no OOM kill
and zero observed container swap. Container wall time was 1 hour 44 minutes
41 seconds, including the probe's planning and qualification overhead; it
is not an isolated Bend emission timing or a measurement of the full build.
The successful receipt is retained at
`runtime/reports/python3_to_bend2_sid03/run-9adc4b15e578497a`.

**Engineering priority:** complete and qualify the native SLH executable.
Compilation throughput is not a current optimization objective. An end-to-end
complete native build taking roughly three to five hours is acceptable at
this stage. Do not delay the complete build for speed optimization merely
because individual components are slow. Defer SID03D throughput-only work
unless the measured or credibly projected total build duration exceeds this
range (approximately five hours), or a correctness/resource blocker requires
a change. This is a prioritization threshold, not a new hard timeout or
permission to weaken qualification, memory containment or source integrity.
Do not extrapolate the longest component's duration across all 377 parts.

Proceed to SID03E (complete native build), reusing the successful SID03C
component under the existing exact-hash cache rules. Keep all mandatory native
differential, ownership, cross-part GC, Lean, and final link gates. Keep the
12 GiB sampled stage guard, 16 GiB container memory ceiling and zero
additional swap. Retain timing and resource receipts for later investigation.
The subsequent SID03F service laboratory qualification remains mandatory;
partition 1 success is not proof of full compilation or runtime correctness.

Resume the full campaign from the successful probe (omit `--probe-part`):

```powershell
python -u -m tools.python3_to_bend2.sid03_bounded_native `
    --run runtime/reports/python3_to_bend2_b03d/1797489744897151036-910eed6d `
    --resume runtime/reports/python3_to_bend2_sid03/run-9adc4b15e578497a
```

The full build duration is currently unknown. If the observed progress
establishes that the whole build is outside the accepted duration range,
reassess SID03D using the retained profiles rather than repeating the
same completed component work.
