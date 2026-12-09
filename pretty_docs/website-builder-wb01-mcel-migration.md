# WB01 — Website Builder MCEL authority audit and migration contract

Baseline: `main_computer_test-20261206-155056.zip` (2026-12-06). Status: documentation-only; native implementation unchanged. Normative product contract: [MCEL Website Builder requirements](mcel-website-builder-requirements.md). Operator contract: [remote Coolify runbook](website-builder-remote-coolify-publishing.md).

## WS00 successor decision

The historical WB01 audit remains the incumbent capability and defect baseline. [Web Studio](web-studio/README.md) is now the approved successor identity (`web-studio`), with independent package and route. The former WB02–WB10 implementation sequence is superseded by WS00–WS10 in [Web Studio acceptance](web-studio/acceptance.md). WB-F and WB-A identifiers remain stable traceability references. Website Builder stays intact during development; Web Studio never mounts or falls back to it. No incumbent route or source is changed by this documentation decision.

## Objective and boundary

Replace the native application with a first-class canonical paired HTML/JavaScript MCEL application. MCEL owns application composition, navigation, semantic form, shared layout, chrome, theme and lifecycle. The website domain owns project artifacts and backend effects. GrapesJS is a bounded visual editing engine, not an application shell. Preview executes website content in an isolated boundary. Website page runtime and website server runtime are distinct from MCEL application runtime. Preserve the existing websites and their legitimate capabilities; do not rewrite their content or mandate MCEL inside produced websites. No parallel native fallback after accepted cutover. No new generic framework or duplicated service.

## Source authority inventory

| Source relative to main_computer/web/applications | Lines | Target |
| --- | ---: | --- |
| apps/website-builder.html | 699 | Retire native shell |
| scripts/website-builder.js | 5241 | Extract bounded domain/editor logic; retire native app |
| styles/website-builder.css | 1903 | Retain website artifact styling only; retire app CSS |
| scripts/dom-bindings/websites.js | 155 | Retire |
| scripts/website-builder-semantic-adapter.js | 1228 | Reconcile useful intent/validation logic; retire competing authority |

The incumbent adapter declares eight objects and twelve intents. The canonical `mcel_apps/website-builder` package is absent. The existing adapter is not evidence of canonical operational mounting. Existing native production route remains active until cutover. Website source authority remains `runtime/websites/<site-id>`; preserve `hub-site` and `johnrraymond` and their manifest, builder state, HTML/CSS/JS/runtime, blog, data, dist, src and `.main-computer` artifacts. Do not rewrite these projects during migration.

Retain existing `main_computer/website_project_manifest.py`, `website_builder_rag_pipeline.py`, `website_builder_generated_editor_pipeline.py`, deployment and CMS authorities. Use the established package/compiler/host/capability conventions from canonical apps. The approved successor target is `mcel_apps/web-studio/`; package filenames follow the actual canonical application convention; integration file names follow actual established conventions when implemented. No package skeleton in WB01.

## Capability conservation ledger

Each item is an obligation, not a claim of proven live support. Test incumbent behavior independently before claiming equivalent canonical behavior. Distinguish executable, configuration-only, unavailable and unverified.

| Domain | Retain / rebind | Retire / correct |
| --- | --- | --- |
| Projects | List/discover, select, deep link, create, archive, protected hub-site, manifest and source load/save, refresh, dirty status, selected-project isolation | Native DOM/selection state; stale response races and silent draft loss |
| Visual authoring | GrapesJS canvas, components/blocks, styles/assets, responsive devices, source HTML/CSS/JS/builder JSON, visual/source bidirectional synchronization | Native layout/controls and independent editor lifecycle |
| Preview | Draft, local, dev, production visit, refresh, separate window, responsive viewport, error state | Unsafe authored-script boundary, preview-induced writes, unverified success |
| Runtime | Frontend-only, configured FastAPI/Node/Express/worker choices, routes, forms, webhooks, database/auth configuration, generated backend source, default and optional MCEL page runtime | Treat configuration-only choices as executable only after evidence |
| Blog/CMS | Dependency inspection, intent persistence, layer install, generated pages/widgets, Directus connection and adoption, volume reuse/new/explicit overwrite, SQLite, schema/permission checks, activity/receipts | Fixture fallbacks and silent simulated installation |
| Publishing | Local/dev/remote targets, controller discovery/registration, SCP, Docker Compose, Podman support, command preview, lane preflight, site and CMS verification, URLs, receipts, recovery | Mutating preflight, unavailable alternative script, false verification |
| Revision | History/review, restore/accept-head/reverse, selected-file basket, commit/push and receipts through Revision Control; read-only status in builder | Direct website Git mutation and legacy Git Tools handoff |
| AI | Chat Console, scoped file discovery/RAG, generated editor, JSON proposals, validation, full-file artifacts, atomic writes, evidence, refresh | Application source editing from website scope; unreviewed or stale replacement; policy ambiguity |

Generated blog widget styling and hydration are website artifacts, not app styling. Preserve them when extracting native code. Retain actual backend APIs; frontend migration is not a reason to change their namespace.

## Existing backend contract inventory

| Method and route | Disposition |
| --- | --- |
| GET /api/applications/websites/sites | Retain |
| GET /api/applications/websites/site | Retain |
| POST /api/applications/websites/site/create | Retain |
| POST /api/applications/websites/site/save | Retain |
| POST /api/applications/websites/site/archive | Retain |
| POST /api/applications/websites/site/publish-target | Retain |
| POST /api/applications/websites/site/publish | Separate read-only plan from admitted execution |
| POST /api/applications/websites/site/git | Retire after equivalent Revision Control acceptance |
| GET /api/applications/deployment/controllers | Retain |
| POST /api/applications/deployment/controller/save | Retain |
| GET /api/sites/{site_id}/blog/install-assumptions | Retain |
| POST /api/sites/{site_id}/blog/intent | Retain |
| POST /api/sites/{site_id}/blog/layers/{layer_id}/install | Retain |
| POST /api/applications/website-builder/chat | Retain and scope |
| POST /api/applications/website-builder/chat/edit | Retain and reconcile review policy |
| POST /api/applications/website-builder/chat/apply-rag-proposal | Retain and validate |

Existing intents: listSites, selectSite, editDraft, saveSite, previewDraft, configureBlogRuntime, publishLocalServer, publishDev, publishRemoteProduction, openVisitUrl, prepareGitToolsHandoff, applyGeneratedWebsiteEdit. Reconcile runtime bindings, replace legacy handoff, decompose runtime configuration into actual backend operations, and cover missing create/archive, synchronization, publish planning/target configuration, controller management, individual layer installation, and storage decisions. Exact new intent names are implementation-stage decisions; do not invent production bindings in documentation.

## Findings and required corrections

| ID | Severity | Source finding | Required correction |
| --- | --- | --- | --- |
| WB-F01 | Critical | Publish dry-run sends editable source and backend can save before checking dry-run | Plan without mutation; explicit save then approved exact-revision deployment |
| WB-F02 | Critical | Blog assumptions, intent and installation use frontend fixture fallback | Actual backend result or failure; no production simulation |
| WB-F03 | Critical | Direct website Git history/restore/reversal competes with Revision Control | Registered repository identity and scoped selected paths; delegated receipts; retire direct handler |
| WB-F04 | Critical | Draft srcdoc sandbox permits scripts and same-origin together | Separate execution context; prove parent app authority inaccessible |
| WB-F05 | High | Adapter can report preview/visit success without real binding; tests inject bindings | Real bound execution and observed evidence required |
| WB-F06 | High | Asynchronous site selection can accept stale responses | Immutable site identity, selection generation, cancellation or rejection |
| WB-F07 | High | Selection replaces editable content and clears dirty state | Preserve draft or explicit save/discard; no silent loss |
| WB-F08 | High | Requirements require review, incumbent generated editor defaults to guarded application | Reconcile to existing review-before-write requirement; no claimed review without evidence |
| WB-F09 | High | Native listeners, editor, timers and asynchronous work lack comprehensive app disposal | Explicit mount/unmount ownership; no stale completions |
| WB-F10 | High | AI allowlist includes native builder implementation source | Website authoring only selected project; application development through Code Editor |

WB-F01 and WB-F06 are integrity blockers before publishing or authoring certification. SCP script `deploy/coolify/push_site_scp.py` exists; `deploy/coolify/push_site_local.py` does not. Presence does not establish live deployment. No fallback for missing bindings or services.

## Navigation and presentation

Preserve `/applications/website-builder`, `/applications/website-builder/hub-site`, and `/applications/website-builder/johnrraymond`. Restore exact dynamic resource identity from observed project inventory. Integrate with [Navigation Law](mcel/navigation-law-v1.md) and [resource workspace convergence](mcel/navigation-e2-resource-workspaces.md). Shared codec owns URL/history. Distinguish website identity from workspace view (design, overview, source, backend, publishing, settings are candidate views, not a fixed URL schema). Missing/archived resources are explicit; never substitute unrelated website. Restore by reads only; no save, publish, install, archive, revision or AI mutation replay. Keep uncommitted text, secrets and transient proposal data out of URL. Back, forward, refresh and departure obey the dirty-state guard.

Use canonical form, layout, shared semantic colors and presentation; no native app chrome or CSS override system. Apply [Chrome unapply contract](mcel/chrome-unapply-contract-v1.md): each outgoing treatment must restore its own resources before incoming application; failure forbids transition. Editor/iframe/Chat Console integrations must dispose their resources on unmount. Preserve primary design/preview area and meaningful separation of source, generated artifacts, runtime, publishing and revision evidence. Legacy diagnostic selectors are incumbent observations, not mandated target structure.

## Revision and AI policy

Use [Revision Control requirements](revision-control/requirements.md) and the existing service/API authority. Website scope is normally a path within an admitted repository, not a new repository by assumption. Resolve authoritative repository identity and website-relative paths before handoff. Preserve read-only history and review capabilities through delegated workflows; restore, accept-head and reversal semantics require explicit reconciliation. Saving and publishing never implicitly commit or push. Publication and revision receipts remain distinct.

Use existing AI pipelines, grounding, validation and full-file replacement packaging. Bind proposal to site identity, saved base revision and draft generation; refuse stale or cross-site application. The existing review requirement remains in force pending explicit product-policy change. Do not extend website authoring to native or canonical application implementation files. Do not claim deterministic fixture edits as generated success.

## Acceptance gate ledger

All gates below are required target tests, not passing results. Record actual receipts and diagnostics under `runtime/reports/website-builder/`. Use isolated disposable sites/services for destructive operations; do not deploy existing production sites as a smoke test. Real remote execution requires an explicitly admitted test target; unavailable dependencies are blockers, not passes.

| Gate | Required witness |
| --- | --- |
| WB-A01 | Canonical paired application compiles |
| WB-A02 | Exact capability/port correspondence; no unbound success |
| WB-A03 | Canonical route mounts without native application |
| WB-A04 | Saved website discovery |
| WB-A05 | Direct deep-link selection |
| WB-A06 | Create and archive disposable site |
| WB-A07 | Protected website archival refused |
| WB-A08 | Cross-site file isolation |
| WB-A09 | Concurrent selection rejects stale results |
| WB-A10 | Dirty drafts preserved or explicitly disposed |
| WB-A11 | GrapesJS mounts correctly |
| WB-A12 | Visual/source editing synchronizes |
| WB-A13 | Save persists intended artifacts only |
| WB-A14 | Draft preview cannot mutate backend |
| WB-A15 | Authored preview cannot access application authority |
| WB-A16 | Runtime configuration persists |
| WB-A17 | Blog setup reports actual backend results |
| WB-A18 | Backend failure never yields fixture success |
| WB-A19 | Existing Directus storage preserved |
| WB-A20 | Destructive storage operation requires explicit confirmation |
| WB-A21 | Preflight changes no source or deployment state |
| WB-A22 | Local publish executes and verifies |
| WB-A23 | Dev publish executes and verifies |
| WB-A24 | Remote publish executes and verifies on admitted target |
| WB-A25 | Failed deployment never verifies lane |
| WB-A26 | Revision Control handoff preserves registered repository and site scope |
| WB-A27 | Direct Git mutation retired |
| WB-A28 | AI edits constrained to selected project |
| WB-A29 | Stale AI proposals cannot overwrite new drafts unnoticed |
| WB-A30 | Navigation Law conformance incl back/forward/refresh |
| WB-A31 | Form Law conformance |
| WB-A32 | Chrome and theme apply/unapply reversible |
| WB-A33 | Unmount disposes owned resources |
| WB-A34 | Existing website artifacts compatible |
| WB-A35 | No native Website Builder fallback |

## Existing test conservation and baseline limitations

Retain backend project, publish-target, Docker lifecycle, deployment generation, failure reporting, golden path and no-deterministic-cheat tests; preserve GrapesJS and AI functionality. Reconcile `test_website_builder_app.py`, `test_website_builder_backend_frontend.py`, `test_website_builder_blog_install_wizard.py`, `test_mcel_website_builder_acceptance.py` and `test_mcel_website_builder_semantic_adapter.py` against canonical authority. `test_blog_backend_hooks_have_routes_with_frontend_fallback` protects obsolete behavior and must be replaced with an actual failure/no-simulation test. Do not weaken legitimate functionality or change tests merely to certify the migration. Existing documentation IDs and legacy diagnostic bindings remain traceable until replacement is implemented.

The preceding WB01 audit reported 87 passes and two failures across 89 completed tests: `test_website_builder_backend_frontend_view_is_first_class` (expected native text absent) and `test_lifecycle_plan_uses_podman_runtime_when_requested` (Podman unavailable in audit environment). Separate collection errors reported missing `game_projects/webgl-demo/game.json`. These are reported prior-audit results, not reruns by this documentation patch. Live browser, service and Coolify operation remain unverified.

## Historical WB01 tranche sequence and exit conditions (superseded by WS00–WS10)

| Tranche | Scope | Exit gates |
| --- | --- | --- |
| WB01 | Documentation-first authority audit and requirements reconciliation | Review contract; no implementation change |
| WB02 | Canonical paired package, host/compiler, capability inventory and route preparation | A01–A03 isolated; no premature production cutover |
| WB03 | Project discovery, selection, create/archive, identity, dirty state and save | A04–A10, A13 |
| WB04 | GrapesJS, source sync and isolated preview | A11–A15 |
| WB05 | Backend/CMS/runtime configuration and real layer receipts | A16–A20 |
| WB06 | Pure deployment planning and admitted execution | A21–A25 |
| WB07 | Revision Control convergence and direct Git retirement | A26–A27 |
| WB08 | Scoped AI authoring, validation, review and stale conflict protection | A28–A29 |
| WB09 | Navigation, form, chrome, lifecycle and operational diagnostics | A30–A33 |
| WB10 | Full regression, existing artifact compatibility, canonical production cutover and native retirement | A01–A35 all required; no legacy fallback |

Under WS00, WS01 establishes a distinct canonical Web Studio host while the incumbent remains active; final cutover is pure, not a dual implementation with fallback. Retire native routing/history/includes, shell, styles, DOM bindings, competing adapter, direct Git handlers and fixture functions only after their legitimate functionality is accounted for and accepted. No application-specific navigation, presentation or lifecycle authority survives cutover. Source inspection, unit tests with mocks and documentation readiness alone never establish production acceptance.
