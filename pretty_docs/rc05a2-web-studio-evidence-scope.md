# RC05A2 — Exact Web Studio evidence applicability review

Scope: the six FA06/FA07/FA10B/FA11 functional proofs reported stale by RC05A run c3693e06dba94ff595c1621393a7337f. This is not a new execution receipt or release certificate.

## Audited transition

Baseline: `main_computer_test-20261208-144554.zip`. Destination: `RC05A2-current-source.zip` (the five-file targeted export; its policy file matches the baseline). SHA-256 values are computed over the original ZIP entry bytes. No normalization or regeneration of original receipts is performed.

| Path | Baseline SHA-256 | Destination SHA-256 |
| --- | --- | --- |
| `main_computer/mcel_web_studio_application.py` | `d446e2aca21ad817bb50d1f9794bc09de877d55934a77a38f0b68756fddc88b9` | `186f64e445daae4354eb31fc5470a2fc57bd48a52ebbe517220e1e916f579fce` |
| `main_computer/web_studio_coolify.py` | `ABSENT` | `3fa95b9ea8d406b7d3a0f224e2a58d3319b10b7751bec61cec7af82519121909` |
| `main_computer/web_studio_publishing.py` | `7542c424dc2659c52f42a8dbfca7e5d7d95b22201b2eecddf6a01a9623cc12a2` | `cb231728168fbab7f7fa828bc6b1a214040574772d87f645b5d1329a62454f6f` |
| `main_computer/web_studio_remote_release.py` | `7d914c5c00a9019c37fce1f44004bb92e5cc6ca9237cb74e27186802d002ecde` | `3565bb2e532c351b356f771fcc7ffda79175c159faf250713890c3e7c4ebe5d2` |

## Findings

- FA06/FA07 starts from nearly all Python files under `main_computer`, plus test and runner dependencies. FA10B and FA11 extend that scope. None of the six targeted financial proofs was found to execute the reviewed Web Studio rendering, publication or release operations. The Testnet readiness runner directly constructs a separate financial controller, without running an ORG service or paid work.
- `mcel_web_studio_application.py`: the only source difference is the `configure-controller` to `discover-controller` intent substitution. The renderer is selected through the Web Studio application branch of `viewport_route_dispatch.py`.
- `web_studio_remote_release.py`: replaces legacy SSH observation with refusal and adds DNS pinning to website HTTPS observation. No financial authority change.
- `web_studio_publishing.py`: replaces SSH publication with a bounded Coolify resource create/update/start/restart/reconciliation path. The routes invoke it only for explicitly selected website publishing/visit operations. It reads controller state, writes website configuration and publication receipts, and makes real remote requests when publication is invoked. It is not globally side-effect-free.
- `web_studio_coolify.py`: new module imports existing registered controller and Coolify client authorities. Its module-level declarations define configuration, constants and functions; deployment operations are invoked from Web Studio publication/discovery. Resource selection, DNS, artifact and ownership checks are within those operations. This review does not certify remote service isolation, resource placement, secrets handling or deployment behavior. Existing deployment/controller/auth/financial modules remain conservative dependencies.

## Disposition

Add exact directed source transitions to the existing `tools/fa12_evidence_scope.py` comparison, separate from legacy validator transitions. Match both endpoints including explicit absence for the newly added module. Changes to another version, removal, reverse transition, shared authority or any unclassified module remain blocking. Existing policy for other paths is unchanged. The evidence comparison returns `EXACT_REVIEWED_APPLICATION_REVISION` for each admitted path. Original receipt manifests and hashes remain unchanged. No live execution, publication or signing is authorized by this policy.

The baseline export is not itself the original historical receipt. Actual receipt predecessors and current source bytes must match the reviewed endpoints; any mismatch fails closed and requires review. Do not extend the map based on filenames alone. This is scoped source equivalence, not original-run hash equivalence or deployed candidate certification. All existing release provenance, freshness, application acceptance and deployment requirements remain in force.

## Validation

The exact archive transition and all three full manifest builders passed a local read-only equivalence check (FA06/07: 680 to 681 paths; FA10B: 691 to 692; FA11: 690 to 691). Targeted regression suite: 36 passed, including original evidence-scope and acceptance validators. Actual Windows historical reports were not available in the source export. Run RC05A against the actual reports after applying this patch; inspect `functional_gaps` if any proof remains blocked. Do not rerun the six financial acceptance campaigns solely because of a scope mismatch.
