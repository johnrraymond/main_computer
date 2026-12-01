# 03 — Functional acceptance

## Test policy

No promotion from screenshots, mocked endpoint health, schema compilation or unit tests alone. Test structural contracts, deterministic ports/ledger fixtures, real browser with controlled fixtures, then live authenticated gateway and deployed services, then disposable consequential operations. Record PASS, FAIL, BLOCKED (reason), NOT_RUN (reason) per test; distinguish independently validated capability from an unavailable dependency. A fixture PASS must never be called live PASS. Do not perform live funds transfers or change production bindings for routine testing. Mutating tests require explicit disposable-write authorization and isolated wallets, networks, Hub ledgers and ORG targets; test data and cleanup must be tracked. Do not request new permissions or expose key material unnecessarily.

## A. Semantic and visual contract

| ID | Requirement / setup | Pass evidence |
|---|---|---|
| W-A01 | Compile canonical native MCEL Wallet; verify registry and authenticated canonical route. | P3 composition valid; no authored HTML/legacy Wallet dependency or fallback; exact admitted capability table. |
| W-A02 | Open all five views, initial Portfolio, History last. | Correct selected nav, exactly active work area, full Observed Records exclusively History; previews limited. |
| W-A03 | Compare each view against 01-work-areas and original PNGs, with seeded truthful fixture records. | Every specified region, action, field, state, and evidence link accounted for; no invented values. Screenshots and region-level trace. |
| W-A04 | Wide desktop and narrow viewport; resize; keyboard/focus, long address and long evidence. | No overlapping, clipped controls or page-wide overflow; usable layout, copy exact IDs, focus and status semantics. |
| W-A05 | Open Details/Transfer/ORG/History directly with empty state, then populated. | Each has visible independent selector or query; no reference to inaccessible controls; meaningful loading/empty/error action. |
| W-A06 | Select wallet in Portfolio, open Details/Transfer; follow evidence links; select History record. | Exact scope propagated on explicit handoff, history filter applied, history selection does not modify source; no spend side effect. |
| W-A07 | Click every exposed control in each view, including filters, refresh, expand, copy, review, retry and export. | Real semantic action or documented disabled reason; no inert controls, stale selection or unimplemented success. |

## B. Discovery, observation and navigation independence

| ID | Requirement / setup | Pass evidence |
|---|---|---|
| W-B01 | Start with provider missing, exposed accounts, denied connect, cached public address and explicit watch. | Silent discovery no wallet prompt; explicit connect only; discovered addresses remain on provider loss. |
| W-B02 | Inventory Mainnet/Testnet/Test/Dev including same chain IDs; same address in multiple networks. | Distinct scope, currency from registry, no cross-scope balance merge. Alias same verified ledger counted once in totals. |
| W-B03 | Local ORG saved binding, service stopped, no identity; then unbound or changed revision. | Read-only discovery does not start service or need admin; status-only entry when unbound; changed revision invalidates obsolete selection/review. |
| W-B04 | Remote known trusted target, no identity, wrong admin, untrusted new pin, correct independent pin. | Actual status, no automatic trust, no operation forwarded until pairing confirmed and admin gate satisfied. |
| W-B05 | Startup while each view selected; periodic refresh while each view selected; inspect selected wallet from relevant views. | Discovery/identity/refresh/inspect admitted without operational-condition-not-satisfied due solely to visibility; no prompt/debit. |
| W-B06 | Concurrent refresh, select two wallets rapidly, enter History during requests, change filters. | Coalesced reads, no stale response replacing correct selection, no busy refusal of valid user work, no lost pagination. |
| W-B07 | Provider account/chain changed, focus/reopen, multiple refreshes, unmount/remount. | Correct invalidation/re-observation, one scheduler/listener set, no hidden tab writes, no duplicate prompts. |
| W-B08 | Inject one ORG 404 and one Hub failure while other sources succeed. | Partial inventory, independently valid observations retained; per-source diagnostics, retry/recovery without global failure. |
| W-B09 | No proof then valid read proof, rejected signing, expired proof, wrong wallet/chain/cluster. | Only exact valid scope yields private ledger; read proof cannot transfer; native independently readable. |
| W-B10 | Unknown balance, stale observation, genuine zero, unavailable native RPC, current credits. | Distinct truthful states; no unknown-to-zero conversion or unrelated field loss. |
| W-B11 | Seed available, held, spent, earned, bridge completed and escrow fields with known values. | Exact integer amounts and clear semantics; no extra spendable value from held/bridged/escrow. |

## C. Transfer safety and recovery (disposable fixtures first)

| ID | Requirement / setup | Pass evidence |
|---|---|---|
| W-C01 | Invalid address, zero/self recipient, blank/negative/overprecision/overflow amount; unknown or insufficient balance; cross-network/cluster selected recipient. | Refusal before debit/signing; exact safe reason. |
| W-C02 | Read-only watched wallet, MSK/read proof only, missing provider account, absent managed signer, mismatched ORG binding. | No transfer; read-authorized not spend-authorized. |
| W-C03 | Review valid draft then edit source, recipient, amount, network, asset, or let review expire. | Review invalidated; fresh explicit confirmation needed; old review never sends. |
| W-C04 | Cancel review/confirmation, deny wallet permission, reject signature/provider code 4001. | No debit, cancelled state; no misleading confirmation. |
| W-C05 | Native fee available/unavailable, insufficient fee funds, Max, decimal rounding. | Validated estimate only, exact arithmetic, safe Max or disabled; no made-up fee. |
| W-C06 | Matching user signature and valid Hub scope, disposable credit send. | Atomic ledger available debit and recipient credit once; held unchanged; matching authoritative receipt and exact amount; affected balances refresh. |
| W-C07 | Valid configured managed ORG signer; then wrong private key, wrong admin/target or changed revision. | Valid transfer only through verified service; negative cases refuse; no key exposed to browser. |
| W-C08 | Lost response after Hub commit, duplicate request, retry original ID, conflicting intent same ID. | Same receipt/no double debit, conflicting intent refused. |
| W-C09 | Expired uncommitted intent plus grace and late racing commit. | Atomic expiry tombstone, no late debit, matching EXPIRED_NOT_COMMITTED. |
| W-C10 | Native correct registry network and account; same chain ID wrong checkpoint; wrong account. | Exact from/to/value transaction only on verified network; wrong checkpoint/account refused. |
| W-C11 | Native receipt pending, success, failure, mismatched tx details; lost send response/no hash. | Correct status; unknown remains locked; no blind repeat, no forged confirmation. |
| W-C12 | Reload browser/CLI during pending Hub/native operation; navigate all views. | Durable original recovery state, no new send while unresolved, no duplicate submission. |
| W-C13 | Two concurrent submit attempts and scheduler refresh during send. | One authorized original transfer; coalesced refresh, no second debit, correct UI. |
| W-C14 | Compare historical/receipt status to capability completed event. | Completion not financial confirmation; correct evidence provenance. |

## D. History, bridge and evidence

| ID | Requirement / setup | Pass evidence |
|---|---|---|
| W-D01 | Seed observed inventory, Hub ledger rows, bridge deposits, native submitted receipts, ORG/connect/authorization events. | Typed distinguishable records with IDs, time/scope/source/status; no inferred transaction from balance change. |
| W-D02 | Combine network/wallet/target/date/type/search filters, clear/reset, no matches. | Correct exact authorized results and active filters; no data from other wallets/owners; predictable default. |
| W-D03 | More than one Hub page, tied timestamps, repeated refresh, filter change and cursor rejection. | Deterministic ordering, scoped cursor, append/dedup, correct coverage, clear errors. |
| W-D04 | Deposit list exceeds existing cap, native indexer absent, partial source outages. | Partial coverage explicitly labelled; no false all-time totals. |
| W-D05 | Select record, expand evidence, copy ID, follow linked wallet; export. | Correct record details; no secret headers, keys, signatures, MSKs or tickets; scope/completeness noted; CSV injection safe if CSV supported. |
| W-D06 | Confirmed receipt and matching ledger event, pending later confirmed, repeated observation. | Correlated records with provenance; no duplicate monetary totals, correct summary definitions. |
| W-D07 | Reload/restart with persisted events and settled receipt; switch authenticated local owner. | Intended durable history survives; cross-owner data inaccessible; safe retention/migration. |
| W-D08 | No observations, no authorized history, no verified transactions, empty result, loading, failed source. | Distinct explanatory empty states with usable action; no “query above” when missing. |

## E. Secure live deployment (non-mutating first)

| ID | Requirement | Pass evidence |
|---|---|---|
| W-E01 | Canonical HTTPS session, anonymous denial, expired/revoked session, cross-origin and forged operation. | Protected page and APIs deny unauthorized access, valid session works; no route fallback. |
| W-E02 | Authenticated inventory, portfolio API, identities API; canonical org API via correct POST, origin/header and target. | Correct HTTP/envelope/operation, actual response and scope. Diagnose 404 by route registration, gateway forwarding, SLH endpoint path/version. A GET 404 is not proof of POST route failure. |
| W-E03 | Live configured networks and Hub scope/portfolio endpoints. | Per-network actual scope and permission, current or explicit blocked state; real balances only on verified read. |
| W-E04 | Local binding and authenticated remote ORG targets where configured. | Actual binding, read/signer status, independent failure diagnostic. No forced production pairing or config change. |
| W-E05 | Open all views during refresh, browser reconnect/reload, read permission with disposable user. | Actual UI/adapter behavior, no operational refusal, no unexplained 404, no unintended signing. |
| W-E06 | Isolated disposable Hub transfer and native transfer on explicitly allowed network, managed ORG transfer if configured. | C06–C12 live-equivalent evidence; ledger/chain confirmation and cleanup; unconfigured path marked BLOCKED, not passed. |
| W-E07 | Inspect browser console/network logs with clean profile and provider extension where required. | Wallet-origin errors resolved or correctly surfaced; extension messages attributed separately. |

## Report and harness requirements

Create a consolidated proposed `tools.mcel_wallet_full_functional_acceptance` command with fixture/default read-only modes and explicit disposable-write flag. Name is proposed, not an existing runnable command. Reuse `tests/test_mcel_wallet_portfolio.py`, `mcel_apps/wallet/tests/portfolio_ports.cjs`, wallet package/surface/operations/truth/browser acceptance tests, existing signed-intent/ledger/ORG ACL regression tests, and prior History navigation test where installed. Add coverage rather than replacing existing tests with visual-only checks.

Write machine-readable report under `runtime/reports/mcel_wallet_full_functional_acceptance/<run_id>/report.json`, with run ID, source revision, endpoint/environment (safe label), mode, authorization flags, timestamps, case ID, status, observed assertion, redacted evidence references, dependency blockers and cleanup result. Store browser screenshots per work area in same run directory. Console summary reports phase + PASS/FAIL/BLOCKED/NOT_RUN; aggregate PASS only when every required gate for declared mode passes. No secret in report; no manual report JSON download. Require explicit promotion review after actual live results. If a capability remains unimplemented or indexer absent, report the exact limitation and coverage, not full success.
