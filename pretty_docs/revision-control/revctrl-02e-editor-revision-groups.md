# REVCTRL-02E — Editor revision groups and automation

## Decision and authority

A revision group is a persistent, exclusive set of document/spreadsheet sources with a dedicated, enrolled Git repository and explicit preservation policy. It is **not** a named pending development change set. It does not make Main Computer's development repository automatic. The live editor continues owning its storage and save authorization; Git preserves copies of exact saved bytes. One editor source belongs to at most one active group, one dedicated repository belongs to one group, and a new group must use an empty unborn registered Git repository inside the existing isolated write roots. No development history or existing worktree may be adopted implicitly. The group repo must be separate from live editor storage. No new Git executor, hosting stack, credential database, listener, or publication mechanism is introduced.

The available source export (`main_computer_test-20261203-160141(1).zip`) predates accepted B2–D. Prior generated patch archives are unavailable in this session. Inspected actual editor storage implementations, journal, Viewport lifecycle, and hardened ingress in the export; use the established accepted B2/D contracts for the additive adapter. The guarded mount preflights three exact anchors against the installed D baseline, refusing unexpected source drift before writing anything. Real B2/D integrated acceptance and installed scheduler bootstrap are not locally certified. No editor source files are replaced. No changes to application navigation/chrome, existing Git Tools, Gitea, or editor callback behavior.

## Implementation

- `main_computer/revision_group_store.py`: SQLite durable group registry, unique source and repository ownership, version CAS, manual default, name/member addition/pause/archive, save digests and persistent snapshot bytes, immutable job batches, job history and quota enforcement.
- `main_computer/revision_group_sources.py`: read-only persisted candidate document and journal-verified spreadsheet adapters, exact member path and source root checks, no browser-submitted receipt/data endpoint, no directory scans.
- `main_computer/revision_group_runner.py`: on-save observation, debounce with maximum wait, interval, and manually queued checkpoint; bounded retries before a plan; deterministic commit/publish execution keys; reconciliation of already-submitted operations, separate local and remote receipts, pause and explicit recovery/finish-local-only.
- `main_computer/revision_service/group_adapter.py`: use existing `preserve_selected_work` and `publish_revision` plans and operation journal. Check dedicated repo HEAD against previous verified group receipt, no unrelated tracked/staged/ignored/untracked files, exact intended bytes, existing write scope, original base and committed parent/tree/path/bytes. Materialize copies in managed group repo only, hold local revision admission transaction during copy, use same-volume temporary candidate and exclusive creation/atomic replacement. No source writes. Never discard foreign working bytes or change another repository. Do not manually modify a managed group repo while it is active; uncooperative filesystem writers cannot be atomically excluded by Git or this service.
- `group_routes.py`: group-specific editor history, byte retrieval, restore preparation, configuration and job contracts via existing admitted `/api/revision` path. No authority bypass or arbitrary input blob acceptance.
- `group_runtime.py`: opt-in Viewport-owned scheduler, persistent latest status/report, no request-triggered scheduling. Reuse same existing registry path/read/write scopes and accepted service instance if already present, otherwise open that registry via its constructor; refuse if constructor/root contract differs. Require hardened gateway. Stop at viewport shutdown; already-submitted executor operations retain their normal recovery journal.
- `revision_office_security.py`: mandatory supplement to D publication scan for compressed Office and decoded candidate document content. Inspect XML text, attributes, split text runs and HTML decoded strings, literal/custom policy patterns and builtins; redacted findings. Deny unreviewed archives, macro formats, encrypted/opaque/nested packages, unsafe entries, external relationships, DTD/entities, embedded objects and expansion budget violations. General ZIP archives previously not decoded are now refused. This is intentionally conservative, not exhaustive detect-secrets parity or full hook/security policy certification. No rendering or execution of HTML, XML, macros or package content.

## Scheduling and durable semantics

Policy is per group and defaults to `{commit:"manual",quiet_seconds:0,max_delay_seconds:0,publication:null}`. `manual` captures pending snapshots without submitting any Git operations until explicit checkpoint. `on_save` schedules the latest observed persisted save on next tick; `debounced` waits for quiet time or maximum delay; `interval` waits a configured duration from first pending save. These are latest-state/coalescing policies, not capture of every keystroke or every intermediate callback. Polling is nominally every two seconds **after** previous tick completes; repository execution and journal-lock latency can extend cadence. Reopening runtime observes latest durable editor state after a crash. In-flight job bytes cannot be replaced by later saves; pending same-member saves are intentionally coalesced, keeping their digests/identities but not every intermediate blob. Job sequence uses insertion order, independent of equal timestamps. Identical consecutive bytes and replayed receipt keys are suppressed, but changed then reverted bytes can be preserved as new history. Maximum 32 members, 16 MiB per source file, 32 MiB per batch, 256 MiB aggregate pending/claimed bytes, 100 groups, and 10,000 retained jobs per group before review. No automatic deletion of Git history. SQLite contents include unpublished editor snapshots; protect the existing revision state directory and its backups; no encryption or secure-erasure guarantee. Source deletions are not automatic revision deletions. Individual member removal/reassignment of an active group is not implemented; archive the group only after all pending work is preserved, or use explicit future migration. Archival retains history and releases source membership, not repository ownership.

The scheduler takes a cross-process OS lock per registry state root. It persists a plan before requesting execution, with a deterministic idempotency key from job, phase, attempt; a missing response is recovered by looking up the existing operation, not submitting another revision. Already-started operations may complete while paused; pause blocks new submissions, including a later publication phase. Policy changes require no active job. Safe failures before planning may retry with persisted bounded backoff; other failures block with typed code and exact operation ID. `retry` explicitly allows a new attempt only after no recorded operation or a known failed/cancelled operation with no prepared receipt. If a recorded operation disappears, remains active, has unknown effects, or has prepared receipt, refuse replay and require existing revision reconciliation. `finish-local-only` explicitly preserves a verified commit without new publication only when no remote operation was released or a prior failure had no prepared effect. It does not roll back a remote publication. State and operation IDs remain queryable. Restore preparation is read-only. No automatic overwrite of a live editor session.

Automatic publication is a separate explicit opt-in: pin target alias, remote binding version, D security policy version, branch. It runs after verified local commit and refuses if outgoing commits are not all recorded group commits (including earlier unpushed group commits), any bound policy/target changes, or D scan refuses. Existing D scope, fast-forward/lease and remote identity checks remain governing. Production remote writes remain disabled and disposable-target restrictions unchanged. Commit success is preserved even when publication is blocked. No automatic mirrors/hooks/force-push.

## Editor source proof

Document source root is the existing `runtime/mcel_document_candidate_drafts` backend (candidate document editor only). Source identity is a real persisted draft path: `created/<32hex>.json`, `pretty_docs/<sha256 of original relative path>.json`, or `scratchpad.json`; JSON format, path binding, HTML, layout, timestamp and exact bytes are verified. Candidate writer uses atomic replacement and optimistic token validation. Observation captures persisted storage state; it cannot distinguish every uncooperative external write or prove a particular editor callback. Existing legacy draft namespace is not silently enrolled. No modification of save endpoints or editor UI.

Spreadsheet source root is the configured existing ONLYOFFICE workbook directory. Only enrolled `.xlsx` files with an existing authenticated ordered-save journal record are observed. `DurableSaveJournal.current(path, mode=...)` validates persisted journal and workbook digest under existing lock. Verify hash again and compare journal state before/after reading bytes; refuse mismatches, late/unverified writes and missing journal; no new grant or journal registration. Initially registered saved workbook can serve as first preserved snapshot; subsequent accepted save states are observed. Registration and key rotation remain editor-owned. If workbook has no journal, no snapshot is captured. The existing candidate save fence is not replaced or weakened.

Historical group reads require group-recorded commit IDs and exact member identity; chunked bytes (64 KiB), SHA-256, size and offset. Restore preview specifies the existing editor contract: document candidate write with current `expected_token` (new save/new revision), or ONLYOFFICE upload as a new copy under existing authorized route. Do not restore into an active workbook or bypass ordered journal. The actual editor UI restore workflow, including native ONLYOFFICE history/version callbacks and live in-place recovery, is deferred to editor integration. Git is the revision-group history authority; no separate native editor history authority created here.

## Routes

All under existing `/api/revision`, protected by existing hardened admission. GET/POST only. `gid`, `mid`, `jid` are exact 32-hex IDs.

| Method / path | Contract |
|---|---|
| GET `/group-capabilities` | 0.6.0, modes, scheduler opt-in and explicit write limitations |
| GET `/group-scheduler` | latest persisted runtime status, stale indication, operator-config flag |
| GET `/revision-groups` | group registry |
| POST `/revision-groups` | `{project_id,expected_version,name,members:[{kind,source,path}]}`; `expected_version` is registered project version; empty dedicated repo required |
| GET `/revision-groups/{gid}` | group, active job, pending count |
| POST `/revision-groups/{gid}/policy` | `{expected_version,policy:{commit,quiet_seconds,max_delay_seconds,publication}}`; group version; publication null or `{target,binding_version,policy_version,branch}` |
| POST `/revision-groups/{gid}/pause` | `{expected_version,paused}` |
| POST `/revision-groups/{gid}/rename` | `{expected_version,name}` |
| POST `/revision-groups/{gid}/members` | `{expected_version,members:[...]}`; additive only, idle group |
| POST `/revision-groups/{gid}/archive` | `{expected_version,confirm:true}`; no pending/active jobs |
| POST `/revision-groups/{gid}/checkpoint` | `{expected_version,confirm:true}`; enqueue pending exact snapshots (does not block on Git) |
| GET `/revision-groups/{gid}/jobs?limit=50` | bounded jobs including exact receipts and errors |
| POST `/revision-groups/{gid}/jobs/{jid}/retry` | `{expected_version,confirm:true}`; safe explicit retry or resume reconciled result |
| POST `/revision-groups/{gid}/jobs/{jid}/finish-local-only` | `{expected_version,confirm:true}`; explicit skip of unstarted publication after verified commit |
| GET `/revision-groups/{gid}/history?member_id=...&limit=50` | group-recorded revisions containing captured member |
| GET `/revision-groups/{gid}/content?member_id=...&revision=...&offset=0` | exact historical bytes, bounded chunk |
| GET `/revision-groups/{gid}/restore-preview?member_id=...&revision=...&offset=0` | same content plus existing editor restore contract; never writes live source |

Installation-owned authority, no newly claimed per-user/editor ACL. `group-capabilities` supplements C and D discovery. All normal D and C endpoints remain unchanged. UI/embedded editor controls follow in REVCTRL-03/04.

## Operator activation (after acceptance, not required for tests)

Scheduler is OFF unless `MAIN_COMPUTER_REVISION_GROUPS_ENABLED=1` is explicitly present in the actual Viewport process environment. Configure existing `MAIN_COMPUTER_REVISION_READ_ROOTS` and `MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS` according to B1, using existing writable disposable repo parent outside installation. Do not enroll `main_computer`. Configure only the actual storage root(s) for enabled source kinds; paths must already exist and be direct absolute directories. For a default local installation, examples (set only after checking actual configured root):

```powershell
$env:MAIN_COMPUTER_REVISION_GROUP_DOCUMENT_ROOT = "$PWD\runtime\mcel_document_candidate_drafts"
$env:MAIN_COMPUTER_REVISION_GROUP_WORKBOOK_ROOT = "$PWD\runtime\onlyoffice\workbooks"
# Existing read/write scope and hardened ingress must already be configured.
# Only after creation of the actual registry and successful acceptance:
$env:MAIN_COMPUTER_REVISION_GROUPS_ENABLED = '1'
```

Ensure these variables are inherited by the normal Viewport lifecycle; no parallel server or launcher. If only one editor kind is used, omit the other source variable. Group creation/configuration through existing authenticated API (native UI pending). Report `runtime/reports/revision-control/REVCTRL-02E-scheduler.json` and state-root `group-scheduler-status.json`; startup refusal emits typed code and report path, does not bring down the Viewport. No separate scheduled ChatGPT task. Live installed scheduler start/stop and exact constructor compatibility require target-machine acceptance; default disabled.

## Apply and certify

```powershell
python new_patch.py "$env:USERPROFILE\Downloads\revision_control_REVCTRL02E_editor_groups.zip"
python -m tools.revision_groups_mount --check
python -m tools.revision_groups_mount
python -m pytest -q --confcutdir=tests `
    tests/test_revision_groups_core_revctrl02e.py `
    tests/test_revision_service_revctrl02e.py `
    tests/test_revision_remote_transport_revctrl02d.py `
    tests/test_revision_service_revctrl02d.py `
    tests/test_mcel_onlyoffice_hardened_candidate.py `
    --junitxml=runtime/reports/revision-control/REVCTRL-02E.xml
```

Expected collection 56 tests (20 new standalone, 6 new real-executor integration, 18 D tests, 12 existing hardened editor tests). Additional existing editor subtests may be reported. If preflight fails, do not force or overwrite source; capture typed failure. For complete regression add B1/B2/B3/C suites (87 collected, known Windows symlink skip). The selected acceptance avoids repeating unchanged 87-case suite before finding any adapter defects; actual full regression remains an integration gate. No scheduler activation, actual Gitea mutation or live editor source writes during tests. Real integration tests use local disposable bare remote and explicitly enrolled empty repositories. On failure they report job/state/operation and typed scheduler error with JUnit report path. Local observed acceptance: 32 passed, 5 subtests passed (20 standalone + 12 existing hardened editor); actual viewport lifecycle anchor syntax/idempotence verified against available export; D scanner/route anchors unit tested with minimal syntax witnesses; actual accepted D mount refused on stale source, as expected. Six integration tests cannot be executed here without installed B2–D source. ZIP and patch dry-run are packaging checks, not installed acceptance.

## Remaining closure

Complete Windows acceptance, then native application and embedded editor workflows. Actual installed signed HTTPS group route and lifecycle scheduler proof, live authenticated Gitea disposable group publication, per-editor permissions, actual live editor restore/ONLYOFFICE native history, production write authorization, remaining local/remote parity (large repos, managed mirrors, patch harness, governed hooks, detect-secrets, retention/GC) are not certified by E. This patch is a working bounded group ledger, scheduler, storage adapters and executor integration, not a declaration of full production parity.
