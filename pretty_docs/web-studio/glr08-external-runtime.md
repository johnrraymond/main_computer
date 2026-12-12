# GLR08 — External Great Library runtime binding

GLR08 supersedes the implicit sibling-directory lookup in GLR07C–G. Great Library's implementation and API contract remain in its own repository. Main Computer owns the runtime adapter, selection, gateway, deployment and lifecycle authority. A website still saves only `{ "runtime": "great-library" }`; it cannot select a source path. No new deployment authority or backend registry is introduced.

## Installation binding

Register a trusted, existing, absolute local package directory from the Main Computer checkout:

```powershell
$package = "$env:USERPROFILE\Backend-Frontend\great-library-runtime"
python -m tools.web_studio_runtime_package register --path "$package"
python -m tools.web_studio_runtime_package register --path "$package" --write
python -m tools.web_studio_runtime_package inspect
```

Registration validates the actual contract and bounded source capture without executing it. Omit `--write` to validate without writing the binding. In Web Studio, open a normal website, select Backend and content runtime, enter the package directory in Register external Great Library package and confirm the installation-wide change. The CLI and UI use the same binding authority. The saved binding is `runtime/state/web-studio/great-library-package.json`, excluded from source exports and version control. No path is saved in the website revision or included in the deployed package identity. An explicit operator registration is a trust decision about executable source, not a code-security certification. Network/device paths, paths inside Main Computer, indirect paths and incompatible packages are refused. There is no fallback search or automatic clone/download. Re-registration is explicit and applies to all future plans; existing publication digest and ownership checks are unchanged.

The existing local snapshot and bounded remote delivery remain necessary deployment artifacts. They are not tracked Great Library source. Existing releases and storage are not modified by registration. Moving the registered package without changing the captured bytes preserves the source digest; changing package bytes still invokes the existing deployment continuity restrictions. If the source is absent or incompatible, new planning/publishing refuses it; no automatic backend migration or replacement is admitted. The independent GLR06 legacy frontend utilities are not part of this runtime binding.

## Acceptance from a non-sibling source

The external package must include the GLR07C runtime declaration, digest-bound OpenAPI snapshot, Dockerfile, requirements and library source. Commit these changes in Backend-Frontend separately if needed. Use a checkout outside MCGLUnified for the relocation test; never overwrite an existing checkout. Register that directory in the unified Main Computer checkout. The unchanged historical qualified release digest is `c57f61d84f21bb9983b150b9fa00b1ceec254318da0c78f89664963ca4715e61` for the supplied source snapshot. New approved source changes may result in a different digest and require separate qualification.

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_great_library_external_binding.py `
    tests/test_great_library_runtime_selection.py `
    tests/test_great_library_runtime_contract.py `
    tests/test_great_library_runtime_provision.py `
    tests/test_great_library_runtime_remote.py `
    tests/test_great_library_reference_site.py
```

Package-dependent tests use the installation's explicit binding, including disposable local roots. Package-independent canonical runner selectors require no package. Live reference gates use the registered package:

```powershell
$env:MCEL_GLR07F_LOCAL = '1'
try {
    python -m pytest -q -s --confcutdir=tests tests/test_great_library_reference_site.py -k live_local_reference
} finally {
    Remove-Item Env:MCEL_GLR07F_LOCAL -ErrorAction SilentlyContinue
}
```

Run the remote gate only in the verified `website-harness` placement, using the existing registered Mother Coolify API and the five `MCEL_WS09D3_*` placement values. Clear any GLR07F resume variables before a fresh disposable run; do not redeploy a failed attempt without diagnosis. A new remote site consumes a Docker network; check capacity first.

```powershell
$env:MCEL_GLR07F_REMOTE = '1'
try {
    python -m pytest -q -s --confcutdir=tests tests/test_great_library_reference_site.py -k live_remote_reference
} finally {
    Remove-Item Env:MCEL_GLR07F_REMOTE -ErrorAction SilentlyContinue
}
```

Expected live gates: `PASS_LOCAL_REFERENCE` and `PASS_REMOTE_REFERENCE`. The remote harness stops the disposable site while retaining volumes. Prior GLR07 live evidence is historical; the new external binding requires these fresh gates. No live Docker or Coolify test was executed during GLR08 patch construction.

## Reverse merge

Complete the existing unified merge if necessary, review and commit only intended changes in Main Computer, and verify the independent Backend-Frontend checkout includes its runtime contract. After the live gates pass, fetch the unified Main Computer branch into the primary repository and fast-forward only if the primary branch is clean and is an ancestor. If the primary has diverged, integrate its latest committed changes into the unified branch first and retest. Do not reset, force-push or copy private runtime state. Register the external package again in the primary installation using the CLI above; its binding is intentionally not transferred by Git. Run `python -m main_computer.mcel_acceptance_runner --app web-studio --check` in the primary installation. The primary repo need not contain or be adjacent to the runtime source. Keep MCGLUnified until the new primary installation and any needed data have been independently verified.
