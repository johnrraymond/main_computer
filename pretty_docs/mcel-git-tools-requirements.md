# MCEL Git Tools Requirements

**Historical specification — retired application.** Active acceptance obligations are owned by `revision-control`; see its package requirements and successor acceptance ledger. Historical MCEL records below retain their original IDs, fields and statuses, but are not active registry enrollment. Shared grammar records remain active.

## Status

This is the documentation-first requirements contract for the Git Tools app.

Backend decomposition, read-path concurrency, and versioned evidence fan-out are planned in `pretty_docs/git-tools-backend-decomposition.md`. That planning document does not authorize implementation and does not alter current routes, runtime behavior, mutation boundaries, or maturity claims.

The current implementation already has a substantial Git Tools workbench, project cards, status APIs, patch inventory helpers, Git ignore/filter/secrets workbenches, project-level publishing plans, and a real MCEL semantic adapter for a governed push slice. Patch 37 enrolled the live Git Tools workbench for runtime-baseline app-surface proof. Patch 38 closed the adapter coverage gap for read-only inspection and push preparation. Patch 39 made ignore-rule preview executable as evidence-only semantic execution, Patch 40 made commitSelectedFiles executable as a guarded commit-plan preflight lane, Patch 41 made prepareLocalGiteaTarget executable as a no-mutation Local Gitea target preflight, and Patch 42 promotes Git Tools to semantic-runtime after the truth audit marks it promotion-ready.

So this document must be read as:

```text
current: semantic-runtime proof for governed publishing, read-only inspection, evidence-only ignore-rule preview, commit-plan preflight execution, and Local Gitea target preflight
planned: future backend mutation contracts may turn preflight receipts into explicit writes, commits, service setup, and pushes only after separate mutation-boundary work
```

The requirements registry parses this document. MCEL Lab and the repository truth audit compare it with app blueprints, adapter coverage, surface policy, runtime evidence, and acceptance evidence. This document is specification evidence, not implementation proof.

```historical-mcel-app
id: git-tools
title: Git Tools
status: specified
current_runtime_status: fullApplicationSemanticReady
current_semantic_runtime_scope: governed-publish-preflight-complete
target_runtime_status: full-application-semantic-runtime
patch_42_promotion:
  executable_now:
    - inspectWorkingTree
    - inspectRemotes
    - inspectPatchInventory
    - preparePush
    - previewIgnoreRule
    - commitSelectedFiles
    - prepareLocalGiteaTarget
  intentionally_preflight_only: []
  evidence_only_execution:
    previewIgnoreRule: >
      Generates a .gitignore diff preview, affected-file explanation, risk
      classification, rollback guidance, and receipt without writing .gitignore,
      running Git commands, committing, pushing, or preparing Local Gitea state.
    commitSelectedFiles: >
      Validates selected repository-relative files, commit message, and
      generated/secret-risk gates, then emits a commit-plan receipt and command
      preview without staging files, creating commits, running Git commands,
      pushing remotes, or preparing Local Gitea state.
    prepareLocalGiteaTarget: >
      Validates a Local Gitea owner, repository name, remote name, host,
      protocol, and port, then emits a target-preparation receipt and command
      preview without starting services, creating repositories, writing Git
      config, running Git commands, switching origin, or pushing.
  promotion_boundary: >
    Git Tools is now declared semantic-runtime because the domain adapter has
    full intent-level semantic coverage, exact acceptance evidence, and exact
    runtime-surface proof; future backend mutation expansion remains outside
    this promotion.
dominant_object: RepositoryProject
primary_user_goal: >
  Inspect repository state, triage files, create safe commits, and publish
  selected project work through governed Git/Gitea actions without exposing
  raw Git plumbing as the default user path.
current_sources:
  - main_computer/web/applications/apps/git-tools.html
  - main_computer/web/applications/scripts/git-tools.js
  - main_computer/web/applications/scripts/git-tools-mcel.js
  - main_computer/web/applications/scripts/git-tools-layout-contract.js
  - main_computer/web/applications/scripts/git-tools-status-api.js
  - main_computer/web/applications/scripts/git-tools-status-refresh-bridge.js
  - main_computer/web/applications/scripts/git-tools-project-panel.js
  - main_computer/web/applications/scripts/git-tools-project-workflow.js
  - main_computer/web/applications/scripts/git-tools-project-card-subscreen.js
  - main_computer/web/applications/scripts/git-tools-project-shared.js
  - main_computer/web/applications/scripts/git-tools-server-panel.js
  - main_computer/web/applications/scripts/git-tools-patch-inventory.js
  - main_computer/web/applications/scripts/git-tools-file-basket.js
  - main_computer/web/applications/scripts/git-tools-file-basket-contract-view.js
  - main_computer/web/applications/scripts/git-tools-gitignore-workbench.js
  - main_computer/web/applications/scripts/git-tools-secrets-filter-workbench.js
  - main_computer/web/applications/scripts/git-tools-semantic-adapter.js
  - main_computer/web/applications/scripts/git-tools-semantic-panel.js
verification:
  - tests/test_mcel_git_tools_layout.py
  - tests/test_mcel_git_tools_semantic_adapter.py
  - tests/test_mcel_git_tools_semantic_panel.py
  - tests/test_git_tools_project_panel.py
  - tests/test_git_tools_patch_inventory.py
  - tests/test_git_tools_file_basket_contract_view.py
  - tests/test_mcel_documentation.py
```

## Semantic app form

Git Tools is defined by repository subjects, governed repository actions,
evidence-first work surfaces, supporting preflight context, risk feedback, and
explicit transients for confirmation and recovery. Visual arrangement is inferred
from those semantics so raw Git plumbing does not become the default user path.

```historical-mcel-form-primitive
id: git-tools.form.subject.repository-project
app: git-tools
status: specified
primitive: subject
meaning: The selected repository project, branch, remote, working-tree evidence, file basket, patch inventory, ignore rules, secrets filters, and publish target.
relationships:
  - Branch, remote, status, diff, staged intent, publish target, and receipts belong to the selected repository project.
  - Patch inventory and file basket evidence derive from repository state but must remain distinguishable from executed Git actions.
  - Publishing evidence connects repository state to an explicit governed target.
constraints:
  - Repository identity, branch, and remote target must remain traceable before any mutation.
  - Local evidence, remote evidence, and planned actions must not be conflated.
  - Raw Git details may support evidence but must not become hidden default authority.
```

```historical-mcel-form-primitive
id: git-tools.form.action.governed-repository-change
app: git-tools
status: specified
primitive: action
meaning: The user inspects repository state, selects files, stages intent, commits, edits ignore/filter rules, or publishes through governed preflight and receipt flow.
relationships:
  - Read actions gather status, branch, remote, diff, patch, and file evidence.
  - Mutation actions require preflight, explicit confirmation, execution boundary, and receipt.
  - Recovery actions derive from failed preflight, failed execution, or stale repository evidence.
constraints:
  - Commit and push remain separate actions.
  - Mutation actions require explicit target evidence and confirmation.
  - Failed actions must produce recovery evidence without pretending repository or remote state changed.
```

```historical-mcel-form-primitive
id: git-tools.form.work-surface.repository-workflow
app: git-tools
status: specified
primitive: work-surface
meaning: The primary stable work surface for repository triage, status review, file selection, commit preparation, governed publish actions, and recovery.
relationships:
  - Enables repository selection, status refresh, file-basket review, patch inventory review, commit preparation, ignore/filter editing, publish preflight, and recovery.
  - Keeps evidence, intended mutation, confirmation, execution, and receipt connected.
  - Presents advanced Git details as supporting evidence rather than default authority.
constraints:
  - The primary repository workflow surface must remain visible and usable.
  - Mutation controls must remain tied to current repository, branch, target, and preflight evidence.
  - Evidence views must not silently execute Git commands.
```

```historical-mcel-form-primitive
id: git-tools.form.context.evidence-and-preflight
app: git-tools
status: specified
primitive: context
meaning: Supporting context that explains branch, remote, status, diff, staged intent, ignore/filter effects, publish target, command preview, receipts, and recovery paths.
relationships:
  - Explains what evidence supports a commit, ignore change, filter change, push, or publish operation.
  - Connects stale, missing, or conflicting evidence to preflight failures.
  - Connects receipts and recovery suggestions to the operation that produced them.
constraints:
  - Context must not hide the distinction between proposed and executed changes.
  - Command preview must remain evidence until the user confirms execution.
  - Receipts must name the affected repository, branch, remote, or target when available.
```

```historical-mcel-form-primitive
id: git-tools.form.feedback.risk-and-operation-state
app: git-tools
status: specified
primitive: feedback
meaning: Feedback about repository freshness, dirty state, staged intent, preflight readiness, confirmation requirement, execution result, recovery state, and contract health.
relationships:
  - Observes repository evidence, action risk, preflight state, execution state, and runtime integrity.
  - Supports user safety, developer diagnosis, and automation without changing repository state.
  - Distinguishes active blockers from resolved or historical findings.
constraints:
  - Feedback must not make a mutation appear successful without a matching receipt.
  - Feedback must not cover or replace the primary repository workflow surface.
  - High-risk or failed operations may demand attention but must remain tied to recovery evidence.
```

```historical-mcel-form-primitive
id: git-tools.form.transient.confirmation-and-recovery
app: git-tools
status: specified
primitive: transient
meaning: Temporary confirmation, preflight, execution-progress, command-preview, receipt, and recovery evidence around governed Git and publishing actions.
relationships:
  - Supports explicit mutation or recovery actions without becoming repository state itself.
  - May demand attention when action risk, missing evidence, conflict, or failure requires a user decision.
  - Ends when the user confirms, cancels, receives a receipt, or switches repository subject.
constraints:
  - Transient mutation UI requires a clear trigger and action target.
  - Transient evidence must preserve repository, branch, remote, and target identity.
  - Transient recovery must not perform a follow-up mutation without another explicit action.
```


## Roadmap use cases

These use cases define Git Tools as a governed repository workflow app. The existing local-Gitea push slice is the reference implementation; the remaining daily Git workflows should reach the same inspect, evidence, preflight, confirm, execute, receipt, and recover standard.

### Use case 1: push current branch to local Gitea

A user has committed local work and wants to push the current branch to the configured local Gitea remote without using raw Git commands.

```historical-mcel-use-case
id: git-tools.use-case.push-current-branch-local-gitea
app: git-tools
status: partially-implemented
type: roadmap-use-case
primary_object: GovernedPushPlan
user_goal: >
  Inspect repository, branch, and remote evidence, confirm the intended local
  Gitea target, push the current branch explicitly, and receive success or
  recovery evidence.
current_support:
  - full-readiness semantic adapter for the governed preflight-oriented scope
  - pushCurrentBranch executable intent
  - preparePush preflight path
  - confirmation and recovery receipts
  - local-Gitea project publishing documentation
planned_support:
  - complete remote inspection intent coverage
  - complete patch inventory and working-tree read intent coverage before push
acceptance:
  - Repository root, current branch, and remote target are visible before push.
  - Push requires explicit confirmation.
  - Commit and push remain separate actions.
  - A successful push produces a receipt tied to the branch and remote.
  - A failed push produces recovery guidance without pretending the remote is updated.
layout_implications:
  - branch and remote identity stay near the push action
  - push evidence is separate from local commit evidence
  - raw Git plumbing remains advanced evidence, not the default path
```

### Use case 2: add a file or directory to `.gitignore`

A user sees generated or unwanted files in the working tree and wants to add the right ignore rule without confusing ignored, untracked, and already-tracked files.

```historical-mcel-use-case
id: git-tools.use-case.add-ignore-rule
app: git-tools
status: planned
type: roadmap-use-case
primary_object: GitIgnoreRulePlan
user_goal: >
  Select an untracked file or directory, preview the proposed .gitignore rule,
  understand whether the target is already tracked, apply the ignore change, and
  refresh repository evidence.
current_support:
  - Git ignore/filter workbench files
  - repository status and file-basket surfaces
  - git-tools-gitignore-workbench.js source boundary
planned_support:
  - semantic addIgnoreRule intent
  - tracked-vs-untracked preflight
  - .gitignore write receipt and recovery guidance
acceptance:
  - The selected file or directory is visible before creating the rule.
  - The proposed .gitignore entry is previewed before write.
  - Already-tracked files warn that ignore alone will not untrack them.
  - The .gitignore file is changed only after explicit confirmation.
  - Repository status refreshes after the rule is written.
layout_implications:
  - ignore actions live near file-triage evidence
  - tracked/untracked/ignored states must be visually distinct
  - destructive untracking is not hidden inside the ignore workflow
```

### Use case 3: switch branches safely

A user wants to switch to another branch while preserving or resolving local work instead of silently overwriting files.

```historical-mcel-use-case
id: git-tools.use-case.switch-branch-safely
app: git-tools
status: planned
type: roadmap-use-case
primary_object: BranchSwitchPlan
user_goal: >
  Inspect the current branch, available branch targets, and dirty working-tree
  state, then switch branches only when local work is safe or explicitly handled.
current_support:
  - repository identity and branch evidence surfaces
  - status APIs and semantic state classification
planned_support:
  - inspectBranches intent
  - branch switch preflight for dirty/conflicting changes
  - branch-switch receipt and recovery guidance
acceptance:
  - Current branch and target branch are visible before switching.
  - Dirty working-tree state blocks unsafe switching by default.
  - The user must choose a safe path such as commit, stash, discard, or cancel.
  - Switching branches refreshes repository and working-tree state.
  - Local work is never silently discarded.
layout_implications:
  - branch navigation is a repository state transition, not a raw command box
  - dirty state must stay visible near branch-switch controls
  - discard paths require a danger boundary
```

### Use case 4: select files, stage, and commit

A user wants to create a local commit from a deliberate subset of changed files while leaving unrelated work untouched.

```historical-mcel-use-case
id: git-tools.use-case.select-files-stage-commit
app: git-tools
status: planned
type: roadmap-use-case
primary_object: CommitPlan
user_goal: >
  Inspect changed files, preview diffs, select the files that belong together,
  stage only those files, write a commit message, create the commit, and keep
  unselected changes untouched.
current_support:
  - file basket and contract view sources
  - status APIs
  - patch inventory helpers
  - secrets/filter workbench surfaces
planned_support:
  - inspectWorkingTree executable intent
  - selectFilesForCommit intent
  - stageSelectedFiles intent
  - commitSelectedFiles intent
  - commit receipt and recovery guidance
acceptance:
  - Changed, deleted, and untracked files are grouped by status.
  - The user can preview diffs before selecting files.
  - Stage/commit includes only selected files.
  - Secrets, generated junk, and oversized artifacts are flagged before commit.
  - Commit message is required before creating local history.
  - Unselected changes remain in the working tree after commit.
layout_implications:
  - file selection, diff evidence, and commit controls stay connected
  - commit evidence is local-repository evidence, not remote publish evidence
  - push remains a separate governed action after commit
```

## Product law

Git Tools is not a terminal with buttons. It is a repository evidence and governed-publishing workbench.

Its core law is:

```text
Repository state must be inspected before mutation.
Publishing must be governed, preflighted, confirmed, and receipted.
Project-level actions belong on the selected project, not hidden inside server plumbing.
Raw Git commands remain advanced or prohibited unless an explicit execution adapter exists.
Remote sync is a user-governed action, never an implicit side effect of save, inspect, refresh, or checkpoint workflows.
```

```historical-mcel-requirement
id: git-tools.repository.evidence-first
app: git-tools
status: specified
type: product-law
aspect: evidence
object: RepositoryProject
requirement: >
  Git Tools must show repository evidence before any commit, push, remote
  repair, ignore-rule generation, file filtering, or recovery action. The user
  should be able to see which repository, branch, remote, files, gates, and
  backend result govern the action.
current_state: >
  The current app has project cards, status API integration, patch inventory,
  file basket workbenches, and a semantic panel. The full read/inspect intent
  coverage is still incomplete in the MCEL domain adapter.
acceptance:
  - Repository root and selected project identity are visible.
  - Branch, dirty state, ahead/behind state, and remote target are visible before push.
  - File selection and ignore/filter evidence are visible before commit or triage.
  - Backend errors are shown as evidence, not hidden behind generic failure labels.
  - Receipts are retained for governed actions.
```

```historical-mcel-requirement
id: git-tools.push.governed
app: git-tools
status: partially-implemented
type: safety-law
aspect: actions
object: RepositoryProject
requirement: >
  Push actions must be governed by current repository state, remote target,
  branch identity, preflight checks, explicit confirmation, execution receipts,
  and recovery classification.
current_state: >
  The Git Tools semantic adapter currently exposes refreshStatus and
  pushCurrentBranch as executable, preparePush as preflight-only, and manual
  command execution as prohibited. This proves a governed-publish slice but
  not full app readiness.
acceptance:
  - Refresh status happens before risky push decisions.
  - Push target is explicit and not inferred as GitHub-only.
  - Preflight blocks missing repository, missing branch, missing remote, stale state, and backend errors.
  - Confirmation is required before mutation.
  - Push execution emits a receipt with repository, branch, remote, result, and recovery hints.
```

```historical-mcel-requirement
id: git-tools.project-card.primary-publishing
app: git-tools
status: planned
type: workflow-law
aspect: workflows
object: ProjectCard
requirement: >
  Everyday project publishing belongs on the selected project card. The user
  should not need to open a server-control panel to push the current project to
  local Gitea or to an explicit remote origin.
current_state: >
  The desired project-level publishing model is documented in
  pretty_docs/git-tools-project-level-publishing.md. This requirements contract
  treats that note as one concrete workflow slice of the broader Git Tools app.
acceptance:
  - Each active project card shows publishing readiness.
  - Push to Local Gitea is available when the local target can be verified or prepared.
  - Push Remote Origin is available only when origin is configured and governed.
  - Server lifecycle and repository publishing are visually separated.
  - Advanced server repair remains available without becoming the primary project path.
```

```historical-mcel-requirement
id: git-tools.remote-sync.explicit
app: git-tools
status: specified
type: safety-law
aspect: actions
object: RemoteTarget
requirement: >
  Remote synchronization must always be explicit, governed, and separable from
  refresh, inspect, save, checkpoint, commit, and local archive workflows.
non_goals:
  - Do not push merely because a project was inspected.
  - Do not push merely because a file was saved in another app.
  - Do not hard-code origin as GitHub.
  - Do not create or rewrite remotes without visible evidence and confirmation.
acceptance:
  - Local Gitea and origin are displayed as distinct remote targets.
  - Remote push requires a selected target and confirmation.
  - Remote creation or repair is separated from push execution.
  - Remote sync receipts identify the target remote and URL family.
```

```historical-mcel-requirement
id: git-tools.manual-command.prohibited
app: git-tools
status: specified
type: safety-law
aspect: actions
object: GitCommand
requirement: >
  Raw manual Git command execution must not be exposed as a normal Git Tools
  semantic intent. Until a separate command-execution adapter exists, manual
  command execution is prohibited by policy and should remain advanced evidence
  or delegated to Terminal with explicit boundaries.
current_state: >
  The current Git Tools semantic adapter classifies runManualCommand as
  prohibited.
acceptance:
  - Default Git Tools UI does not invite arbitrary Git command execution.
  - The semantic adapter reports runManualCommand as prohibited.
  - Advanced evidence can show the equivalent Git operations without executing raw commands.
  - Recovery guidance points to governed actions before suggesting terminal use.
```

```historical-mcel-requirement
id: git-tools.file-triage.explicit-selection
app: git-tools
status: planned
type: workflow-law
aspect: workflows
object: FileTriage
requirement: >
  Changed-file triage must be explicit. The user should be able to select
  exactly which files are included, ignored, filtered, committed, or pushed
  as branch work, with evidence for why each file is safe or risky.
current_state: >
  The app has file basket, file basket contract view, gitignore workbench, and
  secrets/filter workbench code. These should be unified under a Git Tools
  semantic file-triage model.
acceptance:
  - Changed files are grouped by tracked, untracked, ignored, generated, secret-risk, and patch artifact status.
  - Commit preparation uses explicit file selection.
  - Ignore-rule previews are shown before modifying .gitignore.
  - Secret/filter checks are visible before commit and push.
  - Selected-file branch work is separate from full-project publish.
```

```historical-mcel-requirement
id: git-tools.secrets-filter.required-gates
app: git-tools
status: planned
type: safety-law
aspect: evidence
object: SafetyGate
requirement: >
  Secret detection, filter readiness, local.secrets status, and pre-commit
  hook readiness must be first-class gates for commit and push workflows when
  those features are available in the repository.
acceptance:
  - Git Tools displays whether local.secrets is configured.
  - Git Tools displays whether .githooks/pre-commit is present or required.
  - Secret-risk files are blocked or escalated before commit.
  - Filter readiness appears in the same evidence surface as file triage.
  - Gate bypass requires an explicit advanced-policy decision and receipt.
```

```historical-mcel-requirement
id: git-tools.adapter.truth-gated-readiness
app: git-tools
status: specified
type: semantic-runtime
aspect: actions
object: GitToolsAdapter
requirement: >
  Git Tools must not be reported as fully semantically ready until every
  required intent is classified, executable or intentionally prohibited, and
  every risky intent has preflight, receipts, evidence mapping, failure classes,
  and recovery coverage.
current_state: >
  The current adapter registry reports fullApplicationSemanticReady for the
  governed preflight-oriented scope. Required read and planning intents are
  executable, evidence-only mutation preparations remain non-mutating, governed
  push stays explicitly confirmed and receipted, and runManualCommand remains
  prohibited.
acceptance:
  - MCEL truth gate reports fullApplicationSemanticReady only while required intent and recovery coverage remain complete.
  - MCEL truth gate does not report fullApplicationSemanticReady when required read/inspect intents are declared-only.
  - Evidence-only execution does not silently become repository or remote mutation.
  - Intent and recovery coverage audits remain machine-readable.
```

```historical-mcel-requirement
id: git-tools.recovery.receipts
app: git-tools
status: partially-implemented
type: recovery-law
aspect: evidence
object: RecoveryPlan
requirement: >
  Failed or blocked Git Tools actions must produce durable recovery guidance
  that identifies the failure class, safe retry path, prohibited next actions,
  and evidence needed before the user retries or escalates.
current_state: >
  The semantic adapter has recovery classification and recovery coverage for
  the governed push slice.
acceptance:
  - Backend-unavailable, refresh-failed, stale-state, missing-remote, and push-failed cases are classified.
  - Recovery plans state whether retry is safe.
  - Recovery plans state which actions remain prohibited.
  - Receipts can be reviewed after the immediate action completes.
  - Recovery coverage participates in semantic readiness.
```

## Workbench anatomy

The Git Tools app should normally be inspected through these regions.

```historical-mcel-region
id: git-tools.region.identity
app: git-tools
status: specified
region: identity
role: repository-identity-header
responsibility: >
  Identify the selected project, repository root, branch, remote target, backend
  freshness, and semantic runtime scope.
purpose: Active project, repository root, branch identity, backend state age, current runtime scope, and selected remote target.
expected_elements:
  - selected project name
  - repository root
  - current branch
  - active remote target
  - semantic runtime status
  - last refresh age
must_not_contain:
  - destructive controls
  - raw command input
```

```historical-mcel-region
id: git-tools.region.navigation
app: git-tools
status: specified
region: navigation
role: repository-navigation
responsibility: >
  Let the user choose projects, workflow tabs, file baskets, patch inventory
  views, and support areas without mutating Git state.
purpose: Project list, active project cards, repository selection, patch inventory navigation, and workflow tabs.
expected_elements:
  - project cards
  - project search or picker
  - patch inventory entry points
  - file basket entry points
  - server/support navigation
must_not_contain:
  - default raw Git command execution
  - unconfirmed remote mutation
```

```historical-mcel-region
id: git-tools.region.primary
app: git-tools
status: specified
region: primary
role: repository-workbench
responsibility: >
  Own the selected repository workflow, changed-file triage, project publishing
  strip, status summary, and commit/publish content.
purpose: Selected repository workbench, project publishing strip, changed-file triage, status summary, and current workflow content.
expected_elements:
  - selected project card
  - publishing readiness strip
  - working tree summary
  - changed-file groups
  - commit or publish workflow content
must_not_contain:
  - hidden server lifecycle controls
  - unrelated global Git administration as the dominant surface
```

```historical-mcel-region
id: git-tools.region.inspector
app: git-tools
status: specified
region: inspector
role: preflight-inspector
responsibility: >
  Show remote configuration, selected-file evidence, ignore-rule previews,
  policy gates, and action-specific confirmation details.
purpose: Preflight details, remote configuration, selected-file evidence, policy gates, and action-specific explanations.
expected_elements:
  - preflight checklist
  - remote target details
  - selected files
  - secret/filter gate status
  - ignore-rule preview
  - confirmation prompt details
must_not_contain:
  - mutation controls without adjacent evidence
```

```historical-mcel-region
id: git-tools.region.evidence
app: git-tools
status: specified
region: evidence
role: evidence-and-recovery-panel
responsibility: >
  Show status API output, semantic adapter evidence, intent coverage, receipts,
  backend errors, and recovery plans.
purpose: Status API output, semantic panel evidence, patch inventory, receipts, backend errors, and recovery plans.
expected_elements:
  - semantic adapter status
  - intent coverage
  - recovery coverage
  - receipts
  - backend errors
  - patch inventory evidence
must_not_contain:
  - source-of-truth controls that bypass the primary project workflow
```

```historical-mcel-region
id: git-tools.region.actions
app: git-tools
status: specified
region: actions
role: governed-action-panel
responsibility: >
  Group Git actions by risk and route mutations through inspect, preflight,
  confirmation, execution, receipt, and recovery.
purpose: Governed repository actions grouped by risk: refresh, inspect, prepare, commit, publish, repair, and advanced support.
expected_elements:
  - refresh status
  - inspect working tree
  - inspect remotes
  - inspect patch inventory
  - prepare push
  - push selected target
  - commit selected files
must_not_contain:
  - arbitrary Git command input as a normal action
```

```historical-mcel-region
id: git-tools.region.status
app: git-tools
status: specified
region: status
role: repository-status-strip
responsibility: >
  Keep clean, dirty, stale, blocked, running, failed, and completed
  repository/action status visible after refresh and mutation.
purpose: Persistent state line for clean/dirty/stale/blocked/running/failed/completed repository and adapter status.
expected_elements:
  - repository clean or dirty state
  - stale status warning
  - backend availability
  - running action
  - last receipt summary
  - policy block reason
must_not_contain:
  - hidden action results
```

```historical-mcel-region
id: git-tools.region.advanced
app: git-tools
status: specified
region: advanced
role: advanced-git-boundary
responsibility: >
  Isolate server lifecycle, local Gitea administration, mirror setup, remote
  repair, raw payloads, and support diagnostics.
purpose: Server lifecycle, local Gitea administration, mirror setup, remote repair, raw evidence, and support diagnostics.
expected_elements:
  - server lifecycle controls
  - local Gitea diagnostics
  - remote repair helpers
  - mirror setup
  - raw backend payloads
  - advanced recovery notes
must_not_contain:
  - the ordinary project-card publish path
```

## Semantic intents

The app should expose these intents to the MCEL domain adapter registry.

```historical-mcel-intent
id: git-tools.intent.refresh-status
app: git-tools
intent: refreshStatus
status: implemented
current_adapter_status: executable
risk: read-only
default_execution: executable
requires:
  - repository or project context when available
produces:
  - RepositoryState object
  - status receipt
  - backend evidence
receipt: git-tools-refresh-status-receipt
```

```historical-mcel-intent
id: git-tools.intent.inspect-working-tree
app: git-tools
intent: inspectWorkingTree
status: implemented
current_adapter_status: executable
risk: read-only
default_execution: executable
requires:
  - repository root
produces:
  - WorkingTree object
  - changed-file groups
  - tracked and untracked file evidence
receipt: git-tools-inspect-working-tree-receipt
```

```historical-mcel-intent
id: git-tools.intent.inspect-remotes
app: git-tools
intent: inspectRemotes
status: implemented
current_adapter_status: executable
risk: read-only
default_execution: executable
requires:
  - repository root
produces:
  - RemoteTarget objects
  - local Gitea target evidence
  - origin target evidence
  - missing or malformed remote findings
receipt: git-tools-inspect-remotes-receipt
```

```historical-mcel-intent
id: git-tools.intent.inspect-patch-inventory
app: git-tools
intent: inspectPatchInventory
status: implemented
current_adapter_status: executable
risk: read-only
default_execution: executable
requires:
  - repository root
produces:
  - PatchInventory object
  - patch artifact list
  - dry-run applicability evidence
receipt: git-tools-inspect-patch-inventory-receipt
```

```historical-mcel-intent
id: git-tools.intent.prepare-push
app: git-tools
intent: preparePush
status: implemented
current_adapter_status: executable
risk: read-only
default_execution: executable-preflight
requires:
  - fresh repository state
  - current branch
  - selected remote target
  - backend availability
produces:
  - push preflight decision
  - block reasons or confirmation requirements
  - recovery hints
receipt: git-tools-prepare-push-receipt
```

```historical-mcel-intent
id: git-tools.intent.push-current-branch
app: git-tools
intent: pushCurrentBranch
status: partially-implemented
current_adapter_status: executable
risk: remote-mutation
default_execution: governed-executable
requires:
  - successful preflight
  - explicit confirmation
  - current branch
  - selected remote target
  - non-stale repository state
produces:
  - push execution receipt
  - updated repository evidence
  - recovery classification on failure
receipt: git-tools-push-current-branch-receipt
```

```historical-mcel-intent
id: git-tools.intent.run-manual-command
app: git-tools
intent: runManualCommand
status: prohibited
current_adapter_status: prohibited
risk: execution
default_execution: prohibited
requires:
  - explicit future command-execution adapter
produces:
  - policy block receipt
receipt: git-tools-run-manual-command-block-receipt
```

```historical-mcel-intent
id: git-tools.intent.commit-selected-files
app: git-tools
intent: commitSelectedFiles
status: implemented
current_adapter_status: executable
risk: local-repository-mutation
default_execution: executable-preflight
requires:
  - explicit repository-relative file selection
  - commit message
  - clean secrets/filter gates or explicit block reason
produces:
  - commit-plan preview
  - selected file evidence
  - mutation-free command preview
  - evidence-only execution receipt
constraints:
  - Must not stage files.
  - Must not create commits.
  - Must not run Git commands.
  - Must not push remotes or prepare Local Gitea targets.
receipt: git-tools-commit-selected-files-preflight-receipt
```

```historical-mcel-intent
id: git-tools.intent.prepare-local-gitea-target
app: git-tools
intent: prepareLocalGiteaTarget
status: implemented
current_adapter_status: executable
risk: remote-mutation
default_execution: executable-preflight
requires:
  - fresh repository state
  - safe Local Gitea owner, repository, remote, host, protocol, and port inputs
produces:
  - Local Gitea target-preparation plan
  - target URL receipt
  - mutation-free command preview
  - explicit service/platform binding warning
constraints:
  - Must not start Local Gitea.
  - Must not create repositories.
  - Must not write Git config or switch origin.
  - Must not run Git commands.
  - Must not push commits.
receipt: git-tools-prepare-local-gitea-target-preflight-receipt
```

```historical-mcel-intent
id: git-tools.intent.preview-ignore-rule
app: git-tools
intent: previewIgnoreRule
status: implemented
current_adapter_status: executable
risk: read-only
default_execution: executable-preview
requires:
  - fresh repository state
  - selected file, pattern, or candidate ignore rule
  - generated/secret-risk classification when available
produces:
  - .gitignore diff preview
  - affected-file explanation
  - rollback guidance
  - evidence-only execution receipt
constraints:
  - Must not write .gitignore.
  - Must not run Git commands.
  - Must not create commits, push remotes, or prepare Local Gitea targets.
receipt: git-tools-preview-ignore-rule-receipt
```

## Acceptance criteria

```historical-mcel-acceptance
id: git-tools.acceptance.semantic-readiness
app: git-tools
status: specified
requires:
  - refreshStatus is executable.
  - inspectWorkingTree is executable or intentionally reclassified.
  - inspectRemotes is executable or intentionally reclassified.
  - inspectPatchInventory is executable or intentionally reclassified.
  - preparePush is no longer an ambiguous preflight-only gap unless that status is intentionally documented.
  - pushCurrentBranch remains preflighted, confirmed, and receipted.
  - runManualCommand remains prohibited until a command-execution adapter exists.
  - MCEL truth gate reports fullApplicationSemanticReady only after intent and recovery coverage are complete.
```

```historical-mcel-acceptance
id: git-tools.acceptance.governed-push
app: git-tools
status: specified
requires:
  - autosave or refresh does not push.
  - selected project identity is visible before push.
  - selected remote target is visible before push.
  - preflight blocks stale repository state.
  - confirmation is required before push.
  - success and failure receipts include recovery guidance.
  - Local Gitea and origin remain separate user decisions.
```

```historical-mcel-acceptance
id: git-tools.acceptance.project-publishing
app: git-tools
status: specified
requires:
  - project card exposes publishing readiness.
  - Push to Local Gitea is project-level.
  - Push Remote Origin is project-level.
  - server lifecycle remains support/advanced.
  - remote repair is not confused with push execution.
```

```historical-mcel-acceptance
id: git-tools.acceptance.file-triage
app: git-tools
status: specified
requires:
  - changed files are grouped by status and risk.
  - selected-file commit does not include unselected files.
  - ignore-rule edits are previewed before writing.
  - secret/filter gates are visible before commit and push.
  - generated and patch-artifact files are not silently committed.
```

```historical-mcel-acceptance
id: git-tools.acceptance.recovery
app: git-tools
status: specified
requires:
  - backend unavailable has a retry-safe recovery path.
  - status refresh failure blocks push.
  - missing remote explains target setup.
  - push failure preserves evidence.
  - prohibited manual command explains the safer governed alternatives.
```

## MCEL Lab finding seeds

These are documentation-authored finding seeds. MCEL Lab and the repository truth audit compare them with the current app, adapter, and evidence state. Historical seeds remain for traceability and are marked `deprecated` when their gap has closed.

```historical-mcel-finding
id: git-tools.finding.declared-only-read-intents
app: git-tools
status: deprecated
aspect: actions
severity: high
problem: >
  Historical gap: inspectWorkingTree, inspectRemotes, and inspectPatchInventory
  were declared-only even though they were required safe-read intents.
desired_behavior: >
  Keep these intents executable and truth-gated; regressions must be reported
  by adapter and repository audit tests.
required_checks:
  - tests/test_mcel_git_tools_semantic_adapter.py
  - tests/test_mcel_domain_adapter_registry.py
```

```historical-mcel-finding
id: git-tools.finding.prepare-push-gap
app: git-tools
status: deprecated
aspect: workflows
severity: medium
problem: >
  Historical gap: preparePush was an ambiguous preflight-only state while
  pushCurrentBranch was executable.
desired_behavior: >
  Keep preparePush as an executable receipt-producing preparation intent with
  explicit UI evidence and no hidden push.
required_checks:
  - tests/test_mcel_git_tools_semantic_adapter.py
  - tests/test_mcel_git_tools_semantic_panel.py
```

```historical-mcel-finding
id: git-tools.finding.project-card-publishing-contract
app: git-tools
status: open
aspect: layout
severity: medium
problem: >
  The project-level publishing requirements are documented separately from the
  MCEL semantic adapter contract. The implementation should connect project
  card publishing controls to the same governed push semantics.
desired_behavior: >
  Project card actions should show the same target, preflight, confirmation,
  receipt, and recovery evidence as the semantic panel.
required_checks:
  - tests/test_git_tools_project_panel.py
  - tests/test_git_tools_project_workflow.py
  - tests/test_mcel_git_tools_semantic_panel.py
```

```historical-mcel-finding
id: git-tools.finding.file-triage-semantic-model
app: git-tools
status: open
aspect: evidence
severity: medium
problem: >
  File basket, gitignore, secrets/filter, and patch inventory helpers exist as
  app features, but the MCEL semantic model does not yet unify them as file
  triage objects and intents.
desired_behavior: >
  Define FileTriage, ChangedFile, IgnoreRulePreview, SafetyGate, and
  PatchInventory objects in the Git Tools adapter before claiming full app
  semantics.
required_checks:
  - tests/test_git_tools_file_basket_contract_view.py
  - tests/test_git_tools_patch_inventory.py
  - tests/test_mcel_git_tools_semantic_adapter.py
```

## Non-goals

```historical-mcel-requirement
id: git-tools.non-goal.git-terminal
app: git-tools
status: specified
type: non-goal
aspect: actions
object: GitCommand
requirement: >
  Git Tools must not become the default arbitrary Git terminal. Its purpose is
  governed repository workflows with evidence, not unrestricted command entry.
acceptance:
  - Raw commands remain prohibited or advanced.
  - Ordinary users can inspect, triage, commit, and publish without writing commands.
  - Dangerous operations are represented as governed intents, not shell strings.
```

```historical-mcel-requirement
id: git-tools.non-goal.remote-by-default
app: git-tools
status: specified
type: non-goal
aspect: actions
object: RemoteTarget
requirement: >
  Git Tools must not treat remote sync as automatic background behavior. Remote
  publishing is a discrete user action with target evidence, preflight,
  confirmation, execution, and receipt.
acceptance:
  - Refresh never pushes.
  - File save never pushes.
  - Commit never pushes unless the user separately chooses a push action.
  - Local and remote publication can be audited independently.
```


## Runtime diagnosis contract

```historical-mcel-runtime-check
id: git-tools.runtime-check.default-primary-workflow
app: git-tools
status: specified
mode: default
contract: git-tools.contract.default.app-health
check: primary-surface
severity: critical
primary_surface_id: git-tools.surface.workflow
host_selector: "#git-project-workflow-surface"
editor_selector: "#git-project-workflow-surface"
min_width: 420
min_height: 320
observes:
  - "#git-project-workflow-surface"
expects:
  - Git Tools project workflow surface is visible and usable.
  - The workflow surface is not collapsed by rails or proof panels.
failure_message: Git Tools default mode must expose a usable workflow surface.
next_probe: layout.ownerProbe
source_binding: git-tools.binding.project-workflow
test_binding: git-tools.test.semantic-adapter
```

```historical-mcel-runtime-check
id: git-tools.runtime-check.default-required-regions
app: git-tools
status: specified
mode: default
contract: git-tools.contract.default.app-health
check: required-regions-visible
severity: critical
observes:
  - "#git-tools-app"
  - ".git-tools-shell"
  - "#git-project-selector-panel"
  - "#git-project-workflow-surface"
required_regions:
  - git-tools.region.root | #git-tools-app | Git Tools app root
  - git-tools.region.shell | .git-tools-shell | Git Tools shell
  - git-tools.region.project-selector | #git-project-selector-panel | Project selector
  - git-tools.region.workflow | #git-project-workflow-surface | Project workflow surface
expects:
  - Root, shell, project selector, and workflow surface remain visible.
failure_message: Git Tools default mode must preserve project selection and workflow.
next_probe: layout.baseline
source_binding: git-tools.binding.project-workflow
test_binding: git-tools.test.semantic-adapter
```

```historical-mcel-runtime-check
id: git-tools.runtime-check.default-overlay-policy
app: git-tools
status: specified
mode: default
contract: git-tools.contract.default.app-health
check: overlay-policy
severity: warning
observes:
  - "#mc-widget-editor-root"
  - "[data-mcel-proof-surface]"
  - ".floating-tab"
  - ".side-tab"
expects:
  - MCEL/widget/proof overlays are not visible while running the default Git Tools workflow.
forbids:
  - shared.overlay.widget-editor | #mc-widget-editor-root | Widget editor overlay
  - shared.overlay.proof-surface | [data-mcel-proof-surface] | MCEL proof surface
  - shared.overlay.floating-tab | .floating-tab, .side-tab | Floating diagnostic tab
failure_message: Git Tools default mode should not be covered by diagnostic overlays.
next_probe: overlay.detector
source_binding: git-tools.binding.project-workflow
test_binding: git-tools.test.semantic-adapter
```
