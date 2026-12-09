# BIN0405G — Hash-verified local Stable Hub candidate

## Scope and acceptance boundary

BIN0405F corrected the shared service-object extrema primitives. Its six selected
native regressions passed in the enrolled Linux toolchain. The published `safe-1`
SLH remains unchanged and failed normal startup. SEH's 12 managed gates and the
published receiver acceptance remain historical passes. Do not promote, replace,
or republish the official release during this experiment.

This is an intentionally narrow runtime-only incremental build lane. It does not
change the ordinary native-distribution admission policy or Safe Mode. It neither
relabels historical law verdicts as new proof nor substitutes its local result for
production certification. The broader startup primitive audit remains open.

## Historical authority versus current reuse

Find a same-image, successful `slh_retain` or `slh_build` BIN03A4B stage whose
sealed output ELF is the exact published Stable Hub artifact (588297600 bytes,
SHA-256 `050b824b704371bc606c62fec12f900e9e310876cf2fc9e8989a785ee5277a03`).
Require the original stage request/result, Docker completion and console seal,
recorded output hashes, full-build gate results, original partition manifest and
emitted program. This verifies historical bytes against historical receipts, not
against the corrected runtime's headers.

Re-emit the current actual application using the incumbent compiler's source-only
without-Temporal service entry. Require the historical application source pin map
and emitted Bend SHA-256 to match. Generate and structurally verify the current
partition plan using the existing 2400-declaration partitioner. Require complete
manifest equality except companion hashes. The only allowed difference is
`native_scalar_effects.c` for part zero. Anything else refuses before compiling;
there is no fallback to a full build.

Verify every historical component's original program, companion assets, C output,
object SHA-256/size, ELF exports, image, stock compiler/localizer recipe, and (if
applicable) selective emitter certificate. Verify the historical driver recipe
and bytes. The historical full report itself is pinned by the stage's sealed
output record. Unchanged workers must match the current partition recipes exactly.
Use the incumbent stock Bend-to-C / clang-19 pipeline for the one changed root.
Link fresh root, retained workers and retained driver directly, without copying
worker C or object files or rewriting historical receipts. Recheck object hashes
and compiler/application source pins after linking. Require the missing-component
negative link control and Linux x86-64 ELF identity. Save the new artifact and
sealed local build report. No source commit, GitHub credential or native rebuild
of SEH is required for local testing.

Expected (subject to actual retained receipt validation): 1 rebuilt / 60 reused
partitions, 1 reused driver. Re-emission, planning, verification and linking are
real work; do not assume a particular elapsed time. A plan-only run compiles
nothing. A build repeats its own preflight and does not trust a prior plan as
permission to compile. If any plan precondition fails, inspect the actual report;
do not bypass it or delete retained build data.

## Commands (repository root)

```powershell
python -m pytest -q --confcutdir=tests tests/test_native_managed_bin0405g.py --junitxml=runtime/reports/native-managed/BIN0405G-unit.xml
python -u -m tools.native_managed.candidate all
```

Optional separate lanes:

```powershell
python -u -m tools.native_managed.candidate plan
python -u -m tools.native_managed.candidate build
python -u -m tools.native_managed.candidate accept --run-id <successful-build-run-id>
```

`all` performs the same sealed build and then combined acceptance. `accept`
requires the exact successful build ID and does not compile. Add `--lane slh` for
Stable Hub-only acceptance. `plan`, `build` and `all` generate new run IDs unless
an unused `--run-id` is supplied. The existing certified Docker image must be
present. The ordinary toolchain's read-only checkout, reports-only writable
mount, isolated network and bounded execution are used. No online release
fetch is performed by this candidate lane.

## Managed acceptance

Reopen the candidate build and validate its Docker success, console seal and
artifact hash. Use the exact pinned published SEH from the existing managed
receiver cache, read directly without opening or updating receiver policy.
Stage the two artifacts privately (hardlink the candidate when available, otherwise
copy; verify both). Run the existing managed laboratory with its actual FDB,
independent pinned Python peers, isolated Docker network, direct native processes,
SLH and combined gates, and process executable identity checks. The input manifest
and guest report carry explicit local/unpublished artifact provenance; the old
release manifest is not forged or substituted. Host acceptance additionally binds
all actual executable hashes, complete requested gate set and guest provenance.
The private staging files are removed after confirmed container cleanup; retained
build objects, candidate and reports remain. A failed guest can be re-run with
`accept` using the same successful build without recompilation.

Reports and the local ELF are under:

```
runtime/reports/native-managed/candidates/<run-id>/report.json
runtime/reports/native-managed/candidates/<run-id>/plan.json
runtime/reports/native-managed/candidates/<run-id>/artifacts/slh-linux-x86_64
runtime/reports/native-managed/candidates/<run-id>/acceptance/<attempt-id>/report.json
```

Build status `LOCAL_ELF_BUILT_NOT_SERVICE_CERTIFIED` means compilation/link only.
Acceptance `LOCAL_CANDIDATE_REQUESTED_GATES_PASS` means only the requested managed
gates passed against those exact two artifact hashes. Temporal, full paid dispatch,
organization-SLH TLS integration, and Safe Mode deployment are still separate
obligations. Do not publish unless local functional acceptance passes and a
separate release authority admits the candidate.

## Regression evidence

Offline tests cover root-only recipe changes, rejection of worker/bridge/body/ABI
changes, historical receipt versus current input separation, tamper refusal,
actual runtime companion generation, a real Linux C object reuse/link/execute
fixture and missing-component control, Docker seal binding, candidate versus
published artifact selection, and guest provenance/hash enforcement. Fixture
linkage is not evidence that the actual 61-partition ELF builds or starts. That
requires the operator's retained files and certified Docker toolchain.
