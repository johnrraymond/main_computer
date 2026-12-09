# BC02D6 — Compilation and Verification Authority

## Scope and invariant

This tranche is an isolated binding implementation against BC02A/BC02C, extending BC02D5. It is not a production compiler registry, runtime, revision controller or deployment authority. Existing production routes, data and services remain unchanged. All endpoints retain the BC02B authorization and request envelope. No caller-supplied executable code, filesystem path, pytest selector, remote service or deployment target is admitted. The trusted harness provisions immutable, principal-scoped handles; these are not production authorization credentials.

| Endpoint | Actual mechanism | Accepted fixture boundary |
|---|---|---|
| E98 | `mcel_application_packages.build_application_package_catalog` | One pinned installed Calculator package in a disposable workspace; refuse alternate or duplicate application authority |
| E99 | `mcel_app_compile.compile_application` and `mcel_dsl_compiler.compile_dsl_application` | Native paired-source compilation; compare two actual normalized IR artifacts from stable workspace; invalid syntax produces diagnostics and no build artifact |
| E100 | `mcel_application_ir.validate_application_ir` | Accept valid IR; refuse missing capability binding and forbidden effect |
| E104 | `mcel_acceptance_runner.run_pytest_binding` | Fixed trusted three-test suite; real pass, fail and skip accounting |
| E108 | Same native pytest runner | Baseline and changed suite actually execute; skipped or failed tests prevent suite acceptance |
| E109 | BC02D3 immutable artifact/record authority | Capture target version, independently read bytes, digest and observation scope; does not establish truth of arbitrary supplied observations |
| E110 | Exact integer comparison adapter | Independent pinned fixture values 42 and 43; report concrete mismatch; no arbitrary executable oracle |

The `accepted` result of a compilation or validation report is separate from its containing job's successful execution. A job which successfully records a failed validation has not certified an application. An E104/E108 successful job records the native runner results; a skipped or failed test does not become acceptance. The fixture suite is fixed and intentionally has a skipped test. Baseline and changed fixture runs differ by a marker controlling the secondary test, not by a change in production application source.

## Evidence and limits

The package pin describes five installed files and their SHA-256 digests and sizes. Package bytes are checked again immediately before materialization. Compiler inputs and outputs are retained through the disposable BC02D3 authority; the artifact is normalized IR, not an executable release or deployment bundle. Two identical normalized IR byte streams from a stable workspace establish fixture reproducibility, not reproducibility across machines, compiler versions or operating systems. The native Node resolver is used, including its supported Playwright-bundled Node discovery. The native compiler uses a 4000 ms configured evaluation timeout; the native pytest subprocess has a 45-second deadline. Requested memory/disk limits are fixture admission parameters, not OS-enforced resource ceilings. Arbitrary untrusted compilation and general sandboxed test execution are not supported. The adapter currently runs these jobs synchronously and commits results in its disposable SQLite transaction; autonomous build scheduling and arbitrary crash recovery are not established.

The owner-issued workspace grant must match the package pin. Foreign grants, stale or forged references, changed intention payloads and occupied compilation directories are refused. No existing directory is removed by materialization. The trusted process is expected to have exclusive control of the disposable root. Evidence references are verified on capture, and historical references remain immutable. A capture record is not itself a signed proof of actual deployment or runtime behavior.

## Explicitly unimplemented

- E101–E103: actual isolated runtime instantiation, semantic execution and effect observation.
- E105–E107: chrome lifecycle verification, real semantic runtime and general admitted API verification.
- E111–E113: native proof/publication and deployment activation/rollback, with preservation of existing user data.
- E115–E119 and S24: admitted remote Coolify target, deployment configuration, service lifecycle/health, desired-state reconciliation and verified disposal. No actual deployment, planning endpoint, revision-control binding or promotion is added here.
- E114 remains an inventory, not verified remote availability.

Before binding deployment, use a separately admitted disposable target, pinned artifact and native Revision Control/deployment authority. Verify target identity, unrelated-service isolation, actual runtime behavior, interruption reconciliation and cleanup before counting a live pass. No production admission follows from BC02D6.

## Acceptance

Apply after BC02D5 (including BC02D4A). From repository root:

```powershell
python -m pytest -q --confcutdir=tests tests/test_backend_completeness_bc02d6.py --junitxml=runtime/reports/backend-discovery/BC02D6-unit.xml
python -u -m tools.backend_completeness_bc02d6 qualify --admit-disposable --only-new
python -u -m tools.backend_completeness_bc02d6 qualify --admit-disposable
```

`--only-new` does not inherit prior passes: only seven new contracts are exercised and remaining ones are reported blocked or conditional. Full qualification reruns all supported contracts. Reports are retained in `runtime/reports/backend-discovery/BC02D6/<run_id>/`. The new driver also retains independent protocol and observation evidence per endpoint. Expected complete-checkout result: 57 bindings, 56 isolated passes, 132 mandatory blocked, four conditional deferred, zero production bindings. The 12 new regression tests include seven real HTTP scenarios and five authority/pinning regressions. Expected cumulative count is 736 if all prior tests and dependencies pass. A dependency skip does not certify functionality.
