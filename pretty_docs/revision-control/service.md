# Revision Control — shared service and integration contract

Proposed design requirements, not existing APIs. The service is a logical backend authority; this document does not require a new standalone process, container, database or programming language. Reuse current Git/Gitea execution where safe. Select concrete route/schema names after source tracing. No implementation is authorized by an illustrative endpoint alone.

## Domain objects

| Object | Required meaning |
| --- | --- |
| Repository | Stable registry ID; canonical authorized root; Git metadata/worktree identity; lock and archive state; refs; local/external remote bindings. Distinguish project name from root. |
| Revision group | Stable ID, owner/authorized consumers, repository ID, exact membership/path rules, exclusions, policy revision and remote binding; group is not a repository or permission grant. |
| Document scope | Stable host-issued content identity resolved by service to authorized repository/path/group; saved-version token; allowed operations; not a caller-supplied arbitrary path. |
| Revision | Immutable commit/tree/blob identity and path at revision; author/time/message, affected paths and base. Historical content must be bound to the same authorized scope. |
| Policy | Explicit opt-in, trigger, batching, commit identity/message, separately authorized push behavior, allowed paths and destination; versioned effective policy and status. |
| Evidence | Scoped snapshot identity/version, source, freshness, base/head/index/worktree or content tokens; no secrets. A preview is not execution. |
| Operation | Stable ID, actor, scope, policy version if automated, intent, phase, status, result/receipt, cancellation and retry/reconcile data; authorization on every access. |
| Remote | Stable identity and name, service/repository URL and allowed refs; credential reference, not secret payload. |

## Logical interface

The following are capability families, not final transport signatures. Each takes explicit authorized scope and returns a structured result; mutations use intent/evidence binding and authorization. No global selected-project state grants authority.

```text
repository.list / register / inspect / lock / archive / restore
workingChanges.list / diff / previewSelection
revision.history / inspect / content / compareInputs / previewRestore / restore
revision.previewCommit / commit
branch.inspect / previewCreateOrSwitch / execute
protection.inspect / scan / previewIgnore / applyRule / configureProtection
patch.list / inspect / previewApply / apply
archive.inspect / preview / execute
advanced.shims / console / plans
remote.inspect / provision / configure / fetch / pull / previewPush / push
remote.mirrorPlan / mirrorSetup
service.inspect / lifecycle
revisionGroup.list / register / membership / effectivePolicy / updatePolicy
operation.get / events / cancel / reconcile / retry
```

Document and spreadsheet editors consume a narrower scoped projection: resolve/enroll, history, historical content, compare inputs, preview/commit, preview/restore, preview/push, effective policy and allowed policy update, operations. Standalone app consumes the same service with repository/admin scopes appropriate to the caller. Use the authenticated local gateway and current service admission mechanisms; never grant broader operations simply because a surface is embedded. Do not create new credentials in browser or host editor. Server checks canonical paths, symlink/reparse boundaries, ref and remote scope, membership, authorization, lock state and evidence freshness. Avoid secrets in URLs, logs, command previews, receipts and client storage.

## Execution and consistency

1. Inspect scoped evidence, produce plan with explicit target and exact effects. Record base/head, selected paths, index expectations, saved-version tokens where relevant and applicable policy/authorization.
2. Confirm or admit against an explicit unattended policy. At execution revalidate freshness and authorization. Reject stale approval; do not silently broaden scope or redirect target.
3. Serialize incompatible mutations per repository/worktree/index/ref (or establish proven equivalent isolation); independent reads may proceed under bounded, versioned evidence. A repository lock or external Git modification must not be bypassed by a different consumer. Group locks alone are insufficient for a shared Git index.
4. Stage/commit exact intended content and paths using a strategy proven not to contaminate or discard unrelated staged/dirty changes. If exact scope cannot safely be maintained, refuse and explain. Verify actual changed paths and hash before asserting success.
5. Persist operation result and evidence; separately run remote synchronization only if authorized. Git push transports commits reachable from a ref, not a file. Preview outgoing commits and destinations. For document/group-limited authority, allow push only when all outgoing work is permitted, or use a design with isolated refs/repositories; otherwise refuse and offer broader explicit authorized workflow. No force push or implicit remote switch.
6. Expose durable phase results and reconcile uncertain outcomes before retry. A committed local revision is not rolled back merely because a remote fails. Cancellation after a durable effect is not a promise of rollback. Retried intent must not duplicate commits or remote effects; compare operation identity and actual state.

Git commands, file writes, repository setup, remote config, archive and shims remain backend-controlled. Existing preflight-only semantic adapter results may inform plans but cannot certify real mutations. A preview must not perform incidental setup, writes or network publishing. Advanced console/shim execution retains explicit scope and authorization; it is not a bypass for ordinary operation gates.

## Editor integration

Host resolves current document identity and obtains scoped admission through trusted backend. Host retains responsibility for editing, buffer/dirty state, save/flush, safe rendering and existing concurrency guard (including applicable ONLYOFFICE revision fence). Service consumes authorized saved bytes/version, supplies historical bytes through scoped access, and applies only authorized restore after checking current saved version. Host receives completion and reloads/reconciles with current editor state. Refuse stale writes; preserve a recovery copy or equivalent recoverable state before destructive replacement. Do not silently create a Git revision as a side effect of viewing history. The editor may supply semantic document/workbook comparison rendering; shared Revision Control owns selection, revision identity, compare intent, controls and receipts.

Document enrollment, automatic triggers and scheduling are explicit product choices. If enabled, policy authority is independent of browser lifecycle: deduplicate events, coalesce only within defined policy, prevent concurrent jobs from committing the same version twice, validate current policy version at execution, and report refusal/conflict/disabled state. No automation on unrelated projects by default. Saving, committing and pushing have separate causal effects and separate status. Automatic push cannot inherit a broader scope than the authorized policy.

## Migration boundary

`main_computer/git_tools.py`, `main_computer/git_commit.py` and their routes/tests provide real incumbent paths to characterize and reuse or replace deliberately. `main_computer/revision.py` and its viewport routes implement separate local snapshots; `main_computer/onlyoffice_revision_fence.py` implements candidate workbook write fencing. Neither is equivalent to Git history or automatically superseded. Maintain old app until new app certified, but never grant two competing independent production execution authorities. During isolated development use disposable fixtures, not production repositories or Gitea credentials. At cutover migrate registry/lock/remote/group state as applicable and prove clients use the unified authority. Retire only code shown obsolete by dependency audit and parity; no production changes during this documentation patch.
