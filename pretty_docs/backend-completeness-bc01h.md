# BC01H — Consolidated remaining qualification tranche

Baseline: BC01G1, 33 candidate local PASS observations, seven composition PASS observations, 157 prior regression tests (user's accepted baseline, not rerun here). No production change or admission is authorized.

BC01H adds 31 workload implementations and keeps 11 outstanding contracts explicitly unimplemented. All 42 original outstanding candidates are selected by `sweep --new-tranche`; the 11 unimplemented entries remain in `not_implemented`, and the aggregate result cannot be PASS while they remain. The original proposed contracts remain in the catalog for comparison with the narrower executable check lists. The new checks are local experiments; they do not qualify every feature of the original proposed platform contract. No newly added live workload has been executed by the patch author.

## Usage

From the repository root:

```powershell
$tests = Get-ChildItem tests/test_backend_completeness*.py | ForEach-Object { $_.FullName }
python -m pytest -q --confcutdir=tests $tests --junitxml=runtime/reports/backend-discovery/BC01H-unit.xml
python -m tools.backend_completeness_bc01e catalog
python -u -m tools.backend_completeness_bc01e sweep --new-tranche --pull
python -m tools.backend_completeness_bc01e catalog
```

The sweep runs sequentially, retaining complete current PASS evidence on subsequent default runs. `--candidate <id>` can retry a specific workload. `--all` requests repeats. Reports remain under existing BC01D and BC01E report directories. BC01H identifies its workload revisions within those reports. `--new-tranche` for compose retains BC01G behavior. No old composition or candidate check is removed.

## Limits and operating scope

- Existing 20 GiB minimum free-space checks on host and Docker filesystem, 4 GiB distinct image-footprint guard per experiment, one CPU per container, per-container memory/PID bounds, and label-scoped cleanup continue to apply. These are admission checks, not guaranteed disk reservations or a cumulative download quota. SDK dependency acquisition may need substantial time and storage; downloaded images/build caches are retained. No automatic pruning. Do not override guards indiscriminately.
- Only disposable named volumes and the private internal experiment network are used; no host mounts, Docker socket, real physical devices, published ports, host-network access, or production services. `--pull` permits requested image and SDK dependency acquisition; image references and direct SDK pins are not a complete supply-chain audit. Some images use mutable tags. Versions and topology have not been validated live. A missing dependency is blocked rather than counted as a pass.
- vLLM is opt-in (`MC_BC01H_VLLM_CPU=1`), with a CPU image and a synthetic local model; normal disk/image constraints still apply. Do not set this during a broad sweep unless explicitly choosing the CPU inference workload and reviewing its resource budget. Ollama also uses a locally generated synthetic model rather than external weights. No inference quality claim.
- Langfuse uses a compact v2 trace fixture, not v3 platform certification. Jaeger query authorization is enforced by a separate fixture gateway; the internal Jaeger API is not independently authenticated. Keycloak uses an independently checked signed JWT and realm-role permission; session revocation tests refresh-token rejection, not instant invalidation of offline access tokens. Headless simulation, virtual instruments and disposable single-node storage are not physical-device or high-availability certification. The separate FDB and Directus experiments do not replace or recertify the deployed incumbents. Gofer's existing Email acceptance is not automatically invoked and no mail is sent by BC01H.

## Outstanding implementation

The eleven unimplemented candidates are Activepieces, Supabase, Appwrite, Nhost, Ceph, Guacamole, Kasm, Selkies, Authentik, Headscale and Gofer. Candidate-specific blockers are recorded in the catalog. In particular, a disposable multi-service topology, independent client verification, graphical input/video testing, network isolation and appropriate existing incumbent evidence must not be replaced with startup-only tests. The exact original qualification contracts remain available.

## Verification

Local tests exercise orchestration, catalog scope, failure/blocked handling, fixture source syntax and existing regression behavior; they do not establish that the new images, dependencies or runtime APIs resolve and work together. Live Docker qualification is required for each workload. No candidate is automatically promoted.
