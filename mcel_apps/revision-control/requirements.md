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
