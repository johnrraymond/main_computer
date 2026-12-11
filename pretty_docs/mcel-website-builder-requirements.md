# MCEL Website Builder and Websites Requirements

**Historical specification — retired application.** Active acceptance obligations are owned by `web-studio`; see its package requirements and successor acceptance ledger. Historical MCEL records below retain their original IDs, fields and statuses, but are not active registry enrollment. Shared grammar records remain active.

## Status

**WS00 successor decision (2026-12-06):** [Web Studio](web-studio/README.md) (`web-studio`) is the independently registered target MCEL application. Website Builder (`website-builder`) remains the incumbent native application until accepted retirement. Existing machine-readable IDs in this document are incumbent requirements and migration traceability, not a direction to register a canonical package under the incumbent ID. New implementation requirements are governed by [Web Studio requirements](web-studio/requirements.md) and [migration and acceptance](web-studio/acceptance.md). The WB01 findings and domain requirements remain binding as inherited obligations. No runtime enrollment is performed by WS00.

This is the documentation-first requirements contract for Website Builder and the saved websites under `runtime/websites/<site-id>`.

WB01 (2026-12-06), baseline `main_computer_test-20261206-155056.zip`, establishes the documentation-first migration contract. See [WB01 authority audit and migration gates](website-builder-wb01-mcel-migration.md). This is not a promotion or an implementation patch.

The incumbent is a native Website Builder with a registered semantic adapter, saved website project manifests, GrapesJS, draft/local/dev/remote preview lanes, publishing controls, blog/runtime setup, Directus/SQLite and generated site runtimes. The adapter declares 12 intents and eight objects; injected-runtime tests establish bounded intent behavior, not canonical MCEL mounting or live service execution.

```text
current: native application + scope-limited semantic adapter
canonical paired application package: absent
production MCEL operational acceptance: not established
target: separate canonical Web Studio (web-studio); no native fallback at any stage
```

The requirements registry parses this document. Existing machine-readable identifiers are retained where they identify incumbent contracts; legacy identifiers do not authorize continued legacy implementation. `current_adapter_status: executable` on incumbent intents describes declared adapter coverage, not proof of live capability. The target is governed by MCEL authoring, Navigation Law, Form Law, shared presentation and Chrome apply/unapply. Do not promote the runtime or registry on documentation alone.

## Roadmap use cases

These use cases are the roadmap for the rest of this document. They make the website system visible as a product workflow instead of a pile of HTML files, deployment scripts, and Git details.

### Use case 1: edit and preview a saved website

A user opens Website Builder, selects a saved site such as `hub-site` or `johnrraymond`, edits page content or style, previews the draft, saves the site source, and verifies the local preview without publishing to a remote server.

```historical-mcel-use-case
id: website-builder.use-case.edit-preview-saved-site
app: website-builder
status: specified
type: roadmap-use-case
primary_object: WebsiteProject
user_goal: >
  Select a saved website, edit its visible content or styling, preview the draft,
  save the site source, and verify that the saved site still has a coherent
  manifest, builder state, entry HTML, stylesheet, script, and page runtime.
current_support:
  - selectable sites under runtime/websites/<site-id>
  - site.json as site manifest
  - builder.json as builder/editor state
  - index.html, style.css, script.js, and runtime.js as site files
  - draft, local, dev, and remote preview controls
  - GrapesJS design surface and source preview lanes
acceptance:
  - Selecting a site makes its manifest, builder state, and preview status visible.
  - Saving updates only the selected site's intended source artifacts.
  - Previewing a draft does not publish to local, dev, or remote lanes.
  - A failed preview or parse error leaves dirty state visible.
  - Runtime-only evidence does not silently rewrite author-owned source.
layout_implications:
  - site selector and identity must stay visible
  - design surface and preview must be visually primary
  - save/dirty state must be near the editing surface
  - source preview and generated runtime evidence must be secondary
```

### Use case 2: configure a blog-capable website runtime

A user enables or inspects the blog/runtime layer for a website, understands which layers are local files, SQLite data, Directus/CMS state, API routes, and generated blog pages, then accepts only the required setup steps.

```historical-mcel-use-case
id: website-builder.use-case.configure-blog-runtime
app: website-builder
status: specified
type: roadmap-use-case
primary_object: WebsiteRuntimeContract
user_goal: >
  Configure or inspect the blog-capable site runtime without confusing source
  pages, local database artifacts, Directus storage, generated API routes, or
  published website files.
current_support:
  - Blog Runtime wizard
  - runtime layer status
  - Directus connection modal
  - .main-computer/runtime/app.py site server runtime
  - .main-computer/runtime/runtime.json runtime receipt
  - blog/index.html generated blog page
  - data/content.sqlite local content database
  - dist/data/publish-manifest.json content publish manifest
acceptance:
  - The wizard shows runtime layers in dependency order.
  - Directus/SQLite choices are explicit and acknowledged before mutation.
  - Generated blog pages are labeled as generated website artifacts.
  - Existing deployed databases are protected unless the user chooses a destructive path.
  - API route evidence is visible before publishing a runtime-backed website.
layout_implications:
  - runtime dependencies must not be hidden behind generic publish buttons
  - CMS/database state must be visually distinct from page source
  - destructive storage choices require a danger boundary
```

### Use case 3: publish a website to a selected lane

A user has saved a site and wants to publish it to a lane: local server, dev, or remote production through Coolify. Website Builder should show the target, command preview, publish preflight, required acknowledgement, visit URL, and receipt.

```historical-mcel-use-case
id: website-builder.use-case.publish-selected-lane
app: website-builder
status: specified
type: roadmap-use-case
primary_object: WebsitePublishPlan
user_goal: >
  Publish a saved website to one explicit lane, verify the target URL, and keep
  local authoring, local server, dev deployment, and remote production separate.
current_support:
  - Local Server publish controls
  - dev deployment controls
  - remote production/Coolify target controls
  - publish target forms
  - command preview
  - deploy preflight modal
  - visit buttons for local, dev, and remote URLs
  - publish target manifest fields
acceptance:
  - Save does not deploy.
  - Preview does not deploy.
  - Local publish does not imply remote publish.
  - Remote publish requires explicit target evidence and acknowledgement.
  - The selected lane is visible before and after publish.
  - A successful publish records a receipt or manifest update for that lane.
  - A failed publish leaves recovery guidance and does not mark the lane verified.
layout_implications:
  - publish actions must be grouped by lane
  - remote production controls require stronger evidence than local preview
  - visit buttons must show which lane they open
```

### Use case 4: hand website changes to Revision Control

A website edit changes repository files. The user should be able to hand those website-scoped changes to Revision Control, select exactly which site files belong in a commit, commit them locally, and push through the existing governed local-Gitea workflow.

```historical-mcel-use-case
id: website-builder.use-case.git-tools-handoff
app: website-builder
status: specified
type: roadmap-use-case
primary_object: WebsiteChangeSet
user_goal: >
  Turn saved website changes into reviewable repository evidence, then use Git
  Tools for file selection, commit, and governed push rather than hiding Git
  mutation inside Website Builder.
current_support:
  - Native Website Builder has direct Git history/review/mutation controls.
  - Legacy prepareGitToolsHandoff declares website-scoped changed-file basket evidence.
  - website project files live under repository-relative runtime/websites/<site-id>.
  - Revision Control has governed repository operations; website integration is not yet established.
acceptance:
  - Website Builder does not silently commit or push when saving a site.
  - Website-scoped changes can be filtered to runtime/websites/<site-id>.
  - Selected website files can be handed to Revision Control for add/commit.
  - Revision Control owns governed push evidence.
  - Website Builder may display Git receipts but does not pretend they are page preview state.
layout_implications:
  - Git evidence is secondary to editing and publishing
  - repository mutation belongs in an advanced or delegated workflow region
  - commit/push receipts must be distinct from publish receipts
```

```historical-mcel-app
id: website-builder
title: Website Builder and Websites
status: specified
current_runtime_status: scope-limited-semantic-runtime
current_semantic_runtime_scope: website-builder-site-authoring-publish-handoff-v1
target_runtime_status: full-application-semantic-runtime
dominant_object: WebsiteProject
primary_user_goal: >
  Edit saved websites, configure optional site runtime layers, preview and
  publish to explicit lanes, and hand repository changes to Revision Control without
  confusing author-owned source, generated runtime evidence, deployment targets,
  or remote sync.
current_sources:
  - main_computer/web/applications/apps/website-builder.html
  - main_computer/web/applications/scripts/website-builder.js
  - main_computer/web/applications/scripts/dom-bindings/websites.js
  - main_computer/web/applications/styles/website-builder.css
  - runtime/websites/hub-site/site.json
  - runtime/websites/hub-site/builder.json
  - runtime/websites/hub-site/index.html
  - runtime/websites/johnrraymond/site.json
  - runtime/websites/johnrraymond/builder.json
  - runtime/websites/johnrraymond/index.html
current_adapter:
  - main_computer/web/applications/scripts/website-builder-semantic-adapter.js
verification:
  - tests/test_website_builder_app.py
  - tests/test_website_project_manifest.py
  - tests/test_website_publish_targets.py
  - tests/test_generate_websites_compose.py
  - tests/test_website_docker_lifecycle.py
  - tests/test_golden_website_path_smoke.py
  - tests/test_mcel_documentation.py
```

## Semantic app form

Website Builder is defined by website-project subjects, author/preview/publish
actions, primary authoring work surfaces, supporting runtime and deployment
context, feedback about save/publish state, and explicit transients for setup,
generation, and confirmation. Visual arrangement is inferred from those
semantics instead of fixed physical placement.

```historical-mcel-form-primitive
id: website-builder.form.subject.website-project
app: website-builder
status: specified
primitive: subject
meaning: The selected saved website, page source, builder state, manifest, runtime configuration, generated evidence, publish target, and repository handoff state.
relationships:
  - Site manifest, builder state, source files, generated runtime evidence, and publish receipts belong to the selected website project.
  - Author-owned source, local runtime data, generated files, deployment targets, and Git handoff evidence must remain distinguishable.
  - Publish lane evidence derives from an explicit target and preflight state.
constraints:
  - Selected website identity must remain traceable across edit, preview, save, configure, publish, and handoff actions.
  - Generated runtime evidence must not be confused with author-owned source.
  - Remote or deployment state must not be implied by local save or preview.
```

```historical-mcel-form-primitive
id: website-builder.form.action.author-preview-publish
app: website-builder
status: specified
primitive: action
meaning: The user selects a website, edits content or style, previews draft output, saves source artifacts, configures runtime layers, publishes to an explicit lane, or hands work to Revision Control.
relationships:
  - Edit and save actions mutate only the selected website source artifacts.
  - Preview actions derive evidence without publishing.
  - Publish actions require target evidence, preflight, confirmation, execution, and receipt.
constraints:
  - Save, preview, local publish, dev publish, remote publish, and Git handoff remain separate actions.
  - Destructive runtime or storage choices require explicit acknowledgement.
  - Failed preview, save, setup, publish, or handoff actions must preserve recovery evidence.
```

```historical-mcel-form-primitive
id: website-builder.form.work-surface.site-authoring
app: website-builder
status: specified
primitive: work-surface
meaning: The primary stable work surface for selecting a website project, authoring source, inspecting preview evidence, configuring runtime state, and preparing publish or handoff actions.
relationships:
  - Enables site selection, content/style editing, source save, draft preview, runtime setup review, publish preflight, and Revision Control handoff.
  - Keeps author-owned source, generated evidence, runtime setup, and publish state connected to the selected website project.
  - Presents deployment evidence as a governed extension of the authoring workflow.
constraints:
  - The primary authoring surface must remain visible and usable during editing and preview.
  - Publish and runtime setup controls must remain tied to selected website and explicit target evidence.
  - Generated evidence must not claim source authority.
```

```historical-mcel-form-primitive
id: website-builder.form.context.runtime-and-publish-evidence
app: website-builder
status: specified
primitive: context
meaning: Supporting context that explains manifest state, builder state, source artifacts, generated runtime files, database/CMS layers, publish targets, receipts, and Git handoff evidence.
relationships:
  - Explains whether evidence came from source, generated runtime, local server, dev deployment, remote target, or repository handoff.
  - Connects runtime setup dependencies to explicit choices and receipts.
  - Connects publish results to the lane and target that produced them.
constraints:
  - Context must keep author-owned source, generated files, runtime data, and deployed state distinguishable.
  - Context must not hide destructive storage or remote deployment risk.
  - Receipts must name the selected website and target lane when available.
```

```historical-mcel-form-primitive
id: website-builder.form.feedback.save-preview-publish-state
app: website-builder
status: specified
primitive: feedback
meaning: Feedback about dirty state, save result, preview readiness, runtime setup state, publish preflight, publish result, Git handoff readiness, and contract health.
relationships:
  - Observes selected website state, authoring activity, preview generation, setup progress, publish workflow, handoff state, and runtime integrity.
  - Supports user safety, developer diagnosis, and automation without changing website source by itself.
  - Distinguishes active issues from historical or resolved findings.
constraints:
  - Feedback must not claim deployment success without a matching receipt.
  - Feedback must not cover or replace the primary authoring surface.
  - Feedback must identify the selected website, lane, runtime layer, or handoff target when possible.
```

```historical-mcel-form-primitive
id: website-builder.form.transient.setup-publish-and-handoff
app: website-builder
status: specified
primitive: transient
meaning: Temporary setup, generation, confirmation, execution-progress, receipt, and recovery evidence for runtime configuration, publish, and Git handoff operations.
relationships:
  - Supports explicit setup, publish, or handoff actions without becoming website source itself.
  - May demand attention when storage, deployment, or repository risk requires a user decision.
  - Ends when the user confirms, cancels, receives a receipt, or switches website subject.
constraints:
  - Transient mutation UI requires a clear selected website and target.
  - Transient evidence must preserve source/generated/runtime/deployment boundaries.
  - Transient recovery must not perform follow-up mutation without another explicit action.
```


## How saved websites work

A saved website is a repository-scoped project folder, not an opaque CMS record and not a hidden remote deployment.

The working folder shape is:

```text
runtime/websites/<site-id>/
  site.json
  builder.json
  index.html
  style.css
  script.js
  runtime.js
  blog/index.html
  data/content.sqlite
  .main-computer/runtime/app.py
  .main-computer/runtime/runtime.json
  .main-computer/runtime/page-runtime.json
  dist/data/publish-manifest.json
```

The layers have different ownership:

```text
site.json                         website manifest and publish/runtime metadata
builder.json                      builder/editor state
index.html/style.css/script.js    author-owned page source artifacts
runtime.js                        page runtime selected by builder state
blog/index.html                   generated blog page artifact
data/content.sqlite               local content database artifact
.main-computer/runtime/app.py     packaged site server runtime
runtime.json/page-runtime.json    runtime evidence receipts
dist/data/publish-manifest.json   publishable content evidence
Revision Control                         repository commit/push evidence
```

The product law is:

```text
Website Builder owns site editing, runtime setup, preview, and publish planning.
Revision Control owns repository add/commit/push evidence, history, restore and reversal.
The superseded incumbent rule was "Git Tools owns repository add/commit/push evidence"; it is retained here only as a historical contract reference.
Saving, previewing, publishing, committing, and pushing are separate user actions.
```

## Product law

Website Builder is not a raw deployment terminal and not a hidden Git client. It is a governed website workbench.

```historical-mcel-requirement
id: website-builder.source.project-folder-canonical
app: website-builder
status: specified
type: product-law
aspect: source
object: WebsiteProject
requirement: >
  A saved website is represented by a repository-relative project folder under
  runtime/websites/<site-id>, with site.json and builder.json as explicit
  metadata files and page assets as visible source artifacts.
current_state: >
  The snapshot includes hub-site and johnrraymond folders with site.json,
  builder.json, index.html, style.css, script.js, runtime files, blog pages, and
  content publish manifests.
acceptance:
  - Site identity is derived from the selected project folder and manifest.
  - Website Builder never treats a remote deployment as the canonical source.
  - Author-owned page files remain visible as repository files.
```

```historical-mcel-requirement
id: website-builder.layers.separated
app: website-builder
status: specified
type: product-law
aspect: architecture
object: WebsiteProject
requirement: >
  Site source, builder state, page runtime, site server runtime, CMS/database
  content, publish manifests, and Git evidence must remain separate layers.
acceptance:
  - Runtime receipts are not mistaken for author-owned page source.
  - CMS/database choices are not hidden inside page editing.
  - Publish receipts are not mistaken for Git commit receipts.
  - Git receipts are not mistaken for public deployment verification.
```

```historical-mcel-requirement
id: website-builder.save.no-publish
app: website-builder
status: specified
type: product-law
aspect: publishing
object: WebsiteProject
requirement: >
  Saving a website updates selected site source/builder artifacts only. It must
  not publish to local, dev, or remote lanes.
acceptance:
  - Save marks the selected site saved or dirty-cleared.
  - Save does not run Docker, Coolify, SSH, Git push, or remote deployment.
  - Save failures leave dirty state visible.
```

```historical-mcel-requirement
id: website-builder.preview.no-mutation
app: website-builder
status: specified
type: product-law
aspect: preview
object: WebsitePreview
requirement: >
  Previewing a site renders or opens a selected lane without silently changing
  source files, publish targets, Git state, remote services, or CMS storage.
acceptance:
  - Draft preview does not update publish manifests.
  - Local/dev/remote visit actions identify the lane being opened.
  - Preview errors are shown as preview failures, not save or publish success.
```

```historical-mcel-requirement
id: website-builder.publish.explicit-lane
app: website-builder
status: specified
type: product-law
aspect: publishing
object: WebsitePublishPlan
requirement: >
  Publishing is always lane-specific and explicit. Local server, dev deployment,
  and remote production/Coolify targets must be visually and semantically
  separate.
acceptance:
  - Each publish action names its lane.
  - Remote production requires target evidence before deployment.
  - Successful publish records lane-specific receipt or verification.
  - Failed publish does not mark another lane as published.
```

```historical-mcel-requirement
id: website-builder.remote.coolify-governed
app: website-builder
status: specified
type: product-law
aspect: remote-publishing
object: CoolifyPublishTarget
requirement: >
  Remote Coolify publishing requires explicit remote target configuration,
  command preview, preflight evidence, acknowledgement, and post-publish
  verification before the public URL is treated as live.
current_state: >
  The existing remote Coolify publishing runbook documents the operator path and
  the live app has remote production/Coolify target controls.
acceptance:
  - Remote host, domain, project, environment, Directus URL, and compose/service
    details are visible before publish.
  - Required acknowledgement gates risky publish actions.
  - Visit URL is only enabled when a valid target URL is known.
```

```historical-mcel-requirement
id: website-builder.blog-runtime.explicit-dependencies
app: website-builder
status: specified
type: product-law
aspect: runtime
object: WebsiteRuntimeContract
requirement: >
  Blog/runtime setup must expose dependency order, CMS/database choices, API
  routes, local content state, and generated pages before mutating runtime files
  or publishable data.
acceptance:
  - Database, CMS, and blog layers are shown separately.
  - Directus connection choices are explicit.
  - Existing deployed database protection is visible.
  - Generated blog pages are labeled as generated artifacts.
```

```historical-mcel-requirement
id: website-builder.git.delegated-to-git-tools
app: website-builder
status: planned
type: product-law
aspect: git
object: WebsiteChangeSet
requirement: >
  Website Builder may show website-scoped Git evidence, but add/commit/push
  workflows, historical inspection, restore, accept-head and reversal must be delegated
  to Revision Control under its existing registered-repository authority and receipts.
  Resolve the site scope to the actual repository and selected paths; do not assume
  a website is a separate repository.
acceptance:
  - Website save does not commit.
  - Website publish does not push to Git.
  - Website-scoped changed files can be handed to Revision Control.
  - Revision Control push receipts can be linked back to the website project.
  - Direct website Git mutation endpoint and UI are retired after equivalent delegated operations pass acceptance.
```

```historical-mcel-requirement
id: website-builder.generated-editor.no-cheats
app: website-builder
status: specified
type: product-law
aspect: ai-editing
object: WebsiteEditProposal
requirement: >
  AI/generated website edits must use the blessed generated-editor path with
  grounding, validation, patch proposal, full-file replacement packaging, and
  new_patch-compatible artifacts. Deterministic cheats must not replace the
  discovery/repair workflow.
current_state: >
  Existing golden-path smoke tests assert that generated website repair uses the
  blessed generated editor path instead of deterministic edit fixtures.
acceptance:
  - Generated edits include grounding evidence.
  - Patch proposal validation runs before materialization.
  - Replacement artifacts are full-file end states.
  - Site-scoped patch commands are visible.
```

```historical-mcel-requirement
id: website-builder.adapter.truth-gated-readiness
app: website-builder
status: planned
type: semantic-runtime-law
aspect: mcel-truth-gate
object: WebsiteBuilderSemanticAdapter
requirement: >
  Website Builder must not be reported as semanticRuntimeReady until a domain
  adapter can derive website state, expose site/edit/runtime/publish intents,
  preflight risky actions, produce receipts, and classify recovery paths.
current_state: >
  A dedicated adapter is registered, but the incumbent is native and the canonical
  application package and live operational binding have not been established.
acceptance:
  - Adapter derives selected site, dirty state, lane state, runtime state, and
    publish target state.
  - Adapter marks read-only, local mutation, remote mutation, and Git handoff
    intents separately.
  - MCEL truth gate does not report fullApplicationSemanticReady until all
    required intents are covered by the canonical package, real bound operations,
    observed effects, and pure-cutover acceptance.
```

## WB01 canonical migration laws

```historical-mcel-requirement
id: website-builder.canonical-application
app: website-builder
status: specified
type: product-law
aspect: architecture
object: WebsiteProject
requirement: >
  The paired HTML/JavaScript MCEL package is the sole application authority after cutover. GrapesJS and preview are bounded engines; website artifacts remain independent.
acceptance:
  - Compile canonical source and bind actual capability ports.
  - Native shell, navigation, presentation and fallback are absent at cutover.
```

```historical-mcel-requirement
id: website-builder.identity-and-drafts
app: website-builder
status: specified
type: product-law
aspect: source
object: WebsiteProject
requirement: >
  All reads, drafts, writes and asynchronous receipts are bound to immutable site identity and selection generation.
acceptance:
  - Reject stale responses; never associate site A content with site B.
  - Preserve dirty drafts or require explicit save/discard before departure.
  - Create and archive are explicit backend operations; protected hub-site cannot be archived.
```

```historical-mcel-requirement
id: website-builder.preview-isolation
app: website-builder
status: specified
type: product-law
aspect: preview
object: WebsitePreview
requirement: >
  Untrusted authored scripts execute outside application authority; same-origin access plus script execution must not defeat sandbox isolation.
acceptance:
  - Preview cannot access parent application state, credentials or mutation capabilities.
  - Preview cannot save or deploy.
```

```historical-mcel-requirement
id: website-builder.publish-planning-pure
app: website-builder
status: specified
type: product-law
aspect: publishing
object: WebsitePublishPlan
requirement: >
  Planning is read-only. Save and confirmed deployment are separate effects; deploy the exact saved revision and lane admitted by the plan.
acceptance:
  - Dry run cannot save source or mutate deployments, CMS, Git or targets.
  - Reject stale plan or changed site/lane; receipt distinguishes execution from verification.
```

```historical-mcel-requirement
id: website-builder.backend-truth
app: website-builder
status: specified
type: product-law
aspect: runtime
object: WebsiteRuntimeContract
requirement: >
  Production requests must never substitute fixture success for backend failure or missing binding.
acceptance:
  - Runtime layer discovery, intent persistence and installation return actual receipts or explicit failures.
  - Unavailable runtime or deployment modes are not advertised as executable.
```

```historical-mcel-requirement
id: website-builder.canonical-lifecycle
app: website-builder
status: specified
type: product-law
aspect: architecture
object: WebsiteProject
requirement: >
  Use shared MCEL navigation, form, presentation, and lifecycle authority; no competing history or styling.
acceptance:
  - Restore resource identity through observed inventory without replaying mutations.
  - Dispose editors, listeners, timers and requests on unmount.
  - Outgoing chrome unapply succeeds before incoming apply.
```

```historical-mcel-requirement
id: website-builder.generated-edit-scope
app: website-builder
status: specified
type: product-law
aspect: ai-editing
object: WebsiteEditProposal
requirement: >
  AI website authoring is confined to the selected project; review and validation precede writes under the existing requirements policy.
acceptance:
  - Never modify builder implementation from website authoring.
  - Reject stale proposals or surface explicit conflict resolution.
```

## Layout regions

The Website Builder layout should be organized around the website project and its separated layers.

```historical-mcel-region
id: website-builder.region.identity
app: website-builder
status: specified
region: website-identity-header
role: identity-header
responsibility: >
  Identify the selected website, current site metadata, dirty/save state, and
  source-vs-saved status across edit, preview, and publish workflows.
owns:
  - selected site name
  - selected site id
  - current site metadata
  - dirty/save status
must_show:
  - whether a site is selected
  - whether source differs from saved state
must_not_contain:
  - hidden Git push
  - hidden remote publish
layout_laws:
  - site identity remains visible while editing, previewing, and publishing
```

```historical-mcel-region
id: website-builder.region.site-selector
app: website-builder
status: specified
region: saved-site-navigation
role: navigation
responsibility: >
  Let the user choose, create, search, and locate saved website projects without
  performing destructive site operations implicitly.
owns:
  - saved site list
  - create/new website action
  - site search or filter
must_show:
  - which saved site is selected
  - which folder backs the selected site
must_not_contain:
  - destructive site delete without danger boundary
```

```historical-mcel-region
id: website-builder.region.design-surface
app: website-builder
status: specified
region: primary-design-surface
role: primary-work-surface
responsibility: >
  Own the author-facing GrapesJS design canvas, page blocks, and draft page
  state during normal website editing.
owns:
  - GrapesJS design canvas
  - page block editing
  - draft page state
must_show:
  - editability
  - draft preview state
  - editor load/fallback state
layout_laws:
  - design surface remains visually primary during normal editing
  - helper panels must not obscure the selected page without explicit mode change
```

```historical-mcel-region
id: website-builder.region.preview-surface
app: website-builder
status: specified
region: website-preview-surface
role: preview-surface
responsibility: >
  Show draft, local, dev, or remote preview lanes and their availability without
  implying that preview equals publish success.
owns:
  - draft preview
  - local preview
  - dev preview
  - remote preview
must_show:
  - active preview lane
  - preview URL or unavailable reason
must_not_contain:
  - publish success receipts
layout_laws:
  - preview lane is not the same as publish lane mutation
```

```historical-mcel-region
id: website-builder.region.source-and-manifest
app: website-builder
status: specified
region: source-manifest-evidence-panel
role: evidence-panel
responsibility: >
  Expose site source, builder metadata, generated artifacts, runtime selection,
  and manifest evidence for the selected website.
owns:
  - site.json evidence
  - builder.json evidence
  - source preview
  - page runtime selection
must_show:
  - source artifact names
  - manifest/runtime status
layout_laws:
  - generated runtime evidence is secondary to author-owned page source
```

```historical-mcel-region
id: website-builder.region.runtime-products
app: website-builder
status: specified
region: website-runtime-inspector
role: runtime-inspector
responsibility: >
  Show blog, route, backend, Directus, SQLite, dependency, and generated-runtime
  evidence separate from page styling controls.
owns:
  - blog product
  - API routes
  - backend runtime summary
  - Directus/SQLite state
must_show:
  - enabled runtime features
  - missing dependencies
  - generated routes
must_not_contain:
  - page styling controls
```

```historical-mcel-region
id: website-builder.region.publish-actions
app: website-builder
status: specified
region: governed-publish-action-panel
role: governed-action-panel
responsibility: >
  Own explicit save, local publish, dev deploy, remote publish, visit, target-
  lane, and acknowledgement actions without hidden Git side effects.
owns:
  - save action
  - local server publish
  - dev deploy
  - remote production publish
  - visit buttons
must_show:
  - target lane
  - command preview or publish plan
  - acknowledgement state
must_not_contain:
  - Git commit/push as a side effect
layout_laws:
  - publish lanes are grouped and labeled distinctly
  - remote production is visually higher risk than local preview
```

```historical-mcel-region
id: website-builder.region.deploy-preflight
app: website-builder
status: specified
region: deployment-preflight-and-receipt
role: confirmation-and-receipt
responsibility: >
  Show target lane, command/controller preview, warnings, acknowledgement,
  execution receipt, and recovery summary for risky deploy actions.
owns:
  - deploy preflight modal
  - command preview
  - warnings
  - acknowledgement
  - recovery summary
must_show:
  - exact target lane
  - exact command or controller action
  - warnings before execution
layout_laws:
  - risky deployment requires explicit acknowledgement
```

```historical-mcel-region
id: website-builder.region.git-evidence
app: website-builder
status: planned
region: repository-evidence-handoff
role: advanced-evidence
responsibility: >
  Show website-scoped repository paths, Git history references, Revision Control
  handoff state, and commit/push evidence as advanced information.
owns:
  - website-scoped changed files
  - Git history references
  - handoff to Revision Control
  - commit/push receipts from Revision Control
must_show:
  - repository-relative paths under runtime/websites/<site-id>
  - whether Git evidence is local history or remote push evidence
must_not_contain:
  - default raw Git plumbing
```

```historical-mcel-region
id: website-builder.region.chat-helper
app: website-builder
status: specified
region: ai-helper-companion
role: helper-companion
responsibility: >
  Host website-editing suggestions and grounding prompts while keeping author-
  owned source and governed publish controls authoritative.
owns:
  - website editing chat
  - generated edit suggestions
  - grounding/repair prompts
must_show:
  - whether suggestions are applied or only proposed
must_not_contain:
  - direct unreviewed writes
  - hidden deployment
layout_laws:
  - AI help is secondary to author-owned source and governed publish controls
```

## Intents

The legacy `prepareGitToolsHandoff` identifier is preserved solely to describe the incumbent adapter. WB07 replaces it with the canonical Revision Control handoff; it must not remain a second operational path. The additional capability obligations and acceptance gates are enumerated in the WB01 ledger.

```historical-mcel-intent
id: website-builder.intent.list-sites
app: website-builder
status: specified
intent: listSites
risk: read-only
current_adapter_status: executable
target_adapter_status: executable
requires:
  - repository root
produces:
  - site list
  - site identities
  - manifest availability evidence
```

```historical-mcel-intent
id: website-builder.intent.select-site
app: website-builder
status: specified
intent: selectSite
risk: local-state
current_adapter_status: executable
target_adapter_status: executable
requires:
  - site id
  - site manifest
produces:
  - selected site state
  - builder state load result
  - preview source state
```

```historical-mcel-intent
id: website-builder.intent.edit-draft
app: website-builder
status: specified
intent: editDraft
risk: local-state
current_adapter_status: executable
target_adapter_status: executable
requires:
  - selected site
  - editable design/source surface
produces:
  - dirty draft
  - changed field evidence
```

```historical-mcel-intent
id: website-builder.intent.save-site
app: website-builder
status: specified
intent: saveSite
risk: local-file-mutation
current_adapter_status: executable
target_adapter_status: executable
requires:
  - selected site
  - dirty draft
  - intended artifact list
preflight:
  - site path remains under runtime/websites/<site-id>
  - generated runtime facts are not written into author-owned source unless explicitly intended
produces:
  - saved source artifacts
  - dirty state cleared or save error
```

```historical-mcel-intent
id: website-builder.intent.preview-draft
app: website-builder
status: specified
intent: previewDraft
risk: read-only
current_adapter_status: executable
target_adapter_status: executable
requires:
  - selected site
  - draft or saved source
produces:
  - preview render status
  - parse/runtime error evidence
```

```historical-mcel-intent
id: website-builder.intent.configure-blog-runtime
app: website-builder
status: specified
intent: configureBlogRuntime
risk: local-file-mutation
current_adapter_status: executable
target_adapter_status: executable
confirmation: required
requires:
  - selected site
  - runtime layer contract
  - CMS/database choice
preflight:
  - existing database protection
  - Directus URL validity when required
  - generated route list
produces:
  - runtime setup receipt
  - runtime manifest update
  - activity log
```

```historical-mcel-intent
id: website-builder.intent.publish-local-server
app: website-builder
status: specified
intent: publishLocalServer
risk: local-state
current_adapter_status: executable
target_adapter_status: executable
confirmation: required
requires:
  - selected site
  - saved source
  - local platform target
preflight:
  - generated compose path
  - port availability
  - site runtime availability
produces:
  - local publish receipt
  - local visit URL
  - verification status
```

```historical-mcel-intent
id: website-builder.intent.publish-dev
app: website-builder
status: specified
intent: publishDev
risk: remote-mutation
current_adapter_status: executable
target_adapter_status: executable
confirmation: required
requires:
  - selected site
  - saved source
  - dev lane target
preflight:
  - selected lane evidence
  - publish manifest plan
produces:
  - dev publish receipt
  - dev visit URL
  - verification status
```

```historical-mcel-intent
id: website-builder.intent.publish-remote-prod
app: website-builder
status: specified
intent: publishRemoteProduction
risk: remote-mutation
current_adapter_status: executable
target_adapter_status: executable
confirmation: required
requires:
  - selected site
  - saved source
  - accepted remote target setup
  - Coolify controller or remote publish command
preflight:
  - remote host evidence
  - domain evidence
  - Directus/storage evidence when required
  - command preview
  - explicit acknowledgement
produces:
  - remote publish receipt
  - remote visit URL
  - recovery guidance on failure
```

```historical-mcel-intent
id: website-builder.intent.open-visit-url
app: website-builder
status: specified
intent: openVisitUrl
risk: read-only
current_adapter_status: executable
target_adapter_status: executable
requires:
  - selected lane
  - normalized visit URL
produces:
  - navigation receipt or unavailable reason
```

```historical-mcel-intent
id: website-builder.intent.prepare-git-handoff
app: website-builder
status: planned
intent: prepareGitToolsHandoff
risk: read-only
current_adapter_status: executable
target_adapter_status: executable
requires:
  - selected site
  - repository root
  - working tree status
produces:
  - website-scoped changed-file basket
  - suggested delegated revision action (incumbent adapter still names Git Tools)
```

```historical-mcel-intent
id: website-builder.intent.apply-generated-edit
app: website-builder
status: specified
intent: applyGeneratedWebsiteEdit
risk: local-file-mutation
current_adapter_status: executable
target_adapter_status: executable
confirmation: required
requires:
  - selected site
  - grounded edit proposal
  - validation result
  - full-file replacement payload
preflight:
  - patch paths stay under the selected site; application source changes belong to Code Editor
  - proposal base revision and draft generation still match the selected website
  - new_patch-compatible artifact exists
  - user reviews replacement summary before application; incumbent guarded auto-apply is a policy discrepancy
produces:
  - changed site files
  - patch receipt
  - validation evidence
```

## Acceptance

```historical-mcel-acceptance
id: website-builder.acceptance.website-project-model
app: website-builder
status: specified
type: acceptance
requires:
  - hub-site and johnrraymond are discoverable as saved website projects
  - each site exposes site.json and builder.json
  - entry HTML, stylesheet, script, and runtime files are visible
  - selected site identity is shown in the app
```

```historical-mcel-acceptance
id: website-builder.acceptance.save-preview-publish-separated
app: website-builder
status: specified
type: acceptance
requires:
  - save does not publish
  - preview does not publish
  - publish does not commit
  - all repository mutations are delegated to Revision Control
  - each action produces its own status or receipt
```

```historical-mcel-acceptance
id: website-builder.acceptance.publish-lanes-separated
app: website-builder
status: specified
type: acceptance
requires:
  - local server, dev, and remote production lanes are separately labeled
  - remote production requires stronger target evidence than local preview
  - visit buttons identify their lane
  - failed publish does not mark the lane verified
```

```historical-mcel-acceptance
id: website-builder.acceptance.blog-runtime-evidence
app: website-builder
status: specified
type: acceptance
requires:
  - blog runtime layers show dependency order
  - Directus and SQLite choices are explicit
  - generated blog page artifacts are labeled
  - API routes are visible before runtime-backed publish
  - existing deployed database protection is visible
```

```historical-mcel-acceptance
id: website-builder.acceptance.semantic-runtime
app: website-builder
status: specified
type: acceptance
requires:
  - canonical application derives selected site state through actual bound capabilities
  - canonical application exposes read, draft, save, preview, runtime setup, publish, and Revision Control handoff intents
  - remote publish intents require confirmation and recovery receipts
  - MCEL truth gate reports fullApplicationSemanticReady only after canonical mounting, real operational evidence and every required acceptance gate are proven
```

## MCEL Lab findings this document should generate

```historical-mcel-finding
id: website-builder.finding.no-semantic-adapter
app: website-builder
status: open
aspect: semantic-runtime
severity: medium
problem: >
  The dedicated adapter is present but the canonical MCEL package, production
  operational bindings and pure-cutover acceptance are missing.
desired_behavior: >
  MCEL Lab must distinguish incumbent adapter coverage from canonical application
  compilation, operational mounting, actual effects and recovery receipts.
```

```historical-mcel-finding
id: website-builder.finding.layout-layer-separation
app: website-builder
status: open
aspect: layout
severity: medium
problem: >
  Website source, builder state, runtime products, publish lanes, and Git
  evidence are all present in the product area, but MCEL has not yet proven that
  these layers are consistently separated in the rendered app.
desired_behavior: >
  MCEL Lab should infer the Website Builder regions and verify that editing,
  preview, runtime configuration, publish, and Git evidence have distinct owners.
```

```historical-mcel-finding
id: website-builder.finding.git-handoff
app: website-builder
status: open
aspect: git-integration
severity: medium
problem: >
  Website edits naturally produce repository file changes, but the requirements
  need a clear handoff from Website Builder to Revision Control for selected-file
  commit and governed push.
desired_behavior: >
  Website Builder should produce a website-scoped changed-file basket that Git
  Tools can use for add/commit/push workflows without hiding Git mutation inside
  save or publish.
```

```historical-mcel-finding
id: website-builder.finding.website-use-cases-drive-layout
app: website-builder
status: open
aspect: layout-language
severity: low
problem: >
  Websites reveal a layout grammar based on layers: source, preview, runtime,
  publish target, and repository evidence. That grammar is not yet formalized
  across MCEL app requirements.
desired_behavior: >
  MCEL requirements language should support layered layout ownership so apps can
  distinguish author-owned source, generated artifacts, runtime evidence,
  remote target evidence, and repository evidence.
```

## Relationship to existing docs

`pretty_docs/website-builder-remote-coolify-publishing.md` remains the operator runbook for remote Coolify publishing. This requirements document is the product/specification contract that tells MCEL what Website Builder and saved websites are supposed to mean.

`pretty_docs/revision-control/requirements.md` and `pretty_docs/revision-control/api-replacement-matrix.md` govern Revision Control. The legacy Git Tools document and identifier names are historical references, not target authority.


## Runtime diagnosis contract

The following existing selectors are incumbent diagnostic bindings, not canonical HTML/CSS requirements. WB09 must rebind them to the canonical semantic surfaces without weakening usability or overlay checks.

```historical-mcel-runtime-check
id: website-builder.runtime-check.default-primary-preview
app: website-builder
status: specified
mode: default
contract: website-builder.contract.default.app-health
check: primary-surface
severity: critical
primary_surface_id: website-builder.surface.preview
host_selector: "[data-mcel-surface-id='website-builder.surface.preview']"
editor_selector: "[data-mcel-surface-id='website-builder.surface.preview']"
min_width: 420
min_height: 320
observes:
  - "[data-mcel-surface-id='website-builder.surface.preview']"
expects:
  - Website Builder preview/design surface is visible and usable.
  - The selected site surface is not collapsed by inspector or publishing panels.
failure_message: Website Builder default mode must expose a usable preview/design surface.
next_probe: layout.ownerProbe
source_binding: website-builder.binding.builder-runtime
test_binding: website-builder.test.documentation-contract
```

```historical-mcel-runtime-check
id: website-builder.runtime-check.default-required-regions
app: website-builder
status: specified
mode: default
contract: website-builder.contract.default.app-health
check: required-regions-visible
severity: critical
observes:
  - "#website-builder-app"
  - ".website-builder-main"
  - ".website-builder-summary"
  - "[data-mcel-surface-id='website-builder.surface.preview']"
  - ".website-builder-inspector"
required_regions:
  - website-builder.region.root | #website-builder-app | Website Builder app root
  - website-builder.region.main | .website-builder-main | Website Builder shell
  - website-builder.region.summary | .website-builder-summary | Website summary
  - website-builder.region.preview | [data-mcel-surface-id='website-builder.surface.preview'] | Preview/design surface
  - website-builder.region.inspector | .website-builder-inspector | Inspector
expects:
  - Root, shell, summary, preview, and inspector remain visible.
failure_message: Website Builder default mode must preserve summary, preview, and inspector.
next_probe: layout.baseline
source_binding: website-builder.binding.builder-runtime
test_binding: website-builder.test.documentation-contract
```

```historical-mcel-runtime-check
id: website-builder.runtime-check.default-overlay-policy
app: website-builder
status: specified
mode: default
contract: website-builder.contract.default.app-health
check: overlay-policy
severity: warning
observes:
  - "#mc-widget-editor-root"
  - "[data-mcel-proof-surface]"
  - ".floating-tab"
  - ".side-tab"
expects:
  - MCEL/widget/proof overlays are not visible while using the default builder surface.
forbids:
  - shared.overlay.widget-editor | #mc-widget-editor-root | Widget editor overlay
  - shared.overlay.proof-surface | [data-mcel-proof-surface] | MCEL proof surface
  - shared.overlay.floating-tab | .floating-tab, .side-tab | Floating diagnostic tab
failure_message: Website Builder default mode should not be covered by diagnostic overlays.
next_probe: overlay.detector
source_binding: website-builder.binding.builder-runtime
test_binding: website-builder.test.documentation-contract
```
