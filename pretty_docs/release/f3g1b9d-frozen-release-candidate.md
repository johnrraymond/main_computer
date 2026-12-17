> F3G1B9E supersedes the separate operator workflow below. Use the existing release acceptance harness; see `f3g1b9e-harness-owned-candidate.md`. The backend commands remain for diagnostics.

# F3G1B9D — Frozen release-candidate checkout

This is the first production workflow correction following F3G1B9C. The active development repository and release candidate are now separate source authorities. The candidate is a fresh, detached, independently stored checkout of a selected committed tree, with a one-shot full portable manifest. Do not edit it, commit in it, or rebaseline it. To change the release composition, create a new destination at a different selected commit. All four components still ship as dictated by the existing installer; no directory exclusions or relaxed proof admission are introduced.

## Windows workflow

From the development checkout after applying the patch, review and commit the intended release inputs (including this patch if it should ship). Uncommitted changes are explicitly not part of the freeze. An older commit can be selected with `--commit <sha>` if it contains the existing full source-manifest authority and all required release sources.

```powershell
$rc = "$env:USERPROFILE\mc-rc-010-01"
python -m tools.f3g1b9d_release_candidate create --destination "$rc" --commit HEAD
python -m tools.f3g1b9d_release_candidate verify --root "$rc"
```

The destination must not exist and must be outside the development tree. Use a short path for Windows. A failed creation leaves an incomplete destination for inspection; do not reuse it. The fetch is local and shallow, not a shared worktree or object store. It does not copy ignored files, uncommitted source, Git configuration, remotes, historical reports, runtime state, secrets or generated binaries. Submodules are rejected until their contents can be separately bound. The source identity record is stored at `runtime/reports/release-candidate/identity.json` **inside the candidate** and is not itself certification evidence. It is an operational drift witness, not a signed or tamper-proof attestation.

Create a separate environment. Use the supported Python version, project dependency setup and browser/toolchain prerequisites needed by the existing gates. For example:

```powershell
python -m venv "$rc\.venv"
& "$rc\.venv\Scripts\python.exe" -m pip install -r "$rc\requirements.txt"
```

Do not reuse the development venv or install editable packages pointing at it. Package versions, external tools, model/image artifacts and live deployment inputs are not sealed by this source record; they still require their existing qualification and operator review. The candidate must be provisioned separately with whatever legitimate local configuration and isolated test fixtures are needed; do not copy the entire development runtime or private state. A clean checkout intentionally starts without the old reports. Prior receipts may be staged explicitly using their existing documented paths and reviewed by the unchanged release authorities, never automatically admitted just because their bytes were copied.

```powershell
python -u -m tools.f3g1b9d_release_candidate preflight --root "$rc" --timeout 900
python -u -m tools.f3g1b9d_release_candidate installer --root "$rc"
python -u -m tools.f3g1b9d_release_candidate certify --root "$rc" --write-review-template
python -u -m tools.f3g1b9d_release_candidate certify --root "$rc" --report-only
```

The installer operation invokes the existing Windows experimental-v7 builder with `-ReleaseCandidate` and its own temporary stage. It still composes four fresh exports, but **from the frozen tree**, not the moving development tree. Its output and existing release sidecar remain under the candidate's `release_reports/`. The default candidate review and evidence paths are also relative to the candidate. Complete the existing review and deployment identity requirements before requesting certification:

```powershell
python -u -m tools.f3g1b9d_release_candidate certify --root "$rc"
```

This is the real existing certification operation (not a simulation); it may execute its existing revalidation producers. `--dry-run`, `--report-only`, `--write-review-template`, `--authorize-testnet-org-signing`, `--approve-release` and `--reviewer` are explicitly forwarded; the original authority retains their validation and approval rules. The wrapper does not approve, publish, deploy, or authorize signing on its own. For a source-only check, use `verify`.

## Invariants and boundaries

- Every guarded operation checks the pinned commit, detached clean full checkout, Git index state and exact existing full portable manifest before and after the operation. A changed included path blocks even if Git ignores it. A changed commit blocks even if its tree is identical. The baseline is never refreshed by verification.
- The candidate's source-manifest implementation runs from candidate code with isolated Python search paths, rather than importing the development tree's latest implementation. Producers run with candidate cwd and candidate-local venv; Python and Git path override variables are removed. Separate source does not constitute a full machine, environment, or external-service sandbox.
- No operation is concurrent with another guarded operation in the same candidate. If forcibly interrupted, check no operation remains active before manually removing `runtime/reports/release-candidate/operation.lock`. Never remove a live lock. This lock does not prevent a separate process from editing source; use the existing in-run producer checks and the wrapper's before/after checks.
- Existing preflight, harness, MCEL, clean Git, exact package, deployment identity and reviewer admission requirements remain unchanged. The wrapper adds a boundary; it does not substitute for any of these. Running the old release commands directly from development still has the old behavior. Use the new workflow for the release candidate.
- The candidate's own source is frozen, not all development components. A later compiler, game, NanoJev or Main Computer change in development cannot mutate the candidate by normal Git operations. Updating any of those sources *inside* the candidate is forbidden. Pinning a compiled native executable or proving finer-grained component independence across different candidates remains a separate qualification task.

## Regression

```powershell
python -m pytest tests/test_f3g1b9d_release_candidate.py -q
```

Uses real disposable local Git repositories and the existing full manifest implementation. Tests development edits/commits, candidate edits across all four components, ignored portable inputs, generated reports, commit replacement, index flags, environment isolation, locks and failing/mutating producer execution. No real live proof, installer build, deployment, or signing takes place. Windows installer execution and actual release requalification are pending operator execution.
