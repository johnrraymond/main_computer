# WS05 — Backend, CMS and database management

Status: candidate implementation. WS04B actual browser preview passed in the operator environment (5 targeted tests passed, 1 live test passed, Chromium 147); comprehensive network isolation and full production-shell acceptance remain open. WS05 does not change the incumbent Website Builder or the preview network boundary.

## Authority and operation contracts

The canonical Backend workspace adds seven MCEL intents. GET `/api/applications/web-studio/projects/runtime?site=<id>` observes saved configuration and persisted readiness markers; it is not a live health probe. POST to the same endpoint admits one explicit operation with exact site identity, observed project revision, `confirm: true`, and exact operation-specific arguments. The server serializes these operations with WS02 project operations. Long Directus setup holds this process-local lock; full shared-writer convergence and crash-atomic multi-file operations are still open. Source draft and visual design must be staged/saved or discarded before runtime mutations. New source edits during a pending operation are not silently rebased. A failed operation can have partially changed persistent metadata; reopen and inspect before retrying.

| Intent | Actual authority | Outcome |
| --- | --- | --- |
| inspect-runtime | blog_install_assumptions and builder.json | Observed configuration, revision, dependency plan, stored markers |
| configure-backend | save_website_project_files | Validated backend declaration in builder.json; other builder sections retained |
| select-blog | persist_blog_intent | Intent only; refuses resetting existing Blog, CMS or database state |
| prepare-sqlite | install_blog_layer(database) | Prepare canonical SQLite source or preserve existing configured source |
| bind-directus | install_blog_layer(cms) | Non-destructive binding saved; no service startup |
| prepare-blog | install_blog_layer(blog) | Generated content client files and runtime metadata; pending deploy |
| start-directus | configure_website_directus_runtime | Explicit local dependency start, actual service and schema/permissions bootstrap evidence; not a website deploy |

The configuration editor initially accepts the incumbent backend declaration JSON shape. Read the saved configuration, copy the `config` object and submit the edited declaration. `none`, `fastapi`, `node-express`, `worker`, incumbent product identifiers, and bounded route declarations are supported. For example:

```json
{"runtime":"fastapi","base_path":"/api","entry":"backend/app.py","capabilities":["api","forms","webhooks"],"routes":[{"method":"POST","path":"/api/contact","name":"Contact form","source":"backend/app.py"}]}
```

This is configuration, not code generation or proof of working contact forms, webhooks, auth, jobs or arbitrary backend runtimes. The inherited FastAPI website runtime and Directus authorities remain in place. A generated backend source preview, higher-level product/route editors, arbitrary runtime execution and deployment integration remain open. No new custom API runner or simulated success is introduced.

## Storage conservation and startup

Existing configured SQLite data is preserved byte-for-byte by the prepare operation. A canonical unconfigured existing database is passed to the shared keep-existing path. Custom connection provisioning and incompatible content connections are refused rather than silently replaced. Blog intent cannot clear existing CMS/database/runtime configuration. Blog source generation refuses existing target files and unsafe paths. Layer installation follows SQLite → CMS → Blog. Existing enabled Blog is not implicitly reinstalled.

Directus binding is explicit `use_existing` or `create_new` and a public port. Binding is not evidence that a service or blank volume was created. Shared/external bindings can be observed but cannot be started or bootstrapped by WS05. Startup requires canonical site-scoped service and volume names, no known other site reference, no pending/historical overwrite binding, inspected service/port owners and volume attachments, and a free port or the exact expected service. `create_new` refuses an existing unattached volume; `use_existing` is an explicit adoption selection, not proof of provenance of an unattached volume. These checks are bounded to known manifests and observed containers, not a global storage ownership proof. Other independent writers can race after inspection. Existing nonstandard/stale service ownership is refused, not auto-repaired. The shared Directus authority starts the dependency, performs service checks and schema/permissions bootstrap, and may update the selected site's managed Blog artifacts. No website web service publish is requested.

All overwrite/reset requests, including inherited destructive Directus intent, are refused in WS05. Destructive replacement is a distinct open acceptance gate (WB-A20); do not weaken this requirement or provide an implicit reset via publish. A future explicit reset workflow requires verified resource ownership, recoverability/backup, a separately confirmed plan and safe execution. The incumbent's write/reset contracts are unchanged.

Receipts distinguish configuration, pending deployment and verified local Directus. A successful subprocess exit alone is insufficient; the start receipt requires a matching service check and bootstrap success. Stored readiness markers are not live health results. Failed requests propagate as failures; no fixture fallback. Reinspect after any operation, including failures. The browser runtime report is a revision-tagged observation and is cleared on site selection; use Inspect to refresh it after changes.

## Acceptance

| Gate | Candidate evidence |
| --- | --- |
| WB-A16 runtime configuration | Real builder persistence; browser contract; arbitrary backend execution not certified |
| WB-A17 actual backend results | Real Blog intent, SQLite and generated sources; Directus protocol and ownership tests; live startup pending |
| WB-A18 no simulated success | Strict response identity and refusal tests |
| WB-A19 storage preservation | Real SQLite content preservation; Directus refusal tests; live persistence not yet certified |
| WB-A20 destructive authorization | All resets refused, destructive operation implementation/ownership proof pending |

Default tests: `tests/test_mcel_web_studio_ws05.py` (8 passed, 1 skipped locally). Browser test uses intercepted transport to the actual Python project handlers, not a production HTTP/shell witness. Docker is unavailable in the build environment; the Directus execution seam is explicitly mocked in protocol tests, never production.

Optional actual service gate: set `MCEL_WS05_LIVE_DIRECTUS=1` and run `pytest -q -s --confcutdir=tests tests/test_mcel_web_studio_ws05.py -k live_directus_disposable`. This creates a randomly named disposable site and Compose project under pytest temporary storage, selects an available port, and uses the actual shared Directus runtime authority. It can pull the Directus image. It prints the exact disposable site, project, volume names and backend receipt. Teardown runs Compose down for that unique project only and intentionally retains named volumes (no `-v`). The operator may review/remove those exact test volumes later; do not remove any real site storage. The gate may fail if the local Docker-compatible runtime, image, port, schema or bootstrap is unavailable. Full live preservation/redeployment, production shell, authorization and publishing remain pending.

Existing SQLite publishing order regression was corrected in tests only: isolate port/inspection dependencies and assert that the actual planned Compose up sees the published SQLite artifact already present. Production publishing remains unchanged.
