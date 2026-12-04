# Revision Control — implementation sequence and acceptance

All tests below are planned. This documentation patch runs no product tests and makes no certification claim. Reports should be saved under `runtime/reports/revision-control/` with run ID, baseline, fixture identity, operation witnesses, failures and cleanup. Test actual behavior rather than counting frontend controls or semantic intents. Reuse existing test fixtures when safe, create disposable repositories/worktrees and disposable Gitea target for mutation testing. Do not touch production user documents or origin during certification.

## Delivery sequence

| Stage | Deliverable and exit condition |
| --- | --- |
| REVCTRL-01 | Review this requirements/UI/service specification. Expand inherited parity ledger against current handlers and existing tests, including actual effects and known limitations. Resolve decisions necessary for first implementation; remaining open policy options explicitly unavailable. |
| REVCTRL-02 | Implement scoped revision service and reuse proven local Git execution; validate repository registry, exact commits, protection, operation evidence, history and restore on disposable repos; no placeholder UI-only execution. |
| REVCTRL-03 | Integrate real Gitea targets, push/pull and remote management; prove local/external distinctions and partial failure/retry, plus inherited advanced workflows. |
| REVCTRL-04 | Native standalone MCEL app with requirements-mapped workspaces, minimal startup, real service integration, and no legacy frontend bridge. Run isolated navigation/visual/functional tests. |
| REVCTRL-05 | Shared editor-ingested workspace, document/spreadsheet integration and chosen revision-group policy execution. Prove scope, host save boundary, compare/restore and automation independence. |
| REVCTRL-06 | Complete functional parity, cross-consumer concurrency/recovery, security, performance and navigation acceptance. Close unresolved parity items or obtain explicit approval of changed behavior. |
| REVCTRL-07 | Production cutover only after navigation campaign readiness and all required gates; dependency audit, state migration, remove obsolete Git Tools frontend and redundant execution paths; confirm no regressions in existing clients. |

Stages describe work dependencies, not a requirement for seven separate patch archives. Consolidate coherent production implementation where practical. No scaffolding-only completion claims; every implemented capability must have an actual execution path and witness.

## Planned acceptance matrix

| Test | Witness / required result | Requirements |
| --- | --- | --- |
| A01 Registry | Enroll Main Computer fixture and another repository; select, inspect, lock/unlock, archive and restore registry entry; verify exact registry changes and no file deletion. | R01–R02 |
| A02 Status and file basket | Seed tracked, staged, unstaged, ignored, deleted, untracked and blocked paths; match Git evidence and exact selection; inspect diff without mutation. | R02–R03 |
| A03 Commit | Preview causes no index/ref/file mutation; commit selected files with author/message, prove actual changed paths and hash, preserve unselected staged and working changes, verify dry-run and per-file mode where supported. | R03–R04 |
| A04 Branch safety | New branch from known base; switch with safe state; refuse dirty conflict; selected work on branch without mixing unrelated work; verify ref and paths. | R05 |
| A05 Ignore/security | Preview exact rule; apply only confirmed rule; tracked file not implicitly untracked; verify denylist ignored/hook active/scanner findings and redacted receipts; blocked candidate cannot commit via another consumer. | R06–R07 |
| A06 Patch and archive | Enumerate/read/dry-run/apply patch fixture and verify changed bytes; selected-file archive preview and execution with branch/ref/path witnesses; registry archival distinct. | R08–R09 |
| A07 Advanced | Real shim read/run/delete/ordination and governed console/AI-assisted plan/extraction paths where supported, with capability checks and receipts; no implicit execution of generated text. | R10 |
| A08 Gitea | Start/inspect disposable Gitea, provision/configure target, push known HEAD, independently inspect remote ref/object, prove origin unchanged. Service lifecycle and cancellation exercised. | R11–R12 |
| A09 Origin/mirror | Configure disposable external origin; push named ref, verify remote hash; missing origin and rejected push; mirror plan/setup verified without unintended target switch. | R13–R14, R19 |
| A10 History | Seed multiple document revisions; list only authorized scope, inspect immutable identities, retrieve exact historical bytes; compare using editor renderer or honest fallback. | R15, R17 |
| A11 Restore | Restore single doc/workbook after explicit preview, verify prior state recoverable, other files/ref unaffected absent policy, stale/dirty/unauthorized restore refused; host reconciles. | R15, R17 |
| A12 Groups | Create/opt-in and disable group, validate membership and policy, attempt cross-group/path escape and conflicting membership; inspect effective policy; no implicit enrollment/automation. | R16–R18 |
| A13 Editor commit | Open two documents in same repo, save and commit one; independent Git witness proves other file/index state conserved. Unsaved/stale token, wrong scope and permission failures refused. | R17, R21 |
| A14 Policy execution | For each supported trigger, generate saved versions/events and verify exactly intended commits, deduplication, batching, policy change/disable and authorized unattended push. Close UI and prove policy still operates; manual checkpoint without automation. | R18, R20 |
| A15 Push scope | Shared branch with unrelated outgoing commit: document push refused or independently proven authorized; test isolated approved push and explicit broader repo push; never claim only one file was pushed. | R17, R19–R21 |
| A16 Partial failure | Commit then simulate remote outage; verify local hash retained and push pending; retry push only, not duplicate commit. Fetch/pull divergence and conflict visible. | R19–R20 |
| A17 Concurrency | Simultaneous commits from two groups and standalone on same index/ref; prove exact scopes, no lost staged changes, serialized/conflict outcome. Parallel unrelated repos allowed within capacity. External Git changes invalidate stale plan. | R03–R04, R20–R21 |
| A18 Recovery | Restart/reload during operation, lost acknowledgement, cancellation before/after durable effect; reconcile actual Git state; no duplicate accepted effects, no invented success. | R20 |
| A19 Authorization | Invalid scope, path traversal/symlink, foreign document history/operation, locked repo, stale approval and unauthorized target rejected by server, including direct API calls. No credential/secret leakage. | R07, R21, R24 |
| A20 Standalone startup | Instrument requests on mount, idle, navigation and refresh. Only lightweight restore and current workspace's documented bounded reads; no automatic repository-wide status, patch/shim/Gitea fan-out or mutation. Explicit commands reach correct backend. | R22 |
| A21 Embed startup | Open History for doc A: resolve scope/history only; no global inventory, unrelated scans or Gitea probe. Switch to B while A read pending; stale A data never shown for B. Close/reopen and navigate back/forward. | R17, R22–R23 |
| A22 Nested navigation | Two simultaneous editor instances/embeds, different scopes; parent retains nested descriptors, top URL not forced to expose all embeds; focus, reload and deep-link/handoff obey MCEL navigation law; no replay of effects or approvals. | R23 |
| A23 UI coverage | Every requirement mapped to a discoverable control or explicit supported integration; keyboard access, native chrome/theme, loading/empty/error/stale/disabled/read-only/progress/partial success; no preview mislabeled as execution. | R01–R24 |
| A24 Cutover | Registry and permissions preserved; production application authority points only to Revision Control; editor and project clients use unified service; old routes/bridge dependencies identified and obsolete code removed only after proof; regression of system snapshot recovery and editor save fence. | R01–R24 |

## Startup witness detail

Record mount-to-interactive and first-workspace-ready timings separately, request count/route/scope, number of subprocesses, and mutation count. Establish baseline on same fixture and environment, compare cold and warm mounts, repeat with Gitea unavailable and large repository. No invented absolute performance target: establish numeric budget before production acceptance; structural gates apply immediately. At mount a cached status may be rendered without probe. If restoring a Working changes workspace, its scoped local read is permitted; if restoring a Patches workspace, only patch evidence is permitted. No global warm-up routine may load unrelated workspaces. Explicit refresh stays scoped. Distinguish background policy jobs from mount-triggered work using correlation IDs. Unexpected startup mutations or unrelated reads fail regardless of elapsed time.

## Acceptance evidence rules

- For real writes use independent Git/ref/bytes witnesses and remote verification, not just a frontend success label or plan receipt.
- For absence of effects compare relevant ref, index, working-tree, registry, remote, and document state before/after; use scoped tests with unrelated staged/dirty data.
- Every inherited capability must have an action/handler-to-test-to-result mapping; unimplemented inherited targets distinguished from working incumbent behavior. New unsupported policies must not be advertised as active.
- Record `PASS`, `FAIL`, `BLOCKED`, or `NOT_RUN` truthfully per test. No production readiness inferred from static inventory or isolated preview. Complete cleanup for disposable credentials/repos/services and retain reports without secrets.
- Navigation campaign readiness and explicit cutover authorization are prerequisites to production replacement; do not alter existing application registration or parsed truth documents in this patch.
