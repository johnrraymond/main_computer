# RC01A — Release certification assurance

Basis: `main_computer_test-20261203-132242.zip`, including FA12F. This is a
release evaluator correction, not a release approval. No production mutations,
wallet signatures, payments, new deploys or installation are performed.

## Acceptance authority

The 15-gate/40-proof functional inventory is retained. Certification derives
its required P0 proof keys from the same `FUNCTIONAL_PROOFS` table and retains
additional chain-smoke proof requirements. Certification discovery now invokes
all the scoped proof-family validators, including FA01, FA02, FA06/07 and FA09.
The operator cannot substitute a generic hashed file for those named proofs;
summary and detail references must both match when present. Known original-run
hash-only evidence with a changed source remains historical, not candidate
proof. Existing current-browser certification checks remain strict. The
original browser work-cycle functional criterion is accurately described as
an original tested build, not a current-candidate claim.

The source preflight report is candidate-grade only when both required
commands complete successfully and the clean-source manifest is unchanged
across execution. Partial diagnostic commands still work, but their reports
are labeled `diagnostic-only`. Old source preflight reports without a
before-manifest witness are not sufficient for candidate certification.

## Candidate inputs

The portable source ZIP verifier checks actual archive structure, safe
Windows paths, duplicate/aliased names, file types, source inventory and exact
uncompressed SHA-256 bytes. It uses the existing clean-source manifest, checks
the project version and never extracts a file. It excludes obvious local
credential paths, not all possible embedded secrets. This is deliberately not
an NSIS, MSI, MSIX or installed-product verifier. The experimental NSIS v7
builder composes four separate export components; its actual built EXE and
installed payload need their own verifier. Do not substitute a source ZIP
for the product installer if the installer is the advertised artifact.

The deployment binder now validates the actual FA01 chain and Hub observations,
resident SLH lifecycle and deployed SEH lifecycle report schemas and required
postconditions, deriving a distinct scope-specific identity. Sharing one
complete FA01 report across four scopes is legitimate; an unrelated report or
swapped scope identity is not. These identities are observations, not current
container-image or binary attestations. Templates prefill valid observation
candidates without certifying them.

## Remaining fail-closed requirements

`PACKAGE/clean-install`, `PACKAGE/upgrade-rollback` and `CRITICAL/defect-review`
have no substantive candidate receipt validators in this revision. A generic
review cannot pass them (`SUBSTANTIVE_CERTIFICATION_VALIDATOR_REQUIRED`).
No production GO decision is possible until those actual validators and
witness producers exist. The full dependency/deployment equivalence protocol
for historical financial evidence remains open. Do not repeat payment just
to replace original evidence; first establish provenance and current read-only
readiness. No source fingerprint or historical receipt is rewritten.

## Fresh export audit observations

- 12/12 discovered MCEL application packages validate structurally.
- The existing `main_computer.mcel_truth_audit --release-gate --no-write --json`
  reports 20 registry apps and 14 blocking apps in the export. Canonical runtime,
  acceptance and portable certification receipts are absent in the export;
  missing export evidence does not establish that local tests failed.
- The generated requirements registry itself declares `strict_schema_ready:
  false`, zero errors and 35 warnings. Seven runtime-baseline contracts are
  incomplete. The global strict-schema flag contributes to the 14 blocked
  applications, so these are not 14 independent implementation defects.
- Email is still classified legacy and not enrolled by the truth registry,
  despite being one of the 12 valid package manifests. Legacy apps are not
  automatically blocked by the truth audit. A shipped-surface inventory and
  explicit release dispositions must be reconciled before approval.
- The NSIS v7 builder already describes split-export composition (main, game,
  NanoJev, Py2Bend). Its source staging checks are not installation or rollback
  evidence. Product scope and artifact verification must be resolved explicitly.

## Validation

320 selected release, FA01–04 and FA12 tests passed in the analysis environment.
The intentional duplicate-member fixture produces one zipfile warning. The
actual supplied FA12 2,230-event bundle still passes recovery rehearsal with
simulated process absence and a synthetic requester witness in a disposable
fixture. The original paid operation and quarantine remain unchanged. A
portable source ZIP built from the patched snapshot passed byte verification
(4,087 files before adding this document). No production candidate or Windows
installer was available for testing. One older test expecting 39 functional
criteria was corrected to the existing 40; another explicitly expecting no
certification durability requirement now verifies the requirement.

No production Python, browser or core guard fingerprint input is changed by
this patch. Prior accepted evidence remains subject to its existing validators.

## Operator commands

Run the focused certification regressions after applying the patch:

```powershell
python -m pytest -q -o addopts= tests/test_release_acceptance.py tests/test_release_preflight.py tests/test_release_certification_checks.py tests/test_fa02_financial_acceptance.py tests/test_fa03a_auth_persistence.py
python -m tools.release_acceptance --version 0.1.0
python -m tools.release_acceptance --version 0.1.0 --certify --write-review-template
```

The second command should retain existing functional proof acceptance if the
working-tree inputs remain valid. The last command must report NO_GO until
candidate installation/recovery, application scope, defect and deployment
provenance requirements are satisfied. Do not approve or rerun paid campaigns.
