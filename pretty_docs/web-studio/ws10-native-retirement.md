# WS10 — Operational retirement of native Website Builder

**Final status update (2026-12-10):** WS10A passed the actual authenticated post-cutover acceptance (39 passed, 0 failed, 0 skipped). The native app is operationally retired. [Final closure](ws10-closure.md) supersedes earlier pending-cutover statements below; historical requirements and evidence boundaries remain recorded.

## Admission and evidence

The operator explicitly authorized WS10 after `WS09F PASS_HOSTED_WEB_STUDIO ws09f-439621e062ce469f` and 14 passing tests (233.53 s). The earlier WS09D9E witness verified five live Coolify revisions on the same resource. WS09E1 and WS09F2–F4 resolved the scoped restoration, repository inventory and line-ending acceptance issues. These are operator-reported results, not claims of a new live run in the development environment.

## Cutover contract

- Remove `website-builder` from canonical application routes, registry, launcher, desktop icon inventory, native application mounting, and selectable MCEL Lab application blueprint list. The canonical Web Studio application remains unchanged.
- Map old root bookmarks to `/applications/web-studio` and valid old site bookmarks to `/applications/web-studio?site=<site-id>`. Preserve the site identity from the path, not any conflicting query argument. Do not forward arbitrary query arguments or redirect POST requests. Invalid site paths are not migrated.
- Refuse old `/api/applications/websites` and `/api/applications/website-builder` operations with HTTP 410 and the canonical replacement. Remove their dispatch branches. No native fallback, flag or duplicate writer is admitted.
- Stop including native Website Builder HTML, CSS, JavaScript, adapter and DOM bindings in the shared native application page. Maintain GrapesJS assets for MCEL Lab, which independently uses them. Rebaseline the shell icon/launcher oracle for the intentional removal; preserve all other app entries.
- No writes to existing website files, manifests, deployment configuration, Coolify resources, revision history, CMS databases or storage volumes are part of the patch. Preserve public `/api/sites/` routes and shared backend services.

## Dependency disposition

| Source or family | Disposition |
| --- | --- |
| Native launcher, route identity, mounting branch and page includes | Removed from operational application surface. |
| Native website API dispatch | Retired; explicit 410, not a redirect to a writer. |
| `website_builder_generated_editor_pipeline.py` | Retained: imported by `web_studio_ai.py`. |
| Website project manifests, runtime, publication, preview and CMS services | Retained: successor and/or deployed sites depend on them. |
| Existing GrapesJS loader in native application host | Retained: MCEL Lab independently uses GrapesJS. |
| Old native HTML/JS/CSS files, DOM bindings and handler method implementations | Not mounted or externally dispatched. Retained as source evidence for old diagnostics, direct-handler coexistence tests and RAG allowlist fixtures; physical deletion not yet performed. |
| Historical requirements, diagnostic registries, acceptance bindings, icon catalog and smoke fixtures | Retained as historical evidence; these are not canonical app registry entries. Their old native-app-specific test assertions are not a post-retirement operational acceptance criterion. |

The snapshot basis is the December 9 export plus the subsequent patches supplied in this conversation. This is not a fresh inventory of every current live checkout consumer. Therefore the patch uses the existing verified bundle format and exact reference diff: if a shared source file has changed, stop rather than overwrite it with an older copy. Do not use `--allowfuzz`.

## Acceptance

Local targeted regression: 37 passed, 1 skipped (opt-in hosted case). The tests cover the exact bookmark mapping, 410 policy, canonical registry and mount exclusion, existing Web Studio package/browser tests, shell inventory and source authority, restoration constraints and line endings. The local export lacks the full external game bundle, so full viewport/server regression was not exercised here. Historic native-app tests that require the retired application remain historical and have not been rerun as a retirement suite. No production Coolify deployment is repeated.

After the normal server restart, rerun the same focused suite with `MCEL_WS09F_HOSTED=1`. The existing hosted test now verifies the old launcher is absent, a real old `hub-site` bookmark redirects to the correct canonical site, the old API returns 410, the incumbent revision remains unchanged, and the successor disposes normally. The previous hosted acceptance is not a substitute for this post-cutover gate.

Operational cutover is implemented by this patch but not certified until that hosted witness passes. Physical pruning of the retained historical implementations is not claimed. Do not remove shared modules or diagnostic dependencies merely because a name contains `website_builder`.
