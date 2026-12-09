# Web Studio — user and application requirements

All WS-R identifiers are stable successor requirements. The WB01 ledger is the minimum capability conservation baseline, including documented but unverified capabilities. Existing means source evidence, not a live pass. Configuration-only and unavailable options must remain explicitly distinguished. No silent loss or invention of capability.

| ID | User outcome / binding requirement | Inherited audit gates |
| --- | --- | --- |
| WS-R01 | Discover, open, create, refresh and archive saved websites; refuse archival of protected `hub-site`; show exact project identity. | WB-A04–A08 |
| WS-R02 | Read and save intended manifest, builder state, HTML, CSS, JS and runtime files without modifying another site; preserve generated vs author-owned artifacts. | WB-A08–A10, A13, A34 |
| WS-R03 | Keep dirty/save status visible; retain drafts or require an explicit save/discard decision; reject stale reads, writes, proposals and asynchronous completions. | WB-A09–A10, A29 |
| WS-R04 | Visual authoring through GrapesJS: blocks, components, styles, assets, responsive devices and bidirectional synchronization with HTML/CSS/JS/builder JSON source. | WB-A11–A13 |
| WS-R05 | Preview draft, local, dev and production separately; refresh, open separately and inspect errors; draft preview never saves or deploys and cannot access application authority. | WB-A14–A15 |
| WS-R06 | Inspect/configure frontend-only and supported backend runtime choices, routes, forms, webhooks, auth/database capabilities and generated runtime source; distinguish configuration from execution evidence. | WB-A16 |
| WS-R07 | Configure blog/runtime layers in dependency order; persist intent, install individual layers and inspect real receipts, generated blog assets, schema and permissions. | WB-A17–A18 |
| WS-R08 | Adopt or configure Directus/SQLite, preserve existing storage, offer explicit new-volume or destructive overwrite choices; confirm destructive actions. | WB-A19–A20 |
| WS-R09 | Configure deployment targets/controllers; inspect read-only command and deployment plans; explicitly execute exact admitted saved revision in local, dev or remote lane; verify actual receipts and URLs. | WB-A21–A25 |
| WS-R10 | Inspect revision history/review/status and delegate selected-file restore, accept-head, reversal, commit and push to Revision Control, preserving repository and site-path scope; no hidden commit/push. | WB-A26–A27 |
| WS-R11 | Use Chat Console and existing website-scoped retrieval/generated-edit pipelines; review replacement summary, validate paths and base revision before writing; atomic writes and explicit stale conflicts. | WB-A28–A29 |
| WS-R12 | Use canonical MCEL paired HTML/JS, compiler, actual capability ports and host; no native application dependency, wrapper or fallback. | WB-A01–A03, A35 |
| WS-R13 | Support canonical resource navigation, back/forward, refresh and missing/archived resources; restore by reads, never mutation replay. | WB-A05, A30 |
| WS-R14 | Use MCEL Form, Layout, Style, Chrome and lifecycle laws; preserve primary design/preview surface, meaningful source/runtime/revision evidence, reversible chrome/theme and complete disposal. | WB-A31–A33 |
| WS-R15 | Keep incumbent active during successor development; protect existing websites and shared storage; enforce backend-level concurrency across both clients; retire old app only after parity and explicit cutover. | WB-A08–A10, A27, A34–A35 |

## Product policy

- Existing source and published website artifacts are not migrated merely to accommodate the new editor. Website application runtime, page runtime and server runtime are separate concepts.
- Save, preview, deployment planning, confirmed deployment and revision mutations are distinct operations. Read-only planning cannot mutate source, target, CMS, Git or deployment state.
- No production fixture fallback or simulated success. Missing bindings, unavailable runtimes, failed operations and unverifiable outcomes are explicit.
- Existing AI review-before-write requirements govern Web Studio; no automatic policy change. Website AI cannot edit application implementation source. Such work belongs to Code Editor.
- Current local/dev/remote and SCP implementation paths are conserved where proven; the missing alternative local-server publisher is not represented as working. Remote acceptance requires an admitted test target, not an existing production site.

See [WB01](../website-builder-wb01-mcel-migration.md) for the detailed eight-domain capability conservation ledger and all ten findings. The target must satisfy those obligations as well as these successor requirements.
