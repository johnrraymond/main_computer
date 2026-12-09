# BC01I — BC01H corrective qualification pass

This patch is based on the cumulative BC01H sources and the 20261207T231526Z-8a24a157f5 sweep. It is an isolated qualification-harness correction, not deployment or release admission. All earlier successful local evidence remains in place. No production data, containers, volumes or images are removed.

## Corrections

- Garage v1.1.0 uses a scratch image with `/garage` as the command. Explicitly select that executable for both service and independent CLI calls.
- Kopia v0.20.1 installs its executable at `/bin/kopia`, not `/app/kopia`. Verify a fresh successful connection before testing the incorrect password.
- Nakama v3.25.0 rejects identical access-token and refresh-token signing keys. Use distinct fixture-only values.
- Godot JSON parsing does not preserve integer Variant types. Compare the saved state and the expected state in the same JSON-decoded representation. The exact coordinates and nonce remain mandatory.
- Gazebo Harmonic prints model/world identifiers and bracketed headings before the coordinate rows. Parse the documented XYZ row and require exactly three finite numeric coordinates.
- Home Assistant: an HTTP 401/403 response may have a non-JSON body. Require the denial status before ignoring that body, and independently require unchanged authorized device state. A 2xx response to the negative test still fails.
- Keycloak: create complete fixture user profiles without disabling profile validation or reducing role/negative authentication requirements.
- Blender: include additional native libraries, a compatible NumPy version and a build-time import check. The live import and full mesh/render workload still require verification.
- Prefect: set the remote API URL before importing Prefect; the worker exit still needs live verification.
- Windmill, SearXNG and GYOTO: separate assertion sites or attach fixed diagnostic codes without changing expected functional results or tolerances.

The SDK build and service startup paths now retain sanitized diagnostic classifications and numeric HTTP assertion statuses. No arbitrary response text, credentials or raw logs are persisted. Other unresolved cases are not asserted fixed merely because their diagnostics were enhanced.

Source checks: exact Garage v1.1.0 Dockerfile; Kopia v0.20.1 tools/docker/Dockerfile; Nakama v3.25.0 server/config.go; Gazebo Sim 8 model-command documentation; Godot JSON documentation. Keycloak user-profile and Blender library changes are compatibility corrections to verify on the next run, not confirmed runtime root causes.

## Execution

From the repository root:

```powershell
$tests = Get-ChildItem tests/test_backend_completeness*.py | ForEach-Object { $_.FullName }
python -m pytest -q --confcutdir=tests $tests --junitxml=runtime/reports/backend-discovery/BC01I-unit.xml
python -u -m tools.backend_completeness_bc01e sweep --new-tranche --pull
python -m tools.backend_completeness_bc01e catalog
```

The ordinary tranche sweep retains prior passing cases and retries failed/blocked/unexecuted ones. It still reports the eleven unimplemented contracts explicitly. It does not grant the opt-in for vLLM, lower the 20 GiB host/disk reserve, increase the image budget, prune images, or invoke production workloads. FoundationDB and Directus should now have a chance to run, subject to the original safety gates.

## Verification and limits

214 cumulative local pytest tests passed on the reconstructed source, including 17 new cases. Docker is unavailable in the patch construction environment. Live backend behavior is not certified. Eleven candidate fixtures still remain unimplemented; this patch does not claim to complete the catalog or close any W01–W80 weakness. No changes to the seven composition workloads.
