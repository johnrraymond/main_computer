# REVCTRL-02B3 — Historical revision management

Implementation addendum to the OxFxM and semantic intent catalog. B3 extends the independent `main_computer/revision_service` and the existing authenticated singular `/api/revision` mount. No changes to Git Tools, system snapshots, shared navigation or editor save handlers. B1/B2 registry, selected revision planner, approvals, durable operation receipts, operation locks and event streams remain authoritative.

## Semantic separation

| Objective | Intent / operation | Effects |
|---|---|---|
| Find, inspect and compare earlier work (I12, I20) | Bounded history and comparison reads | Read exact Git commit/tree/blob objects, no checkout, no network, no ordinary index/ref/working-file mutation. |
| Recover earlier file content (I13) | `restore_historical_file` | Materialize one regular historical file into the working tree; refuse a dirty destination; never commit or push implicitly. |
| Reverse selected historical changes (I20) | `reverse_revision` | Create a new compensating commit from the inverse of a selected ancestor commit's parent delta. Preserve all working-file bytes; update only selected index entries. |
| Establish a named checkpoint (I18) | `establish_checkpoint` | Create a local lightweight Git tag bound to an exact commit. No overwrite, push or branch switch. |

Saving, restoring, committing and publishing are separate semantic operations. For example, a document restoration creates new working content; the existing I03 `preserve_selected_work` may then commit it. Live editors must eventually coordinate restoration with their save fence, not call the isolated filesystem writer against an open document.

The reversal operation is deliberately a history-only compensation with selected index synchronization. It does not check out the new commit or silently delete/replace working files. A working file that previously matched the reversed commit may therefore appear modified or untracked afterward. Its plan discloses this effect. Full working-tree reconciliation is a separate operation and not implemented as a multi-file atomic checkout in B3.

## Read API

All routes require the existing hardened gateway assertion and a registered project/repository ID. No new routing registration is required. The repository's configured read root authorizes inspection; this is not yet editor-file-scoped authorization. Exact commit IDs must match the repository's hash format and resolve to actual commit objects, not arbitrary revision expressions, branch names, tag names, abbreviated hashes, tree IDs or blob IDs. Known commit objects in an authorized repository can be inspected, including locally present unreferenced commits. Historical file paths are validated independently of the current filesystem. Only portable exact relative paths are accepted. Directory path scopes are supported for history and comparison, not file content.

`GET /api/revision/repositories/{id}/history`

- `anchor` full commit ID; defaults to observed HEAD. An unborn branch returns no history.
- `path` optional literal file or directory scope.
- `follow=true` follows heuristic single-file renames. Each matching commit includes `path_changes`, with `old_path` and `path` where Git detected a rename. Use the actual historical path when retrieving content. Rename inference is not a stable document identity or a guarantee across merges/copies.
- `author`, `search` (literal Git author/message matching), `since`, `until` (UTC calendar dates, committer dates) are optional ordinary-history filters. Rename-follow mode refuses combinations with those filters because Git may omit the rename transition needed to reconstruct earlier names.
- `offset`, `limit` (default 20, max 50). Nonzero offset requires the same pinned `anchor`. Preserve the same filters across pages. History can be truncated by shallow history or unavailable objects; no automatic fetch. Rename-follow pagination replays the bounded prefix instead of using Git's `--skip`, which loses rename transitions; offset + limit <= 1000.
- Returns commit OID, parent IDs, author name/email, authored and committed timestamps, subject, `next_offset`, `anchor`, graph scope. The log is bounded and scoped to the chosen anchor/filters, not an all-refs graph. Query refs and select a different anchor for another branch.

`GET /api/revision/repositories/{id}/revision?oid=...`

Returns commit metadata and message. `GET .../refs?offset=0&limit=40` returns local branch, remote-tracking and tag refs, their object type and peeled target (if annotated), and HEAD. Ref paging is live, not an immutable snapshot.

`GET .../content?oid=...&path=...&offset=0&limit=131072`

Returns exact regular-file historical blob bytes as base64; `blob_oid`, `mode`, total `size`, full-content `sha256`, `offset`, `next_offset`. Maximum blob 16 MiB; maximum chunk 128 KiB; caller reassembles and validates SHA-256. No text transformations, LFS hydration or symlink/submodule dereference. The binary content is the exact Git blob, not an asserted valid document or ONLYOFFICE rendering. A historical file may be absent in the current working tree. No path/revision substitution on missing content.

`GET .../compare?before=...&after=...&offset=0&limit=40[&path=...]`

Returns exact before/after modes and object IDs, status and path(s) from the tree delta. Renames are heuristic (Git `-M`, bounded rename effort); path filtering occurs after rename detection, covering both original and destination paths. No checkout, external diff or text conversion. `GET .../file-compare?before=...&after=...&path=...[&old_path=...]` returns before/after blob metadata, content hashes, mode, UTF-8 unified diff when within bounds, otherwise explicit binary/non-UTF-8 or size-limit classification. Text preview is display-only, not an executable patch. Exact binary bytes are retrieved through `/content`.

## Mutating API

All new mutations use `POST /api/revision/intents`, then `GET /plans/{id}`, `POST /plans/{id}/execute` with immutable digest, explicit confirmation and idempotency key, then operation receipt and events. Explicit reconciliation uses existing `/operations/{id}/reconcile`. No new generic raw Git command endpoint. The existing `/projects/{id}/restore` remains registry unarchive, not historical file restoration.

Common fields: `kind`, `project_id`, `expected_version`. Additional fields:

| Kind | Fields | Contract |
|---|---|---|
| `restore_historical_file` | `revision`, `path`, optional `historical_path` | One working file, exact historical source (possibly earlier name) and destination. Clean regular existing destination or absent untracked destination in an existing parent directory. Refuse staged/unstaged/untracked/deleted dirty destination, ignored new path, unsupported conversion and unsafe metadata. |
| `reverse_revision` | `revision`, `paths`, `message` | 1–64 distinct whole paths. Exact ancestor commit with zero or one parent. Each selected current HEAD entry must equal the source commit's changed entry; selected index entry must equal HEAD. Explicit rename delete/add pair. Later committed edits, staged changes or merges are conflicts, not auto-merged. |
| `establish_checkpoint` | `revision`, `name` | Local lightweight tag creation by compare-and-swap from absent ref; name is validated by typed policy and Git. No existing tag is overwritten. |

All writes remain disabled by default; only explicitly configured isolated write roots can be mutated. Locked/archived projects, changed registry version, stale plan, cancelled approval, unrecognized state or unproven boundaries refuse execution. Existing B2 operation and worker capacity are shared by all three operations; no competing executor. Hooks, security scanning, conversion policies, linked worktrees and production writer handoff remain outstanding.

## Working-file restore recovery

1. Capture exact historical blob and approved current file evidence, HEAD/index/config evidence, target SHA-256 and executable-mode evidence (mode materialization only on Unix). Refuse current dirty content.
2. Prepare candidate on the repository volume under `.git/revision-service-restore-{operation_id}/candidate`. Flush bytes and verify digest. Probe same-volume hardlink support before relocating the original. Record prepared operation receipt durably.
3. Recheck registry, branch/index/config, literal destination, original and candidate. Move existing original to private `previous` in the operation's recovery folder. Verify its bytes; never delete it automatically. Publish candidate with an exclusive hardlink to destination, so a file that appears after relocation cannot be overwritten. Verify final digest and context, durably record success, remove spare candidate link.
4. A process interruption may temporarily leave the working path absent. Reconcile explicitly under the existing operation lock. If verified backup and candidate prove the state, publish the candidate only if destination absent, or recognize the owned candidate hardlink already published. If original was never moved, fail without changing it. A foreign destination or unknown evidence blocks recovery; preserve both candidates and original, never overwrite to force success.

Successful original backups are intentionally retained, with no implicit pruning; they reside at `.git/revision-service-restore-{operation_id}/previous`. They are not commits and not synchronized to Gitea. A prepared artifact can remain following interruption before journaling or after cleanup failure. Restore is not an atomic replacement across multiple paths. The service cannot atomically compare and replace arbitrary files against uncontrolled external editors; the isolated write scope and later editor fence/production writer ownership remain mandatory. OS power-loss durability, ACL preservation, non-Git filesystem metadata, and arbitrary concurrent noncooperating writers are not certified. The original is preserved rather than discarded even if a foreign writer creates a destination during the operation.

## Reversal and checkpoint recovery

Reversal reuses B2 isolated commit index, separate replacement index, typed object construction, commit/tree verification, native index lock, branch CAS, durable prepared record and reconciliation. Its historical source is immutable Git objects, not working content. Current selected working bytes are observed for stale detection and not written. The operation receipt identifies the reversed commit and records that working files were not written. Existing history is not rewritten. Reversing a merge or resolving content conflicts requires a future governed semantic plan.

Checkpoint execution journals the intended absent ref and exact commit, records the ref-writer PID before releasing the CAS command, verifies resulting ref, records success. Reconciliation refuses while the recorded child might publish, recognizes exact published target, fails if tag remains absent, or blocks if another target is present. No force tag, rename or deletion is exposed.

## Acceptance mapping

| Intent / family | Independent witnesses in B3 suite |
|---|---|
| I12 / history | Pinned pagination after new commit; author/message filter; path/directory history; merge parent graph; rename historical path; empty and binary blob reassembly; immutable read effects; invalid revisions and path traversal refused; indirect metadata refused where symlinks are available. |
| I12 / comparison | Add/delete/modify/rename tree deltas, including path-scoped rename; text diff, binary metadata, exact equal-content rename comparison. |
| I13 / restoration | Restore historical binary into clean destination; recreate deleted historical file; recover earlier filename into a new path; separate subsequent I03 commit; dirty destination denial; stale plan denial; staged and unstaged unrelated state preservation; original backup; crash between move and link, after link, foreign destination; actual subprocess termination and explicit reconciliation. |
| I18 / checkpoint | Exact local tag, duplicate request replay, existing tag refusal, collision after plan, actual subprocess termination after ref CAS and reconciliation. |
| I20 / reversal | Selectively reverse additions/deletions/rename and content; verify parent and tree via independent Git; preserve other staging and all working bytes; refuse later committed change or unapproved merge parent. |
| I16 / I23 | Existing B1/B2 regression; signed HTTP historical reads and restore through actual handler/assertion verifier; no legacy route dependency; namespace unchanged. |

Acceptance commands from repository root:

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_revision_service_revctrl02b1.py `
    tests/test_revision_service_revctrl02b2.py `
    tests/test_revision_service_revctrl02b3.py `
    --junitxml=runtime/reports/revision-control/REVCTRL-02B3.xml
```

Linux disposable acceptance: 63 passed (34 regression, 29 B3). The Windows indirect-metadata symlink witness skips only if symlink creation is not permitted. Windows and installed live HTTPS gateway remain to be certified. Test binary data exercises exact storage and transfer, not an actual live Office session.

## Outstanding scope

- Native editor history rendering, editor document identity and save fences, revision groups, automatic policies and remote synchronization.
- Multi-file atomic restore, automatic working-tree reconciliation after reversal, merge reversal/conflict planning, named checkpoint deletion/annotation, reflog recovery and retention/backup governance.
- Larger/packed repository observation scaling (metadata scan bound 20,000 entries; ordinary Git output budget 512 KiB, 5-second Git command timeout; B2 selected limits remain); heuristic rename detection; SHA-256 repository and Windows mode/ACL behavior require further certification.
- Production authority handoff, per-object authorization for consuming editors, governed security hooks/filters/secrets, live gateway certification, and arbitrary power-loss recovery.

Do not claim full OxFxM coverage or production repository mutation readiness from this tranche. The new version endpoint reports only implemented capabilities.
