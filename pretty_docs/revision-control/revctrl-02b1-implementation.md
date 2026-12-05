# REVCTRL-02B1 — Independent repository registry and evidence

This is the first real production API tranche, not a frontend or legacy adapter. The physical mount is singular `/api/revision`; the plural system snapshot API, Git Tools, Website Builder, and MCEL navigation are not changed. The local authenticated installation is the actor boundary, not a caller-supplied owner. No unauthenticated legacy loopback access is granted. A narrow dispatch hook runs after `hardened_ingress.admit`, and unrelated routes continue through their existing dispatchers. The mounted service does not depend on the incumbent Git service.

## Installation and acceptance

Apply the source ZIP with `new_patch.py` from the repository root. Then run:

```powershell
python -m tools.revision_service_mount --check
python -m tools.revision_service_mount
python -m pytest -q --confcutdir=tests tests/test_revision_service_revctrl02b1.py --junitxml=runtime/reports/revision-control/REVCTRL-02B1.xml
```

The mount helper checks current singular route ownership and matches the exact GET/POST ingress methods before inserting the narrow hook. It refuses unexpected methods or literal namespace collisions rather than replacing the shared viewport file with an older export. It is idempotent. Do not use a fuzzy replacement if it refuses. Restart the actual viewport using the normal installation lifecycle to exercise the new mount. Hardened ingress must be enabled; in legacy loopback mode the new domain deliberately refuses access. In a signed authenticated browser session, `fetch('/api/revision').then(r => r.json()).then(console.log)` should report `REVCTRL-02B1`. This is a discovery probe, not full installed HTTPS certification.

## Physical API

All requests are authenticated and typed; unknown paths are errors. No arbitrary Git argv or shell endpoint. IDs are stable 32-hex registry identifiers. In this tranche a project is a registered local directory and the project ID is also its provisional repository handle; it does not imply that Git exists there. Linked worktrees and multiple project-to-repository relationships will require a separately witnessed identity model. No global selected-project state. Main Computer identity is derived from the installation path if explicitly enrolled.

| Method | Relative path | Behavior |
|---|---|---|
| GET | `/` (exact mount without trailing slash) or `/version` | Implemented capabilities only; no Git scan or registry creation |
| GET | `/projects`, `/repositories` | Bounded registry inventory, `after` ID and `limit` (1–40); no Git inspection |
| POST | `/projects` | `{path,name}`; canonical server-scoped directory, durable duplicate-safe registration, no init |
| GET | `/projects/{id}`, `/repositories/{id}` | Registered scope record |
| POST | `/projects/{id}/lock`, `/unlock`, `/archive`, `/restore` | `{expected_version}`; compare-and-set registry state, no worktree changes |
| GET | `/projects/{id}/evidence` | Classifies directory and Git boundary; where supported, HEAD and branch |
| GET | `/repositories/{id}/status` | HEAD OID, branch, unborn/detached/attached observation |
| GET | `/repositories/{id}/changes` | Porcelain v2 staged/unstaged/untracked/optional ignored, rename source, tracked binary/line-count summaries. `ignored=true`, `limit=1..100`, `offset`, `token` |
| GET | `/repositories/{id}/identity` | Direct local/global Git name/email, missing and basic syntax evidence; not final effective commit identity |
| POST | `/repositories/{id}/initialize` | `{expected_version,confirm:true}`; initialize empty independent isolated directory; readback proof |
| POST | `/repositories/{id}/identity/set` | `{expected_version,field,value,expected_local,confirm:true}`; one local `user.name` or `user.email` setting, readback proof; isolated root only |

Unknown resources return 404; stale registry/identity/observation versions return 412; invalid fields/paths 400; unauthorized scope 403; unsupported or unsafe repository boundary 422. Reads expose observation time. Change pagination requires the observation token on nonzero offset; the token covers status and diff counts, not full content digests and is **not** write authorization. The status and diff reads are not an atomic snapshot. The service refuses oversized observations rather than truncating Git results; the per-process stdout cap is 512 KiB and timeout is five seconds. Responses are bounded below the current gateway limit. These short synchronous primitives do not implement the durable long-running operation API.

## Scope and ownership

Default read scope is the installation root; the registry starts empty. Additional local absolute read roots can be configured on the server using `MAIN_COMPUTER_REVISION_READ_ROOTS` (platform path separator, semicolon on Windows). Registration and registry metadata changes are not permission to change Git state. Git init and local identity changes are disabled by default. For explicitly disposable testing, configure `MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS` to local absolute roots outside the installation, also listed within allowed read roots. The isolated root itself cannot be mutated, only an enrolled descendant. Do not configure production roots in this tranche. Locked/archived records refuse Git writes. The SQLite registry is under `runtime/revision-service/registry.sqlite3` and uses immediate transactions for registration and mutations. Existing legacy registry state is not imported. SQLite serialization does not prevent external Git/CLI/editor writers; these are not production write ownership locks. No auto-commit, network operation, patch, publish or commit capability is exposed.

Only ordinary local repositories with direct `.git` directories are supported for executable observations. Missing, nonrepo, parent, bare, indirect, broken/untrusted, configured executable filters/includes and partial-clone cases are distinguished or refused. Global/system config is excluded from state commands, optional locks and fsmonitor disabled, external diff/textconv disabled, lazy fetch and protocols disabled. Identity observes direct global/local config separately. No arbitrary external repository trust sandbox is claimed. Submodule worktrees, linked worktrees, alternate stores, indirect metadata and repository configs with includes/filters require later explicit treatment. Untracked contents are not inspected for binary type. Registry read scopes and local OS permissions are the authority, not a multi-tenant sandbox. Initialization and identity setting use short isolated synchronous operations; reconcile by observation before retry if a process/transport fails. No durable plan/idempotency journal or production write authority is claimed.

## Acceptance evidence and traceability

Local disposable Linux fixture tests use actual Git commands as independent oracles, cover registry persistence, concurrent duplicate registration/locking, scope refusal, initialization, boundary/HEAD detection, staged/unstaged changes, rename, binary summaries, identity change and stale refusal, unchanged config/index/HEAD/worktree on inspection, bounded pagination, namespace collision/idempotence, signed ingress and replay/revocation refusal, and module independence with legacy imports blocked. The HTTP harness executes the actual mounted handler methods and assertion verifier; the full exported Viewport cannot import in the test environment because `game_projects/webgl-demo/game.json` is missing. Full installed Windows HTTPS routing, external write authority, complete G01–G10 evidence/selection/content digests, complete identity resolution and all later semantic intents remain open. S001–S008, S010–S012 are implemented within the limitations above; S003 is consumer-owned navigation, S009's precise selection contract is pending. G01–G04, G06/G09, G71–G72 have initial executable coverage, G05 is restricted to isolated single-field writes; G07/G08 only have status-level evidence and G10 remains pending. Registry transactions cover service-local registry serialization, not general G64–G65 repository operation locking. No full parity certificate is claimed.

Next tranche: exact selection and content evidence, durable typed plan/operation journal, isolated selected-commit execution and preservation witnesses. Do not build UI or enable production mutation until the execution contracts are certified.
