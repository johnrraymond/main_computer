# WS10B — Web Studio migration closeout

**Disposition: operational migration closed within the agreed scope on 2026-12-10.** The operator authorized retirement after WS09F passed and subsequently reported WS10A passing. Web Studio is the sole canonical website authoring application. Do not re-enable the retired native application or add a fallback. This closeout is documentation and limited unreachable-route cleanup, not a new functional development tranche.

## Operator evidence

| Witness | Observed result |
| --- | --- |
| WS09D9B1 | 14 passed; two composed Docker publications |
| WS09D9C | 13 passed; five Docker topology revisions |
| WS09D9D2 | 11 passed; runtime and placement configuration controls |
| WS09D9E/E1 | 3 passed; five actual Coolify revisions, same resource `ficc3agazqf2jdbe0uvdweqo`; see [receipts and scope](ws09d9-closure.md) |
| WS09E1 | 47 passed, two explained skips (opt-in navigation and unavailable Windows symlink creation) |
| WS09F4 | 14 passed, 233.53 s; `PASS_HOSTED_WEB_STUDIO ws09f-439621e062ce469f` |
| WS10A | 39 passed, 229.64 s, no failures or skips; `PASS_HOSTED_WEB_STUDIO ws09f-278812655f484ac8` |

Final report: `runtime/reports/web-studio/WS09F/278812655f484ac8/report.json`; JUnit: `runtime/reports/web-studio/WS10A-native-retirement.xml`. These are operator-reported results, not newly executed live tests or independently retrieved reports. The source audit uses the December 9 repository export with subsequent conversation patches overlaid, not a fresh full live checkout.

The post-cutover run passed authenticated mount and inventory, disposable create/edit/save, dirty departure veto, chrome/theme reversibility, runtime inspection and read-only publishing plan, departure/disposal, history/refresh, exact Revision Control handoff, reviewed scoped historical restore with unchanged HEAD/index/file, return with unchanged incumbent source, disposable archive, launcher removal, exact legacy bookmark migration and legacy API retirement. No live production-site restoration or remote deployment was repeated in WS10A. Prior live Coolify execution is the separate WS09D9E/E1 witness. The gateway correction only admits the approved canonical redirect; its process had to be restarted independently of the CLI. Keep that lifecycle distinction in future operations.

## Source-retirement audit

| Source | Final disposition and rationale |
| --- | --- |
| `main_computer/viewport_state.py` | Remove obsolete `_website_builder_route_site_id`, `_is_website_builder_application_route` and their two constants. No remaining production caller found in reconstructed source; use existing `web_studio_retirement.replacement` for legacy bookmark migration. Retain shared `_application_route_parts`, routing authority and wildcard exports (including `re`). |
| `main_computer/web_studio_retirement.py`, gateway redirect and route dispatch | Retain: deliberate compatibility and 410 boundary, not an alternate application or writer. |
| Native HTML and DOM bindings (`apps/website-builder.html`, `scripts/dom-bindings/websites.js`) | Unmounted. Retain as explicit historical test inputs: `test_website_builder_app.py`, `test_website_builder_blog_install_wizard.py`, `test_mcel_website_builder_acceptance.py` and others. |
| Native JS/CSS (`scripts/website-builder.js`, `styles/website-builder.css`) | Unmounted. Retain: RAG allowlist and materialization fixtures in `website_builder_rag_pipeline.py`, concern analysis in `mcel-concern-core.js`, direct source tests and diagnostics. |
| `scripts/website-builder-semantic-adapter.js` | Unmounted. Retain: `flog_mcel_runtime_smoke.py`, semantic runtime integration and adapter tests. |
| Dormant `viewport_routes_applications.py` legacy handlers | Externally retired by WS10. Retain: direct-handler diagnostic/coexistence tests and shared imports; deleting the mixin wholesale is unsafe. |
| Historical requirements, self-diagnosis, specimen, surface registries and icon fixtures | Retain as historical diagnostic inputs. Not canonical application enrollment. |
| `website_builder_generated_editor_pipeline.py`, website services, GrapesJS | Retain operationally: successor AI and website backend services, independent MCEL Lab GrapesJS consumer. |

The physical cleanup is intentionally limited to the proven obsolete duplicate routing helpers; no whole native asset file is deleted because remaining consumers were found. Moving/deleting retained files requires an explicit diagnostic retirement decision and fresh dependency audit, not another Web Studio feature tranche. Old native mount-specific tests are historical, not valid post-cutover operational expectations. No test is disabled or deleted here. The focused cutover test adds a source-level check of the duplicate parser removal; the navigation test no longer extracts retired helpers. The patch does not alter shared route behavior, authorization, storage, publishing, Email, SLH or other app code.

## Residual requirement disposition

This is a scope-limited operational closeout, not a claim that all original 40 gates are universally certified. The [requirements](requirements.md) and [December 9 residual ledger](ws09-residual-requirements.md) preserve the original obligations. Later WS09E/WS09F/WS10A evidence closes the pending hosted mount/navigation, dirty departure, reversible theme, scoped history review, fixture lifecycle, direct legacy mutation dispatch and exact bookmark cutover witnesses (WB-A03/A05/A10/A26/A27/A30/A31/A32/A33/A35 and WS-A39 within the tested scenarios). WS-A40 has a dependency audit and successful operational retirement witness, not physical deletion of every historical file. Other earlier scoped witnesses remain bounded.

Retain the following explicit limits; they are not newly authorized development:

- Destructive storage reset (WB-A20/WS-R08) remains refused, not passed. Physical remote volume inspection and arbitrary adoption/recovery are not certified; live managed CMS continuity and isolated Docker inventory are distinct witnesses.
- Local/dev static and CMS witnesses do not establish local/dev composed runtime publishing. Remote composition is certified only in the admitted lane. WS09D9E/E1 used browser controls and actual handlers; final hosted acceptance used real authenticated HTTP with nonexecuting publication plans.
- Revision Control uses existing selected-file preservation and review-before-restore. Live `hub-site` review was discarded without execution. Whole-site atomic basket completeness, editable inverse-patch reversal parity and live repository publication were not certified by this migration. Repository-level push remains explicit; no scoped Git push claim.
- AI authoring remains proposal/review/stage/save within its admitted contract; provider/model qualification, broader artifact and cancellation parity remain bounded as documented in WS08. Do not imply a passed live Gemma gate.
- Independent external writers, arbitrary content, full hosted preview egress and exhaustive lifecycle stress are not covered by the focused witnesses. Only participating writer coordination and observed hosted scenarios are established. Existing-site inventory and `hub-site` preservation do not constitute live mutation testing of every incumbent site.

No implicit waiver of these requirements is asserted. The operator authorized the operational cutover and final closeout, not additional product features. Reopen only for a concrete requirement decision or demonstrated defect. No repeated Coolify deployment or new hosted functional tranche is required for this closeout. Focused static/source regression is sufficient for the narrow cleanup; its actual result is recorded in the delivery response.
