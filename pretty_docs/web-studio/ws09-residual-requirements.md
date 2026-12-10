# WS09 — Residual requirements and cutover disposition

**Final status update (2026-12-10):** WS10A passed the actual authenticated post-cutover acceptance (39 passed, 0 failed, 0 skipped). The native app is operationally retired. [Final closure](ws10-closure.md) supersedes earlier pending-cutover statements below; historical requirements and evidence boundaries remain recorded.

**2026-12-09: runtime composition / live remote publication closed; full native replacement not yet certified.** This is a delta audit against the binding [WS00 requirements](requirements.md), [acceptance gates](acceptance.md), [WB01](../website-builder-wb01-mcel-migration.md), and [WS09 convergence ledger](ws09-operational-convergence.md). The [WS09D9 closure](ws09d9-closure.md) records the latest operator evidence. Source basis is the December 9 export plus the applied WS09D9 patches; there is no fresh full-checkout inventory or new operational test in this patch. Older audit entries are historical rather than current blanket statements. A scoped witness does not waive an unmet portion of a requirement.

## All 15 successor requirements

| Requirement | Disposition | Remaining obligation / decision |
| --- | --- | --- |
| WS-R01 Project management | Witness | Existing WS02 disposable create/archive, protected hub-site, inventory/identity; repeat through final shell, no new feature indicated. |
| WS-R02 Artifact integrity | Partial | WS09B shared lock, revision admission, journal and WS09C5F authoring; generated runtime inspect-only; full intended manifest/runtime artifact edit scope and independent writers need explicit reconciliation. |
| WS-R03 Draft/conflict | Witness, final shell pending | WS09B bidirectional stale-write refusal in scoped tests; WS09C5F two-context conflict and draft preservation; hosted departure, refresh, late results. |
| WS-R04 Visual/source authoring | Witness in agreed scope | WS09C1–C5F actual engine, raster asset, responsive/source synchronization; no claim of arbitrary-content parity or unrestricted assets. Reopen only if WB01-required behavior remains missing. |
| WS-R05 Preview | Witness in agreed scope | WS04/WS09C3–C5F separate draft/saved/local/dev/prod and diagnostics; actual preview isolation tested, comprehensive network/hosted boundary still limited. |
| WS-R06 Runtime configuration | Witness in admitted composition scope | WS05 and WS09D9A–E1 actual remote execution; inspect which inherited forms/webhook/auth/database capabilities are required versus merely declared; no automatic general runtime expansion. |
| WS-R07 Blog/layers | Scoped witness | WS05 actual preparation/bootstrap and WS09D1A local/dev CMS; live E1 persistent post and private draft; individual inherited layer/generated-widget/schema/permission coverage must be reconciled against existing evidence. |
| WS-R08 Directus/SQLite | Partial; policy decision | Logical data preserved live, local/dev restart and isolated C physical storage witnesses; scoped adoption and explicit new-volume/destructive recovery choices not universally certified. Destructive reset remains refused; decide whether to preserve requirement or formally withdraw unsafe operation. |
| WS-R09 Publishing | Witness in admitted lanes | Historical local/dev static/CMS execution and E1 live composed remote. Local/dev composed execution is not available; decide if needed for migration, do not claim cross-lane parity. |
| WS-R10 Revision Control | Partial | [WS09E audit](ws09e-revision-parity-audit.md) adds 16 passing focused tests. Existing selected commit and restore/reversal primitives; settle whole-site vs basket, compensating commit vs inverse-patch staging, explicit repository-level push and protected checkout admission. No new Git writer; hosted witness and WS10 retirement remain. |
| WS-R11 AI authoring | Partial; product/model distinction | WS08 reviewed, stale-safe shared Chat Console and explicit batch; actual Gemma gate failed, conditional schema gap open, bounded artifacts and coordination. Determine binding parity versus optional general AI expansion. Model qualification remains distinct. |
| WS-R12 Canonical application | Witness, hosted gate pending | Independent paired package/ports and no native fallback; full authenticated shell must be exercised. |
| WS-R13 Navigation | Partial | Loopback navigation witness; actual hosted deep links/back/forward/refresh and legacy link migration at cutover. |
| WS-R14 Presentation/lifecycle | Partial | WS09A and C5F real engine/presentation witnesses; finish existing WS09F hosted shell and reversible chrome, disposal, dirty/pending departure tests. |
| WS-R15 Coexistence/retirement | Partial; cutover blocked | WS09B participating writers and recovery improve earlier audit; confirm operator evidence, independent writer policy and dependency inventory. Explicit WS10 retirement only after gates and operator authorization. |

## Delta to inherited 40-gate ledger

W = scoped witness exists (not final blanket pass); P = partial or final witness missing; O = open requirement; T = explicitly cutover-dependent. This updates the older WS09A ledger without rewriting historical results. The final shell regression is a shared gate, not a separate feature development effort for each row.

| Gate | State | Current evidence / residual |
| --- | --- | --- |
| WB-A01 | W | Paired compiler/source contract; D9D2 regression. |
| WB-A02 | W | Real bounded ports, E1 publication intents; final correspondence regression. |
| WB-A03 | P | Independent host and browser bridge; actual authenticated hosted shell outstanding. |
| WB-A04 | W | WS02 inventory. |
| WB-A05 | P | WS07B loopback deep link; hosted shell pending. |
| WB-A06 | W | WS02 disposable create/archive. |
| WB-A07 | W | Protected hub-site refusal. |
| WB-A08 | P | Scoped site guard, WS09B shared mutation and C5F; independent writer policy. |
| WB-A09 | W | Selection guards and stale-result rejection; repeat hosted. |
| WB-A10 | W | C5F conflict/draft preservation; final hosted departure guard. |
| WB-A11 | W | Actual pinned GrapesJS. |
| WB-A12 | W | C5F admitted source/visual/assets workflow, explicit unsupported content boundaries. |
| WB-A13 | P | WS09B journal, C5F intended save; Windows crash/independent writer limits. |
| WB-A14 | W | Draft preview read-only; actual loopback/nested preview. |
| WB-A15 | P | Tested CSP/sandbox; hosted authority boundary and bounded egress limitations. |
| WB-A16 | W | D9D2 persisted selection; E1 executable remote runtime transitions. |
| WB-A17 | W | Actual Blog/Directus setup, D1A and E1 CMS witnesses. |
| WB-A18 | W | Explicit failure/no fixture success; final failed-operation regression. |
| WB-A19 | W | D1A restart, D9C external CMS preservation, E1 managed logical content; not arbitrary adoption/physical remote volume proof. |
| WB-A20 | O | Destructive reset refused; explicit product decision and recovery acceptance required if retained. |
| WB-A21 | W | Pure plan; WS09B admission controls. |
| WB-A22 | W | Historical actual local static/CMS; not composed local execution. |
| WB-A23 | W | Historical actual dev static/CMS; not composed dev execution. |
| WB-A24 | W | D9E/E1 actual admitted remote UI-to-Coolify five revisions. |
| WB-A25 | W | Durable uncertain receipt and no replay; E1 reconciles before next transition. |
| WB-A26 | W | Historical scoped Revision Control handoff; R10 remaining semantics separate. |
| WB-A27 | T | WS09B withdrew native direct mutation at admitted boundary; final obsolete endpoint/consumer retirement audit. |
| WB-A28 | W | Scoped AI proposals against admitted site. |
| WB-A29 | W | Review/Stage/Save and stale refusal; no live model qualification. |
| WB-A30 | P | Loopback navigation; hosted history/refresh and legacy cutover. |
| WB-A31 | P | Isolated form and D9D2 actual controls; final hosted conformity. |
| WB-A32 | P | C5F chrome/theme transitions with editor/preview; hosted witness pending. |
| WB-A33 | P | Isolated lifecycle and C5F teardown; hosted stress/pending operations. |
| WB-A34 | P | Existing-site replicas and C5F agreed authoring scope; compatibility of both incumbent sites under agreed retirement criteria, no live production-site mutation. |
| WB-A35 | W | Independent canonical application, no native fallback; final cutover regression. |
| WS-A36 | W | Distinct application IDs and routes. |
| WS-A37 | P | WS09B reports scoped bidirectional stale-write tests, but current operator/hosted evidence needs confirmation. |
| WS-A38 | P | WS09B participating mutation authority; tokenless trusted internal helpers and external writers not governed; audit remaining admitted paths. |
| WS-A39 | T | Legacy bookmark migration and history at WS10. |
| WS-A40 | T | Fresh dependency/consumer audit and actual retirement regression. |

## Minimum justified continuation

1. **Evidence and decisions before patches.** Inspect the current checkout and existing Revision Control/hosted acceptance reports for the residual WS09E and WS09F gates; reuse existing witnesses. Reconcile WS09B operator acceptance and actual protected/current writer inventory. Do not repeat the completed runtime work. Do not infer missing functionality from stale docs alone.
2. **Original WS09E (revision/AI)**: test the existing scoped Revision Control pathway from Web Studio, including accept-head/reversal and scope enforcement; make a targeted correction only if behavior is missing or fails. Separate the user's AI parity requirements from generic Chat Console enhancements and provider qualification. Record explicit disposition of remaining destructive storage and local/dev composed publication requirements; these are product choices, not authority to add infrastructure.
3. **Original WS09F (hosted operation)**: use the actual authenticated shell and existing application conformity/navigation harness, with disposable resources, to verify mount/deep-link, dirty/stale transitions, theme/chrome reversibility, teardown and failure handling. Reuse the E1 verified live deployment evidence instead of automatically recreating Coolify resources. If a full hosted publication is necessary to satisfy a missing path witness, admit one disposable fixture, not another duplicate multi-revision backend campaign.
4. **WS10 only by explicit operator decision** after binding gates are satisfied or explicitly revised: audit dependents, preserve website artifacts and shared services, migrate old links to exact resource identity, retire native routes/assets/obsolete mutations, and run actual regression. No native fallback or silent cutover.

Do not introduce another controller authority, general backend framework, arbitrary runtime orchestrator, alternative transport, or new deployment harness for speculative parity. Nothing in this ledger authorizes editing SLH, Email, Mother, or unrelated applications. Optional engineering enhancements are not prerequisites unless the binding requirements and observed evidence establish that they are necessary.
