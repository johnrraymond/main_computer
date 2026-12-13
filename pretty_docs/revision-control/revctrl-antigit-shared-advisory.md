# REVCTRL-INT01 / ANTIGIT05 — Shared revision intelligence audit and first correction

Basis: repository export main_computer_test-20261212-212920, not the live checkout. The AntiGit implementation in that export predates the current installed AntiGit. The shared service and route edits are applied using guarded anchors on installed files. No claim of live Windows, graphical application, or GitHub acceptance.

## Governing model

One semantic authority, separate from transport and execution. AntiGit is an advisory client. The app, CLI and future AI bindings must consume the same typed evidence and decision rules. A Git primitive may extract bounded facts; Git mutation is not a substitute for analysis. Synthetic pockets are qualification fixtures. No repository cloning, staging, stashing, or fetching in ordinary advisory calls.

## Audit

The 23 intents in `semantic-intent-catalog.md` are targets, not a capability certificate. Source inspection finds:

| Faculty | Actual authority | Gap |
|---|---|---|
| Project scope, status, history | service.Git/RevisionService, History | Bounded observations; indirect/linked checkout not supported; primary with worktrees supported for reads. No semantic preservation decision. |
| Preserve selected work | SelectedRevisions.snapshot/plan/execute, Advanced.precise/changeset | Exact selected content, approval binding, isolated index. User chooses scope; not inferred from untracked content. |
| Set aside/recover work | Advanced.ref_evidence/shelf_commit, recovery, HistoricalOperations | Named shelf commits preserve selected bytes without moving HEAD/index; not an automatic stash-and-clean recommendation. |
| Integrate incoming | Advanced.composition, integrate_revision/branch | Exact-entry comparison with single merge base. Overlapping different entries are refused, even disjoint text edits. Commits preserve working files; not conventional pull semantics. No general native merge equivalence. |
| Publish | RemoteOperations, GitRemote, origin_publication | Target binding, ancestry/rejection, outgoing object checks and approved operation receipts. No generic safe choice among competing integration and publication plans. |
| Rebase/reset/revert | historical operations, recovery, checkout | Compensating revisions and recovery exist. No complete general sequential rebase/reset consequence solver established. |
| Protect/exclude | Advanced.exclusions, ignore_rules, origin publication checks | Explicit rule inspection; no automatic semantic decision about untracked file intent. |
| Operation authority | SelectedRevisions, HistoricalOperations, remote_ops | Typed intents, approval digest, recovery and receipts. Retain existing authorization. |
| Layout / groups / UI | Git.probe, checkout, group routes/runtime, MCEL app | Typed app operations are not proof of automatic intent inference. Current advisory endpoint not yet surfaced in native graphical UI. |

## First correction

`revision_service.advisory.advise` provides two read-only intents, `review` (I02/I03/I05 candidates) and `incorporate_incoming` (I17). RevisionService.observe and GET `/api/revision/repositories/{id}/advice` and `/incoming-advice` consume it; AntiGit uses the same function for bare invocation and `pull`. Other existing AntiGit commands are not changed by this tranche. They retain the earlier implementation and are not part of the qualified advisory path.

The observer uses existing bounded read-only Git facts, no whole-repository inventory, no native merge execution in production. Incoming analysis identifies cached upstream identity, unique merge base, relationship, touched paths, overlapping committed entries and dirty/untracked path collision candidates. Bounded three-way text analysis distinguishes identical changes, competing edits, disjoint edit candidates and unqualified cases. Adjacent edits, repeated alignment anchors, binary, mode/entry differences, missing or multiple merge bases and large inputs must not be declared clean. No semantic compatibility or native Git merge equivalence claimed; renames, attributes/custom drivers, ignored paths, submodule state and actual live remote are not fully modeled. Results are candidates, not a permission or guarantee. No execution planner changed yet.

Bare review does not enumerate ignored content, inspect raw untracked file bytes, classify private content, or claim it is safe to stage or stash. It proposes review for selected commit or shelf, keeping the operator's semantic selection explicit. Existing Git read limits apply; failure is not a clean result. Git status may inspect tracked and untracked filesystem metadata, but no content copies or full byte-hash inventories. Observations are not atomic; do not reuse as approval. Cached upstream is not live GitHub state. The direct CLI needs no registry initialization. The app uses its existing scoped registry boundary.

## Qualification and next work

Synthetic fixture tests compare committed text cases with a native merge witness after confirming the advisory read has not changed the fixture. Additional cases cover dirty/untracked collision, linked worktree registration, VS Code branch annotations, unborn/no-upstream state, app/CLI shared results and bounded ambiguity. Production operation admission remains unchanged.

Next: qualify stronger three-way alignment/rename/attributes handling and working/index/ignored collision analysis; connect bounded analysis to existing integration planning and visible MCEL alternatives; add read-only fresh remote object transport without importing into production; extend shared operation analysis for push, rebase, cherry-pick, reset and revert; retire legacy full-copy rehearsal paths as replacements are qualified. Do not grant write permission from advisory evidence.
