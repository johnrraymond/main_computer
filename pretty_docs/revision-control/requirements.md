# Revision Control — user requirements

## Purpose and scope

A user must be able to manage revisions of Main Computer, independent projects and selected documents/spreadsheets using the same revision service and Gitea integration. They may work directly in Revision Control or use a context-scoped workspace from an originating editor. The service must operate without the standalone UI being open. Existing Git Tools functionality is the minimum preservation baseline, not the limit of the new application.

Requirement IDs are stable design references. Classification: **existing** = source contains a relevant incumbent implementation path, not proof of successful execution; **inherited target** = incumbent documentation specifies the capability, but runtime completeness must be checked; **new** = requested replacement capability; **open** = unresolved policy/design decision. All requirements are targets for the replacement unless explicitly open.

## User requirements

| ID | Classification | User outcome |
| --- | --- | --- |
| R01 | Existing | Discover and enroll repositories/projects by path and name, distinguish Main Computer, select a project, inspect it, lock/unlock it, archive/restore its registry entry; distinguish registry archival from deleting files. |
| R02 | Existing | Inspect repository capabilities, Git root/metadata, HEAD, branch, working status, remotes and readiness; diagnose missing Git, non-repository, absent HEAD, detached/conflicted states and unavailable tools. |
| R03 | Existing / inherited target | Inspect changed, staged, untracked, deleted, ignored and blocked files; filter, group and select an exact set; inspect differences and relevant evidence; preserve unselected work. |
| R04 | Existing / inherited target | Preview and execute selected-file commits with message and author identity, dry run, grouped or per-file mode as supported, exact staged-path evidence, progress, cancellation, result hashes and remaining dirty files. Never silently include unrelated staged or dirty files. |
| R05 | Inherited target | Create a branch from a known base, safely switch to an existing branch, put selected work on a branch and push it; refuse destructive checkout or unauthorized mixing; optional explicit stash/shelve with recovery. Merge is a proposed workspace capability, not certified incumbent parity; establish its exact scope before implementation. |
| R06 | Existing / inherited target | Inspect, preview and edit `.gitignore` with exact rules and affected paths; distinguish tracked from untracked and offer separately confirmed stop-tracking/keep-local when applicable. |
| R07 | Existing / inherited target | Inspect secrets/filter findings by rule and selected scope; configure applicable protection, see progress, remediate or refuse unsafe commit. Preserve canonical `local.secrets`, `.gitignore`, `.githooks/pre-commit` and hook configuration relationship for Main Computer; never expose raw secret values in normal UI/evidence. Distinguish scanner-unavailable, missing protection and unresolved findings; any allowed override must preserve documented protection and evidence. |
| R08 | Existing | Inspect patch inventory, read patches and dry-run evidence, apply authorized patches, inspect effects and failure/recovery evidence. Preserve existing patch format/workflow; no new patch format required. Patch generation is a proposed capability from the mockup; establish its exact scope before implementation. |
| R09 | Existing | Inspect archive-file candidates/status, select exact paths, preview and execute archive branch/file operation; show branch, effects, retained local changes and evidence. Do not conflate project registry archive, file archive branch and system snapshots. |
| R10 | Existing | Inspect, read, run, delete and ordain/unordain Git shims; access governed console execution, AI-generated shim extraction/control planning and AI assistance as supported. Retain advanced operational capabilities without making console/AI the default workflow. |
| R11 | Existing / inherited target | Inspect Gitea/Docker service availability, manage supported lifecycle actions, show readiness and blockers, and see operation progress/cancellation. Service administration is independent of project publishing. |
| R12 | Existing / inherited target | Prepare and configure local Gitea targets: owner, repository, protocol, remote name and URL; provision/verify repository where supported; configure/repair `local-gitea`, push current HEAD and keep `origin` unchanged by default. Explicitly confirm any origin replacement. |
| R13 | Existing / inherited target | Inspect and configure external remotes; push current HEAD to `origin` by remote name, not a GitHub-specific assumption; see URL, auth/rejection evidence, missing-origin setup and recovery. |
| R14 | Existing | Plan and set up supported Gitea push mirrors; expose target, direction, credentials readiness and outcome. No implicit mirror setup as part of a normal local push. |
| R15 | New | Review revision history by repository, group or document; inspect commit, author, time, affected paths and revision identity; compare two revisions or a revision with current saved content; retrieve previous content and safely restore it. |
| R16 | New | Register optional document/spreadsheet revision groups and membership; associate authorized repository and remote scope; inspect/change policy, enable/disable automation and inspect state. Groups are not inherently repositories. |
| R17 | New | From an open document or spreadsheet, access history, compare/open/restore and explicitly commit/push without learning Git plumbing or configuring credentials in the editor. Only the authorized scope is eligible for changes. |
| R18 | New | Support configurable automatic commits for opted-in document/spreadsheet groups and separately configurable automatic push. Manual operation remains available. Do not impose automation on Main Computer or unrelated projects. |
| R19 | New | Show local saved state, commit state and remote synchronization state independently. A failed push retains the local commit. Inspect remote-specific divergence and use explicit fetch/pull/push subject to safety and authorization. |
| R20 | New | Operate and monitor jobs independently of current UI, with durable receipts/recovery, cancellation where meaningful, visible partial success and safe retry/reconciliation after restart or network loss. |
| R21 | New | Use unified revision authority for all consumers, including Main Computer and other projects; no separate editor Git client, per-editor credentials or global selected-project dependency. |
| R22 | New | Start quickly with lightweight state restoration; load only visible workspace evidence on demand; no full inventory/status/patch/shim/Gitea sweep at mount. Unrelated workspaces remain independent. |
| R23 | New | Navigate and embed through MCEL, preserve editor identity, multiple independent embedded scopes, focus and nested address state; closing/reloading UI does not repeat operations or restore expired approval. |
| R24 | New | Provide accessible loading, empty, stale, disabled, denied, busy, failure, recovery and success states with concrete reason/next action; never represent preview as completed work. |

## Revision policy distinctions

Main Computer and other projects use deliberate repository-level revision management by default. Existing project locking, publishing, filtering, archive, patches and advanced tools remain accessible. Optional application-managed revision groups primarily address documents and spreadsheets. A group specifies repository, path/object membership, owner, permitted consumers, commit and push policies, exclusions and remote binding. It is not an authorization grant. A document may be committed without pushing, and a save does not imply either. Scope must be visible. Policies need an explicit opt-in and separate authorization for unattended operations. Automatic operation must respect the same guards as manual operation. No implicit adoption of every open document.

## Open requirements and decision gates

| ID | Decision not yet made |
| --- | --- |
| O01 | Exact automatic trigger(s): manual checkpoint, save, inactivity/debounce, scheduled interval; batching and defaults. Manual checkpoint remains available even with automation disabled. |
| O02 | Group membership overlap, rename/move semantics, document identity across paths, and repository provisioning defaults. Deny ambiguous writes until rules are decided. |
| O03 | Retention/pruning, large or binary document strategy, remote access outside local Gitea, and any history-rewriting operations. No destructive retention by default. |
| O04 | Whether document-level push uses a dedicated branch/repository or an explicitly approved shared-branch push. Git pushes refs, not individual files; never claim a scoped push when other commits would be sent. |
| O05 | Exact editor comparison adapters and fidelity for each supported document/workbook format; unsupported format must have an honest fallback. |
| O06 | Detailed layout/theme, initial workspace preference and final command names. The UI specification gives a starting design, not a new visual framework. |
| O07 | Full equivalence or separate continued existence of incumbent system/debug-asset snapshots and editor save-concurrency fences. Not authorized for retirement by this campaign. |

## Source evidence and parity ledger

Inspected baseline paths (source presence only):

- `main_computer/git_tools.py`: `git_projects`, add/select/archive/restore/lock/inspect, `git_status`, `save_project_gitignore`, security scan workers/events, `git_project_archive_files_status`, `archive_git_project_files`, commit job methods, project action runner, patch/dry-run methods, shim list/read/run/delete/ordination, AI brief/control/shim extraction and console; Gitea service/status/actions, remote target preflight, configure/setup/push, external remote and mirror plan/setup. R01–R14.
- `main_computer/git_commit.py`: selected-set and one-at-a-time commit, dry-run, identity, path validation, merge-state check, job events/cancel. R03–R04. Test real index safety rather than assume it from method names.
- `main_computer/viewport_route_dispatch.py`: `/api/applications/git/` routes for projects, status, project actions, archive-files, gitignore, commit start/cancel/stream, secrets-filter stream, patches/read/apply, dry-run/read, shims, console, control/plan, ai-shim, server status/operation/cancel/action/target-prefunk/remote/configure/setup-local/push-local/external/remote/mirror/plan and mirror/setup. Preserve behavior, not necessarily these routes forever.
- `main_computer/web/applications/apps/git-tools.html` and `main_computer/web/applications/scripts/git-tools*.js`: project panels/wizard, file basket, commit, ignore/filter, archive, patch inventory, server panel, shim console, semantic adapter/bridge and layout. Review incumbent user-facing actions and edge cases before closure.
- `pretty_docs/mcel-git-tools-requirements.md` and `pretty_docs/git-tools-project-level-publishing.md`: preflight versus real execution, selected-file staging, branch and push workflows, local secrets, project-level actions and recovery. `pretty_docs/git-tools-backend-decomposition.md`: incumbent performance and read-model constraints.
- `main_computer/revision.py`, `main_computer/viewport_routes_revision.py`, `main_computer/web/revision.html`: local system/debug asset snapshot, diff and restore path. Separate from Git commits. `main_computer/onlyoffice_revision_fence.py`: candidate save fence protecting workbook writes against stale base; not Git history. Do not bypass or retire these by assumption.
- `tests/test_git_tools.py`, `tests/test_git_tools_*`, `tests/test_mcel_git_tools_*`: existing evidence to reproduce or supersede with witnessed parity tests.

No generalized automatic document/spreadsheet commit-group implementation was established in the source inspection. R16–R18 are new requirements. This ledger captures the identified feature families; it is not a completed exhaustive behavioral trace or runtime certification. Before cutover, expand each into incumbent action/route, fixture, expected effect, replacement intent and witnessed result. Preserve any newly discovered capability or obtain an explicit user decision before retiring it.
