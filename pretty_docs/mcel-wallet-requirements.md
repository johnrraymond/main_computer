# MCEL Wallet requirements registry projection

The package requirements and compiled application define the native Wallet surface. This projection enrolls that surface, without asserting live certification or retirement of the legacy desktop panel. The latter has separate Agent Helper Credits and DNS Control Plane operations that are not currently exposed by the canonical treasury.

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

```mcel-acceptance
id: wallet.acceptance.canonical-treasury
app: wallet
status: specified
requires:
  - The canonical semantic route compiles and renders the Wallet surface.
  - Portfolio, wallet details, transfer, organization and history work areas preserve their independent navigation and network scope, including wallet-scoped balances, history and bridge evidence.
  - Read authorization is separate from spending authority; consequential transfers and retries require explicit confirmation.
  - Disposable behavioral wallet tests cover transfers, receipt recovery and refusal of cross-network requests.
  - Live provider signing, Hub settlement and legacy desktop retirement require independent evidence.
```
