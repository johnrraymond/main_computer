# REVCTRL-02D — Existing Gitea and remote revision authority

## Audit and source boundary

Audited `main_computer_test-20261203-160141(1).zip`. The export predates REVCTRL-02B1–C and does not contain their accepted source; prior generated ZIPs are unavailable in this session. Do not overwrite the user's accepted local executor using an inferred reconstruction. This additive patch contains independent remote primitives, a shared lifecycle extraction, narrow integration hooks, and tests intended for the actual installed C baseline. The mount preflight refuses missing sources, unknown anchors and changed extracted methods before changing any file. The integration acceptance suite is not locally executed or certified; actual installed 02C acceptance is required.

Existing ownership:

- `docker-compose.gitea.yml` declares the one shared `main-computer-gitea` project, service `gitea`, loopback HTTP port 3000 (override `MAIN_COMPUTER_GITEA_HTTP_PORT`), default persistent volume `main-computer-applications_gitea-data` (override `MAIN_COMPUTER_GITEA_DATA_VOLUME`), shared network `main-computer-gitea`, SSH disabled, existing installation lock. Preserve the Compose file, image, service, volume and credentials unchanged.
- `main_computer/container_runtime.py` already resolves Docker/Podman Compose. Reuse it. `main_computer/git_tools.py` embeds lifecycle/status/capabilities, Compose commands and the incumbent credential/account/provisioning functions. `viewport_route_dispatch.py` Control Panel calls `server.git_tools.git_server_status()`. Service supervisor already references Gitea. Website Builder and editors are not migrated in this tranche.
- Move 16 lifecycle methods and 10 existing Gitea constants verbatim into `main_computer/gitea_lifecycle.py:GiteaLifecycle`; legacy `GitToolsService` inherits the same definitions, retaining its own subprocess logging/cancellation. `ExistingGitea` uses those definitions directly without importing Git Tools or the patch harness. No second deployment or new install path. Legacy compatibility callers retain old behavior, including the old first-install path; the new operator start method starts **existing** containers only. Legacy password-reset/user creation/token minting code remains frozen in its old path; new remote authority does not call it, reset passwords, mint tokens or store another credential database. Full legacy credential/consumer retirement remains a cutover obligation.
- The current Gitea image/config is not changed. Live Gitea version and permissions must be observed by the read-only probe, not assumed from the Compose tag. No live Gitea server was available for this test run.

## Apply and accept

From `C:\Users\subsi\main_computer`:

```powershell
python new_patch.py "$env:USERPROFILE\Downloads\revision_control_REVCTRL02D_remote_authority.zip"
python -m tools.revision_remote_mount --check
python -m tools.revision_remote_mount
python -m pytest -q --confcutdir=tests `
    tests/test_revision_service_revctrl02b1.py `
    tests/test_revision_service_revctrl02b2.py `
    tests/test_revision_service_revctrl02b3.py `
    tests/test_revision_service_revctrl02c.py `
    tests/test_revision_remote_transport_revctrl02d.py `
    tests/test_revision_service_revctrl02d.py `
    --junitxml=runtime/reports/revision-control/REVCTRL-02D.xml
python -m pytest -q --confcutdir=tests tests/test_git_tools.py `
    -k 'git_server_start or git_server_capabilities or git_server_docker_unavailable or git_server_wait or docker_compose_exec' `
    --junitxml=runtime/reports/revision-control/REVCTRL-02D-legacy-lifecycle.xml
python -m tools.revision_gitea_probe
```

`--check` must pass before applying the mount; if blocked, retain source and report the exact refusal. Mount is idempotent and checks the actual extracted lifecycle AST against the shared implementation on the running Python interpreter (manifest hashes from the audit interpreter are provenance, not cross-version comparison). Three targeted files are changed in place, with all anchors preflighted and per-file atomic replacement. No network or service changes by mount. The original base revision discovery response retains C's version and assertions; `GET /api/revision/remote-capabilities` separately reports D. The existing protected viewport mount remains unchanged. Restart only by normal installation lifecycle when testing installed HTTPS, not by starting another server.

Expected integrated suite count: 87 prior + 10 standalone transport + 8 new integrated = 105 collected; the known Windows symlink test may skip. This is an expected count, not an observed acceptance result. Six targeted legacy tests are separate. Local evidence: 10 standalone Linux tests passed with actual disposable Git repos and an HTTP fixture for Gitea protocol/readback; 6 existing Git Tools lifecycle tests passed after extraction. Actual C mount refusal against old export was witnessed (`MOUNT_REFUSED_MISSING_02C_SOURCE`). Guarded insertion syntax/idempotence tested with minimal anchor fixtures, not an installed C substitute.

## Targets and credentials

Server-owned environment configuration, not user-provided URLs/commands:

`MAIN_COMPUTER_REVISION_REMOTE_TARGETS` JSON map, e.g. `{"shared-fixture":{"kind":"gitea","owner":"local","repo":"revctrl-fixture-review"}}`. Alias is stable registry metadata. An external target can be `{"kind":"https","url":"https://example.invalid/owner/revctrl-fixture-review.git","username":"existing-account","credential_env":"EXISTING_GIT_TOKEN"}`. External HTTPS only, no userinfo/query/fragment, no arbitrary SSH/remote helper, redirects/proxies disabled. A test-bare target is `{"kind":"test-bare","path":"C:\\disposable-remotes\\fixture.git"}`, under explicitly configured `MAIN_COMPUTER_REVISION_REMOTE_TEST_ROOT`. Its path must be outside the installation and local source trees. This transport is for disposable tests only.

- Gitea credential: reuse explicitly configured `MAIN_COMPUTER_GIT_SERVER_LOCAL_PASSWORD` (incumbent environment name), or existing `MAIN_COMPUTER_GITEA_TOKEN`. No default-password fallback, credential changes, user creation, token minting, browser-provided credentials or secrets in URL/argv/receipt. Gitea API token auth and smart-HTTP Basic auth use the existing account; verify `/api/v1/user` identifies `local` for mutation. Existing scoped token permissions are operator-owned. For external HTTPS, reference an existing environment credential by name, not its value. No external credential value is persisted.
- Every remote write is denied by default. For explicitly disposable tests, `MAIN_COMPUTER_REVISION_REMOTE_WRITE_TARGETS` comma-separated aliases must authorize the exact bound target, AND B2/C isolated local write roots and active/unlocked registry checks must pass. Gitea and external HTTPS mutations additionally require `revctrl-fixture-*` destination repository names. Never configure production targets as disposable. Fetch is remote read but local object/ref write, so requires existing local isolated write authority. No auto-publish, auto-fetch, push on startup or implicit mirror setup.
- Remote binding is service-owned metadata, not rewriting the original repository's `origin`, configured upstream or credential helper. A plan pins the binding version, target identity and policy. Existing local Git remote configuration remains untouched until later consumer migration. Explicit binding selection and version CAS replace the global selected remote. The new APIs do not scan all configured remote targets or probe network during discovery.

## Typed API additions

Authenticated existing `/api/revision` mount. No legacy endpoint aliases or new listeners. GET and POST only.

| Method | Path | Contract |
|---|---|---|
| GET | `/remote-capabilities` | D capability and intent list; no network |
| GET | `/gitea` | Existing loopback Gitea API version / health |
| GET | `/gitea/lifecycle` | Shared Compose identity/status, no lifecycle mutation |
| GET | `/repositories/{id}/remote-binding` | Current project binding version, named target choices |
| POST | `/repositories/{id}/remote-binding` | `{target,expected_version,expected_binding_version}`; initial binding version zero |
| GET | `/repositories/{id}/remote-status?branch=main` | Exact remote ref / local HEAD, equal/ahead/behind/diverged/fetch-required/unborn/remote-absent; no fetch |
| GET | `/repositories/{id}/remote-repository` | Existing bound Gitea repository ID/private/mirror/default-branch etc |
| GET | `/repositories/{id}/remote-inventory?kind=...&page=1` | Branches, tags, releases, push_mirrors, branch_protections, hooks; field allowlist; no raw credentials, mirror URL or upstream error text |
| GET | `/repositories/{id}/publication-policy` | Version, blocked basenames and rule names, not literal rule values |
| POST | `/repositories/{id}/publication-policy` | `{expected_version,expected_policy_version,blocked_names,deny_patterns}`; versioned mandatory additive literal rules; builtin rules cannot be removed |

Remote intent requests use common `kind,project_id,expected_version` plus fields below. All use existing immutable digest approval, idempotency key, bounded worker capacity, per-project active-operation exclusion, durable receipt/events, cancellation boundary and explicit reconciliation.

| Intent | Fields | Effect |
|---|---|---|
| `provision_gitea_repository` | none (target from binding) | Create absent private empty repository for authenticated incumbent account; verify returned ID by readback. Never recreate or modify existing repo. |
| `fetch_remote_revision` | `branch` | Observe pinned exact remote branch; import objects using isolated scratch config; CAS local `refs/revision-service/remotes/{alias}/{branch}`. No HEAD/index/worktree/FETCH_HEAD mutation. Explicit later C `integrate_revision` or `integrate_branch`. |
| `publish_revision` | `branch,revision` | Publish exact full local commit; enumerate every outgoing commit; mandatory bounded scan; check old ref ancestry; lease exact old remote ref (or absent); explicit single refspec. Read back exact resulting remote OID. No automatic tag push, force rewriting, implicit upstream change, or working-tree commit. |
| `publish_checkpoint` | `tag,revision` | Require matching exact existing local lightweight tag and absent remote tag; scan outgoing ancestry and create only that remote tag. Never overwrite tag. |
| `create_gitea_release` | `tag,revision,title,draft` | Require already published exact lightweight tag and no release; bounded plain title and explicit draft flag; create and read back exact release identity and tag. No implicit release notes/assets, tag rewrite, or release update. |

Git push uses `--force-with-lease=<ref>:<exact-old>` specifically to enforce compare-and-swap. Independent ancestor check on the immutable approved old/new objects forbids a non-fast-forward publication. It is not a user-accessible force-push operation. Remote branch protection/server policy still applies. Gitea mutation additionally refuses known push mirrors and active hooks (fan-out not approved), archived and mirror repositories. This is not a guarantee about arbitrary external host hooks or CI. No configured mirrors are automatically triggered by an approved *new service* Gitea publish; external actors remain outside service authority. For external HTTPS, operator must ensure the disposable target has no unexpected publication fan-out.

## Security and reconciliation

Publication inspection reads complete trees and commit metadata of **every outgoing commit**, not only tip changes. Thus a credential introduced and later removed remains detectable before publishing history. Builtin blocked paths/private-key markers, selected credential patterns and unreviewed workflow files are denied. Additional basename and named literal deny rules are persistent/versioned; do not insert actual secrets into a rule (policy is local metadata, not a secret vault). Findings contain rule, commit, path or redacted path identity, not matching content. SHA-256 policy binding is rechecked at execution. Builtin detection is bounded and not exhaustive; no claim of detect-secrets parity or complete production security. Refuse unsupported symlink/submodule content, larger histories (>128 outgoing commits), >4,000 distinct blobs, >16 MiB per blob, >64 MiB total, >20,000 tree entries, scan time >25s. Fail closed rather than claiming partial scan clean. Some legitimate large repositories will require future streaming/scanner integration.

Remote Git commands use sanitized env, explicit allowlisted protocols, disabled redirects/global/system config and credential helpers; actual network operations execute in scratch Git config rather than arbitrary repo remote config. Fetch scratch imports objects into original object store; unreachable objects may remain after refusal. No original worktree mutation. Hooks configured on local repository are refused by existing C `check_repo`; remote security scanning does not certify governed hook integration. Ref writes use existing operation exclusion. Before external mutation, persist prepared receipt and release a child only after recording PID; record sanitized process exit status and marker path. An exact observed remote result can be reconciled without another push. An absent/old ref after ambiguous release is NOT proof the remote request cannot still publish. Reconcile blocks unknown/mixed results, expired/changed target identity or active child. Provision/release creation interrupted after HTTP request requires operator identity verification; cannot automatically attribute a same-name resource or retry. No automatic rollback, force push or destructive cleanup. Raw remote errors suppressed because they can contain credentials; receipts report status, expected OIDs and typed failure code. Full process-tree/power-loss recovery is not certified.

## Live probe / outstanding acceptance

`python -m tools.revision_gitea_probe` performs read-only Compose status and Gitea API version probe; report under `runtime/reports/revision-control/REVCTRL-02D-gitea-*.json`. `--require-auth` checks incumbent login; `--target shared-fixture` reads that existing configured repo and inventory. No credentials required for unauthenticated version probe. Lifecycle `--action start-existing|stop-existing|restart-existing --authorize-shared-service-change` is operator-only and never installs a missing container. Do not run stop/restart on shared live service merely for acceptance. No API endpoint for global lifecycle mutations.

Outstanding: full installed C regression and D worker integration; live existing Gitea credential/permission and HTTPS witness; live disposable Gitea provision/fetch/push/release acceptance; managed mirror creation/update/sync (force-push/secret custody/fan-out governance); complete detect-secrets/scanner/hook parity; saved Git config upstream/remote migration; non-HTTPS external transport, full large-repo capability; editor/group/consumer migration; installed signed HTTPS certification and production writer ownership. Existing Git Tools continues to operate until deliberate cutover. No new production repository mutations authorized.
