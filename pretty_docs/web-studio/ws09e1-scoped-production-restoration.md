# WS09E1 — Scoped production historical restoration

Follow-up to [WS09E revision parity audit](ws09e-revision-parity-audit.md) and [WS07 Revision Control](ws07-revision-control.md). The operator's read-only audit of `hub-site` established that the registered, unlocked repository is the running Main Computer checkout, with production writes admitted and `runtime/websites/hub-site` as the resolved website prefix. The preexisting kind-only installation guard refuses `restore_historical_file`; the audit did not perform a live restoration.

## Authority and effects

Keep `INSTALL_INTENTS` unchanged. Only `restore_historical_file` with an explicit website context resolved by the existing `website_scope.resolve` may gain the exception. The repository must be the actual Main Computer website root's containing installation repository (`service.main_root`); no grant is made to a separate source checkout. Both the exact destination and the historical source must be within the same canonical `runtime/websites/<site>/` prefix. The server records `website_site` in the immutable approved plan, covered by the existing plan digest. An installation-scoped plan cannot be executed by dropping or changing the website query. Arbitrary request fields cannot create the binding.

The same authorization guard governs reservation, worker admission, final file replacement and interrupted-operation reconciliation. The worker resolves the website again under the existing website mutation authority. Recovery checks the persisted scope and literal direct paths without requiring the possibly relocated destination to be present. Existing repository/version/lock checks, exact historical commit/blob observation, path safety, dirty-destination refusal, stale content/index/config refusal, same-volume exclusive publication, original backup, journal and idempotency remain. The already audited incumbent hook may be inspected for scoped restoration; it is not executed. Unknown hooks and unsupported Git content conversion remain refused. No branch switch, repository-wide restoration, compensating commit, implicit commit, index mutation, push, or new registry/API is authorized by this change.

## Verification

On disposable repositories only, the WS09E1 suite covers successful production-equivalent scoped restoration, unchanged HEAD and index, preserved unrelated staged/working files, scope stripping/rebinding and cross-scope/path traversal refusals, lock/stale content refusal, refusal of previously unscoped plans, new nested repository refusal at admission and after reservation, interrupted recovery and incumbent/unknown hook policies. The actual production installation and website were not mutated. The hosted acceptance gate remains open; real production Git attributes and other repository policies may impose additional existing restrictions.

The prior audit's remaining reversal, whole-site selection, repository-wide push and hosted-shell decisions are not changed by this patch.
