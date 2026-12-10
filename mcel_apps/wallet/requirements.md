# Wallet — canonical native MCEL treasury

The declarative application source is `application.js`. The canonical `/applications/wallet` shell child is rendered from its P3 semantic composition and uses the shared presentation controller. No incumbent Wallet UI is required.

```mcel-app
id: wallet
title: Wallet
status: specified
current_runtime_status: scope-limited-semantic-runtime
target_runtime_status: fullApplicationSemanticReady
dominant_object: WalletPortfolio
primary_user_goal: Monitor and transfer native funds and Hub Compute Credits for user and ORG-SLH wallets across Mainnet, Testnet, Test, and Dev.
current_sources:
  - mcel_apps/wallet/application.js
  - main_computer/mcel_wallet_application.py
  - main_computer/web/applications/scripts/mcel-semantic-wallet-ports.js
  - main_computer/mcel_wallet_backend.py
verification:
  - tests/test_mcel_wallet_enrollment.py
  - tests/test_mcel_wallet_history_navigation.py
  - tests/test_mcel_wallet_portfolio.py
  - tests/test_mcel_wallet_backend.py
```

```mcel-use-case
id: wallet.use-case.inspect
app: wallet
status: specified
type: roadmap-use-case
primary_object: WalletPortfolio
user_goal: See all authorized browser accounts, cached public wallet addresses, watched addresses, and authenticated ORG-SLH wallets across configured networks.
acceptance: Show distinct network and Hub scope, current balances, held credits, cumulative bridge deposits, on-chain escrow where configured, transaction history and explicit unavailable states.
```

```mcel-region
id: wallet.region.generated
app: wallet
status: specified
region: Generated Wallet workspace
role: generated-application-surface
responsibility: Generate portfolio, wallet details, source and destination selection, ORG-SLH identity and target selection, transfer review and receipt evidence.
```

```mcel-requirement
id: wallet.requirement.authority
app: wallet
status: specified
aspect: authorization
object: Wallet spending authority
type: safety
requirement: A read proof or MSK cannot spend. A managed ORG signer must be explicitly configured, match the verified ORG binding, and remain inside its service. Native sends require the matching browser account and verified chain checkpoint.
acceptance: No debit without exact network/cluster scope, recipient and amount, explicit confirmation, matching signature and atomic Hub accounting; no cross-network ledger transfer.
```

```mcel-intent
id: wallet.intent.send-credits
app: wallet
status: specified
intent: Send reviewed funds or Hub Compute Credits
risk: security-sensitive
requires: Fresh observation, exact amount and recipient, user review, source-wallet signature.
produces: Hub-verified receipt or chain receipt, or an explicitly unverified result; Hub retries reuse the original signed intent and expired uncommitted intents are atomically sealed.
```

```mcel-acceptance
id: wallet.acceptance.candidate
app: wallet
status: specified
requires:
  - Valid native semantic P3 composition without authored HTML
  - Canonical semantic shell registry and route
  - Separate observation and consequential transfer capabilities
  - Transfer and retry intents both declare mandatory confirmation
  - Structural package tests only; wallet-scoped balances, history, bridge evidence and disposable behavioral wallet tests belong to wallet.acceptance.canonical-treasury
  - Explicit distinction from behavioral treasury acceptance and live acceptance
```

```mcel-finding
id: wallet.finding.promotion
app: wallet
aspect: evidence
severity: info
desired_behavior: Keep canonical route implementation distinct from live acceptance; require evidence of updated deployed Hubs and ORG-SLH services and real wallet authorization.
status: open
problem: Canonical route is implemented. Live acceptance requires updated deployed Hubs and ORG-SLH services plus real wallet authorization; this source snapshot cannot establish those facts.
```

## Runtime authority

The network registry is the only source of user-wallet RPC and Hub destinations. Test and Testnet must be kept distinct even though they share a chain ID. The browser can only enumerate accounts its provider exposes; saved addresses and explicit watch addresses are monitored without importing keys. Local ORG-SLH wallet discovery reads the installation-owned persisted binding in read-only mode, without identity selection or starting ORG-SLH. The current organization store has a singleton binding, not one independent binding per network. The app shows the saved address even when live Hub reads fail. Live local inspection uses only the matching existing Hub read credential; no credential is exposed to the browser. Remote ORG-SLH wallets come from authenticated marketplace bindings. Known direct TLS-pinned ORG-SLH targets are discovered and additional targets can be entered with an independent pin check. New ORG spending authority can be enabled by configuring `MAIN_COMPUTER_ORG_WALLET_TRANSFER_SIGNER_FILE` in that ORG-SLH process to a protected, matching EVM private-key file. It is not a browser secret or an MSK. The Pinky-specific signer is not implicitly authorized for general transfers.

The Stable Hub must run the accompanying ledger changes. Escrow deposited, completed, rectified, withdrawn and remaining units are chain observations, not additional spendable credits. Only available Hub credits are transferable; held credits remain protected. No cross-network bridge, autonomous escrow withdrawal or native server-side ORG key export is implied. Native sends use the browser signer and network checkpoint. Native transaction history beyond submitted receipts requires a chain indexer and is not inferred from balances.
