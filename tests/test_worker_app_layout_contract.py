from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
WORKER_HTML = REPO_ROOT / "main_computer" / "web" / "applications" / "apps" / "worker.html"
WORKER_CSS = REPO_ROOT / "main_computer" / "web" / "applications" / "styles" / "worker.css"
WORKER_JS = REPO_ROOT / "main_computer" / "web" / "applications" / "scripts" / "worker.js"
WORKER_BINDINGS_JS = REPO_ROOT / "main_computer" / "web" / "applications" / "scripts" / "dom-bindings" / "worker.js"
VIEWPORT_ROUTES = REPO_ROOT / "main_computer" / "viewport_route_dispatch.py"
VIEWPORT_ENERGY_ROUTES = REPO_ROOT / "main_computer" / "viewport_routes_energy.py"


def test_worker_app_keeps_buy_and_sell_concerns_in_one_clear_worker_surface() -> None:
    html = WORKER_HTML.read_text(encoding="utf-8")
    css = WORKER_CSS.read_text(encoding="utf-8")
    js = WORKER_JS.read_text(encoding="utf-8")
    bindings = WORKER_BINDINGS_JS.read_text(encoding="utf-8")

    assert 'class="worker-market-tabs"' not in html
    assert 'class="worker-market-tab"' not in html
    assert 'href="#worker-sell-work"' not in html
    assert 'href="#worker-use-remote-workers"' not in html
    assert "Sell Work" in html
    assert "How others pay me" in html
    assert "Use Remote Workers" in html
    assert "How I pay others" in html
    assert html.index('id="worker-sell-work"') < html.index('id="worker-use-remote-workers"')

    # The Worker surface owns both marketplace policies, but the labels make it
    # clear which side pays and which side gets paid.
    assert '<main class="worker-pane worker-seller' not in html
    assert '<section class="worker-pane worker-seller' in html
    assert 'class="worker-pane worker-buyer' in html
    assert 'class="worker-pane worker-hubs' not in html
    assert 'id="worker-add-hub-form"' not in html
    assert 'id="worker-hub-list"' not in html
    assert 'id="worker-test-hubs"' not in html
    assert "workerDefaultHubs" not in js
    assert "workerHubs" not in js
    assert "renderWorkerHubs" not in js
    assert "workerAddHubForm" not in bindings
    assert "workerHubList" not in bindings
    assert "workerTestHubs" not in bindings
    assert "Configure how other hub users pay this machine" in html
    assert "Configure how this machine is allowed to pay other workers" in html
    assert "Enable paid overflow" in html
    assert "Max ETH per estimated token" in html
    assert 'id="worker-remote-credits-per-token" type="number" min="0.000000000000000001" step="0.000000000000000001" value="0.001"' in html
    assert "Approximation only: the UI shows ETH while request budgets are carried as exact wei strings." in html
    assert "Approximation only: used with the prompt estimate to compute the maximum remote request budget." in html
    assert "Busy-local overflow flow" not in html
    assert "Show the count to the user, not the workers' private minimum prices." not in html

    # Remote overflow is a privacy-preserving availability check, not a lowest-price browser.
    assert "Lowest compatible offer" not in html
    assert "lowest price" not in html.lower()
    assert "future/requester concern" not in html

    assert "Advanced seller availability ideas" not in html
    assert "Idle windows, resource limits, model warmth, and future work types" not in html
    assert "Future seller pricing ideas" not in html
    assert "Future allowed work" not in html
    assert "Normal usage hours" not in html
    assert "Lock AI model when working" not in html
    assert "worker-lock-ai-model" not in html
    assert "worker-rental-window" not in html
    assert "lockAiModel" not in js
    assert "workerLockAiModel" not in js
    assert "workerLockAiModel" not in bindings

    # The sell pane must not be a nested <main>: the application shell applies
    # taskbar-reserved padding to main elements, which would shove the seller
    # content to the right and starve the form for width.
    assert html.count("<main") == 0

    seller_section = html[html.index('id="worker-sell-work"') : html.index('id="worker-use-remote-workers"')]
    assert 'class="worker-drawer"' not in seller_section
    network_surface = html[html.index('class="worker-network-surface"') : html.index('id="worker-sell-work"')]
    primary_offer = seller_section[
        seller_section.index('class="worker-card worker-field-grid worker-primary-offer"') :
    ]
    assert 'class="worker-card worker-start-working-card"' not in seller_section
    assert 'class="worker-start-working-card worker-wide" aria-label="Worker setup"' in primary_offer
    assert "Signed Worker Connection" not in html
    assert "Choose a ring, then sign a connection/account-balance order" not in html
    assert "Signed Worker Connection" not in network_surface
    assert primary_offer.index("How others pay me") < primary_offer.index('class="worker-start-working-card worker-wide"')
    assert primary_offer.index('id="worker-offer-credits-per-token"') < primary_offer.index('id="worker-network-ring"')
    assert "Registration hub" not in seller_section
    assert 'id="worker-registration-hub-status"' not in seller_section
    assert 'id="worker-registration-hub"' not in seller_section
    assert 'class="worker-card worker-registration-card"' not in seller_section
    assert 'aria-label="Worker offer registration result"' not in seller_section
    assert "Registration status" not in seller_section
    assert 'id="worker-registration-summary"' not in seller_section
    assert 'id="worker-registered-hub"' not in seller_section
    assert 'id="worker-registered-offer-id"' not in seller_section
    assert 'id="worker-registered-price"' not in seller_section
    assert 'id="worker-registered-model"' not in seller_section
    assert 'id="worker-node-id"' not in seller_section
    assert 'id="worker-endpoint"' not in seller_section
    assert 'id="worker-offer-capability"' not in seller_section
    assert 'id="worker-max-concurrency"' not in seller_section
    assert 'id="worker-execution-mode"' not in seller_section
    assert "Target output tokens per request" in seller_section
    assert 'id="worker-offer-target-tokens" type="number" min="1" step="1" value="1024"' in seller_section
    assert "Matches the requester default max output-token authorization" in seller_section
    assert 'id="worker-offer-models" type="text" value="gemma4:26b-a4b-it-q4_K_M" autocomplete="off" disabled aria-disabled="true"' in seller_section
    assert "Minimum ETH per estimated token" in seller_section
    assert 'id="worker-offer-credits-per-token" type="number" min="0.000000000000000001" step="0.000000000000000001" value="0.001"' in seller_section
    assert "Displayed as ETH decimals; worker registration stores exact wei strings behind the scenes." in seller_section
    assert 'class="worker-card worker-contract-summary"' not in seller_section
    assert "Seller offer contract this UI registers" not in html
    assert "deterministic worker-pull test path" not in html
    assert ".worker-contract-summary" not in css
    assert ".worker-registration-card" not in css
    assert 'id="worker-rental-enabled"' in network_surface
    assert 'Accept paid jobs' in network_surface
    assert 'name="worker-seller-availability-mode"' in network_surface
    assert 'id="worker-seller-availability-mode-totally-idle" value="totally_idle" checked' in network_surface
    assert 'Only when totally idle' in network_surface
    assert 'id="worker-seller-availability-mode-ai-idle" value="ai_idle"' in network_surface
    assert 'When AI is idle' in network_surface
    assert network_surface.index('id="worker-rental-enabled"') < network_surface.index('id="worker-seller-availability-mode-totally-idle"')
    assert network_surface.index('id="worker-auto-hub-mainnet"') < network_surface.index('class="worker-card worker-network-card"')
    assert 'id="worker-rental-enabled"' not in seller_section
    assert "workerSellerAvailabilityModes" in js
    assert "sellerAvailabilityMode" in js
    assert "sellerOnlyWhenIdle" in js
    assert "rentalOnlyWhenIdle" in js
    assert 'const workerSellerAvailabilityModes = Array.from(document.querySelectorAll(\'input[name="worker-seller-availability-mode"]\'));' in bindings
    assert ".worker-auto-hub-card" in css
    assert ".worker-auto-hub-network-mode" in css
    assert ".worker-primary-offer > .worker-start-working-card" in css
    assert "grid-column: 1 / -1;" in css

    assert '<option value="2">Ring 2 - Public</option>' in html
    assert '<option value="2" selected>Ring 2' not in html
    assert '<option value="3" selected>Ring 3 - Public untrusted</option>' in html
    assert '<dd id="worker-network-requested-ring">Ring 3 - Public untrusted</dd>' in html
    assert 'const WORKER_DEFAULT_RING = "3";' in js
    assert '"3": "Ring 3 - Public untrusted"' in js
    assert '"2": "Ring 2 - Public"' in js
    energy_routes = VIEWPORT_ENERGY_ROUTES.read_text(encoding="utf-8")
    assert "collect_windows_user_activity" in energy_routes
    assert "_worker_local_ai_capacity_snapshot" in energy_routes
    assert "Only when totally idle is selected" in energy_routes
    # The layout presents selling first, then buying remote work below it,
    # because a worker must be sell-ready before it can safely use others.
    assert "grid-template-columns: minmax(0, 1fr);" in css
    assert '        "seller"\n        "buyer";' in css
    assert '"hubs"' not in css
    assert '"seller buyer"' not in css
    assert '"tabs tabs"' not in css
    assert '"hubs hubs"' not in css
    assert '"seller seller"' not in css
    assert '"hubs buyer"' not in css
    assert css.index('"seller"') < css.index('"buyer"')
    assert ".worker-market-tabs" not in css
    assert ".worker-market-tab-remote" not in css
    assert ".worker-seller > .worker-pane-head" in css
    assert "grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));" in css
    assert ".worker-remote-policy" in css
    assert ".worker-remote-flow" not in css
    assert "container-type: inline-size" in css
    assert "@container (max-width: 1150px)" in css

    # The remote payment policy is saved to the local backend so Chat Console
    # readiness does not rely on browser localStorage as credit/key truth.
    assert '"/api/applications/worker/settings"' in js
    assert "workerLoadSettingsFromBackend" in js
    assert "applyWorkerSettings" in js
    assert "remoteCreditsPerToken" in js
    assert 'workerPositiveDecimalString(workerElementValue(workerRemoteCreditsPerToken, "0.001"), "0.001")' in js
    assert "hubs:" not in js
    assert "parsed.hubs" not in js
    assert "workerApplyRemoteEnabledFromBackend(parsed.remoteEnabled, {requestStartedAt})" in js
    assert "workerPollRemoteEnabledFromBackend" in js
    assert "WORKER_SETTINGS_POLL_INTERVAL_MS = 2500" in js
    assert "workerRemoteEnabledLastLocalEditAt" in js
    assert "startedAt < workerRemoteEnabledLastLocalEditAt" in js
    # The deployed semantic Worker intentionally replaces implicit autosave
    # with explicitly confirmed seller/requester forms. Browser tests in
    # test_mcel_worker_marketplace_parity exercise these actual controls.
    from main_computer.mcel_worker_application import compile_worker_application
    ir, _ = compile_worker_application(REPO_ROOT)
    intents = {intent["id"]: intent for intent in ir["intents"]}
    for name in ("save-seller", "save-requester"):
        assert intents["intent:" + name]["confirmationRequired"] is True
    source = (REPO_ROOT / "mcel_apps/worker/application.js").read_text(encoding="utf-8")
    assert 'submitLabel:"Save Seller Offer",intent:saveSeller' in source
    assert 'submitLabel:"Save Requester Limits",intent:saveRequester' in source
    assert "changed_fields" in js
    assert "remoteMaxOutputTokens" in js
    assert "sellerTargetTokens" in js
    assert "sellerCreditsPerToken" in js
    assert "target_output_tokens: targetOutputTokens" in js
    assert "remoteAskBeforeSpend" in js
    assert "workerRemoteCreditsPerToken" in bindings
    assert "workerRemoteMaxOutputTokens" in bindings
    assert "workerOfferTargetTokens" in bindings
    assert "workerOfferCreditsPerToken" in bindings
    assert "workerRemoteAskBeforeSpend" in bindings


def test_worker_offer_registration_ui_posts_through_local_proxy() -> None:
    html = WORKER_HTML.read_text(encoding="utf-8")
    js = WORKER_JS.read_text(encoding="utf-8")
    bindings = WORKER_BINDINGS_JS.read_text(encoding="utf-8")
    dispatch = VIEWPORT_ROUTES.read_text(encoding="utf-8")
    energy_routes = VIEWPORT_ENERGY_ROUTES.read_text(encoding="utf-8")

    assert 'id="worker-registration-hub-status"' not in html
    assert 'id="worker-registration-hub"' not in html
    assert '<select id="worker-registration-hub"' not in html
    assert 'id="worker-node-id"' not in html
    assert 'id="worker-endpoint"' not in html
    assert 'id="worker-offer-capability"' not in html
    assert 'id="worker-max-concurrency"' not in html
    assert 'id="worker-execution-mode"' not in html
    assert 'id="worker-register-offer"' in html
    assert 'id="worker-registration-summary"' not in html
    assert 'id="worker-registered-offer-id"' not in html
    assert 'id="worker-registered-price"' not in html
    assert 'class="worker-card worker-registration-card"' not in html

    assert "buildWorkerOfferRegistrationPayload" in js
    assert 'pricing_type: "approx_per_token_v0"' in js
    assert 'credits_per_token: creditsPerToken' in js
    assert "credits_per_token_wei: creditsPerTokenWei" in js
    assert "estimated_credits_per_request: estimatedCreditsPerRequest" in js
    assert "estimated_credits_per_request_wei: estimatedCreditsPerRequestWei" in js
    assert "target_output_tokens: targetOutputTokens" in js
    assert 'unit: "compute_credit"' in js
    assert 'mode: settings.executionMode' in js
    assert '"/api/applications/worker/offer-sync"' in js
    assert '/api/applications/worker/register-offer' not in js
    assert '"/api/applications/worker/hub-health"' not in js
    assert '"/api/applications/worker/settings"' in js
    assert '"/api/applications/worker/multisession-key/request"' in js
    assert '"/api/applications/worker/multisession-key/revoke"' in js
    assert '"/api/applications/worker/multisession-keys/load"' in js
    assert '"/api/applications/worker/wallet-balance"' in js
    assert '"/api/applications/worker/wallet-funding/config"' in js
    assert '"/api/applications/worker/wallet-funding/complete"' in js
    assert '"/api/applications/worker/wallet-funding/balance"' in js
    assert "requestMultiSessionKeySignature" in js
    assert "workerLoadMultisessionKeysForWallet" in js

    assert "workerRegistrationHub" not in bindings
    assert "workerRegistrationHubStatus" not in bindings
    assert "workerOfferTargetTokens" in bindings
    assert "workerOfferCreditsPerToken" in bindings
    assert "workerRegisterOffer" in bindings
    assert "workerRegistrationSummary" not in bindings
    assert "workerRegisteredOfferId" not in bindings
    assert "workerRegisteredPrice" not in bindings

    assert '"/api/applications/worker/offer-sync"' in dispatch
    assert "/api/applications/worker/register-offer" not in dispatch
    assert "self._handle_worker_offer_sync()" in dispatch
    assert '"/api/applications/worker/hub-health"' in dispatch
    assert "self._handle_worker_hub_health()" in dispatch
    assert '"/api/applications/worker/settings"' in dispatch
    assert "self._handle_worker_settings_load()" in dispatch
    assert "self._handle_worker_settings_save()" in dispatch
    assert "changed_fields" in energy_routes
    assert "changed_fields=changed_fields" in energy_routes
    assert '"/api/applications/worker/multisession-key/request"' in dispatch
    assert "self._handle_worker_multisession_key_request()" in dispatch
    assert '"/api/applications/worker/multisession-key/revoke"' in dispatch
    assert "self._handle_worker_multisession_key_revoke()" in dispatch
    assert '"/api/applications/worker/multisession-keys/load"' in dispatch
    assert "self._handle_worker_multisession_keys_load()" in dispatch
    assert '"/api/applications/worker/wallet-balance"' in dispatch
    assert "self._handle_worker_wallet_balance()" in dispatch
    assert '"/api/applications/worker/wallet-funding/config"' in dispatch
    assert "self._handle_worker_wallet_funding_config()" in dispatch
    assert '"/api/applications/worker/wallet-funding/complete"' in dispatch
    assert "self._handle_worker_wallet_funding_complete()" in dispatch
    assert '"/api/applications/worker/wallet-funding/balance"' in dispatch
    assert "self._handle_worker_wallet_funding_balance()" in dispatch
    assert '"/api/hub/v1/credits/multisession-keys/request"' in energy_routes
    assert '"/api/hub/v1/credits/multisession-keys/revoke"' in energy_routes
    assert '"/api/hub/v1/credits/wallet-funding/complete"' in energy_routes
    assert "/api/hub/v1/credits/balance" in energy_routes
    assert '"/api/hub/v1/workers/register"' not in energy_routes
    assert 'def _worker_offer_sync_pending' in energy_routes
    assert "phase12_worker_seller_offer_ui" in energy_routes
    assert "Worker offer changes are local-only." in energy_routes


def test_worker_phase_one_bridge_readiness_reuses_existing_faucet_and_keeps_keys_visible() -> None:
    html = WORKER_HTML.read_text(encoding="utf-8")
    css = WORKER_CSS.read_text(encoding="utf-8")
    js = WORKER_JS.read_text(encoding="utf-8")
    bindings = WORKER_BINDINGS_JS.read_text(encoding="utf-8")
    dispatch = VIEWPORT_ROUTES.read_text(encoding="utf-8")

    assert 'id="worker-bridge-readiness-card"' in html
    assert 'id="worker-connect-wallet"' in html
    assert 'id="worker-disconnect-wallet"' in html
    removed_account_button_id = 'id="worker-create-' + 'bridge-' + 'account"'
    removed_account_button_label = "Create / Load " + "Bridge " + "Account"
    assert removed_account_button_id not in html
    assert removed_account_button_label not in html
    assert 'id="worker-recovery-card"' in html
    assert 'id="worker-confirm-recovery"' in html

    assert 'id="worker-faucet-card"' in html
    assert 'id="worker-request-faucet"' in html
    assert 'id="worker-faucet-readiness"' in html
    assert 'id="worker-faucet-disabled-reason"' in html
    assert 'id="worker-faucet-result-tx"' in html
    assert 'id="worker-faucet-result-from"' in html
    assert 'id="worker-faucet-result-to"' in html
    assert 'id="worker-faucet-result-amount"' in html
    assert 'id="worker-faucet-result-chain"' in html
    assert 'id="worker-faucet-result-runtime"' in html
    assert 'id="worker-hub-credit-card"' in html
    assert 'id="worker-hub-credit-contract"' not in html
    assert 'id="worker-hub-credit-escrow-address"' in html
    assert 'id="worker-hub-credit-amount"' in html
    assert 'id="worker-hub-credit-wallet-balance"' in html
    assert 'id="worker-check-hub-credit-balance"' in html
    assert 'id="worker-fund-hub-credit"' in html
    assert "My Bridge Account" in html
    assert "Money on the machine is money on the bridge." in html
    assert "Bridge address" not in html
    assert "Bridge contract" in html
    assert "Hub Wallet Credit" not in html
    assert "Fund Hub Wallet Credit" not in html
    assert "Fund Hub Wallet Credit" not in js
    assert html.index('id="worker-hub-credit-card"') < html.index('class="worker-card worker-field-grid worker-remote-policy"')
    bridge_card_end = html.index('class="worker-card worker-field-grid worker-remote-policy"')
    bridge_card_start = html.index('id="worker-hub-credit-card"')
    bridge_slice = html[bridge_card_start:bridge_card_end]
    assert "Recovery Methods" not in bridge_slice
    assert "Multi-session Key" not in bridge_slice
    assert "Request 1 local dev-chain credit" in html
    assert "Request Faucet Funds" in html
    assert "verified ethers wallet state" in html
    assert '"/api/xlag/dev/faucet"' in js
    assert "WORKER_DEV_CHAIN_ID_DECIMAL = 42424242" in js
    assert 'WORKER_DEV_CHAIN_ID_HEX = "0x28757b2"' in js
    assert 'WORKER_DEV_CHAIN_RPC_URL = "http://127.0.0.1:18545"' in js
    assert 'WORKER_DEV_CHAIN_NAME = "Main Computer Dev Chain"' in js
    assert 'WORKER_FAUCET_AMOUNT_CREDITS = "1"' in js
    assert "workerFaucetInFlight" in js
    assert "workerFaucetLastResult" in js
    assert "workerFaucetLastError" in js
    assert "function workerComputeFaucetReadiness()" in js
    assert "workerRefreshFaucetRuntimeStatus" in js
    assert "amount_credits: WORKER_FAUCET_AMOUNT_CREDITS" in js
    assert "WORKER_HUB_CREDIT_BRIDGE_ESCROW_ABI" in js
    assert "function workerComputeHubCreditFundingReadiness()" in js
    assert "workerRefreshHubCreditBridgeConfig" in js
    assert "workerRequireBridgeContractCode" in js
    assert "provider.getCode(address)" in js
    assert "Enter the bridge address." not in js
    assert "Bridge deployment config is missing the escrow contract address." in js
    assert "async function fundWorkerHubCredit" in js
    assert "async function checkWorkerHubCreditBalance" in js
    assert "async function checkWorkerWalletCreditBalance" in js
    assert "WORKER_WALLET_BALANCE_TIMEOUT_MS = 8000" in js
    assert "workerReadWalletBalanceFromLocalRpc" in js
    assert "workerReadWalletBalanceFromInjectedProvider" in js
    assert '"/api/applications/worker/wallet-balance"' in js
    assert '"eth_getBalance"' in js
    assert "Wallet RPC unavailable." in js
    assert "Could not read my wallet balance. MetaMask says the RPC endpoint is failing" in js
    assert "Checking automatically" not in js
    assert "browserProvider.getBalance(walletAddress)" not in js
    assert "Check my wallet balance before funding." in js
    assert "Request Faucet Funds for this wallet before funding the bridge." in js
    assert "0 credits available — Request Faucet Funds first" in js
    assert "Amount exceeds my wallet balance." in js
    assert "walletFunding" in js
    assert "POST" in js
    assert 'route_path == "/api/xlag/dev/faucet"' in dispatch
    assert "xlag_dev_faucet_status" in dispatch
    assert "api-xlag-dev-faucet-status" in dispatch

    assert 'id="worker-multisession-card"' in html
    assert "Visible before wallet connection" in html
    assert 'id="worker-request-multisession-key"' in html
    assert 'id="worker-revoke-multisession-key"' in html
    assert "main-computer-worker-bridge-readiness-v1" in js
    assert ("bridge" + "Account") not in js
    assert ("bridge" + "_context") not in js
    assert "async function requestWorkerMultisessionKey" in js
    assert "async function revokeWorkerMultisessionKey(event)" in js
    assert "workerMergeLoadedMultisessionKeys" in js
    assert "local-cache.load.start" in js
    assert "No active multi-session key to revoke." in js
    assert "Active multi-session key revoked in the local backend" in js
    assert "Multi-session key requested and marked active locally." not in js
    assert "workerRandomKeyId" not in js

    assert "workerRequestFaucet" in bindings
    assert "workerHubCreditForm" in bindings
    assert "workerHubCreditContract" not in bindings
    assert "workerHubCreditEscrowAddress" in bindings
    assert "workerHubCreditWalletBalance" in bindings
    assert "workerFundHubCredit" in bindings
    assert "workerCheckHubCreditBalance" in bindings
    assert "workerFaucetReadiness" in bindings
    assert "workerFaucetDisabledReason" in bindings
    assert "workerFaucetResultTx" in bindings
    assert "workerDisconnectWallet" in bindings
    assert "workerRequestMultisessionKey" in bindings
    assert "workerRevokeMultisessionKey" in bindings
    assert ".worker-bridge-card" in css
    assert ".worker-token-list" in css

    assert "not Hub-spendable" not in html
    assert "Hub-spendable" not in js


def test_worker_network_tabs_drive_selected_network_session() -> None:
    html = WORKER_HTML.read_text(encoding="utf-8")
    css = WORKER_CSS.read_text(encoding="utf-8")
    js = WORKER_JS.read_text(encoding="utf-8")
    bindings = WORKER_BINDINGS_JS.read_text(encoding="utf-8")
    dispatch = VIEWPORT_ROUTES.read_text(encoding="utf-8")
    energy_routes = VIEWPORT_ENERGY_ROUTES.read_text(encoding="utf-8")

    assert 'class="worker-card worker-auto-hub-card"' in html
    assert 'name="worker-auto-connect-network"' in html
    assert 'id="worker-auto-hub-status"' in html
    assert 'data-worker-network="mainnet"' in html
    assert 'data-worker-network="testnet"' in html
    assert 'data-worker-network="test"' in html
    assert 'data-worker-network="dev"' in html
    assert 'data-worker-network="none"' not in html
    assert html.index('id="worker-auto-hub-mainnet"') < html.index('id="worker-auto-hub-testnet"') < html.index('id="worker-auto-hub-test"') < html.index('id="worker-auto-hub-dev"')
    assert html.index('class="worker-card worker-auto-hub-card"') < html.index('class="worker-card worker-network-card"')
    assert 'id="worker-network-ring"' in html
    assert 'id="worker-network-work-now"' in html
    assert 'id="worker-work-now-dialog"' in html
    assert 'id="worker-work-now-finish"' in html
    assert 'id="worker-work-now-custom-minutes"' in html
    assert 'id="worker-runtime-activate"' not in html
    assert 'id="worker-runtime-stop"' not in html
    assert 'id="worker-runtime-accept-paid-jobs"' in html
    assert 'id="worker-runtime-availability-mode"' in html
    assert 'id="worker-runtime-policy"' in html
    assert 'id="worker-runtime-policy-reason"' in html
    assert 'id="worker-runtime-hub-availability"' in html
    assert 'id="worker-runtime-active-jobs"' in html
    assert 'id="worker-runtime-last-update"' in html
    assert 'id="worker-runtime-last-heartbeat"' in html
    assert 'id="worker-runtime-last-error"' in html
    assert 'id="worker-runtime-primary-status"' in html
    assert 'id="worker-runtime-primary-reason"' in html
    assert 'id="worker-runtime-primary-next"' in html
    assert 'id="worker-network-connect-wallet"' not in html
    assert "Network selection handles wallet connection" not in html
    assert 'id="worker-network-disconnect"' in html
    assert "Clear auto hub / Disconnect" in html
    assert "The automatic hub above is the only worker/requester target that auto-connects" in html
    assert 'id="worker-runtime-state-card"' in html
    assert 'id="worker-runtime-state-center"' in html
    assert html.index('class="worker-card worker-fleet-card"') < html.index('id="worker-runtime-state-card"')
    assert ".worker-runtime-state-card" in css
    assert ".worker-runtime-state-corner" in css
    assert "grid-column: 3;" in css
    assert "width: 322px;" in css
    assert "min-width: 322px;" in css
    assert "border: 0;" in css
    assert "workerRuntimeStateVisualModel" in js
    assert "workerRenderRuntimeStateCard" in js

    assert "workerAutoHubStatus" in bindings
    assert "workerAutoHubNetworkModes" in bindings
    assert "workerNetworkTabs" in bindings
    assert "workerNetworkRing" in bindings
    assert "workerNetworkWorkNow" in bindings
    assert "workerWorkNowDialog" in bindings
    assert "workerWorkNowFinish" in bindings
    assert "workerRuntimeActivate" not in bindings
    assert "workerRuntimeStop" not in bindings
    assert "workerRuntimeAcceptPaidJobs" in bindings
    assert "workerRuntimeAvailabilityMode" in bindings
    assert "workerRuntimePolicy" in bindings
    assert "workerRuntimePolicyReason" in bindings
    assert "workerRuntimeHubAvailability" in bindings
    assert "workerRuntimeActiveJobs" in bindings
    assert "workerRuntimeLastUpdate" in bindings
    assert "workerRuntimeLastHeartbeat" in bindings
    assert "workerRuntimeLastError" in bindings
    assert "workerRuntimePrimaryStatus" in bindings
    assert "workerRuntimePrimaryReason" in bindings
    assert "workerRuntimePrimaryNext" in bindings
    assert "workerRuntimeStateCard" in bindings
    assert "workerRuntimeStateCenter" in bindings
    assert "workerRuntimeStateFoot" in bindings
    assert "workerNetworkConnectWallet" not in bindings
    assert "workerFleetMainnet" in bindings

    assert ".worker-network-surface" in css
    assert ".worker-auto-hub-card" in css
    assert ".worker-auto-hub-network-mode" in css
    assert ".worker-auto-hub-card .worker-switch.is-selected" in css
    assert ".worker-network-tab" not in css

    assert "WORKER_NETWORK_ORDER = [\"mainnet\", \"testnet\", \"test\", \"dev\"]" in js
    assert 'WORKER_NETWORK_NONE = "none"' in js
    assert '"/api/applications/worker/network-session"' in js
    assert '"/api/applications/worker/work-now"' in js
    assert '"/api/applications/worker/runtime-status"' in js
    assert '"/api/applications/worker/runtime-sync"' in js
    assert "workerLoadNetworkSessionFromBackend" in js
    assert "workerSyncRuntime" in js
    assert "workerRuntimePhaseLabel" in js
    assert "workerRuntimePrimaryDisplay" in js
    assert "workerRuntimePolicyPayload" in js
    assert "workerRuntimeSupervisorFoot" in js
    assert "workerRuntimeSupervisorPayload" in js
    assert "Backend heartbeat active" in js
    assert "Backend heartbeat stale." in js
    assert "supervisor: data.supervisor" in js
    assert "Worker registration has not been submitted to the Hub." in js
    assert "Work now" in js
    assert "Retry Hub Registration" not in js
    assert "Submitted saved" not in js
    assert "const retryingHubRegistration" not in js
    assert "Worker has not been registered with the Hub." in js
    assert "workerSelectNetwork" in js
    assert "workerAutoConnectNetworkFromForm" in js
    assert "workerSetAutoConnectNetwork" in js
    assert "openWorkerWorkNowDialog" in js
    assert "buildWorkerNetworkRegistrationPayload" in js
    assert "WORKER_CONNECT_ORDER_FAR_FUTURE_EXPIRES_AT" not in js
    assert "main_computer_worker_connect_order" not in js
    assert "signer.signMessage(message)" not in js
    assert "Date.now() + 10 * 60 * 1000" not in js
    assert "workerSelectedWalletChainIdHex" in js
    assert "workerSelectedWalletRpcUrl" in js
    assert "workerNetworkWalletConnectedToSelected" in js
    assert "workerSelectNetworkAndConnectWallet" in js
    assert "workerDisconnectSelectedNetworkAndWallet" in js
    assert "Hub reachable · wallet required" in js
    assert "Hub reachable · wallet ready" in js
    assert "Hub session offline" in js
    assert "Reaching hub" in js
    assert "Hub unreachable" in js
    assert "Retry Hub" in js
    assert "Worker setup incomplete" in js
    assert "Worker runtime connected" in js
    assert "Active Hub Session" in html
    assert "Hub session" in html
    assert "Connect your wallet or load an active saved worker multi-session key before completing Worker setup." in js
    assert "workerNetworkConnectWallet" not in js
    assert "workerNetworkWorkNow.disabled = workerNetworkWorkNowInFlight || workerMultisessionInFlight || (!workerWorkNowOverrideActive() && !workerNetworkCanWorkNow())" in js
    assert "Work now" in js
    assert "Working now ·" in js
    assert "Finish after current request" in html
    assert "work-now-no-active-key" in js
    assert "No active multi-session key is loaded for this Hub. Signing a fresh key request before worker registration…" in js
    assert "function workerNetworkAuthorizedWalletAddress" in js
    assert "allowSelectedHubFallback: true" in js
    assert "workerNetworkBrowserWalletConnectedToSelected" in js
    assert "work-now-cached-key" in js
    assert "Connect the matching wallet or load an active saved worker multi-session key before using Work now." in js
    can_start_body = js[js.index("function workerNetworkCanWorkNow()"):js.index("function workerNetworkSetText", js.index("function workerNetworkCanWorkNow()"))]
    assert "Boolean(workerActiveMultisessionKey())" not in can_start_body
    assert "workerNetworkAuthorizedWalletAddress()" in can_start_body
    assert "!workerMultisessionInFlight" in can_start_body
    assert "workerRuntimeActivate" not in js
    assert "workerRuntimeStop" not in js
    assert "The backend supervisor keeps the worker runtime connected while Accept Paid Jobs and local policy allow it." in js
    assert "workerRuntimeShouldSync" in js
    assert "workerNetworkWalletConnectedToSelected()" in js

    assert "WORKER_STATUS_MESSAGE_MAX_LENGTH = 260" in js
    assert "function workerSetSaveStatus" in js
    assert "function workerUserFacingWalletErrorMessage" in js
    assert "Wallet signature request was rejected." in js
    assert "Worker connect order signing failed: ${error.message || error}" not in js
    assert "#worker-save-status" in css
    assert "Keep wallet/provider errors from widening the worker surface." in css
    assert "overflow-wrap: anywhere" in css
    assert "word-break: break-word" in css

    assert '"/api/applications/worker/network-session"' in dispatch
    assert "self._handle_worker_network_session_load()" in dispatch
    assert "self._handle_worker_network_session_select()" in dispatch
    assert '"/api/applications/worker/work-now"' in dispatch
    assert "self._handle_worker_network_work_now()" in dispatch
    assert '"/api/applications/worker/runtime-status"' in dispatch
    assert "self._handle_worker_runtime_status()" in dispatch
    assert '"/api/applications/worker/runtime-sync"' in dispatch
    assert "self._handle_worker_runtime_sync()" in dispatch

    assert "load_hub_network_registry" in energy_routes
    assert "def _handle_worker_network_session_load" in energy_routes
    assert "def _handle_worker_network_session_select" in energy_routes
    assert "def _handle_worker_network_work_now" in energy_routes
    assert "def _handle_worker_runtime_sync" in energy_routes
    assert "def _worker_runtime_policy" in energy_routes
    assert "windows_quser_v1" in energy_routes
    assert '"/api/hub/v1/workers/heartbeat"' not in energy_routes
    assert '_WorkerHubLiveSessionClient.endpoint_path' in energy_routes
    assert '"mainnet", "testnet", "test", "dev"' in energy_routes
    assert '"selectedNetwork": selected_network' in energy_routes
    assert '"workerAutoConnectNetwork": auto_connect_network' in energy_routes
    assert '"workerRequestedRing": requested_ring' in energy_routes
    assert 'auto_connect_network = text(' in energy_routes
    assert 'settings.get("workerAutoConnectNetwork", settings.get("worker_auto_connect_network"))' in energy_routes
    assert 'requested_ring = text(settings.get("workerRequestedRing", settings.get("worker_requested_ring")), "3")' in energy_routes
    assert 'if requested_ring not in {"0", "1", "2", "3"}:' in energy_routes
    assert '{"ring": "3", "label": "Ring 3 - Public untrusted", "description": "public untrusted workers"}' in energy_routes
    assert 'raise ValueError("Worker ring must be one of 0, 1, 2, or 3.")' in energy_routes

    # Cloudflare rejects bare Python urllib requests to the public Hub with 403/1010.
    # Worker Hub probes must send an explicit worker User-Agent and JSON Accept header.
    assert "def _hub_json_request_headers" in energy_routes
    assert '"User-Agent": "MainComputerWorker/0.1"' in energy_routes
    assert '"Accept": "application/json"' in energy_routes
    assert 'headers=self._hub_json_request_headers()' in energy_routes
    assert 'urlopen(self._clean_hub_url(hub_url) + "/api/hub/status"' not in energy_routes


def test_worker_wallet_connect_and_disconnect_use_always_disconnect_cycle() -> None:
    html = WORKER_HTML.read_text(encoding="utf-8")
    js = WORKER_JS.read_text(encoding="utf-8")
    bindings = WORKER_BINDINGS_JS.read_text(encoding="utf-8")

    assert 'id="worker-connect-wallet"' in html
    assert 'id="worker-disconnect-wallet"' in html
    assert "workerConnectWallet" in bindings
    assert "workerDisconnectWallet" in bindings

    assert "async function connectWorkerPrimaryWallet" in js
    assert "async function disconnectWorkerPrimaryWallet" in js
    assert "async function workerGetEthers" in js
    assert "async function workerReadWalletProviderSnapshot" in js
    assert "async function workerEnsureDevWalletChain" in js
    bridge = js.split("function initWorkerWalletOnly()", 1)[1].split("function workerWalletOnlyContextVerified()", 1)[0]
    assert 'bind(workerConnectWallet, "click", connectWorkerPrimaryWallet)' in bridge
    assert 'bind(workerDisconnectWallet, "click", disconnectWorkerPrimaryWallet)' in bridge
    assert 'node.addEventListener(event, handler)' in bridge
    assert 'node.dataset.workerWalletBound = "true"' in bridge
    assert "workerWalletNextOperation()" in js
    assert "workerWalletOperationIsCurrent(token)" in js
    assert "connect.ethers.requestAccounts.start" in js
    assert "connect.ethers.requestAccounts.resolved" in js
    assert "provider.selected" in js
    assert "connect.finalized.connected" in js
    assert "async function workerHydrateConnectedWalletFromProvider" in js
    assert "function workerSchedulePassiveWalletHydration" in js
    assert 'workerSchedulePassiveWalletHydration("mcel-wallet-page-load")' in bridge
    assert "WORKER_WALLET_PASSIVE_HYDRATION_RETRY_DELAYS_MS" in js
    assert "provider.passiveHydrate.schedule" in js
    assert "provider.passiveHydrate.attempt" in js
    assert "workerReadGrantedWalletProviderSnapshot" in js
    assert '"eth_accounts"' in js
    assert '"metamask_getProviderState"' in js
    assert '"eth_blockNumber"' in js
    assert "workerWalletMetadataNeedsRpcRepair" in js
    assert "workerProveInjectedProviderRpc" in js
    assert "workerProveInjectedProviderRpcWithBackoff" in js
    assert "workerRequestDevWalletChainUpdate" in js
    assert "WORKER_METAMASK_RPC_BACKOFF_TIMEOUT_MS = 75000" in js
    assert "WORKER_METAMASK_RPC_BACKOFF_POLL_MS = 3000" in js
    assert 'WORKER_DEV_CHAIN_CURRENCY_SYMBOL = "MCXLAG"' in js
    assert 'WORKER_DEV_CHAIN_LEGACY_REPAIR_CURRENCY_SYMBOL = "ENG"' in js
    assert "workerWalletIsNativeCurrencySymbolMismatch" in js
    assert "workerWalletIsUnknownChainSwitchError" in js
    assert "connect.ethers.switchChain.unknownChain" in js
    assert "connect.ethers.switchChain.done" in js
    assert "preferSwitchFirst" in js
    assert "connect.wallet.addChain.symbolMismatchFallback" in js
    assert "canonical-mcxlag" in js
    assert "legacy-symbol-rpc-repair" in js
    assert "provider.hydrate.rpc-needs-repair" in js
    assert "provider.hydrate.networkPreflight.start" in js
    assert "provider.hydrate.networkPreflight.done" in js
    assert "{probeRpc: true, reason: `hydrate-${reason}`}" in js
    assert "connect.wallet.networkPreflight.start" in js
    assert "connect.wallet.rpcProof.done" in js
    assert "connect.wallet.rpcProof.backoffWait" in js
    assert "connect.wallet.rpcProof.backoffCleared" in js
    assert "connect.wallet.postAccountPreflight.reused" in js
    assert "connect.wallet.postAccountPreflight.wait" in js
    assert "connect.wallet.postAccountPreflight.recheck" in js
    assert "workerReuseSatisfiedWalletNetworkPreflight" in js
    assert "workerFinalizeWalletNetworkAfterAccount" in js
    assert "WORKER_POST_ACCOUNT_PREFLIGHT_REUSE_TIMEOUT_MS = 3000" in js
    assert "WORKER_POST_ACCOUNT_PREFLIGHT_REUSE_POLL_MS = 150" in js
    assert "workerWalletIsRpcEndpointBackoff" in js
    assert "workerWalletRpcBackoffMessage" in js
    assert "async function workerBrowserProviderSend" in js
    assert "browserProvider.send(method, params)" in js
    assert "workerInjectedProviderRequest" not in js
    assert "injectedProvider.request" not in js
    assert "funding-preflight" in js
    assert "provider.hydrate.start" in js
    assert "provider.hydrate.connected" in js
    assert "provider.hydrate.no-account" in js
    assert "workerLoadMultisessionKeysForWallet(address, reason)" in js
    assert "disconnect.ethers.revokePermissions.start" in js
    assert "disconnect.done" in js
    assert "provider.accountsChanged.refresh" in js
    assert "provider.chainChanged.refresh" in js
    assert "Force Disconnect / Reset" in js
    assert "Local state cleared. If a wallet popup is still pending, close it manually." in js
    assert "Wallet accepted. Verifying signer and selected worker network with ethers." in js
    assert "Select Mainnet, Testnet, Test, or Dev before connecting the worker wallet." in js

    connect_start = js.index("async function connectWorkerPrimaryWallet")
    connect_end = js.index("async function disconnectWorkerPrimaryWallet")
    connect_body = js[connect_start:connect_end]
    assert connect_body.index("connect.ethers.requestAccounts.resolved") < connect_body.index("workerFinalizeWalletNetworkAfterAccount")
    assert "preAccountNetwork" in connect_body
    assert "connect-post-account" not in connect_body

    request_update_start = js.index("async function workerRequestDevWalletChainUpdate")
    rebuild_start = js.index("function workerRebuildWalletBrowserProvider")
    request_update_body = js[request_update_start:rebuild_start]
    assert request_update_body.index("if (preferSwitchFirst)") < request_update_body.index("requestSelectedChainUpdate(workerSelectedWalletChainParams()")
    assert request_update_body.index('"wallet_switchEthereumChain"') < request_update_body.index('"wallet_addEthereumChain"')
    assert "workerWalletIsUnknownChainSwitchError" in request_update_body

    ensure_start = js.index("async function workerEnsureDevWalletChain")
    reuse_start = js.index("async function workerReuseSatisfiedWalletNetworkPreflight")
    ensure_body = js[ensure_start:reuse_start]
    assert "metadata.chainId && metadata.chainId !== expectedChainId && !opts.forceUpdate" in ensure_body
    assert "{preferSwitchFirst}" in ensure_body

    finalize_start = js.index("async function workerFinalizeWalletNetworkAfterAccount")
    refresh_start = js.index("async function workerRefreshWalletFromProvider")
    finalize_body = js[finalize_start:refresh_start]
    assert finalize_body.index("workerReuseSatisfiedWalletNetworkPreflight") < finalize_body.index("workerEnsureDevWalletChain")
    assert '"connect-post-account"' in finalize_body

    hydrate_start = js.index("async function workerHydrateConnectedWalletFromProvider")
    connect_start = js.index("async function connectWorkerPrimaryWallet")
    hydrate_body = js[hydrate_start:connect_start]
    assert "eth_requestAccounts" not in hydrate_body
    assert hydrate_body.index("provider.hydrate.rpc-needs-repair") < hydrate_body.index("provider.hydrate.networkPreflight.start")
    assert hydrate_body.index("provider.hydrate.networkPreflight.start") < hydrate_body.index("workerEnsureDevWalletChain")
    assert hydrate_body.index("workerEnsureDevWalletChain") < hydrate_body.index("provider.hydrate.connected")

    required_provider_calls = [
        "ethers.BrowserProvider",
        "eth_requestAccounts",
        "wallet_revokePermissions",
        "wallet_switchEthereumChain",
        "wallet_addEthereumChain",
        "eip6963:requestProvider",
    ]
    for token in required_provider_calls:
        assert token in js

    forbidden = [
        "window.ethereum.request",
        "wallet_requestPermissions",
        "Verify / Finalize",
        "document.hasFocus",
        "window.addEventListener(\"focus\"",
        "window.addEventListener(\"blur\"",
        "Wallet connect and disconnect calls are intentionally removed",
        "observed-only",
        "workerWaitForStableWalletProvider",
    ]
    for token in forbidden:
        assert token not in js

    assert "multisessionKeys: _serverSideMultisessionKeys" in js
    assert "activeMultisessionKeyId: _serverSideActiveMultisessionKeyId" in js
    assert "workerSetPrimaryWalletState" in js

def test_worker_start_replaces_inactive_saved_multisession_key_before_retry() -> None:
    js = WORKER_JS.read_text(encoding="utf-8")
    energy_routes = VIEWPORT_ENERGY_ROUTES.read_text(encoding="utf-8")

    assert "function workerIsInactiveMultisessionKeyError(error)" in js
    assert 'text.includes("saved multi-session key")' in js
    assert 'text.includes("not active")' in js
    assert "function workerMarkMultisessionKeyInactiveOnHub" in js
    assert 'status: "inactive_on_hub"' in js
    assert "async function workerRequestReplacementMultisessionKeyForStart" in js
    assert "requestMultiSessionKeySignature" in js
    assert '"hub-reported-saved-key-inactive"' in js
    assert '"work-now-no-active-key"' in js
    assert "async function workerSubmitNetworkWorkNow" in js
    assert "workerIsInactiveMultisessionKeyError(error)" in js
    assert "workerRequestReplacementMultisessionKeyForStart" in js
    assert "data = await workerSubmitNetworkWorkNow({durationSeconds: duration, activeMultisessionKey});" in js

    stale_detector = js.index("workerIsInactiveMultisessionKeyError(error)")
    replacement_request = js.index("workerRequestReplacementMultisessionKeyForStart", stale_detector)
    retry_submit = js.index("data = await workerSubmitNetworkWorkNow({durationSeconds: duration, activeMultisessionKey});", replacement_request)
    assert stale_detector < replacement_request < retry_submit

    assert "def _mark_worker_multisession_key_inactive_on_hub" in energy_routes
    assert 'record["status"] = "inactive_on_hub"' in energy_routes
    assert "self._mark_worker_multisession_key_inactive_on_hub(" in energy_routes
