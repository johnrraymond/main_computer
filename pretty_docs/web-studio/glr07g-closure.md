# GLR07G — Great Library packaged runtime qualification

Status: **Runtime integration qualified in the demonstrated scope; final candidate and local reference browser evidence pending.** No new production implementation is required by the audit. This ledger supplements the WS acceptance ledger, not a replacement for the existing Web Studio or Mother authorities.

## Governing contract

Great Library 0.9.0 is a packaged application runtime, selected as `{ "runtime": "great-library" }` in the existing saved composition. The external `great-library-runtime` package (originally discovered as a sibling; explicitly registered under [GLR08](glr08-external-runtime.md)) owns the OpenAPI v1 contract and implementation. Without that package, selection is configuration only and deployment is refused. The original React applications are not prerequisites. Publication, catalogue, assets, identity, commerce and entitlements remain a single cohesive backend. Only Great Library alone (without custom runtimes or CMS) is provisionable in `local` or `remote-prod`; `dev` is not admitted. The website gateway reserves `/api/v1`, enforces the 12 MiB edition request and 8 MiB asset response bounds on their admitted routes, and refuses internal and monetary-write routes. Operator and financial settlement authority are not transferred to a website.

Each independent website owns its runtime identity, private PostgreSQL, asset and fence volumes. Local provision uses the existing Docker publisher; remote provision uses the existing Coolify API through the registered Mother controller, with bounded package delivery. Verified frontend republication preserves remote identity and backend/storage declarations. Source upgrades, topology changes, mixed compositions, destructive retirement and production commerce are not admitted by this qualification. The older GLR06F2A adoption-only adapter is a separate path; its live lifecycle is not newly certified here.

## Operator-reported historical live evidence

These are references to console results supplied by the operator, not newly executed deployment tests or independently inspected JSON reports. Paths below are relative to the unified Main Computer repository.

| Gate | Witness | Disposition |
| --- | --- | --- |
| GLR07D | `runtime/reports/great_library_runtime/GLR07D-8091324045954305805d59fea619c4fe/report.json` | `PASS_LOCAL_PACKAGED_RUNTIME`, 1 passed in 90.31 s; two sites, isolation, signed publication, stop/start continuity and cleanup |
| GLR07E | `runtime/reports/great_library_runtime/glr07e-8602b0b01b4a45ce/resume-80e84af7461646e1b723b198e27a4c68.json` | `PASS_REMOTE_PACKAGED_RUNTIME`, 1 passed in 186.99 s; same-resource frontend republication, identity and publication continuity, stop with volumes retained |
| GLR07F1 | `runtime/reports/great_library_runtime/glr07f-e5bc8c2d75644c87/reference-resume-ae8b804a317d4637bd7812fb910deddb.json` | `PASS_REMOTE_REFERENCE`; browser signed publication and anonymous verified text retrieval; same-resource frontend correction |
| GLR07F local browser | No successful console result supplied in the reviewed exchange | Not established; run the local reference gate or supply its original report |

GLR07E initially encountered Docker address-pool exhaustion before container startup. Removing eleven explicitly identified obsolete acceptance services using registered Mother API credentials restored network allocation. No backend correction was necessary. This is a host capacity/maintenance obligation, not proof that all future deployments have sufficient address capacity. GLR07E1 added `tools.mother_state register-coolify --network testnet --controller coolify-b --repo <source-repository> --write` to import one verified controller; source and destination registries are independent, and token rotations must be coordinated. GLR07E3 and GLR07F1 resume only an explicitly admitted existing receipt; they do not replay unknown mutations or create a replacement backend. See the tranche documents for exact safety boundaries.

The remote reference failure was traced to the browser's absolute wall-clock check: the estimated offset was +142 seconds. GLR07F1 preserves signed expiration consistency and type validation while the backend database enforces expiration and one-time use. It does not synchronize the OS clock or weaken signature verification. Actual wallet-extension interoperability was not part of the disposable signing-provider test.

## Synchronized source review (2026-12-12)

Reviewed `main_computer_test-glr-unified-main-20261212-174620-597572Z.zip` and `main_computer_test-glr-backend-frontend-20261212-174556-461068Z.zip`. The merged requirements include both GLR additions and RC05B9B4F successor contracts; the four GLR07F1 files match the delivered patch byte-for-byte. The captured local package/gateway digest is `c57f61d84f21bb9983b150b9fa00b1ceec254318da0c78f89664963ca4715e61`, matching the earlier verified GLR07E runtime witness. This is package identity, not whole-repository candidate certification. The Main Computer archive inventory reports HEAD `b4a2f41515a7c427f8a5970815e55ef4e0a23e16` (pre-merge), with working-tree export semantics; verify merge completion before committing closure. Backend-Frontend HEAD is `ea06e6a7d6228ab8a721e0a5c6b8ab1740349266` with working-tree export semantics. Uncommitted changes in the primary source checkout were not part of the earlier merge. The referenced WS10 closure file was absent from this export; verify it separately in the primary repository.

The post-merge focused regression on these exported files (before GLR07G enrollment) passed 100 tests, 4 live selectors deselected, in 42.20 s. No live deployment was rerun. Run from the unified Main Computer checkout after applying GLR07G:

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_great_library_runtime_selection.py `
    tests/test_great_library_runtime_contract.py `
    tests/test_great_library_runtime_provision.py `
    tests/test_great_library_runtime_remote.py `
    tests/test_great_library_reference_site.py `
    tests/test_mother_coolify_registration_cli.py `
    tests/test_great_library_web_studio_lifecycle.py `
    -k 'not live_disposable and not live_coolify and not live_local_reference and not live_remote_reference'
```

The central runner gains one isolated `web-studio.acceptance.packaged-runtime-admission` contract, with explicit non-live selectors for selection, missing-package refusal, namespace collisions and gateway route refusal. It deliberately does not require a sibling backend checkout in the general Main Computer application acceptance runner. Full package-dependent tests above remain mandatory for the unified integration and are not silently skipped in that suite. The five inherited Web Studio contracts remain unchanged. The new exact binding passed 17 tests with the sibling checkout temporarily absent, through the existing runner execution function using `--confcutdir=tests`; no live selectors were run. The initial 21-test enrollment check passed with both repositories present. Run the canonical app-scoped acceptance command independently:

```powershell
python -m main_computer.mcel_acceptance_runner --app web-studio --check
```

A passing isolated runner report is not live certification. Local browser reference acceptance (if no earlier passing report exists) remains:

```powershell
$env:MCEL_GLR07F_LOCAL = '1'
try {
    python -m pytest -q -s --confcutdir=tests tests/test_great_library_reference_site.py -k live_local_reference
} finally {
    Remove-Item Env:MCEL_GLR07F_LOCAL -ErrorAction SilentlyContinue
}
```

Close the bounded integration after recording the local reference result and fresh repository-bound acceptance. Do not create another remote deployment merely to repeat the historical success; a new release certification, if requested, must bind fresh evidence to the actual candidate. Production settlement, mixed runtimes, package migration/upgrades, destructive retirement, real wallet-extension behavior and security/load certification are future separate objectives, not implied by closure.
