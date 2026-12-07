# Web Studio — application authority and coexistence

## Ownership

| Authority | Owner |
| --- | --- |
| Application composition, navigation/history, semantic form/layout, theme/chrome, lifecycle | Canonical MCEL runtime |
| Web Studio identity, application state, intents, capability contracts | New `web-studio` paired package |
| Visual canvas, components and editor serialization | Bounded GrapesJS integration |
| Draft execution and rendering | Isolated preview engine; no access to application credentials or mutation capabilities |
| Project identity, manifests, source writes and durable concurrency | Shared website-domain backend |
| Runtime/CMS/database installation and storage | Existing website runtime and Directus/SQLite services |
| Deployment plan, admitted execution and verified receipts | Existing publishing authority, corrected where necessary |
| Repository scope, historical operations, commit and push | Revision Control |
| Website RAG/generated replacements | Existing scoped AI pipeline, with reviewed application |

The proposed package root is `mcel_apps/web-studio/`; actual filenames, compiler and host registration follow current canonical conventions. No skeleton or app registry entry in WS00. Existing backend endpoints in the WB01 inventory are reusable domain contracts, even where their historical names contain `website-builder`. A backend route name does not authorize native frontend coupling. Do not duplicate the website service, introduce another semantic adapter or construct a second navigation or presentation framework.

## Coexistence and shared resources

Website Builder remains available at its incumbent route while Web Studio develops independently. Web Studio must never mount incumbent HTML, JavaScript, CSS, DOM bindings or semantic adapter as a fallback. Extract only bounded reusable editor/domain functionality after reviewing dependencies; preserve incumbent behavior while doing so. Existing projects, site IDs, published URLs, databases and storage remain shared persistent resources, not copies. No automatic creation of a new project repository.

Both clients can target the same saved website. A frontend dirty flag or selection generation alone does not prevent cross-client overwrite. Use authoritative saved revision/version checks and atomic compare-and-write at the shared backend mutation boundary; reconcile incumbent write paths before concurrent mutation is admitted. A stale write is refused or explicitly reconciled, not silently accepted. Until this is established, use isolated disposable projects or enforce single-writer admission for operational tests. Guard site identity for all asynchronous operations. Never deploy unsaved content by means of preflight.

## Navigation and presentation

Successor base route `/applications/web-studio`; dynamic resource entry must resolve a real site (e.g. `hub-site` or `johnrraymond`) via the shared navigation codec. The exact nested workspace encoding is established by Navigation Law, not independent history manipulation. During coexistence, incumbent `/applications/website-builder` and existing site deep links remain intact. At retirement, explicitly account for old bookmarks using an approved shared navigation migration or redirect that resolves the same resource; never remount the old app or replay writes. Missing/archived sites are explicit failures. No secrets, dirty draft text or transient AI proposals in URLs.

Follow [Navigation Law](../mcel/navigation-law-v1.md), [resource workspaces](../mcel/navigation-e2-resource-workspaces.md), and [Chrome unapply contract](../mcel/chrome-unapply-contract-v1.md). Each outgoing chrome treatment must undo its own changes before another applies. Editors, Chat Console, listeners, timers, requests and iframes are owned by canonical application lifecycle. Website-generated widget CSS/JS remain website artifacts, not application styling.

## Revision and AI boundaries

Use [Revision Control requirements](../revision-control/requirements.md). Resolve registered repository identity plus site-relative paths before delegation. Reconcile historical restore, accept-head and reversal semantics before retirement of direct Git authority. Web Studio never calls the direct website Git mutation handler. The incumbent may retain its old path until retirement; shared mutation protections must apply during coexistence. AI must remain confined to selected website and exact reviewed base revision, never app implementation files.

## Retirement

After accepted parity, remove the old app registration, native route/render branches, HTML, JS, app CSS, DOM bindings, adapter, obsolete diagnostic assumptions, simulated fixtures, direct website Git mutation handler and obsolete Git Tools handoffs. First audit all consumers, extract legitimate generated-site assets and verify no remaining dependency. Preserve old documentation as historical traceability with supersession labels. No blanket deletion of shared backend modules, generated website files, or runtime storage. No runtime fallback following cutover.
