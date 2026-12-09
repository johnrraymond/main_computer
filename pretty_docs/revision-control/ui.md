# Revision Control — native MCEL UI contract

This specification records the two conceptual mockups agreed as the starting point for design. It defines information architecture, scope, interactions and states rather than fixed CSS or a new chrome implementation. Sample names and values are fictional. Native MCEL composition, existing theme/chrome and shared controls govern actual rendering. No legacy Git Tools HTML or startup bridge is to be transplanted.

## 1. Standalone workspace

Desktop reference (not literal pixel geometry):

```text
Revision Control                                   Gitea: last known state
[ Repository: Main Computer       v ] [ Branch: main v ] [ Sync ]
--------------------------------------------------------------------------
REPOSITORY               Working changes / Main Computer / main
  Overview               Changed files: 4      Unpushed revisions: 2
> Working changes        [Filter] [Group] [Refresh]       2 selected
  Revision history       [x] M  editor.js               [Inspect diff]
  Branches               [x] M  document_service.py
  Patches                [ ] A  test_document_revisions.py
  Synchronization        [ ] M  README.md
                         Selected scope / protections / blockers
MANAGEMENT               Commit message [...............................]
  Repositories           [Preview] [Commit selected] [Commit & push...]
  Revision groups
  Ignore & exclusions    Operation evidence / receipt (when applicable)
  Archives
  Git services
  Operations
  Settings / advanced
--------------------------------------------------------------------------
Revision service: idle                          0 active operations
```

Use the existing MCEL navigation rail, content surface, contextual actions and chrome rather than implementing a second shell. The top context identifies selected repository, branch and relevant remote. Global management is not accidentally scoped by the current repository; when an action needs a repository it must explicitly identify it. Context and status remain visible while operating. Gitea status at mount is last-known/unknown, never an invented connected indicator. Do not force a remote request to render chrome. Use compact data-oriented controls, not a collection of decorative status cards. A narrower viewport may collapse navigation and move evidence into a detail pane, without hiding scope or safety information.

### Navigation and functional surfaces

| Workspace | Initial data on entry | Primary controls and outcome | Requirements |
| --- | --- | --- | --- |
| Overview | Selected repository summary, local identity and cached remote evidence | Inspect readiness; explicit refresh; direct project-level Push to Local Gitea / Push to Origin; explain blockers | R01–R02, R12–R13, R19 |
| Working changes | Repository working-tree evidence; no remote discovery by default | Filter/group/select exact paths; inspect diff; preview ignore/filter and stage/commit; message, identity, commit mode; explicit preview/confirm; commit selected or commit then push to named target | R03–R07 |
| Revision history | Paged revision list for selected scope | Select revision, inspect changed paths and metadata, compare/open, restore selected scope with preview; inspect branch and remote receipt | R15 |
| Branches | Current branch and local branch list | Create from base, safely switch, selected-work branch workflow, preview dirty impact; merge only after branch scope review (R05) | R05 |
| Patches | Patch and dry-run inventory only | Read patch, inspect diff/impact, apply with confirmation, inspect dry-run results and recovery; generation if defined | R08 |
| Synchronization | Configured targets, local ref and last-known divergence | Select target, fetch, pull, push; show actual source/destination ref and outgoing commit set; separate local Gitea and origin actions; configure missing remote | R12–R14, R19 |
| Repositories | Registry, including active/archived entries | Enroll by name/path, select, inspect, lock/unlock, archive/restore; mark Main Computer explicitly; actions on each project | R01 |
| Revision groups | Group registry and policy summary | Create/enroll, select scope, inspect members and owning app, configure opt-in commit/push policy, enable/disable, inspect pending operations; do not auto-enroll other repositories | R16–R18 |
| Ignore & exclusions | Selected repo rule and protection state, fetched only on entry or commit preflight | Preview exact `.gitignore` rules, tracked/untracked effect; explicit stop tracking; scan selected files, review masked findings, remediate, configure denylist/hook coverage | R06–R07 |
| Archives | Registry archives or selected-repo archive candidates, separate modes | Restore registry record; preview selected-file archive to named branch; execute and inspect local effects; link separate system recovery if appropriate | R01, R09 |
| Git services | Cached service inventory, explicit service-status probe | Gitea/Docker readiness, lifecycle, provisioning, credentials readiness, target config, mirror plan/setup, status/progress/cancel; never require this view merely to push a project | R11–R14 |
| Operations | Paged jobs/receipts filtered by scope or all | Inspect progress/events/result, cancel where applicable, reconcile uncertain effects, retry failed phases; navigate away without cancelling | R20 |
| Settings / advanced | Applicable config and capability flags | Project settings, governed console, shim inventory/read/run/delete/ordination, AI assistance/control plan/extraction; use existing Terminal/Code Editor presentation where appropriate, without losing governed execution boundaries | R01, R10 |

The UI may move individual commands into contextual menus/details rather than make every action a separate tab. Do not eliminate a required action. Workspace labels are proposed, not immutable. Provide keyboard navigation and accessible control names; preserve selection and scroll on ordinary evidence refresh; don't carry selections to a different scope. Revalidate selected paths against fresh evidence before execution.

### Working changes and operation flow

The file basket shows status with text/symbol, repository-relative path, eligibility and selection. Distinguish index state from working-tree state; show previously staged but unselected paths. Selecting a directory or group resolves to the exact eligible path set shown at preview. Diff is supporting evidence and must not implicitly stage files. Preview shows intended paths, branch/base, message, author, ignore/secrets protection and blockers; confirm ties to that version of evidence. Commit button starts real execution, not a plan disguised as success. Commit & push explicitly chooses a target and shows outgoing commits; if commit succeeds but push fails show both outcomes, offer push-only retry, and never repeat the commit blindly. Show hash(es), exact paths, remaining changes and operation link after success. On stale preview or scope change, invalidate approval and explain why.

### Synchronization and remote management

Local Gitea is a first-class project publishing target, not a prerequisite to every commit. Show configured remote name, URL (credential-redacted), current local/remote ref, freshness, ahead/behind counts if known, and actions with reasons when unavailable. Preserve `origin` by default. A local target preflight, repository provision, remote configuration, push and external mirror are distinct steps with receipts and explicit authorizations. Push from a group/document must never imply that Git transports only that file; see service contract. Pull/merge conflicts require a separate review surface and no silent destructive resolution.

### Operation state

Show idle, preparing, awaiting confirmation, queued, running, cancel requested, succeeded, partially succeeded, refused, cancelled, failed and uncertain as distinct states. A spinner is not a receipt. Show meaningful progress and safe cancellation limits; operation details remain accessible across route changes and reload. Failure shows reason and next action. Refresh buttons do not run mutations. A user can continue unrelated work where service policy permits.

## 2. Editor-ingested Revision Control workspace

Document Editor and Spreadsheet Editor ingest one shared MCEL workspace, scoped to the active document/workbook. Do not embed the entire standalone application's navigation or write a second Git/Gitea UI. Host remains authoritative for editor content, dirty state, save and rendering; Revision Control owns the embedded controls and revision-service interactions. The panel is collapsible; an expanded/full-width comparison may use a host-provided comparison surface when needed. Proposed default is a right-hand rail/pane, adapted to the host's existing MCEL layout; no new chrome scheme.

```text
Document Editor: Chapter 12.docx                  Saved locally    [Revisions]
-------------------------------------------------------------------------------
Editor content                                    Revision Control      [Close]
                                                  Document: Chapter 12.docx
                                                  Group: Scarab Cycle
  CHAPTER XII                                     Remote: Gitea / manuscripts
                                                  Uncommitted saved changes
  The last light of evening ...                   [History] [Commit] [Policy]

                                                  > Chapter 12 — Dialogue revisions
                                                    Today 14:32   a7b32f1
                                                    Revised opening sequence
                                                    Today 10:18   d9e120a
                                                    Completed first draft
                                                    Yesterday    f2c8b71

                                                  Selected revision: a7b32f1
                                                  [Compare with current]
                                                  [Open revision]
                                                  [Restore revision...]
-------------------------------------------------------------------------------
Page 1 of 8                                      1 local revision awaiting push
```

### Entry and enrollment

- Host provides the authorized active document/workbook identity, not a raw path guessed from a URL or global selected project. Resolve to repository/group/path and allowed actions through the service. Show document name and group with remote name/target only when known.
- If not enrolled, show `Not under revision control` with explicit enroll/choose-group action if permitted. Do not create a repository, group, commit or push merely by opening the panel. If resolution fails, show error and retry. Read-only/unauthorized users see only permitted controls.
- Show independent statuses: editor dirty/unsaved, saved locally, uncommitted saved changes, committed locally, push pending, remote confirmed/unknown, conflict. Do not label a dirty buffer committed. When remote is unavailable, local history and commits remain usable where authorized.

### History tab (default proposed)

Request paginated history for this document only. Rows show message, author if available, time, stable revision identifier and relevant version/path. No repository-wide log mixed into the default view. Select a row and enable actions according to permissions, current saved/dirty state and supported renderer. Empty history suggests an explicit first checkpoint, never creates one automatically. A renamed document's history semantics must be decided (O02); do not silently attach history from a different document.

- **Open revision:** open a read-only historical document/workbook in the host using authorized revision content. Do not overwrite the current working file or discard editor state.
- **Compare with current:** identify selected version versus saved current version; if unsaved editor content is included, label it explicitly and use host support. Provide meaningful document comparison (paragraphs, formatting if supported), and workbook comparison (sheet, cell, formula/value/format as supported). Raw binary Git diff is not a meaningful default. Fall back to honest metadata/download/read-only opening when a format cannot be compared.
- **Restore revision:** preview scope, base and target, explain unsaved changes, confirm with current editor and service authority. Preserve a recoverable prior version and refuse stale/conflicting saves. Restore only this file, not checkout/reset whole repository. Host reopens/reconciles actual restored bytes and reports result. Restoring does not imply commit or push; make follow-up explicit/policy-governed.

Comparison reference:

```text
Compare document revisions · Chapter 12.docx
Previous revision a7b32f1            Current saved revision (or labeled draft)
[Rendered historical content]        [Rendered current content]
[Removed text / change marker]       [Inserted text / change marker]
Summary: 1 paragraph modified       [Back] [Restore selected revision...]
```

Use host rendering capabilities; visual red/green alone is insufficient. Workbook comparison uses sheet/cell coordinate and old/new semantic value, not prose paragraph diff. Historical content is not an editable live document unless explicitly saved as a new authorized object.

### Commit tab

```text
Commit message [......................................]
Scope: Chapter 12.docx (saved content, exact path)
[Save first, if required]   [Preview]   [Commit revision]
[Commit & push to Gitea...]   (show actual outgoing commits before approval)
Local revisions awaiting synchronization: 1
[Push revisions...]          [Operation evidence]
```

Resolve exact authorized saved version. Commit must not include unrelated files. Host supplies a save/flush boundary only with its existing authorization and concurrency checks. If unsaved, request save or explicitly allow committing the last saved version with clear label; never silently capture stale bytes as current edits. Message may be user-entered or policy-generated for automation; show resulting message and hash. Push action obeys ref-level scope authorization; if not possible within document authority, show the blocker and a link to the full Revision Control workspace for approved broader action. No editor-held Gitea credentials.

### Policy tab

```text
Revision group: Scarab Cycle   [Inspect group]
Effective policy: inherited / explicit override (if allowed)
[ ] Automatic commits
    ( ) On save          ( ) After inactivity
    ( ) Scheduled        [timing / batching setting if supported]
Manual checkpoint remains available
[ ] Automatically push committed revisions
Remote: Gitea / manuscripts    [Review scope & approval]
[Save policy]   [Cancel]
```

These triggers were illustrated in the mockup, not settled policy choices. Present only supported triggers; unimplemented options must be clearly unavailable. Default opt-in off for new groups until the user explicitly chooses otherwise. Explain inherited policy, who may edit it, whether change affects group or document, eligible paths, automatic operation scope, authorization, pending jobs and remote behavior. A manual checkpoint is not an automatic trigger; it stays available regardless. Changes need explicit save/confirmation, not mutation on every checkbox toggle. Disablement stops future scheduled admission; show any running work and cancellation capability separately.

## 3. MCEL navigation, composition and lifecycle

Follow `pretty_docs/mcel/navigation-law-v1.md`: separate logical address, live instance, containment, admission and effect receipt. Standalone app owns its route/workspace and current repository context. Editor owns its address and nested embed descriptors for all admitted embedded instances, not a single global URL overwritten by Revision Control. Embedded address changes update the parent-owned nested context through the navigation authority; they need not expose the entire nested address as the browser's top-level URL. Multiple editors and multiple embeds can have different scopes. Do not infer identity from iframe URLs, parent DOM inspection or global selected repository.

On open, validate admission and scoped handoff; on document switch, detach/rebind or open correct instance and cancel stale read requests; on close, release UI subscriptions and presentation state but do not cancel accepted jobs. On reload/back/forward, restore admitted instance/address/focus using fresh authorization; never replay commit, push, restore, old grants or approvals as navigation. A link to the full Revision Control app uses declared navigation, includes only necessary authorized context, and does not smuggle credentials or mutation effects in a URL.

Startup must not reproduce `initGitToolsApp()`/`refreshGitTools()` fan-out: restore lightweight context and issue only the current workspace's bounded reads; an embedded History tab asks for scope resolution/history, not project inventory, server status, patches, shims or repository-wide scans. Background policy jobs run independently of UI and must be attributable to policy, not mount. See acceptance for instrumented request tests.
