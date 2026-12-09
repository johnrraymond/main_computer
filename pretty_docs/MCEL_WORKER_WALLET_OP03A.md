# OP03A — Worker wallet operational authority

Baseline: main_computer_test-20261204-142725.zip. This patch is the functional authority extraction, not the native presentation cutover.

The existing signer and backend operations remain authoritative. `McelWorkerWalletAuthority.observe()` projects wallet, faucet, recovery, key lifecycle and bridge state without depending on authored DOM elements. `execute(command, args)` accepts only explicit allowlisted commands, validates arguments and re-observes the connected marketplace session before protected operations. It returns observed state, not a transaction-success assertion. The funding amount is explicit and persisted rather than read by business logic from the form. Wallet status is retained independently of the presentation. The existing compatibility presentation remains in use for this patch; it continues projecting the same underlying state.

No new backend endpoints, financial authorization paths or signing implementation. No live paid transaction executed by this acceptance.

Acceptance: `python -m pytest -q --confcutdir=tests tests/test_mcel_worker_wallet_authority_op03a.py tests/test_mcel_worker_wallet_compat.py`. The new Node smoke verifies recovery state, input validation, session mismatch rejection, and explicit funding parameters without DOM bindings. Connect/fund dispatch are stubbed at the signer boundary; live provider signing must be accepted separately.
