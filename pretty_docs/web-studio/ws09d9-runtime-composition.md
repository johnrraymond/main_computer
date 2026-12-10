# WS09D9A — Runtime composition foundation

Status: runtime declaration backend and disposable execution harness. This is not a certification of production deployment of arbitrary backend programs. WS09D8 Blog/CMS and website publication authorities remain separate and unchanged within their previously certified scope.

## Canonical contract

`builder.json` is the single authority. The existing `configure-backend` operation admits either the incumbent five-field singular declaration or the new composition shape. The new shape has exactly one top-level key in the operation payload's `config` object:

```json
{
  "runtimes": [
    {"runtime":"fastapi","base_path":"/api/python","entry":"backend/python/app.py","capabilities":["api"],"routes":[{"method":"GET","path":"/api/python/health","name":"Python health","source":"backend/python/app.py"}]},
    {"runtime":"node-express","base_path":"/api/node","entry":"backend/node/app.js","capabilities":["api"],"routes":[{"method":"GET","path":"/api/node/health","name":"Node health","source":"backend/node/app.js"}]},
    {"runtime":"worker","base_path":"/api","entry":"backend/worker/job.py","capabilities":["jobs"],"routes":[]}
  ]
}
```

Each runtime owns its entry, capability selections and route declarations. Empty `runtimes` means no application backend. Worker is a non-HTTP role; its base path has no routing effect. At most one declaration per supported runtime kind is admitted for the current checkbox interface. This is not a general multi-instance orchestrator. Explicit route ownership is validated conservatively across methods, case-insensitive path shapes and parameter segments; backend source paths must be private under `backend/`. Duplicate routes, conflicting runtime ownership and reserved website routes are rejected. Capability selection is not implementation or readiness evidence.

The existing runtime GET returns `runtime_composition` (format, runtimes, execution, publication_blocked) in addition to the existing `config`. Legacy configurations remain unchanged until an explicit save. Conversion removes the competing legacy keys and preserves other backend fields, builder sections and CMS state. An older singular-config writer cannot silently flatten a composed configuration through the shared save authority. Removing every runtime is an explicit composition edit, not a resource teardown.

## Execution boundary

The incumbent runtime controls were configuration-only, not a general executor for Python, Node or worker programs. The canonical publication planner and shared publisher therefore refuse a nonempty new composition before deployment rather than publishing a frontend and falsely claiming that its application backend works. Empty compositions and legacy declarations retain existing publication behavior. The UI should distinguish declared runtime selection from executable and verified status. No production router, image builder, arbitrary code executor, credentials, storage provisioning or new deployment transport is introduced in this tranche.

## Harness

`tests/test_mcel_web_studio_ws09d9.py` verifies the real runtime route, all checkbox combinations, revision checks, preservation, refusal of conflicting routes and publication admission. Its opt-in Docker test uses the established local-daemon-only acceptance helper. From the saved three-runtime declaration it builds fixed disposable FastAPI, Express and Python worker test sources in distinct containers. The worker must read distinct nonce-bearing HTTP witnesses from both concurrently running API processes. This is an actual process test, not a production source deployment or mock success. No public ports, user source, host mounts, persistent volumes or Coolify calls are used. The test may download base images and pinned direct dependencies. Cleanup targets its unique Compose project and locally built test images, not the daemon or unrelated workloads. Build cache may remain.

```powershell
$env:MCEL_WS09D9_DOCKER = "1"
python -m pytest -q -s --confcutdir=tests tests/test_mcel_web_studio_ws09d9.py --junitxml=runtime/reports/web-studio/WS09D9-runtime-composition.xml
```

The next execution gate must connect admitted private backend artifacts, route dispatch and independent service lifecycle to the existing publication authority. Only after actual execution and verification should the production composition guard be lifted. Do not use the fixture's source generator as a production executor. No changes to existing production websites are needed.
