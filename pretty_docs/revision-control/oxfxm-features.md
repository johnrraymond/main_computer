# Revision Control — OxFxM feature and method ledger

Status: proposed requirements/traceability documentation; no production routes, UI or implementation authorized by this patch. Baseline: `main_computer_test-20261203-160141(1).zip` plus REVCTRL-01. This ledger uses object × feature/function × method/observable execution as a working table layout; the exact original OxFxM schema was not found in the export, so this is not a claim of conformance to an undiscovered canonical schema. Existing MCEL contract identifiers are preserved in the companion ledger.

The unit of coverage is a user-visible capability, not an endpoint. A multiplexed legacy endpoint may implement many features. A UI-only operation may require no API. A prohibited operation must have an explicit prohibition or delegated replacement, not be counted as implemented. Every row below has a proposed target and a required behavioral witness. None is certified by source inspection.

## Object × feature × method matrix

Endpoint families are relative to `/revision`; names and HTTP methods are provisional pending contract design. Requirement IDs refer to REVCTRL-01 `requirements.md`.

| Requirement | Object | Feature / user outcome | Candidate API method/resource | Acceptance witness |
|---|---|---|---|---|
| R01 | RepositoryProject | Discover, register, select, inspect, lock/unlock, archive/restore registry record | repositories; projects | Enroll two repos; inspect both; lock denies mutation; archive/restore leaves files intact |
| R02 | RepositoryEvidence | Inspect root, HEAD, branch, status, remotes, capability and errors | repositories/{id}/status | Clean/dirty/untracked/no-HEAD/detached/nonrepo; no mutation |
| R03 | FileSelection | Inspect changes, diffs, eligible/blocked files, tree selection | repositories/{id}/changes; compare | Select subtree; blocked rows remain unselectable; exact relative paths; no unrelated changes |
| R04 | CommitPlan | Preview, grouped/per-file commit, dry-run, author/message, progress/cancel | commits; operations | Pre-staged unrelated file stays staged; exact commit tree; dry run no change; cancel and receipt |
| R05 | BranchSwitchPlan | Create/switch branch, selected-file branch work, safe dirty handling | branches; sync | Dirty switch refused unless authorized safe resolution; selected branch commit/push; merge scope open |
| R06 | GitIgnoreRulePlan | Inspect, preview, save rules, stop tracking while keeping file | exclusions | Preview exact affected paths; save newline behavior; tracked file remains on disk |
| R07 | SafetyGate | Scan and remediate secrets/filter/hook configuration; stream findings | exclusions/scans; operations | Scan synthetic secret without leaking value; reject unsafe commit; check hook and filter readiness |
| R08 | PatchArtifact | List, read, dry-run evidence, apply existing patches | patches | Valid/invalid patch and evidence; expected effects; generation scope open |
| R09 | ArchivePlan | Inspect candidates, preview and archive selected files/branch | archives | Preview no writes; archive exact paths; preserve unrelated files and local state |
| R10 | ShimAndCommandPlan | List/read/run/delete/ordain/unordain shims; AI brief, extraction, plan, console | advanced/shims; advanced/plans; advanced/ai; advanced/console | Round trip shim; ordination context; permitted governed execution; arbitrary command prohibition verified |
| R11 | GiteaService | Status/start/stop/restart/logs/image pull; readiness and operation state | gitea; operations | Disposable service lifecycle; logs and unavailable Docker evidence; cancellation |
| R12 | LocalRemoteTarget | Target preflight, provision/configure local Gitea, push, optional origin switch | gitea/repositories; remotes; sync | Provision target; push known HEAD; origin unchanged by default; explicit origin switch |
| R13 | ExternalRemoteTarget | Inspect/configure external remote, push origin, diagnose auth/rejection | remotes; sync | Disposable remote; set URL; explicit push; missing/auth error; no GitHub assumption |
| R14 | PushMirror | Plan/setup Gitea push mirror, interval/sync-on-commit | gitea/mirrors | Plan nonmutating; isolated target configured; credentials redacted; mirror result |
| R15 | Revision | History, comparison, retrieval, restoration by repository/group/file | history; compare; restore | Two saved versions; exact content/hash; restore only target; compare supported format |
| R16 | RevisionGroup | Register group, membership, ownership, remote scope and policy | groups; policies | Enroll doc and workbook; reject unauthorized/ambiguous scopes; group not repository |
| R17 | EditorScope | Scoped history, open, compare, restore, commit and push from editors | history; compare; restore; commits; sync | Two independent editor scopes; no cross-file commit or unauthorized ref publication |
| R18 | RevisionPolicy | Opt-in automatic commit and separately opt-in push for editor groups | policies; groups; operations | Disabled means no automatic write; opted-in trigger once; push policy separate; triggers open |
| R19 | SyncState | Distinct saved/committed/pushed state; fetch/pull/push; divergence | sync; status | Remote outage preserves commit; divergence reported; pull refuses unsafe dirty state |
| R20 | OperationReceipt | Durable job status/events, cancellation, retry, restart reconciliation | operations | Terminate service during disposable job; reconcile committed vs uncommitted outcome; idempotency |
| R21 | ConsumerAuthority | Unified service, caller scope, credentials and authorization | all families | Same API through editor and standalone; denied scope; no legacy API or imports |
| R22 | WorkspaceEvidence | Demand-driven startup; independent reads | status and all read resources | Mount with no Git/Gitea sweep; entering workspace calls only its resources |
| R23 | EmbeddedContext | Nested navigation, scope and focus; independent embedded instances | consumer context; no dedicated Git endpoint assumed | Two embeds preserve state; reload does not execute mutation or revive approval |
| R24 | OperationEvidence | Loading/empty/stale/busy/denied/failure/success and concrete reason | all families | Stale preflight denied; preview is not completion; partial failure visible |

## Cross-cutting laws

- Preserve evidence-first and governed mutations, preflight and receipt, explicit remote choice, authorization, stale-state refusal, exact selection, redacted secrets, concurrency per repository, and recovery. A configured editor automation policy is explicit standing authorization, not an incidental side effect of opening or saving any document. Main Computer and unrelated projects remain deliberate by default.
- Git pushes refs, not files. Reject document-scope publication that would transmit unrelated unauthorized history; dedicated ref or explicitly approved wider push remains an open design choice.
- No legacy imports, endpoints, global selection, UI bridge, or startup orchestrator. Reuse Git/Gitea infrastructure directly. Existing editor revision fences and system snapshots are not replaced.
- Revision Control may delegate document-format comparisons to editors, and advanced raw commands to Terminal under explicit policy. Preserve advanced shim workflows with typed authority; arbitrary command execution is not an ordinary revision endpoint.
- Require source-to-feature-to-contract-to-test traceability; never certify a row merely because a route exists or a preview succeeds.

## Closure gate

The 24 rows are the current requirements coverage, not proof of exhaustive feature discovery. Before implementation freeze, expand compound rows into atomic methods; characterize all dynamic wizard commands, payload flags, AI/shim behaviors, and UI-only actions; inspect callers outside Git Tools; reconcile source contracts and user decisions; assign executable positive and negative tests to every atomic method. See the route and source ledgers. No capability may disappear silently.
