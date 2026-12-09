# BC01J — Targeted final migration candidate retest

Scope: SearXNG, Blender and Directus only. All previously recorded qualifications and composition evidence are retained. Other candidates remain deferred, not disqualified. No production changes, managed certification, promotion or weakness closure is authorized.

## Evidence and corrections

- SearXNG BC01I `SEARXNG_RESULT_MISMATCH`: fixture engines used plain HTTP without enabling it. SearXNG documents HTTPS-only defaults and per-engine `enable_http` (https://docs.searxng.org/admin/settings/settings_engines.html). Enable HTTP only for the two disposable internal upstreams; verify configuration readiness via `/config`, require independently observed distinct upstream requests and matching results, retain upstream failure and isolation checks. Exact runtime cause remains subject to retest because the upstream failure evidence was absent in BC01I. The existing mutable image tag is retained; the immutable resolved ID is recorded. No public search provider is contacted.
- Blender BC01I `PROBE_ASSERTION_FAILED`: the SDK built successfully and the runner received a zero exit status but the last line did not match the required marker. Native output following a Python print is a plausible explanation. Scope the correction to Blender: unbuffered client, exactly one standalone completion record anywhere in stdout, zero exit required, explicit successful operator results and artifact checks, independent imported geometry and native render checks. No common marker acceptance rule is weakened. Invalid native input must be rejected or cancelled.
- Directus BC01H `DNS_FAILURE`: service exited with code 1 before collection creation. The old fixture starts Directus immediately after PostgreSQL creation, without authenticated database readiness. Require an independent authenticated TCP SQL query before Directus launch, retain admin login readiness and all existing collection/permissions/restart checks. The original server exit cause remains unconfirmed. No incumbent database or deployment is contacted.

## Execution

From the repository root after applying the patch:

```powershell
$tests = Get-ChildItem tests/test_backend_completeness*.py | ForEach-Object { $_.FullName }
python -m pytest -q --confcutdir=tests $tests --junitxml=runtime/reports/backend-discovery/BC01J-unit.xml
python -u -m tools.backend_completeness_bc01e sweep --candidate searxng --candidate blender --candidate directus
python -m tools.backend_completeness_bc01e catalog
```

The targeted sweep uses existing images by default. Add `--pull` only if a required image is missing. Existing reserve and image-budget checks remain unchanged. No automatic image eviction. No full-tranche retest required.

## Verification

230 cumulative tests passed against the source reconstructed from BC01 through BC01I plus the targeted changes. Python compilation passed. Docker is not available in the patch-building environment; live functional confirmation remains required.
