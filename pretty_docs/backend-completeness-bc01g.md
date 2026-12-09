# BC01G — Complete composition suite

BC01F2 is the baseline. This patch implements COMP04–COMP07 together in the existing BC01D lab and BC01E coordinator. It does not add candidate probes or authorize production admission. Existing COMP01–COMP03 and their evidence are retained. No new image or SDK dependency is introduced; exact resolved IDs remain in the reports. If a previously qualified image is no longer cached, the run blocks unless `--pull` is explicitly supplied.

## Run

From the repository root:

```powershell
$tests = Get-ChildItem tests/test_backend_completeness*.py | ForEach-Object { $_.FullName }
python -m pytest -q --confcutdir=tests $tests --junitxml=runtime/reports/backend-discovery/BC01G-unit.xml
python -u -m tools.backend_completeness_bc01e compose --new-tranche
python -m tools.backend_completeness_bc01e catalog
```

`compose --new-tranche` selects all four BC01G compositions; the default `compose` command checks the full seven-composition catalog and retains complete current-contract passes. `compose --all` forces every composition. `sweep --new-tranche` retains its BC01F candidate meaning. All four use the existing host and daemon free-space guards, per-experiment image budget, bounded containers, internal networks and exact-label cleanup. Failures continue to the next experiment unless the safety stop is triggered. The new composition report revision is BC01G. Reports remain under `runtime/reports/backend-discovery/BC01D` and `BC01E`.

## Contracts and scope

- COMP04: seed RDF, derive graph and vector identities from actual RDF query, independently resolve and check relationship and cosine ranking, repeat after abrupt restart of all three stores, mutate vector revision, reject the inconsistent representation and reconcile. Deterministic vectors are not model embeddings. This is a bridge-level consistency test, not a cross-database transaction guarantee.
- COMP05: issue a read-scoped OpenBao dev token; verify write denial; submit missing, invalid and valid credentials to an explicit gateway holding separate NATS credentials; independently consume the actual durable event and commit SQL result; revoke the token and prove rejected submissions cannot increase the stream count or change the committed SQL row. No production credentials, direct client broker access, concurrent revocation guarantee or general authorization certification. The gateway/worker are experimental adapters, not production code.
- COMP06: MQTT QoS 1 publication, actual Node-RED MQTT input and flow-local transformation/deduplication, Prometheus scraping of the metric endpoint, independent PromQL evaluation of the first and final values. Duplicate event and distinct second event produce exact counts and transformed values. Deduplication is flow-local and in memory; no production device authorization or exactly-once guarantee.
- COMP07: actual binary artifact with digest and SQL metadata; quiescent single-writer logical recovery point; independent SeaweedFS fetch and PostgreSQL dump staged together; encrypted Restic backup with a recorded snapshot ID; drop only the disposable SQL table, delete only the disposable artifact, erase staging copies; restore into a separate empty labelled volume and rehydrate the actual SQL dump and bytes; independent verification against the original digest, identity, length and bytes. No production or host files are touched. Not a concurrent distributed atomic snapshot.

All managed bake-ins, license and security review, and production authority admissions remain separate. Local source/test verification does not establish live Docker success.

### BC01G1 — COMP06 correction

The original MQTT broker config ID and hostname were both `mqtt`. Node-RED 4.0.9 `Flow.start` treats config-property values matching config-node IDs as dependencies (except `id`, `wires` and `_users`), so this fixture contained a circular self-dependency. The config ID is now distinct from the hostname. The experiment uses a fresh nonce-scoped MQTT topic and a retained readiness marker on the same subscription, independently verified through HTTP before the non-retained measurements. The readiness marker cannot mutate measurement metrics. Duplicate processing is checked before the second measurement, and each metric mismatch has a distinct fixed diagnostic code. The original four functional gates and cleanup remain mandatory. No new images or production changes. Retest only COMP06 with `python -u -m tools.backend_completeness_bc01e compose --candidate comp06`.
