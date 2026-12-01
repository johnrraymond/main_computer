# 07 — Work-area presentation refinement

## Implemented

The Wallet opts into a shared, mode-specific presentation layout. The descriptor is `mcel_apps/wallet/workarea-presentation.json`. Its five modes map every view-conditioned native semantic node exactly once; the runtime verifies the mapping before assembling the live work areas. The generated semantic IR remains the operational authority. No duplicate action handlers, app-specific HTML, replacement theme, or independent financial state are introduced.

- Portfolio: four scope-aware summary tiles, expandable network groups, aligned compact tables, public-address copy controls, compact quick actions and independent connectivity status.
- Wallet Details: compact scoped wallet picker, three balance tiles, wallet authority and ledger/bridge/escrow evidence, and read controls.
- Transfer: compact source and recipient pickers, ordered transfer draft, review and authorization panel, pending recovery and archived receipt preview. Submission control requires a reviewed status; the existing port still checks exact draft identity, expiry, fresh scope, authorization and all original submission safeguards. Editing invalidates the port's review; the displayed last review is historical until a new review is obtained.
- Organization SLH: observed binding, targets and coverage, managed wallet table, identities, connection controls, diagnostics and endpoint evidence.
- History: query/filter toolbar, compact records table, selection/evidence panel and human-readable counts and applied filters. Record selection remains independent of wallet selection.

Bounded archived evidence previews are read-only native intents, using the same authenticated Wallet history API. The portfolio and organization previews request at most five records; wallet and transfer previews inspect a bounded subset and match the current observed wallet/network/target/chain/cluster, returning at most five. They do not alter the History query, cursor or selected record. No preview is claimed to be complete transaction history. Organization endpoint evidence can cover multiple organization targets.

The shared renderer's opt-in components preserve existing collection selection intents, group expansion, native form fields, operation guards and the application theme. Desktop work areas use a two-thirds/one-third layout where applicable; constrained work areas stack panels. Tables own their horizontal overflow. Unbound status-only wallet rows remain observable but cannot be picked as financial sources.

## Verification

Targeted Wallet navigation, portfolio, backend and DSL compiler tests: 36 passed. Chromium fixture checks assert one visible work area, complete semantic node coverage, four Portfolio metrics, preserved network group expansion across refresh, bounded portfolio evidence, compact picker scope, independent record and wallet selection, transfer edit refusal, and no panel overflow at 1600, 1000 and 640 pixels. These are fixture-backed tests, not live financial certification. A broader shared-renderer regression run timed out before a final summary; do not treat that run as certified.

## Remaining differences and acceptance

This is a visual refinement using existing MCEL primitives and truthful backend observations, not a pixel-identical implementation of the concept images. The browser fixture uses the base workbench theme; the deployed shell supplies its own presentation palette. Live shell visual approval remains required. Remaining design refinements include individual authorization/ledger subpanels, scoped History deep links, a Max-fill control, explicit removable filter chips, the exact initial date-field/default alignment, and richer organization connectivity graphics. The last reviewed draft may remain visible after edits, but cannot authorize the edited draft. The previous backend limitations (Dev credit transfers, native public RPC certification, ORG connectivity, legacy pending reconciliation, complete native indexing and bounded export) remain unchanged. Do not present illustrative balances, fees or authority as actual data.
