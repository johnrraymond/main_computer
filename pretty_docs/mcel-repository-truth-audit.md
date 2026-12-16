# MCEL repository truth audit and CI gate

## Purpose

`main_computer/mcel_truth_audit.py` turns the browser-side MCEL app truth
snapshot into a repository report and an opt-in CI gate.

The audit does **not** create another requirements, adapter, or surface truth
system. It loads the existing authorities under Node:

- `McelRequirementsRegistry`
- `McelDomainAdapterRegistry`
- `McelAppSurfaceRegistry`
- `McelAppTruthGate`

It then supplies optional FLOG/runtime and acceptance evidence and wraps the
canonical `mcel-app-truth-snapshot-v1` result in a deterministic repository
report.


## Acceptance evidence runner

Generate repository-bound acceptance evidence before the release gate:

```bash
python main_computer/mcel_acceptance_runner.py
```

The runner writes:

```text
runtime/reports/mcel-acceptance/mcel-acceptance-report.json
runtime/reports/mcel-acceptance/mcel-acceptance-report.md
```

It discovers `mcel-acceptance` declarations from the requirements registry and
executes only explicit mappings from
`main_computer/mcel_acceptance_bindings.json`. Planned/draft/open contracts
remain visible as `not-due`; enforceable contracts cannot pass without
collected, passing pytest evidence.

The accepted report schema is:

```text
mcel-acceptance-evidence-report-v1
```

See `pretty_docs/mcel-acceptance-evidence.md` for binding and status rules.

The functional application release sequence is:

```bash
python -m main_computer.mcel_acceptance_runner --refresh --check
python main_computer/mcel_truth_audit.py --release-gate
```

## Commands

Generate JSON and Markdown reports without failing on app gaps:

```bash
python main_computer/mcel_truth_audit.py
```

Use the default FLOG report when it exists:

```text
runtime/reports/flog/mcel-runtime/mcel-runtime-flog-report.json
```

Supply evidence explicitly:

```bash
python main_computer/mcel_truth_audit.py \
  --runtime-evidence runtime/reports/flog/mcel-runtime/mcel-runtime-flog-report.json \
  --acceptance-evidence runtime/reports/mcel-acceptance/mcel-acceptance-report.json
```

Enable the default CI gate:

```bash
python main_computer/mcel_truth_audit.py --check
```

Require fresh runtime proof and declared acceptance proof as additional CI
policies:

```bash
python main_computer/mcel_truth_audit.py \
  --check \
  --require-fresh-runtime \
  --require-acceptance
```


Run the release-grade gate against the canonical report paths:

```bash
python main_computer/mcel_truth_audit.py --release-gate
```

`--release-gate` enables the following functional policies:

```text
--check
--require-acceptance
--require-repo-match
```

It requires fresh exact-source canonical acceptance and validates each due
contract's actual passing execution against its registered binding. It does
not discover, read, or require FLOG reports; even a malformed or failing FLOG
report cannot block release. The composite `runtimeSurfaceProven` and
`semanticRuntimeProven` claims remain diagnostic and are not rewritten to PASS.
Run `--check --require-fresh-runtime` or `--app` separately for runtime and
architectural qualification. `--require-fresh-runtime` and explicit `--require-portable-promotion` cannot be
combined with `--release-gate`; runtime selection flags are ignored in release
mode. F3D separates standalone portable certification/promotion from host release; use `--require-portable-certification` or `--require-portable-promotion` separately. The release package/install gate is unchanged.
`--latest-acceptance-evidence` remains available for intentional canonical
discovery outside the conventional path; partial reports remain inadmissible.

Reports are written to:

```text
runtime/reports/mcel-truth-audit/mcel-repository-truth-audit.json
runtime/reports/mcel-truth-audit/mcel-repository-truth-audit.md
```

Use `--no-write --json` for machine consumption without creating files.

## Evidence discovery and repository binding

Runtime evidence can be selected from the newest schema-valid canonical FLOG
report:

```bash
python main_computer/mcel_truth_audit.py --latest-runtime-evidence
```

Acceptance evidence can be selected from the newest schema-valid canonical
acceptance report:

```bash
python main_computer/mcel_truth_audit.py --latest-acceptance-evidence
```

Reports declaring `mcel-evidence-scope-v1` with `canonical: false` are skipped
during this discovery. They remain usable as explicit diagnostic inputs, but
partial acceptance reports cannot satisfy the repository release gate; FLOG is not a release input.

Explicit evidence paths and their corresponding `--latest-*` options are
mutually exclusive.

FLOG and acceptance reports carry a versioned **MCEL authority-source**
repository fingerprint using:

```text
mcel-repository-provenance-v3
sha256-source-path-content-v2
```

The prior `v2` selector hashed every Git-tracked and non-ignored untracked
file in the monorepo. This caused unrelated Mother and NanoJev changes to
invalidate Calculator and Code Editor proofs. In `v3`, both Git and snapshot
modes apply the same conservative MCEL authority-source selector:

- the shared `main_computer/` host and verifier implementation;
- generated app sources under `mcel_apps/` and the local platform host;
- versioned `runtime/websites/` sources and the Code Editor browser fixture;
- MCEL, FLOG, and Code Editor tools and regression tests, reviewed-patch code,
  MCEL specifications, and relevant root configurations.

Unrelated root Mother mutation code, `tools/mother/`, Mother-only tests, and
NanoJev documentation are **not** certified application source and do not
invalidate an MCEL certificate. The strict package generator still binds
all generated asset bytes, host projection fingerprints, semantic fingerprints,
and the full declared intent set independently. An MCEL authority-source edit
or newly introduced matching file changes the v3 source fingerprint.

The `scope` field is `git-tracked-and-unignored-mcel-authority-v3` or
`snapshot-mcel-authority-v3`; `selectionMethod` remains
`git-tracked-and-unignored` or `snapshot-source-roots`. Snapshot fallback
records candidate source roots scanned (filtered by the same authority selector)
as `sourceRoots`.

Mutable and generated runtime reports, caches, profiles, and temporary output
remain excluded. Earlier v2 attestations are **not** silently grandfathered
in: the verifier refuses an unsupported source schema. Regenerate runtime,
acceptance, and live provider evidence **once** after installing this change.
Keep all genuine MCEL authority sources stable while certifying.

Evidence binding is reported as:

- `exact`: produced from the current repository source state;
- `mismatch`: produced from a different source state;
- `unbound`: no repository provenance was declared;
- `unsupported`: provenance uses an unknown schema or algorithm;
- `absent`: no evidence report was selected.

The audit also reports an evidence-input status separately from fingerprint
binding:

- `canonical-exact`: canonical evidence is present and exactly bound;
- `missing-canonical`: the conventional canonical report is absent;
- `partial`: the selected report is app/scenario scoped;
- `stale`: runtime evidence exceeds the configured age window;
- `fingerprint-mismatch`: provenance belongs to another source state.

These statuses prevent a partial run from being mistaken for repository-wide
proof or from being diagnosed merely as unrelated apps losing conformance.

Explicitly mismatched or unsupported evidence is never forwarded to
`McelAppTruthGate`, so it cannot prove runtime or acceptance truth. A mismatch
is an audit-integrity failure. Use `--require-repo-match` to make unbound legacy
evidence fail the check as well.

Acceptance evidence should copy the current top-level
`repositoryProvenance` object into its own report envelope. The current object
is available in both the FLOG report and the repository truth-audit JSON.

## Node runtime discovery

The audit executes the canonical browser-side truth authorities under Node.
It resolves the executable in this order:

1. the explicit `--node` value, when supplied;
2. a system `node` available on `PATH`;
3. the Playwright-bundled Node runtime from the installed Python package.

This means a normal Playwright-backed virtual environment can run the audit
from a fresh PowerShell session without manually adding Playwright's driver
directory to `PATH`:

```powershell
python main_computer/mcel_truth_audit.py --check
```

Use an explicit executable only when a particular runtime must be selected:

```powershell
python main_computer/mcel_truth_audit.py --check --node C:\tools\nodejs\node.exe
```

An invalid explicit `--node` value is an execution error; the audit does not
silently ignore an operator-selected runtime and fall back to another one.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | The audit completed; report-only mode always uses this when execution is trustworthy, and check mode found no blocking reasons. |
| `1` | `--check` found a blocking declared-policy violation or an enabled required-evidence gap. |
| `2` | The audit could not execute reliably, for example because Node is unavailable, an explicit evidence file is malformed, or a core authority cannot load. |

## Default enforcement

Default `--check` fails only on:

1. Findings produced by `McelAppTruthGate` with `blocking: true`.
2. Audit integrity failures, such as a statically discovered domain adapter
   failing to load.

Examples of truth-gate blocking findings include:

- `requirements-schema-invalid`
- `requirements-contract-incomplete`
- `runtime-diagnosis-incomplete`
- `surface-policy-failed`
- `acceptance-test-failed`
- `semantic-readiness-overclaimed`

The following remain visible but non-blocking by default:

- legacy or unenrolled apps;
- missing domain adapters;
- missing runtime evidence;
- stale runtime evidence;
- missing acceptance evidence;
- partial implementation.

This preserves the rule that CI only fails when an app violates the level of
conformance it has declared. An incomplete legacy app is not treated as a
broken enrolled app.

`--require-fresh-runtime` and `--require-acceptance` deliberately promote
evidence gaps into audit-policy failures. App-level proof gaps retain their
existing codes, while repository-level evidence selection uses distinct codes:

- `audit-required-runtime-proof-missing`
- `audit-required-acceptance-proof-missing`
- `audit-canonical-runtime-evidence-missing`
- `audit-canonical-acceptance-evidence-missing`
- `audit-runtime-evidence-partial-scope`
- `audit-acceptance-evidence-partial-scope`
- `audit-runtime-evidence-stale`
- `audit-evidence-repository-mismatch`

`audit-required-acceptance-proof-missing` is emitted only when the app has no
repository-bound acceptance evidence. If evidence is present and fails, the
truth gate's `acceptance-test-failed` finding is the single blocking reason;
the audit does not also mislabel the same failure as missing proof.

## Report schema

The repository envelope uses:

```text
mcel-repository-truth-audit-v1
```

Important sections:

- `configuration`: check mode, release-gate mode, and enabled evidence policies;
- `repositoryProvenance`: the exact current source fingerprint;
- `evidenceInputs`: selection mode, path, schema, timestamp, SHA-256, provenance, and repository-binding status;
- `authorities`: whether the four canonical truth authorities loaded;
- `sourceInventory`: repository-relative paths and hashes for authority and
  domain-adapter sources;
- `loaderDiagnostics`: deterministic adapter loading evidence;
- `summary`: truth-status, maturity, blocking, and promotion counts;
- `apps`: compact per-app enforcement and promotion summaries;
- `truthSnapshot`: the unchanged canonical `McelAppTruthGate` snapshot.

The audit does not rewrite truth-gate findings. Per-app enforcement reasons
retain `source: mcel-app-truth-gate` when they come from the authority.

## Declared maturity levels

The audit normalizes surface-registry maturity into three promotion levels:

| Registry maturity | Audit level |
|---|---|
| `legacy` or unenrolled | `legacy` |
| `runtime-baseline` | `runtime-baseline` |
| `host-workbench` | `runtime-baseline` |
| `semantic-runtime` | `semantic-runtime` |

The raw registry maturity remains in every app summary.

## Promotion rules

Promotion output is advisory. It never edits the app-surface registry.

### Legacy → runtime baseline

An app is ready for review when all of these are true:

- requirements are present, strict-schema valid, and complete;
- a registered adapter proves runtime-core readiness;
- fresh runtime evidence is present;
- runtime diagnosis completed;
- the runtime scenario passed;
- an app-surface policy is registered;
- no truth-gate blocking finding exists.

The app must still be explicitly enrolled and assigned required runtime layers
in the registry during the promotion patch.

### Runtime baseline → semantic runtime

An app is ready for review when all of these are true:

- requirements are fully specified;
- the domain adapter proves full-application semantic readiness;
- the declared app-surface runtime policy is freshly proven;
- declared acceptance evidence passes;
- no truth-gate blocking finding exists.

### Semantic runtime

A semantic-runtime app has no automatic next level. The audit reports whether
its current full semantic proof is complete. A surface-only pass is not enough.

## Freshness

The default runtime-evidence freshness window is seven days (`168` hours).
Override it with:

```bash
python main_computer/mcel_truth_audit.py --max-evidence-age-hours 24
```

Evidence without a parseable timestamp cannot count as fresh.

## CI example

A conservative repository gate that fails only on declared violations:

```bash
python main_computer/mcel_truth_audit.py --check
```

A release gate that requires fresh canonical functional acceptance bound to
the exact repository source state:

```bash
python main_computer/mcel_truth_audit.py --release-gate
```

Override the default seven-day freshness window when needed:

```bash
python main_computer/mcel_truth_audit.py \
  --release-gate \
  --max-evidence-age-hours 24
```

The JSON and Markdown reports should be retained as CI artifacts so a failed
gate remains explainable.

## Patch 19: source-bound portable package promotion

The canonical 19-intent evidence is produced by the *real live* standalone
Chromium/Ollama/Mathics proof, not by a model stub or a copied pass verdict.
The audit separately evaluates that evidence before granting **portable package
promotion eligibility** for `calculator` and `code-editor`. It does not silently
upgrade either application's declared maturity, rewrite a package manifest, or
switch its production presentation or capability authority.

From the repository root, after installing Patch 19, run:

```powershell
python -m pytest tests/test_mcel_portable_repository_certification.py -q
python tools/mcel_portable_intent_probe.py `
  --authorize-external `
  --model gemma4:26b-a4b-it-q4_K_M `
  --external-timeout-s 90 `
  --output .\runtime\state\mcel\port-proof-live-v4.json `
  --json > ..\archive\live-probe-v4.json
python tools/mcel_portable_certify.py `
  --proof .\runtime\state\mcel\port-proof-live-v4.json `
  --json
python main_computer/mcel_truth_audit.py --require-portable-certification --check
```

The certifier writes the canonical UTF-8 evidence at
`runtime/reports/mcel-portable/mcel-portable-certification.json`.
Standalone portable certification requires this independently verified certificate.
F3D excludes it from ordinary host `--release-gate`; explicit portable certification and promotion retain their evidence requirements.
This independent portable proof is not a FLOG presentation report. It is not sufficient for a proof to say
`passed=true`: the verifier regenerates the exact standalone packages, checks
all asset digests, presentation manifests, current repository provenance,
receipt hashes, bounded semantic fixtures, negative authorization checks and
byte-accurate filesystem effects. The verifier re-runs on every truth audit.

The proof and certificate are **local, hash-bound evidence**, not remotely signed
attestations. Source provenance and file hashes detect changes against the current
checkout; they do not authenticate an adversary with permission to rewrite both
source and evidence. A new source change invalidates the old proof. The older
`live-probe-v3.json` passes the earlier bounded fixture but **does not** contain
Patch 19 source bindings, so it cannot be imported as a promotable certificate;
run the v4 probe after applying the patch. The verifier intentionally restricts
certification to the recorded bounded semantic fixtures; general host behavioral
parity, provider authorization in production, and arbitrary user expressions
remain outside this particular certificate.

The audit reports `portableCertification` and per-app `portablePromotion`,
with `sourceAuthorityModified=false`. If a normal truth-gate policy already
blocks an app, its portable promotion remains blocked even if its independent
package proof passes. Missing or refused evidence becomes a blocking
`audit-portable-certification-not-proven` finding when required.

## RC05B10D4 — Native operational evidence admission

The repository audit can join a canonical native mount witness with current
canonical acceptance evidence. FLOG records the actual native child response
SHA-256 and byte count and its document time origin, and inspects the existing
mount owner without dispatching any intents. Admission compares that response
against the current canonical renderer, the owner and diagnostic IR identity,
and the unchanged five-layer conformance policy. A successful mount is not an
operational proof. Both reports must be fresh, canonical and exactly bound to
repository source. Every currently enforceable contract must have its exact
current binding and complete passing execution; missing or filtered tests,
skips, stale reports and source or mount mismatches are refused.

Calculator is the first reviewed effect oracle. Its existing isolated browser
oracle now requires actual completed receipts for six direct intents in addition
to independent behavioral assertions. The seventh intent is delegated to the
embedded Chat Console; its controller behavior is independently observed rather
than represented as a direct dispatch. Provider transport remains mocked in this
scope. The old eleven-intent structured requirements and host-bound acceptance
clause are not silently translated into the seven-intent native inventory. The
audit exposes `nativeOperationalProofs` and reports
`requirements-reconciliation-required` until that authority is reconciled.
Verified native binding evidence alone cannot claim complete semantic runtime.
Other applications need their own reviewed effect coverage before admission.
The existing JavaScript truth evaluator remains unchanged; the new readiness
view is available only inside the repository audit's evidence bridge.

## RC05B10D5 — Calculator requirements reconciliation

The seven canonical native intents now constitute the active requirements
inventory. The eleven former declarations remain historical, not active. Native
keypad entry and clear, graph range reset/redraw and separate expression clear,
all four model-help workflows and symbolic evaluation remain acceptance
obligations. The existing 23-case browser oracle verifies these effects and
rejects computation changes before explicit model handoff. The existing
admission rule remains unchanged: stale source, missing or incomplete evidence,
and retired intent declarations are blockers. This reconciliation is not a
current-source release certificate; refresh canonical runtime and acceptance
evidence before admission.

## RC05B10D7 — Application-scoped truth qualification

Qualify an active canonical application without rerunning the entire repository
campaign:

```powershell
python -m main_computer.flog_mcel_runtime_smoke --app calculator
python -m main_computer.mcel_acceptance_runner --app calculator --check
python -m main_computer.mcel_truth_audit --app calculator
```

`--app` selects exactly one canonical, non-retired application. The auditor
selects the newest applicable runtime and acceptance reports independently,
unless the corresponding explicit evidence path is supplied. A newer failed or
incomplete attempt is not replaced with an older passing report. An explicit
path selects that report for reproducible evaluation; it does not bypass any
admission check.

Both inputs must carry the exact current repository fingerprint, fresh dated
evidence, a recognized evidence schema and declared coverage of the application.
Canonical evidence is also eligible; other applications' results do not govern
the selected application's truth. Runtime evidence must contain exactly the
current scenario inventory for that app, with matching routes, passing results
and trials, and no mount-self-test-only substitute. Scenario-scoped evidence
qualifies only if it covers the complete current app scenario inventory. Every
currently enforceable acceptance contract must have its complete passing execution
with its current binding and selectors; skipped, filtered or failed executions
are refused. Non-enforceable declarations remain obligations, not proof.

Application qualification always checks complete semantic runtime proof using
`McelAppTruthGate.evaluateAppTruth()` and the existing proof validators. Native
Calculator evidence still requires the reviewed seven-intent effect oracle,
exact served document and mount/IR identity. Other native applications do not
inherit Calculator's oracle. Authority-loading failures remain integrity
blockers. No application code, registry, evidence producer or production
presentation authority changes.

The output schema is `mcel-application-truth-audit-v1`, with one truth record,
`configuration.qualificationAppId`, `releaseCertificationEligible=false`, and
per-input `applicationAdmission` diagnostics. Output files are isolated under
`runtime/reports/mcel-truth-audit/apps/<app>/mcel-application-truth-audit.json`
and the corresponding `.md`. `--output-dir` changes the parent directory, not
this app-specific suffix. Exit 0 means qualified; 1 means evidence or truth
requirements failed; 2 means an operator/audit error. `--no-write` suppresses
artifact writing, not checks.

`--app` is incompatible with release and portable certification/promotion
options. Application qualification never performs repository portable
certification or promotion. The original repository-wide report schema, paths,
canonical acceptance admission remains separate from scoped qualification;
scoped reports remain inadmissible to `--release-gate`. Fresh evidence must be generated after this
source patch is applied. Synthetic regression witnesses test the admission
mechanism, not the live installation.

## F3D: acceptance authority reconciliation

Revision Control and Web Studio enroll their existing package-declared requirements
and four/five acceptance contracts in the generated browser registry. Their existing
requirement ledgers and unresolved live evidence obligations remain governing.
The truth audit uses the same combined central and package binding discovery as
the acceptance runner; no aggregate PASS can substitute for current contract executions.

The two Code Editor hosted-dependent contracts consume the same separately
authorized receipt. With current-source Main Computer running, refresh the existing
isolated certificate if needed, then preflight served source before executing the
existing hosted harness.

```powershell
python -m tools.mcel_code_editor_full_functional_acceptance --mode isolated --profile full --signals integrated
python -m tools.mcel_hosted_signal_cutover_acceptance --app code-editor --preflight-only
python -m tools.mcel_hosted_signal_cutover_acceptance --app code-editor --allow-editor-read-history --authorize-disposable-writes
```

The last command requires explicit authorization for read-history effects and
disposable fixture writes; it never authorizes production cutover or live providers.
Do not proceed after failed preflight. Canonical refresh consumes the resulting receipt
without invoking this workflow automatically. Refresh once source is stable.
