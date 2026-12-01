# 04 — Implementation and capability register

## File ownership and implementation boundaries

| Existing file / area | Responsibility |
|---|---|
| `mcel_apps/wallet/requirements.md` | Existing MCEL normative requirements; extend with traceable redesigned use cases without removing security contracts. |
| `mcel_apps/wallet/application.js` | Five declarative work areas, typed state, local selection/filter intents, declared operational effects, native semantic surface and relations. |
| `mcel_apps/wallet/blueprint.json`, `mcel.app.json`, `contracts/*` | Keep package/contract metadata consistent where changes require it. |
| `main_computer/mcel_wallet_application.py` | Compile/mount canonical P3 app; lifecycle and scheduler orchestration via admitted runtime. |
| `main_computer/web/applications/scripts/mcel-semantic-wallet-ports.js` | Exact admitted requests; observation/identity/selection adapter; structured evidence, transfer review and recovery; no arbitrary UI rendering. |
| shared MCEL semantic runtime/layout/value updaters | Extend only if needed for independently admitted read effects, shared components, structured presentation or responsive layout; regression-test other apps. |
| `main_computer/mcel_wallet_route.py` | Authenticated fixed route operations, input/scope validation, upstream error mapping; add only necessary scoped contracts. |
| `main_computer/wallet_portfolio.py`, Hub credit ledger/indexer and ORG wallet/ACL services | Authoritative wallet-scoped reads, atomic transfer/accounting and status; preserve security and protocol invariants. |
| `main_computer/slh/organization_wallet.py`, `wallet_acl.py` | Binding, protected managed signer and scoped read authorization. |
| `tests/test_mcel_wallet_portfolio.py`, `mcel_apps/wallet/tests/*`, existing wallet/security regression tests | Preserve and extend structural, adapter, browser, and financial acceptance. |
| proposed new `tools/mcel_wallet_full_functional_acceptance.py` | Consolidated repeatable functional certification and reports. |

Do not assume these are the only files that will change. Inspect exact current checkout and any intervening patch before coding. The original source snapshot contains the four-view Wallet; separate History patch exists and user's live screenshot shows five items. Reconcile against latest source rather than overwrite unrelated changes. No source edits or deletion list are included in this documentation-only ZIP.

## Capability and gap register

`Existing` means code inspected in baseline, not live certification. `Extend` means existing primitive is insufficient for full mockup. `New` means no implementation identified in reviewed wallet source. `Conditional` means dependent on deployed services or capabilities not proven.

| ID | Capability | Baseline / work required | Acceptance |
|---|---|---|---|
| G01 | Five work areas | History nav patch exists; restructure current inventory/selection and full history separately; native semantic layout. | A01–07 |
| G02 | Inventory discovery/watch/browser | Existing port and inventory route; expose correctly, progressive states, source dedup. | B01–04 |
| G03 | Background observation | Existing mount and timer; fix view-dependent operational admission and global busy collisions. | B05–08 |
| G04 | Portfolio totals / health | Extend raw rows to scoped, truthful aggregates and status. | B02,B08,B10–11 |
| G05 | Wallet inspection/read proof | Existing details and proof; independent selector, structured fields and authorization states. | B09–11 |
| G06 | Bridge/deposit/escrow | Existing wallet-scoped evidence; render structured, preserve units and limits. | B11,D01,D04 |
| G07 | Transfer input and send | Existing consequential flow; independent source, exact destination mode and review. | C01–04,C06–07,C10 |
| G08 | Non-mutating review and fee/Max | New structured review and validated native fee path; safe disable/fallback where unavailable. | C03,C05 |
| G09 | Managed signer / ORG connection | Existing admin/TLS pin/binding flow; clearer statuses and remediation; no invented policy. | B03–04,C07,E04 |
| G10 | Pending recovery | Existing pending original intent/native hash; extend owner-scoped durable protected persistence, visible recovery and receipt archive. | C08–14,D07 |
| G11 | ORG 404 and Hub read health | Conditional live issue; stage-aware diagnostics, route/deployment verification; no assumption that all faults share cause. | B08,E02–04 |
| G12 | History query and pagination | Existing one-wallet string history and cursor; new structured cross-scope query/filter/result contract. | D01–04,D08 |
| G13 | Durable events/receipt archive | New persistence and safe evidence ingestion; no fictional prior events/backfill. | D01,D05–07 |
| G14 | History export | New safe scoped export and coverage. | D05 |
| G15 | Native full chain history | Conditional on real chain indexer; otherwise submitted receipts only. No automatic chain-wide indexer deployment implied. | D04 |
| G16 | Endpoint health/latency and recent auth evidence | Extend real event instrumentation; only report measured timings and actual authority. | B08,D01,E02–04 |
| G17 | Optional illustrated recipient address book, QR, named treasury/HSM, policy limits | Not established by source. Existing inventory recipient selection fulfills main flow. Do not invent additional systems; implement only when supported/approved, or document visibly unavailable affordance. | A07,C01–03 |
| G18 | Consolidated acceptance | New harness, fixture and actual live results independently recorded. | E01–07 and all fixture cases |

## Implementation order and gate criteria

1. **Establish baseline and diagnose live connectivity.** Compile current Wallet, inspect active History patch, reproduce each navigation state and capture actual request/response stage. Verify authenticated gateway and route registration using correct POST and headers, SLH `/v1/wallets` and `/v1/wallets/portfolio` versions, Hub scope and read paths. Do not mutate live wallet state. Gate: reproducible failures with evidence and exact owner of each defect; if deployed services inaccessible, keep live diagnosis BLOCKED.
2. **Repair operational lifecycle.** Separate visibility and read admission in supported MCEL architecture, coalesce reads, fix selection and late response handling, preserve consequential confirmation. Gate: A01 and B05–08, shared-runtime regression tests. This is a prerequisite for cosmetic redesign.
3. **Establish typed wallet state and truthful observation.** Preserve raw verified amounts/scope, derive rows, statuses and aggregates; local/remote bindings, identity and signer authority independently. Gate: B01–04,B09–11; exact scope checks.
4. **Implement five work areas through native semantic composition.** Deliver shell-consistent work areas using the written layout specifications and separately supplied approved visual references; separate selectors, query tools, responsive structure, links and diagnostic states. Gate: A02–07, D08. No fictitious success badges or dead controls. Unsupported fields explicitly unavailable until underlying capability implemented.
5. **Complete Transfer workflow and recovery.** Implement non-mutating review, amount/fee constraints, exact confirmation invalidation, durable pending and settled evidence without changing atomic accounting. Gate: C01–14 on isolated fixtures, regression of existing security tests. Review/authorize/submit affordances are not authority to bypass existing signing protocol.
6. **Complete structured History and evidence.** Implement provenance-aware ingestion, owner-scoped persistence, retention and migration, filters/paging/details/export, evidence previews. Gate: D01–08, owner isolation and redaction.
7. **Full functional and live certification.** Run all structural/fixture/browser gates and actual live read-only gates, then explicit disposable transfer certification. Compare five views against the written layout specifications and external mockups when available; record any approved design variance. Gate: actual result report, no unresolved mandatory failure, no hidden blocked capability. Optional unconfigured services labelled with real coverage. No claim of completion from static mockups or fixture-only success.

## Design decisions to verify before implementation

- Five views and shared state follow the approved concepts. Portfolio owns live inventory; full observed records/history lives only in History. Other views retain limited contextual evidence previews as illustrated.
- The mockups show aggregate credits and native balance as single numbers. Actual financial totals must be partitioned by verified ledger and native currency/network scope, not treated as fungible across unrelated networks.
- Exact desktop proportions, default seven-day filter, 60-second initial refresh and structured protected evidence persistence are proposed implementation decisions; adjust via native semantic policies if justified, retaining all responsibilities and acceptance conditions.
- Mockup logo and header are not a new shell; use current shell. UI artwork contains invented names/amounts/healthy statuses, contradictory authorization wording and unsupported illustrative controls. These are not backend contracts. Build actual data and real authority first.
- The existing baseline has no verified full native history indexer, durable cross-wallet audit catalog or fee estimate in reviewed port. New capabilities must be deliberately implemented and certified or explicitly disclosed; no silent omission or dummy data. Decide retention and exact export format at implementation review. Current singleton local ORG binding does not become multiple local organization wallets merely because an image shows three.
- Current live 404 and Hub read failures are not resolved by these docs. Live endpoints and latest working checkout are not available in this documentation task. Do not infer deployment success from inspected source or prior reports.

## Traceability and delivery

Each implementation change references W-UI/W-AR requirements, G gap IDs and W-A–W-E acceptance cases. Maintain cumulative implementation patch as repo-relative ZIP; no raw Markdown at archive root. Do not include runtime secrets, fixture balances masquerading as data, generated reports or unrelated churn. Keep old wallet code retired rather than introducing fallback. Preserve prior changes and tests; list deletions separately only when explicitly necessary. Final implementation delivery contains changed files, application instructions, tests actually run, and remaining blockers. The specification package itself is documentation only.
