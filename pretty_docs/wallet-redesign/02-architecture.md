# 02 — State, operations and authority

## W-AR-01 Baseline and invariants

This design extends the canonical application in `mcel_apps/wallet/application.js`, compiled by `main_computer/mcel_wallet_application.py`, served at `/applications/wallet`, with `main_computer/web/applications/scripts/mcel-semantic-wallet-ports.js` implementing admitted capabilities. Existing `mcel_apps/wallet/requirements.md` remains normative. Do not revive `web/applications/apps/wallet.html` or legacy `wallet.js` as a fallback. The port, API handlers, Hub ledger, chain RPC and ORG service are separate authority boundaries. The semantic UI consumes results; it is not an accounting or authorization authority.

* User wallet address discovery is not proof of ownership. Browser provider exposes only accounts the user has authorized it to expose. Cache/watch addresses are public read-only observations. No importing keys into the UI.
* The network registry defines permitted user-wallet Hub/RPC destinations and currency. Chain ID alone is insufficient (Test and Testnet can share one). Hub cluster and exact network are distinct. No cross-network bridge or arbitrary Hub URL routing is introduced.
* Local ORG discovery reads installation-owned saved binding in read-only mode without starting ORG-SLH, choosing an identity or revealing a credential. Local binding is currently singleton. Remote wallets use authenticated marketplace binding and independently TLS-pinned direct targets. No automatic trust of a newly observed fingerprint.
* Available Hub credits are the only transferable Hub balance. Held, spent, earned, cumulative completed bridge deposits and on-chain escrow must not be added to it. Native funds and credits are different assets. Unknown amounts are not zeros. Keep exact integer base units; render decimal strings only at presentation boundaries.
* An MSK or read proof cannot spend. Managed ORG signing needs configured protected matching key in its own service (`MAIN_COMPUTER_ORG_WALLET_TRANSFER_SIGNER_FILE`), matching verified ORG binding, and explicit applicable authorization. No browser secret, key export, implicit Pinky signer authority or generic admin privilege as a spend proof. Native sends use matching browser account and verified chain checkpoint, not server-side ORG keys.
* All consequential operations require explicit exact review and confirmation. Hub transfers must remain atomic/idempotent and recovery must use original signed intent. No success on unverified receipt. No autonomous transfer, signer activation or withdrawal.

## W-AR-02 Existing contracts (observed in baseline)

The semantic port admits exact app, intent, effect, capability, operation, runtime method, risk and argument keys (string values). Preserve this fail-closed contract; if adding typed operations update DSL and admission table together. Existing intent IDs are listed without the `intent:` prefix.

| Intent | Capability / operation / runtime method | Input keys | Current result |
|---|---|---|---|
| refresh-identities | wallet-observer / identities / observeIdentities | none | identity list |
| discover-wallets | wallet-observer / inventory / discoverWallets | none | inventory rows |
| refresh-portfolio | wallet-observer / portfolio / refreshPortfolio | none | observed rows |
| connect-provider | wallet-observer / connect / connectProvider | none | rows; explicit provider access |
| add-wallet | wallet-observer / watch / addWallet | wallet | rows; persist public watch address |
| add-org | wallet-observer / org / addOrg | identity,target,address,port,pin | rows; local/remote admin flow |
| inspect-wallet | wallet-observer / inspect / inspectWallet | selected | detail |
| authorize-read | wallet-observer / authorize / authorizeWalletRead | selected | detail; explicit signed read proof for user |
| next-history | wallet-observer / history / nextHistoryPage | selected | detail from next Hub page |
| send-credits | wallet-transfer / send / sendFunds | selected,destination,recipient,amount,asset | transfer receipt; consequential |
| retry-transfer | wallet-transfer / retry / retryTransfer | none | recovery receipt; consequential |

Observer intents are declared external-read in baseline; connect/add-org/authorize-read still require explicit user interaction for permission, pairing or signing. Do not place them in unattended scheduler. `choose-wallet`, `choose-recipient`, `choose-identity`, `switch-view` are local selection intents. Existing `send-credits` and `retry-transfer` have `confirmationRequired:true` in DSL.

Existing row fields: id, owner, network, wallet, hub, cluster, chain, available, held, spent, earned, bridged, native, status, signer, observedAt. Detail has wallet/network/hub/cluster/chain and same balances/state, plus history/nextPage/bridgeDetails/escrow (currently rendered strings); receipt has status/message/transferId/receiptId/source/recipient/amount. Identity list has deviceId,label. Do not discard these fields when introducing structured equivalents. In particular preserve history paging and escrow/deposit evidence.

### Gateway / downstream map

| Authenticated local API | Contract |
|---|---|
| POST `/api/applications/wallet/portfolio` | `X-MCEL-Wallet-Operation: portfolio`; JSON; `operation:inventory`; `local-observe` with wallet,before; `observe` with network,wallet,proof,before; `send` or `transfer-status` with network,wallet,intent,signature. Registry-derived destinations only. |
| POST `/api/applications/wallet/org` | `X-MCEL-Wallet-Operation: org-wallet`; JSON with exactly target,identity,address,port,pin,operation,arguments. target local uses empty address/port/pin; network uses host, port and optional confirmed SHA256 pin. |
| GET `/api/applications/slh/identities` | same-origin authenticated; response `mcel.slh.identities.v4b`, state AVAILABLE and validated identity list. |

Local handlers require loopback, accepted Host/Origin, same-origin fetch metadata and fixed operation headers; protected HTTPS gateway must forward appropriately without bypassing session or origin checks. Success envelope `{ok:true,result:...}`; error envelope `{error:{code:...}}`. Adapter must preserve HTTP code, endpoint, safe backend code and stage for diagnostics even if a response is not JSON. Do not weaken validation or bypass the gateway to repair 404s.

ORG operation allowlist in `mcel_wallet_route.py`: inspect GET `/v1/wallets`; portfolio POST `/v1/wallets/portfolio` with limit,before; reconcile POST `/v1/accounting/reconcile`; transfer and transfer-status POST `/v1/wallets/transfer` and `/v1/wallets/transfer-status` with intent,signature; managed-transfer and managed-transfer-status POST `/v1/wallets/managed-transfer` and `/v1/wallets/managed-transfer-status` with intent only. Local and remote authenticated admin connection is closed in finally. Pairing-required result returns endpoint and fingerprint without forwarding operation. Do not expose reconcile as casual read refresh: it is not part of the redesign's automatic observation flow.

Hub reads: GET `/api/hub/v1/credits/wallet-scope` then POST `/api/hub/v1/credits/wallet-portfolio`. User read proof `main-computer.wallet-read.v1` binds cluster_id, chain_id, wallet_address, expires_at; canonical sorted JSON, EVM personal_sign; verifier requires matching address/scope and expiry no more than 86400 seconds ahead (port requests 86300). Alternative matching active Hub read credential stays server-side. Verify returned account_id, wallet_address, cluster_id, chain_id. Native observation uses registry chain RPC, verifies chain ID, reads latest checkpoint and balance at that block; configured escrow code and wallet-specific call values read at same checkpoint. Local ORG reads validate binding revision and scope. Remote reads validate wallet schema `main-computer.slh-org-wallet.v1` and matching portfolio scope. For custom ORG Hub without registry RPC, native state is unavailable, not a guessed currency.

Hub `ledger_view` in `wallet_portfolio.py` reads wallet-scoped account and transactions consistently under lock; fields available_credit_wei, held_credit_wei, spent_credit_wei, earned_credit_wei, bridge_completed_credit_wei. Transactions contain transaction_id, transaction_type, credit_wei, created_at, deposit_id. Limit 1..100, current client requests 50; opaque before cursor is the transaction ID; unknown cursor refused. Deposit records capped at 50 plus count; do not claim all deposits loaded. Bridge evidence includes status, funding/completion tx hashes and units. Native full history is not provided by this contract.

## W-AR-03 Proposed shared state (logical schema, not an existing API)

Use typed structured semantic records, or equivalent supported native primitives. The following is the minimum conceptual contract; implement with versioned schemas and adapters. Keep data authority separated from local presentation state. `unknown`/`unavailable`/`not-configured`/`stale`/`current` must be distinguishable. Null or tagged absent values must never be coerced to numeric zero. No placeholder fixture data in production.

| State | Required fields and ownership |
|---|---|
| Wallet inventory | Stable entry ID; owner kind/label; normalized address or absent; network registry key/custom scope; Hub URL; cluster/chain; target and binding revision where relevant; discovery sources and observed time; signer kind/availability; binding state. Derived from inventory and validated observations. |
| Observation | Wallet ID and exact scope; independent credit/native/escrow/read authorization/connection states; exact base-unit balance fields with asset symbol and scope; checkpoint hash/number; last attempted and successful timestamps; safe reason code; provenance; coverage. Cache prior verified values only with stale label and timestamp. |
| Selection | Renderer-local view, selected detail wallet, transfer source, recipient mode/address/ID, selected ORG target/identity, history record ID and filters. Shared selection handoff explicit; no implicit cross-selection or auto-send. |
| Transfer draft/review | Source scope + revision, final resolved recipient, asset, integer amount, fee/total when verified, fresh balance/checkpoint, blockers, review version/digest and expiry, authorization state. Bind exact draft to confirmation; invalidate on mutation. |
| Pending transfer | Original ID, scope, intent/hash, source, destination, amount, status, authorization recovery reference, created/updated time. Durable, scoped to authenticated local owner; never clear ambiguous outcome on navigation. Protect signed payloads at rest; never put them in audit/export. |
| Evidence record | Stable source-scoped record ID, category/type, time and provenance, wallet/target, network/cluster/chain, optional amounts/asset and ledger/receipt/deposit identifiers, status, safe summary, redacted structured details. Separate actual timestamps from ingest timestamps. |
| History result | Applied query, stable ordered record IDs, source coverage and errors, per-scope cursor and pagination, loaded count, complete count only if proved; selected record independent of transfer. |
| Diagnostics | Safe operation ID, endpoint/stage, HTTP status/backend code, start/end timestamps, retryability, action; no credentials, keys, signed payloads or sensitive headers. |

Dedup balance totals by verified asset ledger scope plus wallet address; aliases (e.g. same user and ORG address) are multiple discovery sources, not extra money. Preserve separate UI identities and authority contexts even when balances deduplicate. Do not merge identical address across network/cluster. Current IDs are `user:<network>:<wallet>`, `org:local`, `org:local-status`, and `org:network:<address>:<port>`; revalidate scope and binding revision before using an old selection. Preserve status-only records, but never allow them into a transfer. Network changes or binding revisions invalidate stale review/selection. A failed refresh must not substitute a different wallet.

## W-AR-04 Lifecycle, concurrency and operational admission

Baseline `render_wallet_page` mounts shared operational runtime then calls discover-wallets, refresh-portfolio and refresh-identities; timer refreshes every 60000 ms while visible. After choose-wallet it executes inspect-wallet; after authorize-read/send/retry it refreshes. Baseline port serializes everything with a `busy` flag; `when:inView(...)` guards multiple action surfaces. History patch places full portfolio collection in History. These features create risks: action visibility can suppress programmatic operations; global busy can refuse competing refresh/inspection; refreshing can overwrite paged detail. The prior browser reproduction reported operational-condition refusals, but final fix must prove causation against current runtime.

Required: explicitly distinguish presentation conditions from capability admission. An authorized automatic read uses a declared operational entry point independent of active tab and UI control; do not disable operational admission globally or use hidden fake buttons. If MCEL currently ties these together, extend semantic contract/runtime narrowly and test other apps. Consequential action admission continues to enforce current explicit interaction, confirmation, exact effect and authority. Do not add a bypass invoking port directly from page script.

Startup: load cached public inventory/binding and pending metadata; discover silently (`eth_accounts`, not eth_requestAccounts), refresh authoritative observations, load identity directory with independently visible status; recover persisted pending state read-only where safe. Render progressively. Refresh on interval (retain current 60 s while visible as initial default), tab focus/reconnect, explicit refresh and relevant account/chain/binding changes. Coalesce duplicate work, prevent overlapping refreshes, apply bounded parallel reads and retry transient failures with backoff; a failed org read cannot abort all user reads. Existing remote discovery one-shot `orgDiscovered` must permit explicit refresh/retry after failure. No silent signing or pairing. Stop timers/listeners on unmount and avoid duplicates.

Schedule reads around explicit mutations: queue/coalesce background refresh rather than refusing valid user operation; reserve transfer/authorization work; release in finally; preserve per-wallet generation/request ID. Cancellation or ignoring stale responses must not cancel already-submitted financial effects. Refresh inventory and selected detail coherently, but don't reset independent history cursors or filters on periodic refresh. Treat out-of-order results, account revocation, unavailable identity, changed network or changed binding as invalidation; preserve pending recovery. Use runtime/reports for acceptance reports, not manual JSON downloads.

## W-AR-05 Transfer protocol and recovery

1. Build draft from exact scoped source and recipient. Reject zero address, self-transfer, invalid decimal/amount bounds, wrong network/cluster and unknown/insufficient available balance. Source signer must be eligible. For saved recipient, verify compatible scope. Typed address is resolved within source scope, not cross-network discovery.
2. Non-mutating review (new structured capability) reads fresh state and returns exact details and blockers. Native fee estimation (new, validated path) must not fabricate fees; if unavailable explain and let provider review fees subject to safe submission guard. No estimate is a guarantee. Recheck after confirmation and before signing/submission; edits invalidate prior review.
3. Hub compute-credit: canonical `main-computer.org-credit-transfer.v1` includes transfer_id, cluster_id, chain_id, wallet_address, recipient_wallet_address, credit_wei, expires_at; existing port uses UUID and 300-second expiry. Explicit confirmation, matching personal_sign or applicable managed signing inside service. Persist original intent/recovery record before sending. Hub POST `/api/hub/v1/credits/org-transfers` or verified ORG transfer path; scope/amount/receipt matched, atomic ledger debit/credit, no held-credit debit. Retry original intent (not a new ID), use status endpoint `/api/hub/v1/credits/org-transfer-status` or ORG status path. Expiry plus grace (baseline status seals absent expired intent after 60 seconds) atomically prevents late commit. Only clear pending on matching verified final disposition.
4. Native: match browser `eth_chainId` and checkpoint hash to registry observation; match exposed account to source. Explicit confirmation; recheck network immediately before send; `eth_sendTransaction` for exact from/to/value; provider handles signing. Persist pending before request. Rejection code 4001 is cancelled; unknown request outcome is unverified, never blindly resend. A validated hash is stored; reconcile by `eth_getTransactionReceipt` and `eth_getTransactionByHash`, matching from/to/value and scope. Distinguish mined success/failure, pending and unverified; don't imply finality beyond available evidence. When no hash, require safe user/provider reconciliation, no automatic reset.
5. Return receipt with original identifiers and verification status. Refresh affected balances and history without resetting UI. Baseline statuses NONE, CANCELLED, PENDING, CONFIRMED, FAILED, UNVERIFIED, EXPIRED_NOT_COMMITTED. “Completed” capability call does not prove “CONFIRMED” transaction. Unverified keeps pending lock; resolve with explicitly authorized retry/status path. Any new background status-only observation must not resubmit or sign.

## W-AR-06 Evidence and persistence extensions

Baseline storage `mcel.wallet.portfolio.v2` in localStorage contains public wallet list, ORG contexts and pending (including signed Hub intent for recovery); read proofs held in memory. The baseline does not provide durable, structured cross-wallet audit history, persistent settled receipt catalog or fee estimation. Implement owner-scoped protected persistence for pending/settled receipts and event history, not shared browser-profile data across local users. Migrate existing pending safely; preserve original IDs, scope and exact proof where needed, never discard a recoverable pending transfer. Do not persist/read proof or signing credential beyond what is needed and explicitly allowed; short-lived proofs remain memory-only unless a separate secure design is approved. No public storage of bearer secrets. If migration cannot prove owner or scope, quarantine and provide safe reconciliation instead of submitting. Browser storage and durable server store access must remain behind authenticated HTTPS and owner isolation.

History ingest: (a) wallet-scoped Hub transactions and bridge records with authoritative IDs; (b) native submitted receipts matched to exact scope; (c) actual app operations/authorization events with disposition and safe evidence; (d) observed wallet snapshots and endpoint results with source and timestamp. Mark local observations versus authoritative ledger receipts; do not invent missing timestamps or reconstruct old transactions from balance deltas. Preserve existing observation listing in History even if no durable events yet. Correlate ledger receipt and app event where IDs prove same operation; keep provenance, not double count. Define retention, capacity, access, and explicit deletion policy before durable store promotion; no silent loss of unresolved pending. Export sanitized authorized view. Native indexer, complete historical backfill, organization-wide policy catalog, recipient address book and advanced monitoring metrics are not baseline features; do not synthesize them.

## W-AR-07 Failure taxonomy and remediation

| Evidence | Presentation and remediation |
|---|---|
| 401/403 local gateway, LOCAL_ORIGIN_REQUIRED | Session expired or protected origin refused; authenticate/reload via canonical gateway. No alternate insecure route. |
| 404 wallet org | Identify route vs upstream endpoint failure; retain status and request ID; verify deployed route, gateway forwarding and exact SLH path/version. UI shows target unavailable and retry. |
| ORG_UNAVAILABLE: ENDPOINT_NOT_FOUND / ADMIN_IDENTITY_REQUIRED | Target endpoint/identity failure; allow selection/refresh/reconnect; no fake binding. |
| PAIRING_REQUIRED | Show peer fingerprint, require independent confirmation; no forwarding until pinned. |
| READ_SIGNATURE_REQUIRED | User wallet read-only proof action; no debit authorization. |
| HUB_READ_UNAVAILABLE_OR_NOT_AUTHORIZED | Ambiguous backend read error, show reason; diagnose Hub connectivity, deployment and matching credential separately. |
| HUB_SCOPE_UNVERIFIED / scope mismatch | Refuse spending, show scope issue, retry trusted source only. |
| RPC_UNAVAILABLE_OR_WRONG_CHAIN / BROWSER_RPC_NETWORK_MISMATCH | Native unavailable or signer wrong chain/checkpoint; do not block independent valid Hub observation; refuse native send. |
| NOT_CONFIGURED / Unbound | Explain missing configuration/binding; no zero balance or transfer source. |
| Operational-condition-not-satisfied / busy refusal | Internal operational contract/scheduler defect if valid background read; show retry and instrument; fix admission not by weakening authority. |
| Unknown/timeout/stale/unverified | Preserve last verified state with timestamp if available; distinguish absence of evidence from confirmed failure; no consequential retry with fresh ID. |

Console `contentscript.js` listener and ObjectMultiplex warnings in live screenshot may be extension-related; isolate via clean browser with and without required provider before attributing to wallet. Treat the API 404 as independently actionable. This package does not assert root cause of the live 404.
