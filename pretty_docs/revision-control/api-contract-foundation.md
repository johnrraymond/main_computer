# Revision Control — independent API contract foundation

REVCTRL-02A2. Design proposal for implementation review; no production code or route registration. Read after `requirements.md`, `service.md`, `oxfxm-features.md`, `api-replacement-matrix.md`, and the atomic ledgers. Those establish the why and coverage; this establishes the common request/effect contract. Paths in the ledgers are now normalized to explicit repository scope; the older matrix's unscoped families are shorthand, not permission to use global selection.

## Domain and integration boundary

The logical domain is `/revision`; the sole physical HTTP mount is `/api/revision` (singular), as decided by REVCTRL-02A3 `route-namespace-audit.md`. Preserve existing exact `/revision`, `/revisions`, `/revision-control` snapshot pages and `/api/revisions/*` APIs. All HTTP examples below use the physical mount. Initial transport supports GET/POST only; `transport-contract.md` binds legacy logical verbs and event polling. No public alias or bypass. Standalone `/applications/revision-control` remains a separate future MCEL route. Runtime namespace/authentication gate N01–N12 is required before certification.

The service owns all revision execution. No imports of `GitToolsService`, legacy Git route handlers, semantic adapters or browser-global state. Do not wrap the incumbent generic panel runner. Git executable, existing patch harness, independent credential facility, system logging, established Gitea service and authorized filesystem facilities are legitimate shared infrastructure. Audit actual ownership before reuse. New service must be runnable in an isolated repository with legacy Git Tools removed. The existing Git Tools remains frozen during development. All write testing targets disposable repositories and disposable remote namespace; production writers cannot share ownership until an explicit cutover or proven common locking authority. No changes to editor save fences or system snapshots.

## Resource identities

| Resource | Identity and required evidence |
|---|---|
| Repository | Server-issued stable `repository_id`; canonical worktree root, Git common directory identity, worktree identity, registered scope, current HEAD/ref and capability. A path is evidence, not authorization. An uninitialized candidate is distinct from a proven worktree. |
| Project | `project_id`, user-visible name, repository binding, role (Main Computer vs independent), active/archived, locked, configuration version. Archive is a registry operation; never delete repository files. A project may be enrolled before Git initialization. |
| Ref | Fully qualified ref name, exact expected OID or explicit unborn state; detached state represented separately. No implicit current branch at mutation time. |
| Path selection | Explicit normalized repository-relative paths; expected content/index state; directory selection resolves to exact file set before approval. Reject escape, pathspec expansion, nested repo ambiguity, symlink/reparse escapes and unauthorized members. Handle rename endpoints and deleted paths as typed entries. |
| Group | Stable `group_id`, repository, explicit object/path membership, owner, permitted consumer scopes, policy revision, remote binding. A group is not a repository or a privilege grant. |
| Revision | Immutable commit OID plus path at that revision; content digest and format. History queries must be scope-filtered. |
| Remote | Repository + remote name, fetch/push URL (redacted), target ref, credential reference not secret. Service identities must not be inferred from strings supplied by untrusted clients. |
| Plan | Opaque `plan_id`, typed intent, actor/scope, complete resolved effects, expected state, digest, expiration and approval status. No shell string or arbitrary command list. |
| Operation | Opaque `operation_id`, actor/scope, kind, durable idempotency key, plan identity, lifecycle, ordered events and receipt. |
| Patch/recovery artifact | Stable ID, format, digest, authorized repository/target and manifest. No arbitrary read-file endpoint. |

The authenticated actor is resolved by the server. Consumer context may narrow authority but cannot grant itself additional authority. Caller-provided `repository_id`, group or object reference must be looked up and authorized; never trust caller-supplied absolute roots, `allow_mutating_actions`, `blocked_paths`, Git executable or credential values as authoritative. Read operations also enforce permissions.

## Common contract

Read endpoints are demand-driven and independently callable. GET must never initiate a worktree mutation, network push, implicit fetch, service startup, credential enrollment, full cross-workspace inventory or mutation approval. A requested expensive read may return a scoped job if needed; no unrelated work. For status, return explicit freshness and `observed_at`; cached divergence is not live remote proof. Bound pagination for history, changes, event logs, inventory; use stable cursors tied to scope and observed version. Reject invalid scope rather than silently falling back to Main Computer.

Plan creation is logically nonmutating with respect to repository, editor content, Git configuration and remote. Persisting a plan record or evidence report is permitted. Return exact predicted changes and the evidence required to approve; no preview = execution. Plan execution must reauthorize, re-resolve resource identities, recheck current state, acquire necessary ownership and compare expected state before mutating. Use typed resources/actions; never forward raw Git/shell arguments from the API. Confirmation cannot authorize paths/remote/commands not in the plan. Policy-triggered operations use versioned standing authorization instead of interactive approval but go through the same validation.

Illustrative contract (field names are proposed, not installed):

```json
{
  "repository_id": "repo-example",
  "expected": {"ref": "refs/heads/main", "head_oid": "<observed oid>", "state_token": "<opaque observed state>"},
  "selection": [{"path": "docs/chapter.docx", "content_digest": "<digest>"}],
  "mode": "selected_set",
  "message": "Revise chapter",
  "identity_ref": "<authorized identity>"
}
```

`POST /api/revision/repositories/{r}/commits/plans` returns a plan with `plan_id`, `kind`, `scope`, `expected`, `effect_summary`, `selected_paths`, `blockers`, `approval_required`, `expires_at`. The state token must cover the actual facts necessary for this method (e.g. HEAD, selected content, index, policy and repository lock); it is not an assertion that one HEAD hash protects all state. A denied or stale plan returns concrete reason and refreshed evidence if permitted. `POST /api/revision/repositories/{r}/commits` takes `plan_id`, `approval` and `idempotency_key`, and returns a durable operation identifier, not a fake success. Idempotency keys are bound to actor, scope, kind and canonical payload digest. Repeated same key and inputs return the same operation; conflicting reuse is refused. Other destructive/remote operations follow the same pattern. `/plans/{p}/execute` is a typed plan executor, not a generic Git endpoint; no raw commands. Read evidence can be synchronous.

| Status | Semantics |
|---|---|
| 200 | Completed read or verified synchronous result |
| 201 | Created durable resource |
| 202 | Accepted durable operation, not completed work |
| 400 | Malformed or invalid input |
| 401/403 | Unauthenticated / scope or operation denied |
| 404 | Unknown resource within caller's visible authority |
| 409 | Conflict, busy, incompatible state or idempotency mismatch |
| 412 | Stale expected state or expired plan |
| 422 | Semantically blocked operation (e.g. safety policy, no HEAD, unsupported format) |
| 503 | Required dependency unavailable |

Response errors contain stable `code`, safe `message`, `retryable`, `resource_id` and permitted `evidence` or `operation_id`. Proposed codes: `SCOPE_DENIED`, `REPOSITORY_NOT_PROVEN`, `PARENT_BOUNDARY_AMBIGUOUS`, `HEAD_MISSING`, `STALE_PLAN`, `LOCKED`, `BUSY`, `UNRELATED_INDEX_ENTRIES`, `SECURITY_BLOCKED`, `SCANNER_UNAVAILABLE`, `UNAUTHORIZED_OUTGOING_HISTORY`, `REMOTE_REJECTED`, `DEPENDENCY_UNAVAILABLE`, `RECOVERY_REQUIRED`. Do not send raw subprocess output by default; redact or restrict logs. Existing snapshot artifacts may contain sensitive contents; authorized access only.

## Operation state machine and safety invariants

Proposed operation states: `accepted`, `running`, `cancel_requested`, `succeeded`, `failed`, `canceled`, `partial`, `recovery_required`. Terminal success requires a witnessed effect. Cancellation after a point of no return reports the actual committed effect, not a false rollback. A process interruption may leave an unknown outcome: reconcile Git refs/index/content and remote evidence before retry, never assume failure means no mutation. Persist intent and progress before irreversible boundaries. Each per-file commit in sequential mode has a separate effect receipt; retry only unfinished steps. Partial archive/removal, patch restore, composite provision/push, and remote failure after local commit must be visible. Durable artifacts and reports under established `runtime/reports` conventions (no manual JSON download requirement).

Operation lock scope is canonical Git common-directory identity plus worktree/resource as relevant, not browser selection or arbitrary project ID. Serialize conflicting refs/index/worktree/config operations, including aliases for the same repository. Independent repositories may proceed concurrently. Remote/global Gitea lifecycle needs separate service-level authority. External Git tools can change files despite service locks; compare state before writes and use expected-old-value ref updates where applicable. Establish actual mutation ownership and cross-process coordination before production writers enabled.

### Initial commit safety decision

Current `git_commit.py:run` rejects unrelated pre-staged paths; selected-set mode permits a pre-staged subset of selected paths for a retry; per-file mode is stricter. Initial parity shall refuse safely rather than silently unstage or incorporate unrelated entries. Isolated temporary index support is desirable but must pass explicit preservation tests before activation. Commit safety must be backend-derived, including ignore rules, policy scan, exact path eligibility, author identity and no unintended merge. A caller-supplied blocked list is not sufficient. Selected staged versus current working contents must be clearly specified in the plan; do not silently choose one version when both differ. Reject unsupported ambiguous selections until policy is defined.

### Publish safety decision

Git pushes refs, not files. An embedded document push must determine all commits and affected paths that would become reachable at the destination ref, not just the selected document or most recent commit. If outgoing history exceeds caller authority, refuse with `UNAUTHORIZED_OUTGOING_HISTORY` until a separately authorized broader scope or an isolated ref/repository model is selected. A local commit remains durable and visible if remote push fails. No implicit origin rewrite, mirror, force push or pull; separate approvals for those actions. Remote status must distinguish stale observations, authentication errors, non-fast-forward rejection and verified destination OID.

## First implementable API tranche

Implement actual capability, not empty endpoints. Start with `GET version`, project registry list/enroll/archive/restore/lock/unlock, repository boundary/readiness/status/changes/identity, and explicit initialization. These cover S001–S012, S102 and relevant P rows. They create independent identity, scoped authority, evidence and mutation tests necessary for commits. Add repository-scoped staging/commit plans and real execution immediately after these are green. The first tranche may safely return `NOT_IMPLEMENTED` only for explicitly unshipped methods (not advertise them as usable). No generic action endpoint. No standalone or embedded UI registration in this tranche.

## Decisions still required before dependent execution

1. Static mount decision closed by REVCTRL-02A3; runtime N01–N12 witnesses remain required.
2. Destructive cleanup/reset and conflict/merge/rebase support vs Terminal delegation; no unapproved destructive default.
3. Normal project patch generation format vs existing recovery snapshots; distinguish legacy implemented functions from planned enhancements.
4. Editor automatic trigger(s), batching, stable object identity across rename, overlap rules, allowed ref/remote strategy and consent lifecycle (O01–O05). Until agreed, manual editor checkpoints only; auto policies disabled and scoped publish fail-closed.
5. Existing shim storage/ordination migration, advanced raw command delegation and AI context access; do not import unsafe executor as convenience.
6. Migration of registry records, locks, patch/shim/recovery artifacts and active jobs; verify current formats, identify authoritative state, no blind state copy. Production cutover not authorized by this pre-coding patch.
