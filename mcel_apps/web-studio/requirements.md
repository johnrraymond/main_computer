# Web Studio — canonical application contract

The governing requirements are [WS00](../../pretty_docs/web-studio/requirements.md), [authority](../../pretty_docs/web-studio/authority.md) and [acceptance](../../pretty_docs/web-studio/acceptance.md). WS01 established the independent application identity, launcher, paired compiler source, operational host and system presentation enrollment. WS02 enrolls the first real project capabilities: inventory, exact resource opening, create, archive, source read and revision-checked save. Website Builder remains active and is never a fallback for Web Studio.

The canonical resource address is `/applications/web-studio?site=<canonical-id>`. Opening an address observes only. Draft changes are held in a selected-project in-memory draft shared by the generated source form and WS03 visual engine; dirty or pending work blocks resource transition until saved or explicitly discarded. WS03 adds a static-content GrapesJS design engine and explicit stage-to-source review. Changed files are saved together using the observed project revision. WS03A actual-engine acceptance passed; arbitrary-content parity is pending; see [WS03](../../pretty_docs/web-studio/ws03-authoring.md). HTML, CSS, JavaScript and builder JSON are writable through the existing project authority; the generated runtime is inspect-only. Site manifest and runtime configuration editing belong to WS05. Save does not publish or commit. 

The shared project authority serializes project create, archive, read and save operations within a single server process and supplies content-derived revision observations. Web Studio mutations require an exact observed revision. Legacy tokenless saves can still overwrite later Web Studio changes, and other domain writers are not covered by this lock. Full bidirectional coexistence, including non-project writers, remains a mandatory open gate; do not mark WS-R15 complete. No incumbent frontend code is changed in WS02.

WS04 introduces draft/saved isolated static execution snapshots and bounded preview controls. See [WS04](../../pretty_docs/web-studio/ws04-preview.md) for the exact execution boundary, resource admission, candidate evidence and open security gates. It is not a backend runtime, publishing operation, or certified general network sandbox.

WS05 enrolls saved runtime observation, backend declarations, Blog intent, SQLite preparation, Directus binding, Blog preparation and guarded local Directus execution. See [WS05](../../pretty_docs/web-studio/ws05-runtime.md). Configuration is not runtime proof, no deployment is admitted, and destructive storage reset remains blocked pending ownership/recovery acceptance. No native dependency or fixture fallback.

WS06 enrolls read-only planning, controller and target configuration, and explicitly confirmed saved-site publishing via the existing deployment authority. See [WS06](../../pretty_docs/web-studio/ws06-publishing.md). Remote transfer is never route verification. No draft is accepted for publishing. Live deployment acceptance remains separate.

WS07 adds the canonical saved-site `open-revisions` read intent and scoped Revision Control handoff. See [WS07](../../pretty_docs/web-studio/ws07-revision-control.md). No direct Git mutation, registration or push occurs in Web Studio. Existing production and revision authority checks are preserved; live navigation and incumbent retirement are separate gates.

WS08A enrolls proposal-only AI authoring against the existing generated-editor pipeline, restricted to saved HTML/CSS/JavaScript, with explicit review, draft staging and ordinary revision-checked save. See [WS08A](../../pretty_docs/web-studio/ws08-ai-authoring.md). Live-model acceptance and shared Chat Console embedding remain open.

WS08B mounts the shared canonical Chat Console in the AI authoring workspace, binding its text evaluation to `propose-ai` and its browser-local thread to the selected site. It adds no write authority and never routes through the incumbent auto-apply endpoint. Review, Stage and Save retain their existing boundaries. Application acceptance is distinct from live model qualification; the remaining conditional schema gap, model failure and broader conversational/authoring parity remain open. See [WS08](../../pretty_docs/web-studio/ws08-ai-authoring.md).

WS08C adds scoped multi-conversation management through the shared thread controller, bounded branch history, explicitly assigned multi-file proposals against one saved snapshot, visual builder-state admission, and cooperative cancellation/late-result rejection. The existing project writer and review/Stage/Save contract remain authoritative. No automatic cross-file planning, provider interruption, arbitrary artifact mutation or qualified model is claimed; see [WS08C](../../pretty_docs/web-studio/ws08-ai-authoring.md#ws08c--scoped-conversations-explicit-multi-file-review-and-cancellation).

WS09C1 conserves the incumbent's specialized visual block catalog through the existing pinned GrapesJS adapter. Blocks use the existing static-content admission boundary, responsive component-local styling, embedded raster placeholders and existing Blog runtime markers. The project draft and WS09B revision-checked persistence remain authoritative. Existing-site source/metadata conservation must be witnessed on disposable copies of `hub-site` and `johnrraymond`; the actual-engine opt-in gate is independent of the browser protocol-double contract test. Project asset import, published views and final authoring acceptance remain open; see [WS09 operational convergence](../../pretty_docs/web-studio/ws09-operational-convergence.md#ws09c1--visual-block-and-existing-site-conservation).


WS09C2 extends the existing visual editor and shared project writer to site-local raster assets. The asset library observes public PNG/JPEG/GIF/WebP files under `assets/` with restricted path segments. Image imports are explicitly staged, normalized by the browser to a static PNG, and content-addressed; they are not independent writes. Source/asset preview and Save share the existing revision and recovery authority. Saved project images and source remain unchanged until Save. No asset deletion, remote URL import, SVG, animated import preservation, CSS image URL authoring, or arbitrary-file writer is admitted. See [WS09C2 operational convergence](../../pretty_docs/web-studio/ws09-operational-convergence.md#ws09c2--website-asset-authority).

WS09C3 extends the existing `open-preview` intent to the exact `local`, `dev` and `remote-prod` publication lanes in addition to `draft` and `saved`. The existing publishing read endpoint returns only the selected site's admitted visit address and historical evidence; no draft overlay, plan, secret resolution, deployment, server-side target probe or new writer is admitted. Published pages use a separate-window link with opener isolation and, when supported, a credentialless opaque sandboxed frame. A configured address, last recorded local verification or frame load is not current reachability, rendering or content-identity evidence. Direct visits remain available if embedding is blocked or application functionality requires normal browser credentials. See [WS09C3 operational convergence](../../pretty_docs/web-studio/ws09-operational-convergence.md#ws09c3--published-website-access).

WS09C4 adds bounded, explicitly untrusted per-snapshot browser diagnostics and an opt-in automatic draft refresh intent. Automatic refresh is off by default, requires an open draft snapshot, observes source/visual changes only, debounces before invoking the existing preview read, and stops on refusal, expiry, close, workspace transition or disposal. Diagnostics do not authorize mutations or attest runtime health. See [WS09C4 operational convergence](../../pretty_docs/web-studio/ws09-operational-convergence.md#ws09c4--preview-lifecycle-and-diagnostics).

WS09D9D2 exposes runtime checkboxes with explicit per-runtime declarations and Mother-registered Coolify placement controls, bound to existing revision-checked `configure-backend`, `discover-controller` and `configure-target` operations. Saving does not deploy or generate source; CMS and independent storage remain separate. Controller registration remains in Mother; Web Studio only reads an enabled, public inventory. See [WS09D9D1 conformity contract](../../pretty_docs/web-studio/ws09d9d1-configuration-conformity.md) and [WS09D9D2 implementation](../../pretty_docs/web-studio/ws09d9d2-configuration-ui.md). Full browser qualification and live UI-to-Coolify publication remain separate gates.

## Current convergence status (2026-12-09)

Historical tranche restrictions above must be interpreted with later authority and acceptance evidence. WS09B superseded the process-local-only/tokenless incumbent mutation situation for participating HTTP writers; external writers and final coexistence remain bounded. WS09C5F passed consolidated authoring in its admitted scope. WS09D9 passed real remote composition, configuration, publication and topology changes through browser controls and production route handlers, using Mother's registered Coolify authority. See [WS09D9 closure](../../pretty_docs/web-studio/ws09d9-closure.md) and [residual requirements](../../pretty_docs/web-studio/ws09-residual-requirements.md). Local/dev composition, full hosted shell, unqualified AI model and final retirement remain distinct limitations. No requirement or safety restriction is waived by this status supplement.

GLR06F2A is the separate, historical adoption-only path for an explicitly adopted Great Library local deployment. The saved website manifest binds the persistent release UUID and three existing container IDs; the `manage-local` intent performs confirmed start/stop/restart through the existing publishing route. No create/rebuild/delete, arbitrary Compose execution, static source editing, remote publishing, private-key use, or wallet authority expansion is admitted. Live acceptance is separate.

GLR07B admits Great Library as a packaged application runtime through the existing revision-checked composition declaration and runtime selection controls. Its declaration is exactly `{ "runtime": "great-library" }`. The existing package owns its implementation; no custom entry, image, credentials or routes are admitted. Selection is not provisioning or live evidence. The original GLR07B publication refusal is superseded by GLR07D (local) and GLR07E (remote-prod) for Great Library alone; dev, mixed runtime/CMS and unavailable packages remain blocked. Existing custom runtimes and CMS retain their authorities.

GLR07C binds the trusted external package API contract (explicit installation registration under GLR08) and reserves `/api/v1`; GLR07D admits independent local Docker provisioning with private per-site database, assets and fence volumes. GLR07E admits Great Library alone in the canonical remote Coolify publishing lane, using the registered Mother controller and bounded inline package transport. Independent private database and asset/fence volumes are preserved across frontend revisions. Remote runtime source upgrades, topology transitions, development lane, mixed runtimes and monetary writes remain blocked. Live acceptance is separate; see [GLR07E](../../pretty_docs/web-studio/glr07e-remote-packaged-runtime.md).

## RC05B9B4F — successor acceptance enrollment

The retired application records remain historical. These are scoped isolated successor obligations, not full live certification. The original requirement IDs and remaining evidence obligations are retained in the existing successor requirements and acceptance ledgers.

Inherited coverage: Website Builder semantic-runtime; WS-R12–R15, WB-A01–A03, A05, A27, A30–A35.

```mcel-acceptance
id: web-studio.acceptance.canonical-isolated
app: web-studio
status: specified
requires:
  - Canonical paired package and native mount use actual Web Studio capability authority, independent launcher and shared presentation; no native fallback.
  - Retired routes and bookmark migration preserve resource identity and refuse legacy API operations.
```

Inherited coverage: Website Builder website-project-model; WS-R01–R03, WB-A04–A10, A13.

```mcel-acceptance
id: web-studio.acceptance.website-project-model
app: web-studio
status: specified
requires:
  - Discover saved website identities and observe manifest, builder, entry HTML, CSS, JS and runtime files; preserve existing site artifacts on disposable copies.
  - Create and archive scoped sites, refuse protected archive and stale saves, preserve other site files.
```

Inherited coverage: Website Builder save-preview-publish-separated; WS-R02–R05, R10, WB-A11–A15, A26–A27.

```mcel-acceptance
id: web-studio.acceptance.save-preview-revision-boundaries
app: web-studio
status: specified
requires:
  - Save, preview, deployment and repository mutation are distinct; draft preview cannot mutate source or access parent authority.
  - Revision Control handoff is exact site and repository scoped, rejects stale/foreign scope and never auto-enrolls or commits from Web Studio.
  - Visual/source contract and saved revision checks preserve author-owned artifacts.
```

Inherited coverage: Website Builder publish-lanes-separated and semantic-runtime publication; WS-R09, WB-A21–A25.

```mcel-acceptance
id: web-studio.acceptance.publishing-lanes
app: web-studio
status: specified
requires:
  - Local, dev and remote production lanes remain distinct; visit evidence is read-only and target-bound.
  - Planning is read-only and explicit approval binds the saved revision; stale, failed or unverifiable publication cannot certify a lane.
  - Recovery preserves verified progress and refuses unsupported transport.
```

Inherited coverage: Website Builder blog-runtime-evidence; WS-R06–R08, WB-A16–A20.

```mcel-acceptance
id: web-studio.acceptance.blog-runtime-evidence
app: web-studio
status: specified
requires:
  - Runtime declarations, blog layers, Directus and SQLite choices are explicit; actual preparation preserves existing data and custom artifacts.
  - Stale or destructive mutation and foreign storage are refused; an unverified backend response cannot claim success.
  - Browser runtime configuration exposes routes and distinguishes intent from verified execution.
```

WS-R01–R15 and WB-A01–A35 remain governing. Actual GrapesJS, live Directus, local/dev/remote publishing, authenticated navigation and hosted cutover evidence are independently required where applicable; these isolated contracts do not certify them. The opt-in live selectors are not invoked by this offline runner.

### Inherited evidence gaps retained

| Former contract | Successor evidence still required outside the isolated binding |
| --- | --- |
| website-project-model | Actual resident existing-site inventory and hosted resource identity, not only disposable copies. |
| save-preview-publish-separated | Actual visual engine and live hosted operation boundaries, including distinct save/preview/publish receipts and no implicit commit. |
| publish-lanes-separated | Independently verified local, dev and admitted production lane execution/visit evidence. |
| blog-runtime-evidence | Actual runtime installation and Directus storage/ownership witnesses, visible dependency order and deployed database protection. |
| semantic-runtime | Full canonical mounting, real operational receipts, recovery and all applicable WB-A gates; no adapter-readiness shortcut. |

The existing WS acceptance ledger owns these gates. Retirement does not waive any of them.


## GLR07G — packaged Great Library acceptance

The isolated application contract below is intentionally package-independent: standalone Main Computer can select Great Library but must refuse provisioning if the explicitly registered external package is unavailable. Full package, live local and remote acceptance are separately qualified against an explicitly registered external package; see [GLR07G](../../pretty_docs/web-studio/glr07g-closure.md). These requirements add to, not replace, the five RC05B9B4F contracts and inherited gates.

```mcel-acceptance
id: web-studio.acceptance.packaged-runtime-admission
app: web-studio
status: specified
requires:
  - Great Library selection uses revision-checked saved composition and canonical browser controls without deployment side effects or site-supplied package overrides.
  - Missing trusted package blocks publication before placement or external effects; mixed compositions and unsupported lanes remain unadmitted.
  - Gateway refuses internal and monetary-write routes; API namespace is reserved against conflicting custom declarations.
  - GLR08: package location is explicit installation-level operator configuration shared by CLI and Web Studio, never a site override; absent or invalid binding refuses provisioning. External source bytes retain existing release digest and continuity checks.
```

## Release registry projection (F3D)

The existing WS-R01–R15 and WB-A01–A35 ledgers remain governing; this projection enrolls the successor identity and its six declared contracts without claiming comprehensive live parity.

```mcel-app
id: web-studio
title: Web Studio
status: specified
current_runtime_status: paired-source-compiled
target_runtime_status: semantic-runtime-proven
dominant_object: Selected website and saved revision
primary_user_goal: Author, preview and explicitly publish a selected website while preserving source and runtime authority.
current_sources:
  - mcel_apps/web-studio/application.js
verification: Existing six scoped isolated acceptance contracts; see pretty_docs/web-studio/requirements.md and acceptance ledger for remaining obligations.
```

```mcel-use-case
id: web-studio.use-case.author-preview-publish
app: web-studio
status: specified
type: website-authoring
primary_object: Selected website and saved revision
user_goal: Discover, edit, preview, save and deliberately publish the selected website.
acceptance: WS-R01–R05, WS-R09–R10; existing website-project-model, save-preview-revision-boundaries and publishing-lanes contracts.
```

```mcel-region
id: web-studio.region.workspace
app: web-studio
status: specified
region: Website authoring workspace
role: primary-workspace
responsibility: Preserve selected site identity, design and source editing, preview, runtime configuration and publication evidence.
```

```mcel-requirement
id: web-studio.requirement.revision-publication-boundary
app: web-studio
status: specified
type: safety
aspect: authority
object: Selected website and saved revision
requirement: Keep save, preview, deployment planning, confirmed deployment and repository mutation distinct; refuse stale revisions and foreign site scope.
acceptance: WS-R02–R05, WS-R09–R10, WS-R15; preserve author-owned artifacts and require actual target-bound publication receipts.
```

```mcel-intent
id: web-studio.intent.save-reviewed-site
app: web-studio
status: specified
intent: Save reviewed website changes
risk: local-file-mutation
requires: Exact site identity and current saved revision, reviewed changes and explicit Save.
produces: Revision-checked save outcome without implicit deployment or repository mutation.
```

```mcel-finding
id: web-studio.finding.release-evidence-scope
app: web-studio
status: open
aspect: evidence
severity: info
problem: Isolated successor contracts do not certify all actual-engine authoring, live runtime, publication, authenticated navigation and hosted cutover obligations in the existing ledgers.
desired_behavior: Preserve independent operational evidence requirements and do not infer live success from isolated acceptance.
```
