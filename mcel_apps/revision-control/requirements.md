# Revision Control

Native MCEL standalone workspace. Repository context is explicit; local saves, immutable plans, approvals, commits and publication are separate. Uses only the singular admitted revision API. No startup mutation or automatic network probe. Repository-specific reads are bounded and reset on repository change. Preserve existing production write restrictions. See pretty_docs/revision-control/requirements.md and ui.md.

## Official Binaries location

REVCTRL-BIN02 adds Binaries as an addressable management view. Auto Update defaults checked and persists; backend receiver mode refuses manual selection, rollback and publication. Official pull requires no publishing credentials; exact source-coded remotes, verified signed paired release, and publisher-only credentials govern release distribution. Scoped build evidence is not service execution authorization.

## MAIN02C — configured local Gitea publication

The exact admitted user checkout can independently publish its attached HEAD to
its configured GitHub `origin` and its incumbent HTTP loopback `local-gitea`
remote. Both paths use `/api/revision`, immutable plans, explicit approval,
non-rewrite ancestry and exact remote-ref verification.
The configured Gitea route is limited to the incumbent `local` account's
checkout-name repository; it reuses existing credentials without resetting or
minting them. MAIN02C1 permits existing public and private repositories alike;
visibility is observed in preflight and publication plans, not an authorization
requirement. Git authentication and server write/branch authorization still
apply. Mirror/hook fan-out is refused; repository/account identity is rechecked
before and after execution. No automatic provisioning, remote rewrites,
visibility changes, or tracking changes. Missing, mirrored or unsupported
destinations remain blockers. Ordinary bound-target and private disposable
fixture scopes are unchanged.

Live acceptance: `python -m tools.revision_main02c_live_acceptance --confirm-lock-cycle`.
No commit or push; the runner restores the original lock state and revokes its
session. Actual publication requires explicit plan approval in the UI.

## MAIN02C4 — retirement of duplicate publication scanner

Revision Control does not independently inspect outgoing historical content. The existing pre-commit hook and Secrets Filter remain the project's security authorities; neither is modified by this tranche. A successful publication plan is not a content-security certificate. Existing remote scope, locking, explicit approval, non-rewrite verification, and exact remote readback remain. Prior publication plans and revision-group publication grants require fresh review; the old policy endpoint exposes retirement metadata only. No content-scan cache is consulted. Existing refusal of unsupported hooks is unchanged; this tranche does not add hook execution to the selected-file executor.

## MAIN02D — Push All and durable progress

Push All reviews one exact attached commit for the configured GitHub `origin` and
loopback `local-gitea` remotes. One immutable approval uses the existing remote
worker and operation lock. Each destination has its own durable subjournal,
remote-child marker, status and verified receipt. Already synchronized destinations
are verified without a push. A blocked destination is shown in the review and
never implicitly retried; another admitted destination can complete independently.
Partial success is recorded explicitly. Unknown outcomes require reconciliation
of the existing operation, without repeating a push. No changes to origin,
upstream, worktree, index, security scanners or hook policy.

The activity panel reads the exact operation after submission and refreshes
while queued, running or prepared (every three seconds while visible). It
restores the latest operation on repository selection/reopen, displays
per-destination results and stops polling terminal outcomes. Polling cannot
submit publication, and repository changes discard stale observations.

## MAIN02E — incumbent pre-commit integration

Selected local revisions, including staged, worktree and composition sources,
execute the existing Main Computer `.githooks/pre-commit` via Git's native hook
runner against the private candidate index. The hook checks only the staged
candidate against `local.secrets`, not unrelated staging or later worktree
edits. Hook refusal or execution failure stops before branch/index mutation.
The reviewed evidence binds the admitted hook path and normalized script
fingerprint; a changed or unknown hook requires new support/review. The exact
production source checkout also recognizes its shipped incumbent hook when no
`core.hooksPath` is configured. No Git config or source hook is modified. A
missing `local.secrets` file retains the incumbent's skip behavior and is
reported separately from a successful check with a secret source present.
Raw hook output and secret values are not included in UI or receipts.

The existing Secrets Filter is unchanged. Publication and Push All admit the
known pre-commit hook but do not run it on historical commits. Other executable
hook configurations and unsupported non-selected revision operations remain
outside this tranche; they are not silently bypassed. Pending selected-commit
plans prepared under the old evidence contract must be reviewed again.

## UI01A — Semantic working units and publication

The authored HTML and DSL declare the work unit; MCEL remains the only
renderer. Every immutable-plan producer has a local, scope-bound review,
approval, discard, submission and result surface. The global approval rail is
retired. The context rail retains repository-wide Lock/Unlock with one control
visible per repository state, and the active work unit offers contextual
unlock remediation. Ordinary publication is a native Publish subview; advanced
bound-target, checkpoint, provisioning and release operations remain available
in a separate subview. No backend route, scanner, executor or navigation
mechanism changes.

Review and operation progress are typed records with an owning scope and
lifecycle status. Separate destination results and blocked-destination review
facts remain visible; raw immutable evidence is available in disclosure.
An approved plan cannot retain a visible Approve control. Polling observes the
exact journal operation; no automatic publication or retry is introduced.
The local `observe-review` read intent projects the port-held plan, never
creates or executes one, and clears expired or version-invalid review state.
Periodic read-only lifecycle observations keep state-dependent MCEL conditions
fresh; active progress retains the existing three-second polling cadence.
The 110 existing MAIN02E capability effects remain; this observation adds one
read-only effect, making 111 total. Direct-action result scoping, navigation
caption refinement and comprehensive narrow/theme/chrome acceptance remain
subsequent UI work.

## UI03 — Changes and commit working unit

Changes keeps its changed-file collection and commit selection in the active
view. The routine Inspect and commit region contains the highlighted-file diff,
commit message and source, scoped review, explicit approval and durable result.
Advanced selected-work forms (precise edits, shelf and archive) occupy a separate
native region in the same view, so the file collection remains available; they
retain their own exact-plan review and result. No new route, renderer or backend
authority is introduced. Commit initiation is disabled while locked, reviewing
or executing. The repository rail remains the repository-level lock authority.

The review uses the immutable plan's selected paths and message, distinguishes
index from worktree, and identifies whether the incumbent pre-commit hook is
configured to run. Review does not claim a hook has passed. The terminal result
uses the actual commit receipt's new_head and selected_count, reporting the
hook result separately (including refusal and absent local.secrets). Successful
commits submitted in the current Changes view request a read-only refresh of
repository context and changed files; the historical result remains available.
No implicit push, commit, hook modification or retry. All 111 effects and 125
intents remain. Advanced forms are stacked below the routine unit, not hidden
by a custom disclosure; common density and navigation refinement remains UI05.

### UI04 — remaining operational working units

The plan-producing intent-to-unit mapping remains authoritative for the live
review, approval, submission and result. Approval labels describe the selected
operation; other plan producers are unavailable while an operation is active or
a different unit owns a reviewed plan. Observations remain available. The
server remains the authority for lock, exact plan, scope and execution checks.

The 23 direct-result intents project a typed last-action record into their
owning region (change sets, remote binding, group membership, group policy,
group jobs, operation reconciliation, repository management or repository
context for lock/unlock). Request acceptance is not durable operation success.
The activity rail contains the in-flight mirror and receipt activity only.
Direct results are transient observations, not another operation journal;
repository changes and group selection invalidate them. Existing binary
policy and installed-release projections remain in Binaries.

Named change-set preservation admits the actual `preserve_selected_work` plan
only with the exact requested change-set id and version. Hook outcome is not
claimed during review. Durable operations whose initiating unit is ambiguous
are inspectable in Operations; journal restoration is not a synchronization
check. All 111 effects, 125 intents, server endpoints and existing security
mechanisms are preserved.

### UI05 — semantic presentation density

The native working units keep their typed observations and existing authority.
Revision Control opts into the shared record presentation for context, review,
progress and direct results: omit empty values, disclose internal scope/effect
fields and exact approval metadata, abbreviate identifiers for display only,
and retain full identifiers in keyboard-operable evidence disclosures. The
operation result is not a fresh remote synchronization observation. Individual
GitHub and Gitea results and blocked destination reasons remain visible.

Repository navigation opts out of redundant field captions; the original
field metadata, identity, path, status and selection semantics remain intact.
Native workspace action flows group adjacent parameterless capability controls
without changing their execution, condition, confirmation or sequence. Forms,
state projections, navigation and semantic template groups are boundaries.
The generic presentation options are opt-in; no app-specific renderer or
chrome rules are introduced. All 111 effects and 125 intents remain intact.

## REVCTRL-03 — Isolated canonical acceptance

```mcel-acceptance
id: revision-control.acceptance.canonical-isolated
app: revision-control
status: specified
requires:
  - The canonical paired HTML and JavaScript package compiles with the admitted revision authority, launcher and addressable workspace routes; no legacy Git Tools API fallback.
  - Real disposable repository operations demonstrate project-scoped workspace and operation-list observations, pagination and isolation.
  - The isolated browser fixture demonstrates inventory-only startup, explicit selected-work review and approval, preservation of unrelated staged changes, and native navigation with repository-scoped operation observations.
  - Installed signed HTTPS, live Gitea writes, live publication, comprehensive security parity and production cutover require separate evidence; isolated acceptance does not certify them.
```

## RC05B9B4F — successor acceptance enrollment

The retired application records remain historical. These are scoped isolated successor obligations, not full live certification. The original requirement IDs and remaining evidence obligations are retained in the existing successor requirements and acceptance ledgers.

Inherited coverage: Git Tools file-triage; R02–R07, A02–A05.

```mcel-acceptance
id: revision-control.acceptance.file-triage
app: revision-control
status: specified
requires:
  - Observe scoped status and exact selected paths; do not mutate during inspection or planning.
  - Commit only reviewed files, preserve unrelated staged changes, and refuse stale or unauthorized selection.
  - Preview ignore rules before writing and preserve unrelated state; selected revisions use the incumbent pre-commit hook and reject blocked candidates.
```

Inherited coverage: Git Tools governed-push and project-publishing; R11–R14, R19–R20, A08–A09, A15–A16.

```mcel-acceptance
id: revision-control.acceptance.governed-publication
app: revision-control
status: specified
requires:
  - Project-scoped publication shows separate origin and local Gitea targets; preflight is read-only, plans bind exact repository and revision, and execution requires approval.
  - Use disposable remote witnesses for exact attached HEAD publication, stale-state refusal and preservation of origin.
  - Expose blocked destinations and durable per-destination outcomes; partial failure or reconciliation never blindly repeats publication.
```

Inherited coverage: Git Tools recovery and semantic-readiness; R20–R24, A18–A24.

```mcel-acceptance
id: revision-control.acceptance.recovery-and-retirement
app: revision-control
status: specified
requires:
  - Refuse stale approval, preserve exact scoped state and reconcile interrupted commits without duplicate effects.
  - Unknown remote outcomes must reconcile recorded state without replay; legacy route refusal and migrated lock restrictions remain enforceable.
```

The existing canonical-isolated contract carries the semantic readiness mount/selected-work witness. R01–R24 and A01–A24 remain governing, including unresolved advanced capability, scanner/hook scope, live remote publication, mirror, scheduler and recovery obligations. No legacy UI parity or live remote pass is implied by these bindings.

### Inherited evidence gaps retained

| Former contract | Successor evidence still required outside the isolated binding |
| --- | --- |
| semantic-readiness | Full native runtime and presentation evidence; patch inventory and governed advanced/manual command policy remain R08/R10, not proof of the retired adapter. |
| governed-push | Installed exact-target publication and confirmation evidence; no implicit publication from autosave or refresh. |
| project-publishing | Live remote provisioning/repair, Gitea administration, mirror and actual remote readback where supported; R11–R14 remain binding. |
| file-triage | Full risk grouping and Secrets Filter visibility, generated/patch artifact exclusions and any unsupported commit modes; R02–R07 remain binding. |
| recovery | Backend unavailable and missing-remote recovery, failed refresh, durable cancellation and advanced command refusal remain R20/R24 witnesses. |

Do not infer complete parity from passing isolated successor contracts. Missing implementation or evidence is an outstanding obligation, not a retirement exemption.

## Release registry projection (F3D)

The existing R01–R24 and A01–A24 ledgers remain governing; these structured summaries enroll the successor identity and its already-declared four contracts, not a claim of comprehensive live parity.

```mcel-app
id: revision-control
title: Revision Control
status: specified
current_runtime_status: paired-source-compiled
target_runtime_status: semantic-runtime-proven
dominant_object: Selected repository and reviewed revision
primary_user_goal: Inspect, review, commit and publish explicitly selected work through the singular revision authority.
current_sources:
  - mcel_apps/revision-control/application.js
  - main_computer/viewport_routes_revision.py
verification: Existing four scoped isolated acceptance contracts; see pretty_docs/revision-control/requirements.md and acceptance ledger for remaining obligations.
```

```mcel-use-case
id: revision-control.use-case.review-selected-work
app: revision-control
status: specified
type: revision-management
primary_object: Selected repository and exact reviewed changes
user_goal: Inspect, review, commit and explicitly publish selected work without including unrelated changes.
acceptance: R02–R07, R11–R14, R19–R24; existing file-triage, governed-publication and recovery contracts.
```

```mcel-region
id: revision-control.region.workspace
app: revision-control
status: specified
region: Repository-scoped revision workspace
role: primary-workspace
responsibility: Expose project identity, selected changes, review, publication and operation evidence independently.
```

```mcel-requirement
id: revision-control.requirement.review-boundary
app: revision-control
status: specified
type: safety
aspect: authority
object: Reviewed revision and destination
requirement: Read-only inspection and planning must not commit or publish; approved operations bind the exact repository, selection, revision and destination.
acceptance: R03–R04, R11–R14, R19–R20; preserve unrelated state, reject stale approvals and reconcile unknown remote outcomes without replay.
```

```mcel-intent
id: revision-control.intent.commit-reviewed-selection
app: revision-control
status: specified
intent: Commit explicitly reviewed selection
risk: local-repository-mutation
requires: Current repository identity, exact selected paths, reviewed plan and explicit approval.
produces: Scoped commit outcome, resulting revision identity and remaining state.
```

```mcel-finding
id: revision-control.finding.release-evidence-scope
app: revision-control
status: open
aspect: evidence
severity: info
problem: Isolated successor contracts do not certify all live remote publication, mirror, installed transport, security parity or recovery obligations in the existing ledgers.
desired_behavior: Retain those obligations and admit only evidence that actually establishes the relevant scope.
```
