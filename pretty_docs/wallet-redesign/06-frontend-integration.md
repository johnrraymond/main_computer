# MCEL Wallet frontend integration

## Scope and prerequisite

Apply after the backend endpoint and temporary Dev Hub read compatibility patches. No change to Hub deployment, firewall, gateway authorization, ledger implementation or network registry is made by this patch. The experimental Dev Hub remains the managed default. Local Test stays optional. This is the operational frontend integration pass, not a claim of pixel-level mockup conformity or live financial certification.

## Work areas

The canonical Wallet surface remains generated from `mcel_apps/wallet/application.js`. The five native navigation entries are Portfolio, Wallet Details, Transfer, Organization SLH and History (last). Portfolio discovers and refreshes scoped inventory, renders backend totals and independent Hub/RPC diagnostics, connects browser accounts and manages scoped monitored addresses. Details selects a wallet, distinguishes signed read authorization from spending authority, and displays live balances, archive freshness, scoped ledger evidence, bridge records and escrow. Transfer shares the selected wallet but has independent recipient selection and typed amount/asset fields. It obtains a backend review before explicit authorization and submission. Organization SLH displays binding evidence, diagnostic records and identity/endpoint connection controls. History uses the backend archive, query filters, pagination, independent record selection and evidence inspection. It is not the wallet selector. Export is a bounded JSON page with the continuation cursor retained. It is not a full blockchain index.

## Operational lifecycle

Hidden background intents are not conditioned on view visibility. The host runs discovery, observation, summary, pending status, identities and network health at mount, refreshes the wallet every 60 seconds while visible, and schedules relevant projection refreshes on navigation and operation completion. Port calls are serialized. The history query initially covers the preceding seven days; submitting blank filters requests all scopes/times. An unobserved value is not zero. Totals retain ledger/chain separation and archive coverage. Existing ORG endpoint failures remain diagnostic evidence rather than fabricated balances.

Shared renderer changes are opt-in through labelled generated nodes and inline activity. The DSL adds `optionalArguments` for named existing state bindings so empty alternative recipient inputs do not disable a valid action; exact schema and operation admission are unchanged. The port enforces the one-recipient rule. The application does not provide authored HTML layout or wallet-specific CSS overrides.

## Financial safety

The reviewed transfer must match all current arguments, be at most 60 seconds old, and remain reviewable. Submission rechecks scope, recipient, asset, exact base-unit amount, fee, total debit and managed authority against a new backend review. Form and provider changes invalidate the review; a changed draft is refused before signing. Explicit user confirmation is still required. Native transfers verify the browser chain and checkpoint and create a protected durable backend pending record before submission. A lost hash-attachment response retains the candidate hash without replaying submission. Candidate hashes are not receipts until verified by the backend. Credit transfers retain the existing signed/managed transfer routes and verify matching intent fields and intent digest before declaring confirmed. A non-secret local unresolved marker is persisted before submission; matching archived evidence or durable pending recovery is needed to resolve it. Old browser pending state is not discarded or blindly resubmitted; explicit legacy reconciliation is still required. No new signature is stored in browser-local storage. The backend remains the final authority for signing, atomic admission, and ledger effects.

## Verification and remaining gates

The local targeted pytest suite passed 35 tests, including a real Chromium mount with simulated backend responses, switching all five views, independent wallet and record selection, background refresh while History is visible, and review followed by an edited draft refusal. The Node Wallet port fixture verifies exact credit amounts, signed/managed receipts, lost-response recovery without a second submission, and cross-network refusal. The broader selected MCEL regression suite passed 23 tests; one generic self-diagnosis audit could not start Node due to Linux E2BIG (argument length). It was not counted as a pass. No live credentials or real funds were used.

Remaining work: exact dashboard layout, summary tiles, dense tables, quick action layout, copy affordances and a Max button need further presentation refinement against the approved mockups. History export is bounded to the first 100 records per export with continuation metadata. Native receipt recovery and backend preparation have backend test coverage; end-to-end live provider mutation remains uncertified. Legacy browser pending migration and multi-tab recovery need further certification. Local Dev compute-credit transfers are unsupported by the temporary Hub adapter. Testnet/Mainnet native RPC and live ORG-SLH authorization remain outstanding. No financial or deployment acceptance is implied by this integration.

## Local commands

```
python -m pytest -v tests/test_mcel_wallet_history_navigation.py tests/test_mcel_wallet_portfolio.py tests/test_mcel_wallet_backend.py tests/test_mcel_dsl_compiler.py
python -m tools.mcel_wallet_backend_live_acceptance
```

After installation restart the CLI and refresh the authenticated Wallet page. Exercise each work area with existing read-only observations first. Do not approve real transfers merely to certify the frontend.
