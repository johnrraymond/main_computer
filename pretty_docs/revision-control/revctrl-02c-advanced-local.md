# REVCTRL-02C — Advanced local revision management

## Authority and semantic contract

Build on accepted B1/B2/B3 and the existing authenticated singular `/api/revision` domain. No legacy Git Tools imports, route migration, UI registration, production write authorization, network requests, or background repository scans. New intents use the same immutable expiring plans, digest approval, operation idempotency, executor capacity, per-project exclusion, native Git locks and durable operation receipts. User intentions are typed, never raw command strings. Project registry locks and isolated write roots remain prerequisites for every repository mutation.

The version endpoint advances to `0.4.0` / `REVCTRL-02C`. All operations below are functional within the stated bounds. No legacy parity claim. API bodies remain bounded (128 KiB for the revision route, rather than the prior 16 KiB); gateway admission remains unchanged. Standard Git patch and portable content patch payloads are bounded to 100,000 encoded/serialized characters, with a smaller standard export limit. Normal repository read/write limits remain in force. In particular, Git calls use the existing five-second per-command timeout except the bounded checkout child (30 seconds). No UI code is changed.

## Read and registry API

All repository resource routes use prefix `/api/revision/repositories/{project_id}`. Project ID is a registered repository context. History, refs, operations and planning APIs from prior tranches remain.

| Method | Suffix | Contract |
|---|---|---|
| GET | `/branches` | List local branch refs and exact object IDs (bounded to 200). |
| GET | `/shelves` | List durable `refs/revision-service/shelves/*` references. |
| GET | `/archives` | List real archive branches `refs/heads/revision-archive/*`. |
| GET | `/recovery` | Bounded last 100 reflog records across refs, with exact object IDs, selector and subject; no ref writes. |
| GET | `/precise-diff?path=...` | UTF-8 base vs current working file, digest pair, anchored edit blocks and selectable units. |
| GET | `/ignore-rules?path=...` | Literal `.gitignore`, ordered lines, byte digest or null, newline convention and terminal-newline indicator. |
| POST | `/exclusions` | `{ "paths": [...] }`; exact path ignore decision, matching rule source and pattern, including negations. No rule writes. |
| POST | `/patch-export` | `{ "before": exact_oid, "after": exact_oid, "paths": [...] }`; portable content-patch v1 with exact preimage Git entries and target base64 bytes/modes, including additions/deletions/binary. |
| POST | `/git-patch-export` | Same fields; ordinary full-index Git diff including binary patch, base64 data, SHA-256 and exact paths. |
| GET | `/changesets` | List persistent named selections (bounded to 100 per project). |
| POST | `/changesets` | `{ "name": ..., "paths": [...] }`; create persistent version-1 set. |
| POST | `/changesets/{id}/update` | `{ "expected_version": n, "name": ..., "paths": [...] }`; replace named selection, version CAS. |
| POST | `/changesets/{id}/close` | `{ "expected_version": n }`; close without deleting record or committing. |

Change sets are user-maintained selections, **not automatic revision groups**, Git staging, or commit history. They may overlap. They are not automatically closed after commit. A change-set plan binds the set ID/version and exact selected content; later changes invalidate approval, and active repository operations prohibit change-set mutations. Registry mutations are refused for locked/archived projects; no implicit repository writes from creating a selection.

## Semantic intent API

POST `/api/revision/intents` with common `kind`, `project_id`, `expected_version` and the fields below. Plan retrieval, approval, events, cancellation and explicit reconciliation are the existing B2 methods. No Git command endpoint. `message` is a bounded nonblank one-line message; exact full object IDs are required. Ref names are portable and validated by Git.

| Kind | Additional fields | Actual effect |
|---|---|---|
| `create_branch` | `name`, `revision` | Create absent local branch at exact commit; no checkout. |
| `rename_branch` | `name`, `new_name`, `revision` | Atomic CAS create destination/delete source; inactive branch only, no tracking/config metadata or linked worktrees. This is a ref rename, not migration of branch-specific configuration/reflog. |
| `retire_branch` | `name`, `revision` | Delete inactive branch only if its tip is ancestor of current HEAD. No force deletion. |
| `switch_branch` | `name`, `revision` | Switch to existing exact local branch, materialize index and tracked worktree. Clean-only, no force or overwrite-ignore. See limits below. |
| `recover_revision` | `name`, `revision` | Make a new local branch pinning exact reachable or still-present commit, including reflog-discovered objects. |
| `preserve_changeset` | `changeset_id`, `changeset_version`, `source`, `message` | Preserve exact current selection with B2; plan binds group version. `source` is `worktree` or `index`. |
| `preserve_precise_work` | `path`, `before_sha256`, `after_sha256`, `choices`, `message` | Commit selected edit blocks/line units from a tracked UTF-8 working file. Unselected bytes remain in worktree. Other staging preserved. |
| `preserve_shelf` | `name`, `paths`, `source`, `message` | Create a durable named shelf commit rooted at current HEAD (or empty root); preserve selected content without moving HEAD, index or working files. |
| `retire_shelf` | `name`, `revision` | Remove shelf ref only if exact shelf commit is already an ancestor of current HEAD. A cherry-picked equivalent tree is not proof of retained original ancestry. |
| `archive_selected_work` | `name`, `paths`, `source`, `message` | Create/extend separate archive branch with selected existing contents, including unchanged tracked or untracked regular files. First archive commit has no parent; later commits CAS the prior archive tip. No removal in this operation. |
| `remove_archived_file` | `name`, `revision`, `path`, `expected_sha256` | Remove one local file only after verifying exact current content/mode and archive reachability. Retain original in private recovery folder; index/HEAD untouched. Later selected deletion commit is separate. |
| `apply_revision_patch` | `patch`, `message` | Verify exact content-patch preimages and target bytes; create a new commit with exact patch effects and preserve working bytes. Reverse by exporting with source/target swapped. |
| `apply_git_patch` | `data`, `paths`, `reverse` (boolean), `message` | Apply standard Git diff/binary patch to private Git object/index store; verify actual changed paths exactly match approved selection; commit verified result via existing isolated-index transaction. No original object mutation during plan. Explicit reverse flag. |
| `integrate_revision` | `revision`, `message` | Integrate non-merge commit via exact parent/current/target entries, preserving local unrelated history and working bytes. Conflicting paths refuse rather than invoking external drivers. |
| `integrate_branch` | `revision`, `message` | Conservative exact-entry three-way merge with one merge base, new two-parent commit. Refuse overlapping changed paths; no automatic line merge. Preserve working bytes. |
| `stop_tracking_selected` | `paths`, `message` | Commit deletion of selected tracked entries, retain their local working bytes; unrelated staging preserved. No implicit ignore-rule insertion. |
| `edit_ignore_rules` | `path`, `expected_sha256` (null if absent), `lines`, `newline` (`lf`/`crlf`), `terminal_newline` | Edit exact approved `.gitignore` working bytes, with original backup; do not commit or stage. |
| `materialize_revision_file` | `revision`, `path`, `expected_sha256` (null if absent), optional `historical_path` | Materialize exact historical content, with explicit approval of current destination bytes (including dirty bytes). Preserve original, index and HEAD. |
| `materialize_revision_absence` | `revision`, `path`, `expected_sha256` | Materialize absence of a regular path in specified revision; preserve displaced working bytes in recovery. No index/HEAD mutation. |

Precise selection choices: `[{"edit": 0}, {"edit": 2, "units": [1]}]`. Omission of `units` selects the complete edit block. Equal-length substitutions, pure insertion and pure deletion can be selected per line; unequal-length replacement blocks stay indivisible. This is a deterministic diff-based selection, not arbitrary hand-written patch parsing. Existing tracked file, no selected-path staging, unchanged mode, at most 128 KiB aggregate text and 4,000 lines. B2 file-level selection still handles binary, add, delete and rename pairs. No force overwrite of staged work.

Patch and integration commit **only**; working files are deliberately preserved, even if they then differ from the new commit. Use explicit `materialize_revision_file` / `materialize_revision_absence` intents to reconcile intended files separately, after inspecting outstanding changes. These are not conventional `git merge`/`git apply` working-tree semantics. In particular, no automatic working-tree materialization of a multi-file integration, no partial conflict-resolution commit, and no silent discard. Branch merge refuses no-tree-change ancestry-only merge and multiple merge bases. Integration ignores no already-applied identical path change, but refuses divergent overlapping entries. Standard Git patch is staged privately in a bare scratch repository referencing original objects as alternates; scratch objects/index are isolated and discarded. This does **not** replace the existing Main Computer patch harness (patch-file inventory, strict-root matching, reports, backups and ZIP application remain a separate obligation).

## Durable execution and recovery

- Ref mutations: atomic `update-ref --stdin` transaction with old-object CAS, no dereferencing symbolic refs. Journal all expected ref transitions and record writer PID before commands are released. Reconciliation recognizes all-old/all-new only, blocks unknown/mixed outcomes. Rename/retire refuse active branch and configured branch metadata. Archive/shelf builds exact verified tree in temporary index; preserve bytes in reachable commit before publishing ref; no worktree or index mutation. Archive extension CAS checks original tip. Archive cleanup has its own explicit per-file plan and reachability check.
- Composition commits: reuse B2 isolated commit and next-index construction, exact tree/parent/identity/blob verification, native index lock and recoverable ref/index journal. Supports two-parent integration commits. Precise content or historical/patch output bytes are independently hashed and revalidated; originals not overwritten. Security scan coverage remains not implemented and isolated-only.
- File edits/materialization/removal: reuse B3 private same-volume recovery folder `.git/revision-service-restore-{operation_id}/previous`. Byte digest and mode checked against approved state; original retained; exclusive hardlink publication for file replacement, no overwriting foreign destinations; deletion uses relocation only. Interrupted removal is recognized only with exact retained original and absent destination. Reconciliation never blindly retries. Retention/GC of backups remains explicit future work.
- Clean switch: require attached committed branch; verified index equals parent tree; `git status` clean including ignored/untracked files; independently hash each current tracked file. Destination and source regular portable paths only, no attributes or linked worktrees, maximum 256 paths and 64 MiB per tree; individual files <=16 MiB. Refuse directory/file path transitions, special modes, indirect metadata and content conversion. Gated child journals PID before Git switch can run; marker written only after child has exited/reaped Git. No force, no automatic retry, no overwrite-ignore. Verify exact target HEAD/index and working bytes after execution. Recovery verifies complete old or new state; mixed/unknown state is blocked, not reset. A child whose outcome marker is absent is intentionally not assumed dead/safe. Process-termination after publication tested; no claim of arbitrary power-loss atomic checkout or protection against uncooperative external filesystem writers. These limits keep production writes disabled.

## OxFxM closure accounting

The following is a functional disposition against the existing atomic ledger; feature IDs remain in the prior governing documentation. Coverage here refers to implemented bounded variants, not entire requirement closure.

| Domain | Delivered in C | Remaining obligations |
|---|---|---|
| Branches / integration | Create, inactive ref rename and merged retire; bounded clean checkout; reflog recovery; exact-entry cherry-pick/merge with conflict refusal. | Configured branch rename, worktrees/submodules, detached-head checkout, advanced conflict resolution, rebase, amendment, ancestry-only merge, fully materialized multi-file integration. |
| Change sets and selection | Persistent named selections/version CAS, plan linkage, line and edit-block partial commit, whole-file B2. | Multi-file line/hunk plans, arbitrary unequal-length replacement splitting, automatic change-set population. |
| Shelf / archive / recovery | Durable shelf refs and reads through B3 history/compare/materialize; safe ancestor-only retirement; real archive branch create/extend; explicit verified working-file removal; reflog pinning; recoverable file changes. | Full staged+unstaged+untracked recovery bundle, atomic multi-file restore or cleanup, full shelf switch/unshelve/discard lifecycle, recovery storage retention. |
| S020–S023 exclusions | Read/edit ordered literal ignore rules, per-path preview, stop tracking in a compensating deletion commit retaining local bytes. | Expanded directory/glob preview, generated-file classification policies, index-only untrack variant. |
| S024–S036 security | Existing refusal of unsupported hooks/filters and isolated scope; no production readiness assertion. | Saved security policy, redacted scanners, detect-secrets, local.secrets, governed hook execution, security job events and readiness; not implemented in C. |
| S037–S043 / S100 patches | Bounded portable content patch and ordinary Git diff export, dry-plan validation and exact-scope commit/reverse. | Main Computer patch-harness inventory/application including strict-root/dry-run evidence and reports; no automatic working-tree apply. |
| S044–S048 archive | Ref-backed archives preserve selected content and history, removal separately approves one exact archived file, unrelated index/worktree unchanged. | Batch archive + tracked deletion commit / multi-file cleanup, directory expansion, retained recovery backups lifecycle. |
| Authority / execution | Existing signed API mount, shared durable operations, new real ref and checkout recovery; independent of legacy UI and code. | Windows acceptance, live installed HTTPS ingress, production write handoff, per-editor authorization, power-loss behavior. |

## Acceptance

Run from the repository root:

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_revision_service_revctrl02b1.py `
    tests/test_revision_service_revctrl02b2.py `
    tests/test_revision_service_revctrl02b3.py `
    tests/test_revision_service_revctrl02c.py `
    --junitxml=runtime/reports/revision-control/REVCTRL-02C.xml
```

Linux disposable-repository run: 87 passed (63 prior, 24 new), including independently observed Git bytes, index/tree, refs, merge parents, archive reachability, patch scratch object isolation, negated ignore rules, change-set version CAS, clean/dirty branch switching, process termination after atomic branch rename and completed checkout followed by reconciliation. Expanded existing signed ingress test separately passed with branch creation and persistent change sets. Windows test run is not yet performed; prior indirect metadata symlink test may skip where symlinks are unavailable. No live installed HTTPS run. Do not certify complete local parity or enable production writes. Remaining local gaps should be explicitly scheduled with subsequent consolidated domains rather than marked done.
