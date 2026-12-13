# MCEL acceptance evidence runner

## Purpose

Candidate acceptance-evidence invalidation, repair-stage re-entry, and narrow rerun guidance are governed by `pretty_docs/mcel-compiler-diagnostics-and-repair-protocol.md`.

`main_computer/mcel_acceptance_runner.py` converts declared MCEL acceptance
contracts into repository-bound execution evidence.

The runner does not define product truth. Authorities remain separated:

- `pretty_docs/*.md` and validated package `requirements.md` files declare `mcel-acceptance` obligations;
- `main_computer/mcel_acceptance_bindings.json` maps legacy central contracts to concrete pytest selectors;
- package `tests/mcel_acceptance_bindings.json` files map package contracts to package-relative selectors;
- pytest execution proves or rejects those bindings;
- `McelAppTruthGate` consumes the app-level result;
- `mcel_truth_audit.py --release-gate` binds the report to the exact repository
  source fingerprint.

A passing test file cannot prove an acceptance contract unless the binding
catalog explicitly names that contract.

## Consequential-effect accounting boundary

Acceptance evidence proves the behavior named by an enforceable contract. It does not automatically prove that every consequential effect was declared, used the correct authority, reached a legal terminal disposition, completed cleanup, or left no unexplained residue.

`pretty_docs/mcel-consequential-effects-and-proof-accounting.md` defines that additional reconciliation layer. Acceptance bindings may provide effect evidence, including prohibited-effect nonoccurrence, receipts, cleanup, cancellation, and recovery, but the final effect-accounting verdict must compare those results with IR declarations, SCM/capability evidence, browser observation when applicable, and repository provenance.

A generated test binding is not independent proof merely because the compiler produced it. The bound execution and captured evidence remain separate authorities.

## Commands

Run all declared acceptance contracts and write evidence:

```bash
python main_computer/mcel_acceptance_runner.py
```

Require the acceptance runner itself to return nonzero when an enforceable
contract is not proven:

```bash
python main_computer/mcel_acceptance_runner.py --check
```

Refresh the existing canonical report (also invoked automatically by executing
`tools.release_acceptance --certify`):

```bash
python -m main_computer.mcel_acceptance_runner --refresh --check
```

Refresh discovers the same central and package-local contracts and uses the same
report writer. It reuses only exact-source, fresh, unfiltered passing contract
records from the canonical report with the current complete inventory and binding
catalog. The original execution timestamps and the prior report's freshness clock
are retained; app-scoped reports are not promoted to canonical evidence. Missing,
failed, stale, or mismatched records are executed with their complete registered
selectors. Failed or unavailable contracts do not prevent independent isolated
contracts from running. The report records the number of reused contracts and
actual pytest executions. A skipped required test remains unproven.

The current bindings use isolated deterministic checks (including mocked AI
behavior) and the separately authorized Code Editor hosted-core receipt consumer.
The latter is checked after isolated work, is never reused across refreshes, and
is reported as `prerequisite-unavailable` if its existing validator cannot admit
the receipt. No live model, hosted mutation, paid work or deployment workflow is
launched by the refresh. Existing live authorization boundaries are unchanged.
`--refresh` cannot be combined with app filters, alternative binding catalogs,
pytest filters or alternate output paths. Every executing CLI run checks source
provenance before and after; source drift returns exit code 3 and leaves the
previous report unchanged. This is not a substitute for candidate certification.

Run one app without replacing the canonical all-app report:

```bash
python main_computer/mcel_acceptance_runner.py --app file-explorer
python main_computer/mcel_acceptance_runner.py --app contract-counter --check
```

The scoped report is written under:

```text
runtime/reports/mcel-acceptance/apps/file-explorer/
```

Replacing the canonical report with partial evidence is an explicit operator
action:

```bash
python main_computer/mcel_acceptance_runner.py   --app file-explorer   --overwrite-canonical
```

List declarations and bindings without executing pytest:

```bash
python main_computer/mcel_acceptance_runner.py --list-contracts
```

Canonical artifacts from an unfiltered run:

```text
runtime/reports/mcel-acceptance/mcel-acceptance-report.json
runtime/reports/mcel-acceptance/mcel-acceptance-report.md
```

Every report declares `mcel-evidence-scope-v1`. Canonical reports use
`canonical: true`; filtered reports use `canonical: false` and list their
selected and covered apps.

The release-grade sequence is:

```bash
python main_computer/flog_mcel_runtime_smoke.py
python main_computer/mcel_acceptance_runner.py
python main_computer/mcel_truth_audit.py --release-gate
```

## Contract states

The requirements declaration status controls whether a contract is due now.

Currently enforceable:

- `specified`
- `partially-implemented`
- `implemented`
- `verified`
- `current-plus-planned`

Visible but not currently enforceable:

- `draft`
- `planned`
- `open`

A future contract is reported as `not-due`. It is not silently deleted and it
does not count as executed proof.

An enforceable contract may report:

- `pass`: explicit binding, tests collected, all passed;
- `missing-binding`: no execution mapping exists;
- `no-tests`: pytest collected no tests;
- `fail`: one or more bound tests failed;
- `execution-error`: pytest could not complete reliably.

Only `pass` proves an enforceable contract.

## Binding catalogs

The legacy central binding catalog uses schema:

```text
mcel-acceptance-bindings-v1
```

Each binding contains:

```json
{
  "id": "file-explorer.binding.acceptance.read-only-browse-preview",
  "appId": "file-explorer",
  "acceptanceContractId": "file-explorer.acceptance.read-only-browse-preview",
  "runner": "pytest",
  "selectors": [
    "tests/test_viewport_file_explorer.py"
  ]
}
```

Safety rules:

- contract IDs must exist in the requirements registry;
- binding app IDs must match the declaration;
- one contract may have only one binding;
- selectors must be repository-relative `tests/*.py` pytest selectors;
- absolute paths and `..` traversal are rejected;
- missing test files are an error;
- a zero-test pytest result is not a pass.

The catalogs are execution maps, not second requirements registries.


Generated application packages use:

```text
mcel.package-acceptance-bindings.v1
```

The package manifest declares the file through `tests.acceptanceBindings`. Its selectors are package-relative and must remain beneath the package's declared tests root. Package validation rejects mismatched app identities, unknown acceptance contract IDs, duplicate targets, unsupported runners, traversal, symlink escapes, and missing test files.

The acceptance runner combines central and package sources without merging their authority. Duplicate contract IDs, duplicate binding IDs, or a contract bound both centrally and locally are fatal. Package execution evidence records the source package root, package fingerprint, binding-file hash, declared selector, and resolved repository selector.


Binding precision rule:

- bind a contract to the narrowest pytest selectors that actually prove that
  contract;
- do not bind several unrelated contracts to a whole broad test module when a
  single platform-specific failure would make every contract fail;
- preserve the exact selector, command, stdout, and stderr in each contract
  result so an environment-specific failure remains attributable.

## Evidence schema

The JSON report uses:

```text
mcel-acceptance-evidence-report-v1
```

It includes:

- deterministic repository provenance;
- requirements-registry metadata;
- central binding-catalog hash and package binding-file hashes;
- validated application-package fingerprints;
- app-level pass/fail results;
- contract-level declaration and execution status;
- pytest command, return code, duration, counts, and bounded output;
- missing bindings and failed contract IDs.

The app truth gate reads the report's `results` entries. An app passes
acceptance only when every currently enforceable contract in that app passes.

## Historical implementation baseline (Patch 28a; not current release disposition)

Patch 28a binds the specified Calculator no-hidden-mutation contract to focused
boundary tests covering local arithmetic/graph execution, explicit model and
Mathics routes, and the absence of file, Git, revision, checkpoint, or terminal
mutation paths.

Website Builder's three core acceptance contracts use contract-specific pytest
selectors. They no longer execute the entire broad Website Builder test module,
so one unrelated or platform-specific failure cannot be amplified into three
contract failures.

File Explorer, Git Tools, MCEL Lab, and the Website Builder blog-runtime
contract remain bound to their existing focused suites. Planned Calculator,
Code Editor, MCEL Lab, and Website Builder semantic-runtime contracts remain
visible as `not-due`.

The runner still exposes real failures. Precision removes false amplification;
it does not suppress a failing bound contract.

## Historical package-local baseline (retired Contract Counter fixture)

The historical Contract Counter fixture declared `contract-counter.acceptance.operation-control` in `mcel_apps/contract-counter/requirements.md` and bound it locally through `tests/mcel_acceptance_bindings.json`. The bound test executed increment, reset, stale, duplicate, prohibited, and failed-postcondition paths through `mcel-application-runtime.js` layered over `mcel-scm.js`. The app-scoped command returned passing evidence without a central binding-catalog edit.

## Current release integration (December 8, 2026)

The package-local responsibility map in [application scaffolding](mcel-application-scaffolding.md) is normative. Contract Counter and Workbench are retired examples; use the active shared application/package/conformance mechanics, not fixture-specific helpers. Existing legacy central contracts retain their declared bindings. Do not create another registry or manually maintain duplicate package obligations in unrelated central files.

The release application consumer currently builds the central requirements registry, whereas `mcel_app_prove.py` already validates package-local requirements through that parser and `mcel_acceptance_runner.py` already supports package-local binding discovery. The December 8 audit records incomplete/malformed contracts, missing bindings and stale or missing admitted evidence. Merely combining inputs does not establish a complete contract: duplicate identities, semantic conflicts, missing block families, invalid selectors and absent proof must fail closed. The package-local proof helper also requires central strict-schema readiness; a correction must address that dependency, not bypass it. Use the existing authorities with differential verification before changing defaults. The [release patch plan](release-acceptance-0.1.0-patch-plan.md) tracks the targeted repair. MCEL V1 four-app qualification remains separate from Main Computer release certification. No source or evidence promotion is authorized by this status update.
