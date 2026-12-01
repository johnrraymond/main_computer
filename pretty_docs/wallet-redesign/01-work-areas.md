# 01 — Work areas and visual specification

## W-UI-01 Shared shell and design system

Use the established MCEL shell, left application rail, gold-on-dark-green typography, shared glass surfaces, subtle CRT/grunge, selected navigation treatment and existing semantic presentation elements. Do not reproduce the mockup logo/header as a separate shell. Use the work area available after the shell; all work-area panels are subordinate to the shared navigation. Match the relative hierarchy of the approved visual concepts, described in the work-area layouts below: clear heading and brief task description, primary actionable controls, current status and evidence. Do not make all panels equally prominent. Prefer aligned structured rows over unformatted object dumps. Gold is the normal action/selection color; green indicates verified success only; warnings and unavailable states have both text and meaningful contrast. No color-only status. Reuse shared components; if a required semantic primitive is absent, extend the shared renderer with tests rather than smuggling arbitrary HTML/CSS into the application.

At wide desktop sizes use the approximate reference proportions; navigation about 15% of inner viewport, main column 85%, right utility panel around one-third of work area where appropriate. At narrower widths reflow columns into vertical sections, retain all controls and table access (local horizontal scrolling or expandable rows), keep labels readable and avoid page-wide clipping. No fixed pixel dependency on the external visual references. Scroll large tables independently where useful; keep the heading and query context accessible. Keyboard navigation, focus order, enter/space activation and selected-state indication must work. Do not put important errors solely in console output or hidden disclosures. Display full addresses and IDs with copy affordances; abbreviated display never changes actual value. Accessible text must identify status, button and copy target.

## W-UI-02 Portfolio — current inventory and availability

**Layout:** Full-width heading and four summary cards; below, a roughly two-thirds-width expandable wallets-by-network list and one-third-width quick actions and portfolio status column. Full-width recent operation evidence at the bottom, with a History link.

Purpose: answer “What wallets do I have, where are they, what funds are available, and what needs attention?” Default landing view. This is current state, not a raw observation log.

| Region | Required content and interaction |
|---|---|
| Overview | Available Hub Compute Credits by verified Hub/network scope; pending/in-flight operation count within known scope; connected browser/signer wallets versus discovered wallets with denominator defined; native balances grouped by actual network and currency. Mark partial coverage. Never sum incompatible ledgers or native currencies. |
| Wallets by network | Expandable Mainnet/Testnet/Test/Dev groups and separately labelled custom ORG Hub scope. Each row: owner/type, name if known, full/copyable address, network, available, held, cumulative bridged, native currency balance, observation state, read authorization, signer state. Compact columns may move secondary facts into row expansion. Count distinct wallets by defined scope, avoid duplicate observations being counted as funds. |
| Row actions | Select wallet → Wallet Details with that exact scope. Transfer → Transfer with source prefilled only if wallet is bound; still require fresh preflight. Details/copy actions do not sign or debit. Unbound/status-only records provide diagnostics, not a spend target. |
| Quick actions | Connect browser wallet (explicit provider request); Refresh Portfolio (read-only, current status); Observe Address (enter public address, validate and add watch); provide access to Organization SLH for adding a remote target. |
| Portfolio status | Last completed refresh, partial coverage, per-source connectivity, read authorization and pending issues. An authenticated browser session is not a proof of Hub authorization. |
| Recent operation evidence | Small bounded preview of genuine activity/receipts, time/type/network/details/status, link to full History. Not a second full Observed Records list. |

On initial load show discovery and observation progress separately. A missing provider still permits cached/watch/local ORG discovery. Empty inventory provides Connect Wallet and Observe Address; no hidden prerequisite. Failed Hub reads leave addresses and any independently verified native balance visible. Recovered readings update in place without resetting selection or collapsing user-open groups. A connected signer is not necessarily spend-authorized. “Not observed” is not zero.

## W-UI-03 Wallet Details — inspection of one wallet

**Layout:** Full-width heading and wallet picker; below, a larger wallet summary panel with three balance tiles, full address and two authority/connectivity cards, alongside a smaller key/value details panel. Full-width recent authorizations and wallet evidence tables stacked below.

Purpose: answer “What is true about this particular wallet and what authority do I have?” Provide an independent wallet picker at the top, populated from shared inventory; preselect the Portfolio selection when valid, otherwise prompt to select. Selector shows owner, address, network and scope, not just a duplicate label. Refresh and authorize read are visible here. Unbound entries cannot be selected for inspection.

| Region | Required content and interaction |
|---|---|
| Wallet summary | Native balance and actual currency; available Hub credits; held credits; spent and earned totals; cumulative bridge completed amount explicitly not an additional balance. Show availability/freshness independently. |
| Full address | Exact normalized wallet address, copy action, owner and network. |
| Connectivity/authority | Hub read result, native RPC/checkpoint state, browser account presence, managed ORG signer eligibility, read proof expiration when known. Provide `Authorize Hub inspection (read only)` for user wallets when required; do not promise managed spending from this action. |
| Details | Network registry name, Hub URL, cluster ID, chain ID, owner/binding context, signer/authority, timestamps and status. Only expose fields the source actually verifies. |
| Bridge and escrow evidence | Deposit ID, status, units, creation time, funding/completion transaction references when available; configured escrow deposited/completed/rectified/withdrawn/remaining units, explicitly collateral rather than extra credits. No autonomous withdrawal action. |
| Recent authorizations | Actual scoped read/connection/managed authorization events, expiry and outcome if recorded. Not a fictional policy approval or invented grantor. Link to History filtered by wallet and authorization. |
| Wallet evidence | Bounded preview of actual Hub ledger transactions, bridge evidence and app operations; link to History scoped to this wallet. Preserve existing older Hub transaction access through History paging. |

Upon selection, load scoped detail; clear or explicitly label old data during transition. Ignore late responses from earlier selections. Refresh updates detail and inventory coherently. For read-proof rejection, expired proof or no matching browser account, state the specific remediation and retain legitimate independent chain data. With no selection show picker and explanation, not “query above.” Selecting a wallet must never invoke a spending action.

## W-UI-04 Transfer — explicit review, authorization and submission

**Layout:** Full-width heading; two-column workspace with six numbered workflow steps on the left and review summary, policy/status and review/authorize/submit controls stacked on the right. Full-width transfer evidence table below. The workflow precedes the review controls in keyboard order.

Purpose: send Hub credits within one verified Hub ledger, or native currency on the verified selected network, with clear distinction between the two. This view must be independently usable. Source picker is local to this work area but uses shared wallet inventory; selection from Portfolio or Details can seed it. It must be visible even when no balance is available. The user may inspect a watch-only source, but submission is unavailable without applicable signer authority.

| Workflow region | Required behavior |
|---|---|
| 1 Source wallet | Show owner, address, network, Hub/cluster as applicable and spendable availability. Change invalidates review and authorization for the previous draft. |
| 2 Destination | Explicit address input or existing compatible recipient from inventory. Address/recipient modes are mutually exclusive; show final exact resolved address. Validate nonzero valid address, reject self-transfer. No QR scanner or address-book backend is assumed; implement only if supported and separately accepted. |
| 3 Network/asset | Network derives from selected scoped source; change network by selecting correct scoped source, not by silently moving funds. Asset choices Compute Credits or native actual registry symbol. Reject cross-network/cluster ledger transfers; Test and Testnet remain distinct. |
| 4 Amount | Exact decimal input, positive, at most 18 decimals under existing contract, uint256 bound. Display relevant available balance. Max for credits uses available only; native Max reserves verified applicable fee, otherwise disabled with explanation. Never use JS float for amounts. |
| 5 Fee estimate | Native fee only from a validated estimation path and verified network (new capability); show amount and limitations, or “Not available; provider will review network fee.” Do not invent fee, percentage, gas or policy. For Hub credit transfer report protocol fee only if established, otherwise no fee information. |
| 6 Authorization | Distinguish read proof, browser signer availability and managed ORG signing eligibility. Show operation-specific readiness. Do not equate wallet connected or read-authorized with spend-authorized. |
| Review Transfer | Non-mutating preflight with source, destination, network, cluster/chain, asset, exact amount, applicable fee and estimated debit; fresh scope/balance/checkpoint and blockers. Require explicit confirmation of the exact reviewed draft. |
| Policy & status | Actual requirements, applicable authority, available balance, warnings and actionable blockers. No unsupported policy engine, limits or authorization claims. |
| Authorize / Submit | Authorize is an explicit user interaction for required signing or managed authorization, not a generic unlock. Only submit the exact confirmed and appropriately authorized draft. Existing flow combines confirmation, signing and send; if separated into mockup controls, preserve equivalent security and expiry, and invalidate on edits. Do not sign on navigation or review. |
| Transfer evidence | Show immediate receipt with transfer ID/chain hash, result, amount and source/recipient. Bounded genuine recent transfer preview and scoped History link. Pending recovery control always available for unresolved transfer, not a second send. |

States: editing → invalid or ready → reviewing → reviewed → explicitly confirmed/signing → submitting → pending/confirmed/failed/cancelled/unverified/expired-not-committed. User edits, provider account/chain changes, changed scope/binding, expired review or insufficient fresh balance invalidate review. Pending/unverified locks new submission while preserving recovery context. Show the correct persisted transfer on reload. Never retry a native submission automatically after unknown outcome; inspect original hash, or require a safe reconciliation when no hash exists. Do not label a completed UI request as a confirmed financial transaction.

## W-UI-05 Organization SLH — discover, connect and diagnose

**Layout:** Full-width heading and five overview tiles; primary two-thirds column with connectivity and Hub read/authorization health side by side, then discovery, endpoint details and linked identities, then expandable managed wallets. Right utility column with quick actions and diagnostics. Full-width operation evidence below.

Purpose: explain and manage the relationship between Main Computer, the organization's SLH service, the verified Hub and bound wallet. Organization identity is not necessarily the Hub identity; display only verified roles and scopes. Support multiple known remote target contexts and the local singleton binding. A status-only record remains visible even without a wallet address.

| Region | Required content and interaction |
|---|---|
| Organization overview | Selected target, local/remote, actual network/environment, endpoint reachability, admin/authorization state, bound-wallet count with scope; distinguish unavailable, unbound and unknown. |
| Connectivity | Main Computer → SLH endpoint → verified Hub/binding; show each independently tested stage and error, not inferred healthy from another stage. Local read-only discovery does not require starting ORG-SLH or selecting identity. |
| Endpoint details | Target host/port or local label, verified Hub URL, cluster and chain, TLS pairing/trust state. Last successful observation/handshake or measured latency only where instrumented. |
| Hub read / authorization | Separate Hub scope/read health, identity availability, ORG admin connection, managed signer eligibility and binding revision. Read-only access never implies managed spend. |
| Discovered/managed wallets | Expandable list of actual local and remote binding(s) with owner, address, scope, balance/read/authority state. Do not infer multiple organization accounts from the illustration. Retain known address on read outage, mark stale/unavailable. |
| Linked identities | Actual identity picker using SLH identities, target form local/network, address/port and independently verified TLS fingerprint when pairing required. No credentials or private keys in display. |
| Quick actions and diagnostics | Refresh organization observations; reconnect a known target through existing authenticated flow; request required identity/admin or managed authorization; inspect organization evidence (read-only). Explicit user pairing and independent fingerprint validation; no arbitrary URL proxy or automatic trust. |
| Operation evidence | Genuine recent endpoint/discovery/binding/read/authorization events, with source and result; History link scoped to target/organization. |

For the observed `/api/applications/wallet/org` 404, show “Organization endpoint unavailable” with safe error code, failing stage and retry/remediation. Distinguish Main Computer route absent, gateway forwarding problem and downstream SLH endpoint missing; never label all as a bad user credential. A failed organization must not block independent user wallet observations. If identities unavailable, show Refresh identities and reason, not an empty dead selector. If pairing required, show fingerprint for independent verification and explicit confirmation. Managed signer configuration remains an operator/service responsibility; UI explains lack of eligibility without requesting private key upload.

## W-UI-06 History — observed records and audit evidence

**Layout:** Full-width heading and query/filter toolbar, followed by a full-width selectable records table. Below, selected-record details and expandable operation evidence occupy the larger left column; summary count tiles and active/removable filters occupy the right column.

Purpose: query and inspect observation records, wallet ledger history, bridge deposits, submitted transfer receipts, authorization and connection events across available scopes. Keep History last in navigation; full Observed Records exists here exclusively. Portfolio/Details/Transfer/ORG may show bounded task-specific evidence previews and links, not the full explorer.

| Region | Required content and interaction |
|---|---|
| Query toolbar | Visible search (address, tx/receipt/record ID, operation/keyword), network/Hub filter, wallet/target filter, UTC date range, record type, Refresh/query and Export. Defaults all scopes, recent range (7 days as illustrated), all types; visibly show defaults and allow all time. Filtering applies to authorized data only. |
| Records table | UTC time, record type, wallet/target, network/Hub, concise details, actual state. Observation snapshots distinguish from transactions; ledger rows, bridge deposits, operation receipts and endpoint events retain provenance. Stable ordering newest first with deterministic tie-break. Select row opens record evidence, does not change spend source. Expand details/copy IDs. |
| Selected record | Stable record ID, timestamps, scope, status, exact amounts and identifiers where known, reason codes, source and verification level; expandable safe structured operation evidence. No private keys, MSKs, session tickets, signatures, secret headers or raw authorization payloads. |
| Summary | Count of result records, transfers, observations, other operations; explicitly current loaded page vs complete result scope when total unknown. Do not miscount duplicate observations or pending and settled versions. |
| Active filters | Display actual applied filters with remove/reset, clear all; separate no filters from default recent range. |
| Pagination | Preserve Hub cursor semantics per wallet; load more/older with explicit coverage and no duplicate records. Do not present fetched subset as complete history. Changing scope/date/query invalidates incompatible cursors. |
| Export | Export the authorized filtered result with scope, provenance, timestamps, completeness and safe evidence; no sensitive fields. Clearly distinguish loaded results vs full export. Format choice may be CSV/JSON, implement safely (CSV formula injection protection). |

Empty state distinctions: loading; no observation yet (visible Refresh); no authorized data (remediation); no matches (clear filters); no verified transactions; partial/unavailable source; historical coverage not configured. An inventory snapshot is not necessarily a durable historical record; retain provenance and distinguish current observed records from persisted events. Do not fabricate timestamps or derive transactions from balance changes. History should remain useful while some sources are down. Full native history requires an indexer; until present label coverage “submitted receipts only.”

## W-UI-07 Navigation and deep links

| Origin | Target | State passed |
|---|---|---|
| Portfolio wallet | Wallet Details | exact scoped wallet ID |
| Portfolio/Details transfer | Transfer | source ID, no preapproved transfer |
| Details authorization/evidence | History | wallet + optional record type |
| Transfer evidence | History | wallet + transfer type/receipt ID |
| ORG evidence | History | target and verified scope |
| History selected record | Details (explicit action only) | wallet ID if available |

All five work areas retain their local UI state during navigation where safe; a pending send remains recoverable independent of view. Changing view does not submit forms, request browser permission, sign, pair, or discard pending receipts. Selection highlighting must reflect current work area. Links to History must set real filters, not simply switch navigation. Back/forward or equivalent semantic navigation must not replay consequential actions.
