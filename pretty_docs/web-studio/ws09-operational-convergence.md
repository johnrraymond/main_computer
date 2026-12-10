# WS09A — Operational convergence and retirement audit

**Final status update (2026-12-10):** WS10A passed the actual authenticated post-cutover acceptance (39 passed, 0 failed, 0 skipped). The native app is operationally retired. [Final closure](ws10-closure.md) supersedes earlier pending-cutover statements below; historical requirements and evidence boundaries remain recorded.

Disposition: **RETIREMENT BLOCKED — targeted convergence required.** Baseline reconstructed from `main_computer_test-20261207-133319.zip` plus WS08A1, WS08A2, WS08B and WS08C, not a fresh export of the operator's entire checkout. The operator reported 34 passing WS08C regression tests and one passing actual HTTP/browser-storage test. Earlier reported live witnesses are historical evidence, not reruns against this baseline. No application, website or deployment is retired by WS09A. Gemma qualification is explicitly deferred, not represented as a pass.

## Capability conservation against WB01

| Domain | Conserved and demonstrated | Still incomplete or deliberately restricted | Closure |
| --- | --- | --- | --- |
| Projects | Inventory, exact selection, create/archive, protected site, four editable artifacts, read-only generated runtime, revision admission, draft guards | Full manifest authoring, tokenless incumbent writer, independent writers, multi-process and crash durability | WS09B |
| Visual authoring | Actual pinned GrapesJS; blocks, components, styles, devices, source staging and no-op preservation | Asset manager is configured with upload disabled and empty assets; embedded raster images only; network-backed CSS, external images and forms are source-only; broader incumbent block catalog and runtime choices not equivalent | WS09C |
| Preview | Draft/saved static snapshot, real browser JS/CSS, local navigation and responsive sizing, separate window and tested CSP/sandbox restrictions | No published-lane visit control in preview; resource exclusions/limits; no complete runtime error telemetry; remote browser transport and comprehensive egress security not certified | WS09C |
| Backend | Saved declarations for none/FastAPI/Node/worker; routes/products; existing runtime authority | Configuration is not executable arbitrary server code; generated backend source preview and optional page-runtime selection need explicit acceptance, not a new backend | WS09D |
| Blog/CMS | SQLite and Blog preparation; actual Directus service and bootstrap; non-destructive storage admission | Custom/external/shared adoption is restricted, reset refused, restart durability and generated widget parity not certified | WS09D |
| Publishing | Read-only plan, explicit admitted execution, actual local and dev receipts | Remote SCP is transfer only, no Coolify provisioning or verified route; remote ownership and artifact secret admission incomplete; no alternative local-server script; CMS-backed deployment, target recovery, durable execution uncertainty, existing unregistered-site registration | WS09D/WS09B |
| Revision | Real scoped selected commit/restore, preserved unrelated staging, live scoped navigation, repository-wide operations require scope exit | Protected checkout restoration remains prohibited; accept-HEAD/reversal equivalence and old direct handler retirement outstanding | WS09E |
| AI | Shared Chat Console, scoped conversations, prior turns, existing grounding pipeline, reviewed explicit batch, cooperative cancellation | Arbitrary file classes, automatic cross-file planning, provider interruption and cross-tab storage consistency incomplete; model-independent contract accepted, actual Gemma failed, conditional schema gap retained | WS09E; model qualification separate |

Sources: existing [requirements](requirements.md), [WB01](../website-builder-wb01-mcel-migration.md), WS02–WS08 tranche documents and implementation: `web_studio_project_routes.py`, `web_studio_preview.py`, `web_studio_runtime.py`, `web_studio_publishing.py`, `web_studio_ai.py`, `website_project_manifest.py`, canonical paired package and `mcel-web-studio-*.js` ports/engines. The eight domain rows preserve the WB01 conservation obligations; a safer restriction is not silently counted as parity. Existing incumbent functionality that was only configuration or simulated success is not a required false-success behavior.

## Forty acceptance gates

Legend: **WITNESS** = scoped historical or WS09A evidence exists; not blanket production certification. **PARTIAL** = positive evidence but remaining required conditions. **OPEN** = not established. **WS10** = deliberately deferred until actual retirement. No gate is waived or inferred from registry membership.

| Gate | Disposition | Evidence and residual requirement |
| --- | --- | --- |
| WB-A01 | WITNESS | WS01/WS08C paired compiler and source-contract tests. |
| WB-A02 | WITNESS | WS01 and successive actual bounded ports; offline failure not success. Regress after closure edits. |
| WB-A03 | PARTIAL | Canonical isolated host; real loopback isolated dispatchers; production authenticated shell still open. |
| WB-A04 | WITNESS | WS02 real project handlers and read-only discovery. |
| WB-A05 | PARTIAL | WS07B actual addressed loopback navigation; final production gateway/shell pending. |
| WB-A06 | WITNESS | WS02 disposable create/archive. |
| WB-A07 | WITNESS | WS02 hub-site archive refusal. |
| WB-A08 | PARTIAL | Site identity/path guard, selected Git and AI scope; independent shared writers still open. |
| WB-A09 | WITNESS | WS02 selection generation/guard and WS08C stale-response refusal, repeat at full shell. |
| WB-A10 | PARTIAL | Explicit discard and departure guards; drafts in memory; final shell exit and recovery pending. |
| WB-A11 | WITNESS | WS03A actual GrapesJS; external CDN dependency and arbitrary content remain open. |
| WB-A12 | PARTIAL | Static admitted content synchronization; unsupported visual content and asset parity pending. |
| WB-A13 | PARTIAL | Exact batch admission and save tested; filesystem crash durability and independent writers pending. |
| WB-A14 | WITNESS | WS04 snapshot read-only HTTP and actual browser test; no publish/save authority. |
| WB-A15 | PARTIAL | WS04B tested CSP/sandbox and actual loopback; comprehensive network isolation and remote browser boundary not established. |
| WB-A16 | WITNESS | WS05 real declaration persistence; executable runtime choices not inferred. |
| WB-A17 | WITNESS | WS05 SQLite/Blog preparation and verified actual Directus receipt. |
| WB-A18 | WITNESS | WS05 failures stay failures; no native fallback or fixture success in successor. |
| WB-A19 | PARTIAL | SQLite byte preservation and Directus retained volumes; restart persistence and adoption ownership pending. |
| WB-A20 | OPEN | Destructive reset currently refused, not implemented. Explicit authorized scoped replacement/recovery needs decision and test. |
| WB-A21 | WITNESS | WS06 actual read-only plan; legacy dry-run remains mutating. |
| WB-A22 | WITNESS | WS06 disposable local port 18100 verified; CMS-backed deployment not inferred. |
| WB-A23 | WITNESS | WS06 disposable dev port 18101 verified; CMS-backed deployment not inferred. |
| WB-A24 | OPEN | Remote transfer unverified; requires explicitly admitted disposable remote target and route/content verification. |
| WB-A25 | WITNESS | WS06 failed/uncertain receipt and wrong identity refusal; crash outcome recovery remains open. |
| WB-A26 | WITNESS | WS07A1 scoped backend and WS07B live navigation, real selected commit/restore. Protected checkout restrictions remain. |
| WB-A27 | WS10 | Native Git mutation endpoint still present and reachable; successor does not call it. |
| WB-A28 | WITNESS | WS08A–C bounded immutable proposal input and selected-site tests; no arbitrary file authority. |
| WB-A29 | WITNESS | WS08 revision and stale proposal tests; no automatic model writes. |
| WB-A30 | PARTIAL | WS07B actual loopback history/refresh; full application shell and old bookmarks still pending. |
| WB-A31 | PARTIAL | WS09A existing conformity probe observes form profile and successful mount self-test; full per-workspace Form Law and actual shell not certified. |
| WB-A32 | PARTIAL | WS09A applied chrome and clean exit observed; actual Web Studio chrome/theme transitions and editor/preview independence still pending. |
| WB-A33 | PARTIAL | WS01/03/04/08 lifecycle witnesses and WS09A synthetic persisted/nonpersisted exit probe; full shell/resource stress pending. |
| WB-A34 | PARTIAL | WS09A saved-copy exact source observation and byte-preserving preview capture for both existing sites; edit/publish and visual parity on disposable replicas still pending. |
| WB-A35 | WITNESS | Independent canonical host, no native JS/CSS/adapter imports or fallback; final deletion separately gated. |
| WS-A36 | WITNESS | Distinct registered routes/IDs; both remain available. |
| WS-A37 | OPEN | Guarded-to-guarded writes serialize, but legacy tokenless writes can overwrite later successor state; cross-client CAS gate not passed. |
| WS-A38 | OPEN | Legacy publish, CMS, AI, Git and independent filesystem mutations can bypass successor boundaries; process-local lock insufficient. |
| WS-A39 | WS10 | Legacy deep links currently enter native application; exact approved bookmark migration and history tests needed. |
| WS-A40 | PARTIAL | Source consumer inventory below; no deletion until migration/retirement and dependency regression. |

## New WS09A evidence and correction

The existing MCA12G `tools/mcel_application_conformity.py` audit had no invocation adapter for either Web Studio or Revision Control despite both being registered canonical semantic applications. Its registry consistency check therefore blocked the whole audit. Enroll both using their existing host renderer and `mcel-workbench` operational root; no new framework or application behavior. The current inventory has no missing or unexpected adapters after the change. Actual isolated Chromium probes for both hosts observed correct operational mount/presentation ownership, applied form/chrome, successful mount self-test, preserved ownership on synthetic persisted exit, and release of ownership/form/chrome/mouse resources on ordinary exit. No page errors in the direct-exit scenarios. The new tests exercise both direct and persisted-then-ordinary exit; this is not an actual BFCache or authenticated shell test.

On the reconstructed baseline, both existing sites were read with the actual project reader and captured with the actual saved preview snapshot function. `hub-site`: nine admitted resources, 1,021,272 bytes; `johnrraymond`: nine admitted resources, 136,696 bytes. Both include HTML, CSS, JS, generated runtime, Blog index and four content-client files. This is admission evidence, not actual rendering or backend behavior of those sites. The acceptance test works on temporary copies, verifies exact bytes of admitted root assets and checks that no copied artifacts changed. No real site is mutated. Asset and data admission deliberately excludes private metadata; no claim that every actual site resource is admitted.

## WB-F findings disposition

| Finding | Current state |
| --- | --- |
| WB-F01 | Successor read-only plan fixes the defect; incumbent path still saves source before dry-run. |
| WB-F02 | No successor fixture fallback; incumbent fixture behavior still present. |
| WB-F03 | Successor delegates; native direct Git endpoint still active. |
| WB-F04 | Successor opaque authored preview boundary and CSP tested; not comprehensive network isolation; incumbent sandbox unchanged. |
| WB-F05 | Canonical successor operational mounting and bounded ports observed; legacy semantic adapter still present until retirement. |
| WB-F06 | Successor identity/selection guard; independent writers not addressed by UI generation. |
| WB-F07 | Successor explicit dirty-draft boundary; crash recovery not certified. |
| WB-F08 | Successor review/Stage/Save; incumbent auto-apply still present. |
| WB-F09 | Successor lifecycle observed in isolation; full shell and stress pending. |
| WB-F10 | Successor selected-site AI snapshot; incumbent application-edit allowlist remains pending retirement. |

## Retirement dependency audit

Lexical inventory (case-sensitive patterns `website-builder`, `website_builder`, `WebsiteBuilder`; Python/JS/JSON/HTML/CSS/CJS under main_computer, tests, tools, mcel_apps; reconstructed baseline before WS09A): 90 matching files. This is a conservative candidate inventory, not proof every textual reference is an active dependency. A source-level search plus consumer tests must be repeated against the actual WS10 baseline. Registry/package/runtime files outside this filter, documentation, generated artifacts, runtime and dynamic callers require explicit review before deletion.

- **Retire after successor acceptance:** native HTML/CSS/JS, DOM bindings and old semantic adapter. Shell include/launcher branches in `web/applications.html`; legacy route recognition in `viewport_state.py`, `viewport_route_dispatch.py`, `app-routing.js`, `desktop-icons.js` and navigation DOM bindings. Preserve exact old resource addresses by approved Navigation Law migration, not a native fallback.
- **Reconcile shared registries and diagnostics:** application shell grouping, surface/blueprint/requirements registries, icon registry, acceptance bindings, truth/runtime package audit, concern/planner/diagnostic/Lab references. Do not delete shared registry modules. Remove obsolete native application entries only; preserve unrelated applications and canonical identities.
- **Split shared backend routes:** `viewport_routes_applications.py` and `viewport_route_dispatch.py` contain legacy application-specific Git and AI mutation routes plus reusable website/domain APIs. Retire native-only callers and unsafe direct mutations after scope parity. Never delete the shared website project authority or deployment/controller, CMS, SQLite, runtime generation and retrieval infrastructure just because a name contains `website_builder`.
- **Keep:** `website_project_manifest.py`, `website_builder_generated_editor_pipeline.py`, `website_builder_rag_pipeline.py` and Web Studio AI bindings; existing site data, generated assets, published URLs, volumes, credentials and site-specific Git histories. Historical file/module naming is not native frontend dependency.
- **Reconcile tests and tools:** legacy DOM/layout/fixture assertions become historical or replaced with successor functional witnesses; retain domain tests. Existing smoke and AI bakeoff tooling needs an explicit caller decision, not mass deletion or test weakening.

### Exact lexical candidate paths

- ``main_computer/flog_code_editor_live_smoke.py
- ``main_computer/flog_mcel_runtime_smoke.py
- ``main_computer/flog_mountables_browser_smoke.py
- ``main_computer/mcel_acceptance_bindings.json
- ``main_computer/mcel_applications_shell_host.py
- ``main_computer/mcel_runtime_package.py
- ``main_computer/mcel_truth_audit.py
- ``main_computer/rag_chat_website_builder_operator_smoke_v5.py
- ``main_computer/rag_code_edit_agent_guidance_smoke.py
- ``main_computer/rag_debug_site_only_golden_path_smoke.py
- ``main_computer/rag_golden_website_path_smoke.py
- ``main_computer/rag_website_builder_real_edit_smoke.py
- ``main_computer/viewport_route_dispatch.py
- ``main_computer/viewport_routes_applications.py
- ``main_computer/viewport_state.py
- ``main_computer/web/applications.html
- ``main_computer/web/applications/apps/mcel-lab.html
- ``main_computer/web/applications/apps/website-builder.html
- ``main_computer/web/applications/icons/mcel-icons.v1.json
- ``main_computer/web/applications/scripts/app-routing.js
- ``main_computer/web/applications/scripts/desktop-icons.js
- ``main_computer/web/applications/scripts/dom-bindings/navigation.js
- ``main_computer/web/applications/scripts/dom-bindings/websites.js
- ``main_computer/web/applications/scripts/mcel-app-blueprints-core.js
- ``main_computer/web/applications/scripts/mcel-app-surface-registry.js
- ``main_computer/web/applications/scripts/mcel-applications-shell.js
- ``main_computer/web/applications/scripts/mcel-concern-core.js
- ``main_computer/web/applications/scripts/mcel-diagnostics-counter-widget.js
- ``main_computer/web/applications/scripts/mcel-project-concern-workbench.js
- ``main_computer/web/applications/scripts/mcel-requirements-registry.js
- ``main_computer/web/applications/scripts/mcel-self-diagnosis.js
- ``main_computer/web/applications/scripts/mcel-specimen-planner.js
- ``main_computer/web/applications/scripts/mcel-supercut-packs-planner-domains.js
- ``main_computer/web/applications/scripts/website-builder-semantic-adapter.js
- ``main_computer/web/applications/scripts/website-builder.js
- ``main_computer/web/applications/styles/base.css
- ``main_computer/web/applications/styles/mcel-diagnostics-counter-widget.css
- ``main_computer/web/applications/styles/website-builder.css
- ``main_computer/web_studio_ai.py
- ``main_computer/website_builder_generated_editor_pipeline.py
- ``main_computer/website_builder_rag_pipeline.py
- ``main_computer/website_project_manifest.py
- ``tests/fixtures/mc_encoding_prompt_replay_v1.json
- ``tests/test_activity_snapshot_poll_feedback.py
- ``tests/test_agent_rag_pretty_docs.py
- ``tests/test_debug_site_only_golden_path_smoke.py
- ``tests/test_deployment_controllers.py
- ``tests/test_flog_mcel_runtime_smoke.py
- ``tests/test_git_tools_file_basket_contract_view.py
- ``tests/test_mcel_acceptance_runner.py
- ``tests/test_mcel_app_blueprint_contracts.py
- ``tests/test_mcel_app_surface_registry.py
- ``tests/test_mcel_applications_shell_canonical_promotion.py
- ``tests/test_mcel_backend_browser.py
- ``tests/test_mcel_chat_console_retirement.py
- ``tests/test_mcel_code_studio_app.py
- ``tests/test_mcel_concern_core.py
- ``tests/test_mcel_diagnostics_event_logging.py
- ``tests/test_mcel_documentation.py
- ``tests/test_mcel_file_basket_model.py
- ``tests/test_mcel_lab_app.py
- ``tests/test_mcel_layout_frob_crosscheck.py
- ``tests/test_mcel_project_concern_workbench.py
- ``tests/test_mcel_promise_gap_frob.py
- ``tests/test_mcel_requirements_registry.py
- ``tests/test_mcel_runtime_package.py
- ``tests/test_mcel_sanity_check.py
- ``tests/test_mcel_semantic_runtime_integration.py
- ``tests/test_mcel_shell_view_navigation.py
- ``tests/test_mcel_web_studio_ws01.py
- ``tests/test_mcel_web_studio_ws08a.py
- ``tests/test_mcel_web_studio_ws08b.py
- ``tests/test_mcel_web_studio_ws08c.py
- ``tests/test_mcel_website_builder_acceptance.py
- ``tests/test_mcel_website_builder_semantic_adapter.py
- ``tests/test_rag_code_edit_agent_guidance_smoke.py
- ``tests/test_viewport_applications_static_core.py
- ``tests/test_viewport_script_initialization_resilience.py
- ``tests/test_viewport_static_pages.py
- ``tests/test_website_builder_app.py
- ``tests/test_website_builder_backend_frontend.py
- ``tests/test_website_builder_blog_install_wizard.py
- ``tests/test_website_builder_grapesjs_assets.py
- ``tests/test_website_project_manifest.py
- ``tools/ai_infrastructure_audit_smoke.py
- ``tools/fixtures/mcel_semantic_applications_shell/registry.json
- ``tools/mc_ai_v1_acceptance.py
- ``tools/mcel_promise_gap_frob.py
- ``tools/mcel_sanity_check.py
- ``tools/promise_coverage/mcel_promises.py

## Closure sequence (no new application framework)

1. WS09B: shared mutation authority and recovery. Inventory all source/CMS/Git/publish writers; choose an explicit coexistence admission rule or converge every relevant writer; prove stale-write refusal both directions and recoverable batch/deployment failure. Do not simply change a legacy save test or add a frontend lock. Until then do not edit the same site concurrently in both apps.
2. WS09C: authoring/preview conservation. Test existing site replicas, admit legitimate assets safely, preserve source-only active code, expose published-lane visits with clear saved/draft/published distinctions, and test viewport/theme independence and actual runtime errors. Decide unsupported incumbent behavior explicitly.
3. WS09D: runtime/publishing convergence. Disposable Directus restart, SQLite and CMS-backed publish end-to-end; safe storage/target ownership; review remote artifact classification and execute only against an explicitly admitted disposable remote target. Remote production cannot be certified without that target. Higher-level backend/runtime controls should use existing authorities, not simulated execution.
4. WS09E: revision and AI residuals. Reconcile protected restoration and accept-HEAD/reversal semantics with Revision Control law; retain model-independent acceptance and decide remaining AI artifact/coordination/provider gaps. Model qualification is separate; no validation relaxation.
5. WS09F: final shell and presentation acceptance against current checkout. Actual authenticated shell navigation, theme/chrome transition and teardown with mounted engines, failed-operation recovery, old and new app coexistence, repeat all impacted regression gates. Require explicit operator cutover decision and current dependency audit before WS10. Do not deploy to live production sites as acceptance.

WS09A acceptance: `tests/test_mcel_web_studio_ws09a.py`, existing `tests/test_mcel_application_conformity.py`, WS01 package/source-contract tests and mount inventory. Evidence reports belong under `runtime/reports/web-studio/`. A passing WS09A means the audit and these scoped witnesses passed, not authorization to delete Website Builder. No production code or incumbent files are changed by this patch.

## WS09B — Shared mutation authority: implementation and scoped evidence

Both Web Studio and the incumbent HTTP source writer now require the observed project revision. The incumbent's archive, publishing-target, actual publishing and Blog mutation paths also require that revision. A stale or absent token is refused before mutation. Creation has no pre-existing revision. The incumbent's mutating dry-run is withdrawn in favor of the Web Studio plan; direct native Git mutation is withdrawn in favor of Revision Control; native AI requests are proposal-only and the incumbent's explicit auto-apply route is refused. Manual source editing remains available. Trusted internal Python helpers retain their existing tokenless call compatibility: this is not a claim that every arbitrary filesystem or administrative writer is governed.

The common authority serializes participating project, runtime, CMS, preview, AI and website-intersecting Revision Control operations across threads and processes. The advisory lock is repository-wide, rather than per site, to avoid cross-operation lock-order problems. Long operations may delay other participating requests. It does not prevent nonparticipating external editors or readers from accessing the filesystem.

Source saves prepare a durable journal containing before/after hashes and replacement bytes for the four editable files, generated runtime, runtime metadata and manifest. Individual file replacement is atomic; the complete batch becomes consistent under the common lock. After process death, the next participating operation rolls a valid journal forward. Unexpected bytes or invalid journals cause a refusal and retain the journal for investigation, rather than silently overwriting external work. The Linux process-death witnesses cover preparation and intermediate replacement; Windows power-loss durability and independent readers outside the lock are not certified. Journals and the authority lock are internal runtime state, not publication artifacts.

Canonical deployment writes an execution-admitted receipt before external execution and replaces it with the result after completion. An interrupted execution therefore leaves durable evidence of an uncertain outcome, not a false success. This does not authorize automatic replay, prove remote rollback, or make Docker, database, archive and registry mutations a single filesystem transaction. Actual external outcome reconciliation and storage recovery remain open for WS09D; historical restore and protected checkout semantics remain open for WS09E.

Scoped evidence against the 2026-12-07 15:16:43 source snapshot: 127 passing backend tests, 13 browser/live tests deselected, including independent process contention, bidirectional legacy/canonical stale-write refusal, missing revision refusal, forced process death, external-byte conflict refusal and interrupted deployment admission evidence. The exported source lacks the unrelated game bundle; the local test harness substituted its loader result solely to permit viewport imports. Website mutation handlers and persistence were exercised without substituting their implementations. The operator must repeat the acceptance suite on the actual checkout. Browser dirty-draft behavior, full shell operation, live remote deployment, and Windows process-death behavior require their corresponding live or operator witnesses. No incumbent retirement authorization is implied.

## WS09C1 — Visual block and existing-site conservation

The canonical visual engine now registers ten website blocks: section, text, heading, hero, three-feature grid, image/text split, call to action, Blog list, Blog post viewer and footer. The existing `ws-*` IDs are retained, with `ws-hero` and `ws-split` added. The seven incumbent specialized block shapes are conserved with adapted starter copy and responsive component-local styling, rather than copying a global site stylesheet or the incumbent shell. Example anchor destinations remain author-editable; fixed IDs are not introduced on repeated insertions. Hero and split use small embedded PNG placeholders, not the incumbent SVG data or remote images. Blog widget, source reference, route prefix, header, items and placeholder markers use the shared runtime's contract. Existing backend Blog/runtime asset generation remains authoritative. GrapesJS upload and storage stay disabled; no asset import, arbitrary filesystem writer, or new persistence authority is admitted.

`tests/test_mcel_web_studio_ws09c1.py` exercises each saved website through the production design adapter and the existing revision-checked save route using disposable site copies. Default acceptance uses actual Chromium with the explicitly labeled WS03 engine protocol double; it observes the registered block catalog, decodes the images, measures responsive layout in the browser, checks exact no-op source return, compares unrelated DOM nodes and original attributes after a headline change, verifies CSS/JS/builder preservation and confirms original website bytes were not changed. The opt-in `MCEL_WS09C1_LIVE_GRAPES=1` tests the actual pinned GrapesJS engine, including real component edits, rendered images, registered block insertion and teardown. This is not full application-shell or actual Blog runtime execution certification. Existing source-only restrictions, head preservation and review/Stage/Save semantics remain in force.

Local evidence against the 2026-12-07 15:16:43 source plus accepted WS09B: both new contract cases passed, both actual-engine cases intentionally skipped; the pinned CDN could not be resolved in the local environment. The broader WS03/WS02/WS01 and source-contract regression reported 13 passed, 1 skipped and 1 failure (WS03 `test_browser_visual_contract_double`: execution context destroyed by navigation); the same failure reproduced with the original unmodified design script. No actual-engine existing-site compatibility or retirement authorization is claimed. Run both new opt-in cases and existing visual regressions on the operator's checkout. Asset inventory/import, published views, diagnostics, actual concurrent browser acceptance and presentation independence remain subsequent WS09C gates.


## WS09C2 — Website asset authority

The existing `open-design`, `stage-design`, `open-preview`, `save-file` and `discard-draft` capability ports now carry website image state. No new MCEL intent, storage manager or independent upload endpoint is introduced. GET `/api/applications/web-studio/projects/assets?site=...` observes the exact selected site and its revision, and returns bounded public raster image representations. Site-relative `assets/...`, `./assets/...` and `/assets/...` references resolve only from that observed inventory. The visual canvas remains `img-src data:`; temporary data URL aliases distinguish identical bytes at different paths and serialize back to the exact persistent relative references. The original source is returned unchanged for a no-op. GrapesJS native URL input, upload and direct embedding are disabled; the specialized editor uses a local file picker and the existing Asset Manager selection workflow. Existing embedded raster images remain admitted. The specialized editor uses the pinned upstream image model's `src` property for replacement, not just the HTML attribute.

Imports are add-only static RGB/RGBA PNGs named `assets/ws-<sha256>.png`. PNG/JPEG/GIF/WebP input is decoded by Chromium and re-encoded as PNG; imported animation and original metadata are not conserved, and the original local file is untouched. The server validates the path, hash, PNG header, CRC, dimensions, scanline structure, compressed stream and end marker. No arbitrary external fetch, server path import, SVG or destructive replacement is admitted. Limits: 4 MiB per selected or normalized image, 8 million pixels after browser decode, 128 admitted library images, 12 MiB aggregate bytes in the visual inventory/import set. Saved public raster files with supported safe paths participate in the observed website revision through streaming hashes even when too large for the visual inventory; an over-budget inventory is refused without disabling source editing. Linked directories/files and case-ambiguous asset paths are refused. Existing raster bytes are never rewritten by this interface. Existing file types/paths outside this bounded library remain source-only; their existing publishing and preview behavior is not expanded.

Staging, draft preview and discard are memory-only. Saved preview refuses an asset overlay. A single WS09B journal commits admitted images alongside HTML/CSS/JS/builder and generated runtime artifacts. Commit and recovery both enforce content-addressed add-only PNG admission. Participating readers recover interrupted transactions before observing source or assets; unexpected external changes still block recovery. Existing publishing fingerprints already cover the entire saved website tree, including images. Actual Docker/remote publication is not certified by this change. No new package dependency.

`tests/test_mcel_web_studio_ws09c2.py` exercises the actual route handlers, image admission, HTTP preview snapshots, revision conflicts, site isolation, source-only operation with large saved images, process termination and journal recovery. Its Chromium protocol-double workflow exercises the production visual adapter/ports and real backend, image decoding and import normalization, selection, staging, stale refusal, discard, save and relative-path serialization. The opaque local test harness supplies SHA-256 through an explicit test-only bridge when native WebCrypto is unavailable; actual pinned GrapesJS acceptance uses secure browser WebCrypto and a real engine modal. The opt-in gate `MCEL_WS09C2_LIVE_GRAPES=1` remains required before actual-engine asset integration is certified.

## WS09C3 — Published website access

Five viewing sources share the existing canonical `open-preview` operation: Draft, Saved, Local, Dev, and remote Production (`remote-prod`). Draft/Saved retain the existing immutable WS04 static-snapshot service and draft-only asset overlays. The three published choices use GET `/api/applications/web-studio/projects/publishing?site=<exact-id>&lane=<local|dev|remote-prod>`. The existing inspection GET with just `site` and consequential publishing POST contract remain unchanged. The read endpoint observes the selected site's revision and address, without admitting source, draft images, deployment plans, credentials or a writer. No Docker ownership probe, SSH secret resolution, DNS resolution, target HTTP probe, publishing or automatic target repair occurs. Participating project reads remain subject to WS09B recovery. A missing local registration is refused, not created as a viewing side effect.

Local/Dev use the existing local platform registry, exact site repository path, unique lane port/service, and HTTP(S) root address on loopback with its registered port (bind addresses normalized to localhost). Production uses the site's configured remote domain, with scheme-less names normalized to HTTPS. Unsafe/missing values, credentials, non-HTTP(S) URLs, query/fragment, non-root paths, ambiguous parsing, remote IP literals and internal-style DNS names are refused. The backend returns `configured`, `recorded-verified` or `recorded-unverified`; local historical evidence is attributed only when the last published URL and service match the current registry lane. The existing remote transfer path has no verified live production evidence, so remote is reported as configured only. No claim is made that DNS, redirects or current target content are verified. The address is a browser destination, never a server-side fetch.

The application validates the site, observed revision, lane and read-only evidence receipt before mounting; an application-host origin is refused. Published pages do not run inside the WS04 snapshot server and do not obtain its diagnostic or release-token authority. The frame uses `sandbox="allow-scripts"` (opaque origin, no form submission, top-level navigation or popups) and credentialless/no-referrer where supported; without credentialless support the direct link is offered instead. Live pages may initiate network requests, redirect, fail CORS or require credentials; this is not a comprehensive network sandbox or live-site security audit. The direct link is explicit, opener-isolated and no-referrer; it does not preserve the embedded sandbox once opened. X-Frame-Options, CSP, mixed-content or browser/network policy may prevent embedding. A frame load signal is not confirmation of rendering, reachability or identity. The link stays available in such cases. Actual target verification, deployment and runtime acceptance remain WS09D. Published viewing does not transmit unsaved source; dirty drafts remain intact, and changing sites closes the old view. Switching away from an isolated snapshot releases its existing token; a published view has no snapshot token.

`tests/test_mcel_web_studio_ws09c3.py` exercises the actual publishing read and project handlers with disposable sites and registries, negative address admission, distinct lane/site binding, historical evidence, byte-preserving reads, and explicit refusal to invoke deploy/probe/secret-resolution paths. Its default Chromium contract cases use the real compiled Web Studio host and ports with an in-process transport bridge, block all published network requests, check dirty-draft preservation, sizing, link/frame policy, invalid receipts, site transitions and teardown including snapshot token release. This is not evidence of a reachable website. Opt-in `MCEL_WS09C3_LIVE_VISIT=1` uses actual loopback HTTP for the canonical host and two disposable published site servers, verifies local embedding and inaccessible parent, a dev endpoint with X-Frame-Options DENY, and a direct popup with no opener. The local environment refused loopback navigation before the host loaded (`ERR_BLOCKED_BY_ADMINISTRATOR`); repeat this gate on the operator checkout. No existing or production website is contacted or deployed during acceptance. The consolidated local WS09C3/WS02/WS04/WS06/WS01/source-contract regression passed 43 tests, with three live gates skipped. WS09C4 diagnostic/lifecycle extensions and WS09C5 final authoring certification remain open.

### WS09C4 — Preview lifecycle and diagnostics

The existing WS04 static snapshot server and isolated two-frame boundary are retained. The document injection classifies JavaScript errors, rejected promises, resource-load errors (capture phase), and CSP violations; resource messages use a same-origin pathname or a generic label rather than an arbitrary external address. The trusted wrapper admits messages only from its opaque authored child and labels them with the current snapshot session; the application requires that wrapper's exact frame window, origin, token, message kind and category. All diagnostic contents are advisory, untrusted text; authored code may fabricate or suppress them. No diagnostic message grants any mutation, network or operation authority. Each snapshot admits at most 200 diagnostic events, retaining the latest 50 in the application DOM, with 500 characters per message and its own session heading. New snapshots start a new diagnostic history. No durable logging or published-view telemetry is added. Existing CSP, sandbox and no-mutation guarantees remain; comprehensive browser egress security and remote browser transport are not certified.

The canonical `set-preview-refresh` read intent admits only `on`/`off` for the selected website. Automatic refresh is off initially and scoped to an open isolated draft snapshot. When enabled, a 250 ms observation interval and a 750 ms stable-change debounce cover HTML/CSS/JS and admitted visual/staged assets. Refresh uses the same canonical `open-preview` intent, revision check, resource limits and source serialization as manual opening. It does not save, deploy or issue a new request while another project operation is pending. No idle snapshot churn or automatic retries after refusal; the previous immutable snapshot and the unsaved draft remain on a rejected refresh. Re-enabling or reopening is explicit. The preference survives a successful replacement of the same draft/revision and otherwise resets on close, expiry, source operation, publication switch, site change or disposal. A preview generation guard releases a late snapshot receipt if the prior viewport closed while the request was pending. The current device is preserved across automatic replacement.

The wrapper checks session status using a bounded non-overlapping poll with abortable requests and stops on page exit or loss of the session. A 410 is described as expired or released, while transport failure is described as unavailable. The application also enforces receipt expiry, removes listeners and timers, releases obsolete tokens through the existing endpoint and rejects obsolete messages. The shared loopback server remains a shared backend service; release failures are bounded by existing server-side TTL.

`tests/test_mcel_web_studio_ws09c4.py` exercises the real snapshot handler and HTTP expiration, actual injected diagnostic code in an opaque Chromium srcdoc, exact frame/origin/session filtering and bounded text history, the compiled canonical application/real project handlers with an explicit in-process bridge, debouncing, no idle churn, disabling refresh, revision conflict refusal with draft preservation, generation-guarded late receipts, and release/disposal. The opt-in `MCEL_WS09C4_LIVE_PREVIEW=1` gate requires real loopback HTTP and nested preview execution, including diagnostic classification and external navigation refusal. The local environment refused the host navigation before application load (`ERR_BLOCKED_BY_ADMINISTRATOR`); repeat it on the operator checkout. The contract suite is not a substitute for that gate. No deployed or existing website is changed. WS09C5 remains the consolidated authoring and theme-independence acceptance tranche.

### WS09C5 — Consolidated authoring acceptance

The operator's WS09C1B result was 9 passed with actual GrapesJS enabled, WS09C2A was 18 passed and 1 skipped (Windows link creation), WS09C3 was 43 passed / 3 skipped plus its successful actual HTTP gate, and WS09C4 was 53 passed / 6 skipped plus its successful actual nested preview gate. These are separate accepted components, not evidence that all components have been exercised in one authoring workflow.

`tests/test_mcel_web_studio_ws09c5.py` adds a real loopback HTTP contract test (restricted canonical host and actual project handlers), a two-context Chromium canonical application test with an explicit in-process transport bridge, and an opt-in combined live test (`MCEL_WS09C5_LIVE_AUTHORING=1`). The browser cases use a disposable copy of `johnrraymond` and verify that the original website bytes remain unchanged. Both contexts observe one saved revision; one writes through the canonical Save intent and the other is refused with HTTP 409 while its draft survives. Explicit reload/reconciliation then preserves the winning CSS and saves the edited HTML. Both test cases use the existing shared color and chrome controller, with Civic/Machine and Vulcan/TNG transitions, and check source state and lifecycle release. The live case also exercises actual pinned GrapesJS, a local image import and asset picker insertion, actual nested draft and saved preview rendering and image decoding, computed heading appearance across presentation changes in the canvas and preview, identical staged asset payload retention after a stale-save refusal, and teardown of a live editor and snapshot together. It does not admit publishing, Git, AI or database writes. Live HTTP navigation was blocked in the development environment before the canonical host loaded; operator acceptance is required. No protocol double substitutes for the live engine. The production shell, complete remote deployment and residual revision/AI requirements remain WS09D–F; retirement is not authorized by this patch alone.

### WS09D1 — Local runtime publication boundary and CMS lifecycle

Operator acceptance of WS09C5F (2026-12-08): the complete live authoring workflow passed in 85.04 seconds with actual pinned GrapesJS, two independent browser contexts, real HTTP, source/asset conflict preservation, explicit reconciliation and teardown. Authoring convergence is complete within the agreed scope.

The existing runtime and publishing authorities already implement Blog preparation, source SQLite provisioning, Directus schema/permission bootstrap, named database/uploads volumes, local/dev Compose deployment, strict site/lane identity verification and durable publication receipts. The existing SQLite publisher protects an owned deployed artifact and stages a changed source instead of overwriting it. These mechanisms are reused; no CMS, database or container framework is introduced. A configured backend or successful command alone does not prove a running backend or retained data.

The shared site-server served files directly from the authoring tree, including `ssh_password.local`, source/deployed SQLite files and their staging artifacts. Its static serving boundary now excludes known private metadata, credential/key/hidden files, SQLite/database files and sidecars, nonpublic `data/` and `dist/data/`, and packaged runtime source. It validates both the requested and resolved path, including the root HTML and CSS routes. Explicit `data/public/` and normal public site assets remain available; ordinary nested Blog routes still resolve to the authored index. This is a known-private-artifact policy, not a complete content classification/security proof. Existing running containers need a rebuilt image to receive the correction; arbitrary file contents, external writers, hard links, and unrelated static servers are not certified. The change intentionally withholds authoring manifests from direct download; `/api/site/status` remains available.

`tests/test_mcel_web_studio_ws09d1.py` exercises the actual site-server HTTP transport against private/public witnesses, encoded paths and resolved aliases. The opt-in `MCEL_WS09D1_LIVE_CMS=1` gate creates one random disposable website in pytest temporary storage with its own registry, Compose project and named volumes. It uses canonical WS05/WS06 handlers to provision SQLite/Directus/Blog, inserts both a published and a draft Directus post, uploads a file, verifies the anonymous CMS policy without a filter, publishes Local and Dev, and checks the actual website list/detail routes and private-artifact refusal. The test stops and starts only the disposable CMS service, checks the post identities, draft confidentiality and uploaded bytes, modifies a source SQLite post, republishes Dev and requires the existing deployed artifact to remain byte-identical while a changed artifact is staged. Source SQLite witness data must survive. Teardown runs Compose down only for that exact disposable project, never `down -v` or global pruning. Named volumes are retained and printed. This is not a container-removal/volume-adoption or disaster-recovery proof. No live deployment or remote network action was performed in development (no Docker/Podman available). Operator live acceptance remains required.

Local regression: 44 passed, 5 deselected (browser/live gates). The two extra Phase 0 tooling/export checks fail because the supplied source export omits `tools/local-platform/verify-docker.py` and its export declaration; neither assertion depends on the modified site server. No tooling/export files are changed here. Windows symlink creation may skip the resolved-alias test.

Remaining WS09D gates: safe recovery/adoption of detached existing CMS volumes, uncertain deployment outcome reconciliation, arbitrary backend runtime parity, and remote artifact admission plus actual Coolify route/content identity verification. The current SCP implementation archives almost the whole saved tree (except `ssh_password.local`) and replaces target-directory contents; it is not a safe public-artifact classifier or a proof of deployment. The remote publisher must be reconciled with explicit artifact classification, storage ownership, backup/recovery and target identity before a disposable remote acceptance. No remote production publish is authorized or certified by WS09D1.

### WS09D1A — Container ownership evidence and Windows UTF-8

Operator WS09D1: HTTP confidentiality PASS, resolved-alias test skipped, actual Directus startup, published/draft record creation, upload and initial anonymous policy verification reached successfully. Local publication planning then refused with `Foreign volume attachment; startup refused`. Two Windows subprocess reader threads reported CP1252 decoding failures. The previous Docker inspection handlers used locale-dependent text capture and could treat missing inspection stdout as an empty owner list. This is a demonstrated code defect and a plausible causal explanation of the reported refusal; the exact ownership response from that run was not captured, so the live causal attribution remains provisional.

Container ownership probes now capture bytes and decode stdout strictly as UTF-8, rejecting missing output and malformed inspection data. Container inspect results must account for every listed full container ID. Volume admission retains its existing ownership checks, with bounded count-only diagnostics on an unmatched attachment, and refuses unavailable attachment/existence evidence. Human-oriented local Compose and mutation output uses explicit UTF-8 with replacement for invalid diagnostic bytes; the disposable cleanup command uses the same convention. No volume ownership rule, destructive-reset restriction, storage configuration or cleanup scope is relaxed. Previously retained unattached `create_new` volumes are still refused, not silently adopted. No attempt is made to delete or reuse the earlier disposable volumes.

`tests/test_mcel_web_studio_ws09d1a.py` exercises a real subprocess returning UTF-8 with a byte undefined in CP1252, malformed or absent inspection evidence, and admitted versus foreign volume attachments. The existing opt-in WS09D1 CMS lifecycle test is unchanged in its substantive assertions. Local focused regression: 80 passed, 5 deselected (live/browser). Actual Docker lifecycle remains pending on the operator machine.

### WS09D2 — Managed remote release admission and reconciliation

Operator WS09D1A: 18 passed / 1 Windows symlink skip. The disposable CMS lifecycle passed Local and Dev publishing, Directus restart, storage preservation, redeployment and exact-project cleanup. Retained named volumes were intentional. Detached-volume adoption/recovery remains separate from this successful restart witness.

The previous SCP script recursively archived the authoring tree and cleared the existing remote target. WS09D2 retires that live execution route (including the legacy HTTP writer and standalone destructive command). Web Studio keeps its saved-source, revision-bound, single-use publishing plan. The remote-prod lane's `scp` configuration label remains compatible; the transport now streams an immutable bounded ZIP over strict host-key-checked SSH to a standard-library Linux worker. Planning is local and read-only. No remote command is issued until explicit confirmation and durable local admission. Public HTML/CSS/JS, admitted public assets and explicit `data/public/` files are allowed; private storage, hidden paths, local credentials, builder data, arbitrary runtime Python and raw authoring manifests are not transferred. A trusted site-server template and minimal runtime-only manifest are projected, including credential-free explicit remote CMS service URL if present. This is path/role classification, not a scan for secrets deliberately embedded in public content. The 32 MiB/1000-file budget, exact digests and link/path checks apply on both sides. Source export includes the worker explicitly.

A new target must not already exist. The parent directory must be explicitly provisioned, direct and accessible to the admitted SSH identity. The remote worker holds a cooperating parent-directory lock, validates old owned release hashes and all write paths, refuses foreign/unmanaged destinations, collisions, hardlinks, symlinks, mountpoints (including Linux same-device bind mounts), and unexpected changes. It never executes Docker commands or recursively deletes a directory. Only previously owned unchanged files can be replaced/removed, and all unmanaged data is preserved. A pending marker precedes any file installation; the complete marker follows verification of every new file. File replacements are atomic individually, not an atomic multi-file directory switch. The target directory identity is preserved for subsequent releases. The new remote site server refuses serving a pending/missing/invalid marker or mismatched runtime and serves only admitted, hash-checked public bytes; unadmitted storage remains inaccessible even when retained on disk. Local/dev behavior is unchanged. Remote status exposes only release receipt/digest and loaded runtime hash, never owner token or private marker content.

An authenticated remote no-write admission refusal is distinguished from uncertainty and permits a corrected new explicit plan. Interrupted/unknown and completed-but-unverified receipts instead block a fresh release. The canonical Reconcile remote deployment control accepts the exact receipt ID and observes the historical admitted release via SSH; it sends no archive or mutation request. The receipt becomes verified only after independent remote disk observation and public TLS validation: exact site/lane identity, release receipt/digest, loaded runtime hash and homepage bytes, and published CMS read when Blog is enabled. HTTPS requires a public DNS hostname on port 443, certificate verification, a pinned validated public address, bounded reads and no redirects/proxy/cookies/credentials. This is evidence of a running route, not Coolify controller-resource identity or automatic provisioning. A configured domain or a successful transfer alone is not sufficient. Historical verified visit evidence does not assert current reachability. A partial remote release is refused and remains a manual recovery blocker, not silently replayed. Nonparticipating remote writers, filesystem power loss and automatic recovery of partial multi-file releases remain outside certification.

#### Disposable actual remote acceptance

1. Choose a dedicated test site such as `ws09d2-witness`, a disposable HTTPS DNS name and an explicitly authorized Linux SSH host. Provision the separate parent `/srv/main-computer/ws09d2-acceptance` on that host, with access for the SSH user; do not pre-create the child site directory. Establish the host key in the workstation's SSH known_hosts using independently verified host identity. Use the existing site credential setup or SSH agent/default key. Do not copy or print a production credential into reports.
2. In Web Studio create the disposable site, save a recognizable page, configure the remote target with its own site id, authorized host, dedicated parent and HTTPS root URL, then plan and explicitly publish remote-prod. Inspect the publishing receipts for the receipt ID. A transfer without live route evidence must remain unverified.
3. In Coolify configure a dedicated runtime workload (not an existing production workload) mounting `/srv/main-computer/ws09d2-acceptance/<site>` read-only at `/app/sites/<site>`, using Python 3.12, command `python /app/sites/<site>/.main-computer/runtime/app.py`, exposed port 8080, `CONTENT_ROOT=/app/sites`, `SITE_ID=<site>`, `MC_SITE_ID=<site>`, `SITE_LANE=production`, `MC_RUNTIME_LANE=production`. Configure the disposable HTTPS route. If Blog is enabled use a separately admitted CMS service and remote environment; no database volume or existing CMS is provisioned or changed by the publisher. The operator owns the Coolify workload creation/start/restart. Do not point this witness at `hub-site` or `johnrraymond`.
4. Reconcile the receipt in Web Studio, or set `MCEL_WS09D2_LIVE_REMOTE=1`, `MCEL_WS09D2_SITE=<site>`, `MCEL_WS09D2_RECEIPT=<receipt id>` and run `python -m pytest -q -s --confcutdir=tests tests/test_mcel_web_studio_ws09d2.py -k live_remote --junitxml=runtime/reports/web-studio/WS09D2-live.xml`. This real SSH + public HTTPS gate only observes the existing release and updates its local evidence; it never publishes, restarts or removes a container. Keep the disposable release and receipts until review. No global cleanup.

Existing legacy remote directories must not be automatically adopted or cleared. Migration to a separately provisioned managed parent and operator-approved Coolify mount change can preserve the old directory and existing independent CMS storage, but that production cutover requires its own ownership review and explicit authorization. Existing HTTP-only production targets must be configured with working HTTPS before verified publication. Automatic Coolify provisioning, controller-resource identity, partial-release repair, detached storage adoption and live production migration remain outstanding. Old direct-execution tests are replaced by refusal tests; dry-run compatibility reports remain diagnostic only. No actual remote network operation was undertaken in development. The test suite uses a real Linux subprocess worker, real local HTTP site-server transport, controlled SSH/public HTTPS seams, and the opt-in live remote gate. Local selected regression: 118 passed, 10 deselected. Further 36 legacy tests passed with the unrelated missing game bundle substituted solely for viewport import; the unmodified export cannot import those tests without the absent game manifest. Windows may skip the Linux-only subprocess witness and symlink-negative test. Full remote acceptance is not claimed.

### WS09D2A/B — Disposable Coolify operational campaign (API only)

**Governing transport:** use the existing Mother-registered Coolify API token. No direct SSH/SCP, Paramiko, host keys, SSH credential setup, or terminal API is authorized in this campaign. The prior WS09D2A direct-host implementation is superseded. Coolify itself manages its connected server using its established authority. Do not fall back to host access if an API operation is refused.

`tools/web_studio_ws09d2a.py` creates a fresh `ws09d2-<16 hex>` website in an isolated local report workspace. It uses the actual canonical saved-project authority, existing WS09D2 artifact classifier and release worker, and actual site-server and Directus bootstrap. It does **not** invoke the older canonical SCP publisher. The bounded artifact archive, trusted release worker and CMS bootstrap travel inside the custom Compose definition via the controller API. The web container verifies the archive and builds a fresh private container-local release before it starts the public site-server. It has no host bind mount, host Docker socket or published management port. Directus is private on the service network and has two dedicated named volumes. The first startup creates the witness posts and upload only in a new empty CMS. Every subsequent release and restart must retrieve the same records and uploaded bytes, without reseeding. Only an opaque witness digest, runtime instance identifier and admitted artifact count are added to the disposable site's status response. The Coolify API token never enters the deployed containers or report. The disposable CMS credentials are generated in memory and passed through the existing controller's Compose configuration, not embedded in website files or the public proof. Keep management credentials and Compose configuration private.

Run read-only discovery first, or reuse an already accepted discovery:

```powershell
python -u -m tools.web_studio_ws09d2a discover --host coolify-b
```

Use exact controller/network and placement selectors: `--network testnet`, `--server-uuid <uuid>`, `--project-uuid <uuid>`, `--environment-uuid <uuid>`. A unique disposable HTTPS address is derived from the server IP, or from an explicitly supplied `--domain-suffix` for an already-routed wildcard domain. DNS must resolve exclusively to the selected public server IP; verified TLS is required. No DNS changes, certificate bypass or production target selection is performed.

```powershell
python -u -m tools.web_studio_ws09d2a run --host coolify-b --admit-disposable
```

The campaign creates exactly one custom Compose service using `POST /services`, independently observes its name, description, UUID, environment and server listing, starts it using `POST /services/{uuid}/start`, and verifies the first release by HTTPS. The controller owns provisioning. A changed saved revision is captured and installed via `PATCH /services/{uuid}` and a restart request. The unchanged CMS service and volume declarations are required. The second release must have distinct content and an identical CMS witness digest. The service is then stopped and started again; a new runtime instance with the same release and CMS digest must be observed. Private resource URLs must return 404. The final stop is verified by controller status, and no Docker-wide cleanup is requested. This is an API-only lifecycle and functional storage preservation witness, not independent host-level Docker attachment inspection. The controller API token needs ordinary service create/update/start/stop access; no additional terminal permission is requested. The inline bundle has a 96 KiB command budget suitable for the small acceptance site, not arbitrary production sites.

Reports are under `runtime/reports/web-studio/WS09D2A/<run-id>/report.json`, schema `ws09d2a.api.v2`. The report records each API mutation intent and release identity before the request. It never contains the bearer token or CMS credentials. It distinguishes public runtime evidence from controller acknowledgement. No uncertain create, update, start, or delete is replayed automatically. A failed campaign must be observed or explicitly cleaned up, not blindly restarted. The old SSH-stage failed run used a different schema; do not reinterpret it as an API-owned workload.

```powershell
python -u -m tools.web_studio_ws09d2a status --run-id <run-id>
python -u -m tools.web_studio_ws09d2a cleanup --run-id <run-id> --admit-disposable
```

Cleanup requires exact ownership and controller binding. Optional `--delete-service` requests deletion of only the verified disposable service, with volume/configuration/network deletion and Docker-wide cleanup disabled. Success retains controller metadata and storage unless the explicit deletion is requested; physical volume retention is not independently certified by this harness. No host directory removal is necessary, because the website release is container-local. The canonical production SCP publication route remains separate and is **not** accepted by this API-only campaign. Production migration must bind the existing controller API authority and appropriate deployment artifact transport; no automatic adoption of incumbent production storage.

Offline acceptance: `python -m pytest -q --confcutdir=tests tests/test_web_studio_ws09d2a.py tests/test_mcel_web_studio_ws09d2.py -k 'not live'`. The controlled campaign and actual local release-worker/runtime subprocess tests are not a live Coolify or Directus result. Actual installed controller API, HTTPS, CMS storage and service status acceptance remain required. API references: https://coolify.io/docs/api/endpoints/services/create-service ; https://coolify.io/docs/api/endpoints/services/update-service-by-uuid ; https://coolify.io/docs/api/endpoints/services/start-service-by-uuid ; https://coolify.io/docs/api/endpoints/services/stop-service-by-uuid .

### WS09D2C — Directus first-admin bootstrap correction

Operator API-only run `42261300168e4bb8`: controller create, exact resource identity, start, DNS and verified HTTPS connection succeeded; proxy returned HTTP 503. Coolify API logs established that Directus 11.5.1 refused the generated `ws09d2a@example.invalid` administrator email, then restarted with an already initialized database. Admin login returned HTTP 400; the website exited during the CMS bootstrap assertion before listening. The campaign now uses `admin@example.com`, the same default identity used in the accepted local Directus path, with an independent random password and secret per run. Bootstrap failure logs include a bounded phase code rather than an opaque assertion or private response content. No authentication rule, transport policy or persistence requirement is relaxed.

Stop the exact failed disposable service using `cleanup --run-id 42261300168e4bb8 --admit-disposable` (do not request deletion), preserve its partially initialized volumes, and start a fresh uniquely identified campaign. Do not attempt to repair or reinitialize the old database in place. No production site or volume is touched. Actual remote bootstrap and remaining lifecycle acceptance require a live run.


### WS09D2D — Running-service redeployment and bounded resume

Live run `d98adcdd64ba4521` passed first-release HTTPS, CMS and confidentiality. The subsequent Compose update returned successfully, but the old harness called `/start` on a running service, which Coolify refuses. New campaigns use `POST /services/{uuid}/restart?latest=false` after updating the saved Compose. Initial start and the later verified stop/start cycle are unchanged. An explicit `resume --run-id d98adcdd64ba4521 --admit-disposable` accepts only the legacy HTTP 400 at the redeploy stage, with the original accepted CMS witness and exact owned resource. It observes the second release first; if not present it requires the original live instance and CMS witness before requesting one restart. No new create, PATCH, credentials or volume deletion. A recovery intent is recorded before the restart; another uncertain recovery is refused. The original storage digest, new instance, release identity, restart and final stop are still required. Physical volume inspection remains outside this API-only witness.

## WS09D3 — Canonical API-only publication authority

D2D's successful live campaign (`d98adcdd64ba4521`) demonstrated the service API create, saved Compose update, running-service restart and storage continuity. D3 promotes the bounded inline release installation mechanism to the canonical Web Studio `remote-prod` plan/publish/reconcile route. The old SSH transport is a refusal-only compatibility entry point. No new token, SSH key, terminal or SCP fallback is admitted.

### Operator workflow

1. Open the saved website, then **Discover registered controller** in Publishing with `{"controller_id":"coolify-b","network":"testnet"}`. The returned inventory is read-only and contains only projected UUIDs, names, reachability and transport classification. The existing Mother registry resolves the credential privately.
2. Save the explicit Coolify target JSON, for example `{"controller_id":"coolify-b","network":"testnet","server_uuid":"i52ohskcdas3jf21davzaedk","project_uuid":"vf1n3kzj0l46ls0fizmjpijj","environment_uuid":"dltj2kkc8swe3p7m9wxaaudu","domain":"https://unique-disposable.example.com/","cms_url":""}`. Use a real unique DNS name that resolves exclusively to the selected server. The example domain is illustrative, not a configured target. Blog sites require an already-operated HTTPS Directus URL in `cms_url`, with public published-read access. The publication path does not create or alter CMS storage or credentials. An existing private-network-only CMS, a new production CMS, and incumbent workload adoption require a separately reviewed binding/migration; they are not admitted here.
3. Plan `remote-prod`, then explicitly publish the same saved revision. The plan binds controller origin and generation, placement, domain and artifact digest; it does not write remotely. The bounded API request admits at most 96 KiB of inline command arguments after compression, so larger websites are refused rather than transferred through an alternate transport. The existing artifact rules remain in force.
4. Use **Inspect publishing** and **Reconcile remote deployment** with the exact receipt ID if runtime verification is pending. Reconciliation only observes; it never repeats a create, patch or restart. A crash or ambiguous API outcome blocks further publication until resolved. New managed workloads have unique names, immutable placement and no mounted storage. The resource UUID, exact owner description, environment, server inventory, one web component and route are checked. Before update, the saved Compose declaration must match the previously admitted digest and the old runtime must verify. This prevents adoption and storage declaration overwrite; it is not a physical Docker volume inventory. First create uses `/start`; updates use `/restart?latest=false`. No domain override or Docker-wide cleanup is permitted. HTTPS verification pins the admitted address and checks the exact release, runtime digest, homepage and (where bound) CMS published-read evidence.
5. Existing legacy site manifests, storage and resources are not migrated automatically. Legacy receipts that are unresolved or belong to another publisher require separate ownership review; existing legacy visit URLs remain readable. The canonical configuration is `web_studio_coolify` in the saved `site.json`, separate from the legacy target. A verified managed target cannot be rebound by editing the configuration form. The controller must expose the saved raw Compose through its existing API scope; if it cannot, D3 refuses rather than guessing storage ownership. Do not add credentials or switch transport to bypass this refusal.

### Acceptance

`tests/test_mcel_web_studio_ws09d3.py` exercises the canonical HTTP-handler route with real project files and receipts, controlled Coolify responses, and an actual Linux release install subprocess. Opt in to `test_live_canonical_coolify` with `MCEL_WS09D3_LIVE=1` plus `MCEL_WS09D3_CONTROLLER_ID`, `MCEL_WS09D3_NETWORK`, `MCEL_WS09D3_SERVER_UUID`, `MCEL_WS09D3_PROJECT_UUID`, and `MCEL_WS09D3_ENVIRONMENT_UUID`. The live witness creates a new static disposable site with unique sslip.io DNS and a unique Coolify workload, publishes two releases through the canonical path, reconciles each against HTTPS, then stops only its verified service with no volume deletion. The site and receipt records are retained for inspection. On failure, preserve the printed site and receipt; observe/reconcile them before another run. D2D remains the live CMS storage continuity witness; the D3 existing-CMS binding is tested at the contract level, not against a production CMS. No existing site is changed during acceptance.

## WS09D9 — Final composition/publication disposition (2026-12-09)

This is a current-status supplement to the historical WS09A–D entries above. WS09D9B/B1 and C passed actual Docker acceptance; D1 configuration conformity and D2 browser controls completed; E/E1 passed the five-revision actual Coolify functional pathway through real browser controls and route handlers. See [closure and exact receipts](ws09d9-closure.md). WB-A24 now has a real admitted remote witness. Local/dev composition and authenticated hosted-shell dispatch are not covered by that witness. No physical remote storage inspection is claimed.

The [residual ledger](ws09-residual-requirements.md) updates the 15 requirements and 40 acceptance gates, and supersedes the initial WS09A gate dispositions where later evidence exists. WS09D9 is closed; the original WS09E revision/AI and WS09F hosted-shell gates remain subject to actual evidence and product decisions. WS10 retirement is not authorized. No further backend composition tranche is justified without a demonstrated defect or retained unmet binding requirement.
