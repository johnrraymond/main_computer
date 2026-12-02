from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
WORKER_HTML = REPO_ROOT / "main_computer" / "web" / "applications" / "apps" / "worker-wallet-compat.html"
WORKER_CSS = REPO_ROOT / "main_computer" / "web" / "applications" / "styles" / "mcel-worker-wallet.css"
WORKER_JS = REPO_ROOT / "main_computer" / "web" / "applications" / "scripts" / "mcel-marketplace-worker.js"
WORKER_BINDINGS_JS = REPO_ROOT / "main_computer" / "web" / "applications" / "scripts" / "dom-bindings" / "mcel-worker-wallet-bindings.js"
VIEWPORT_ROUTES = REPO_ROOT / "main_computer" / "viewport_route_dispatch.py"
VIEWPORT_ENERGY_ROUTES = REPO_ROOT / "main_computer" / "viewport_routes_energy.py"


def test_worker_app_keeps_buy_and_sell_concerns_in_one_clear_worker_surface() -> None:
    from main_computer.mcel_worker_application import compile_worker_application, render_worker_page
    ir, _ = compile_worker_application(REPO_ROOT)
    intents = {intent['id']: intent for intent in ir['intents']}
    assert {'intent:save-seller', 'intent:save-requester', 'intent:register-offer',
            'intent:choose-network', 'intent:save-policy'} <= intents.keys()
    for name in ('save-seller', 'save-requester', 'register-offer', 'save-policy'):
        assert intents['intent:' + name]['confirmationRequired'] is True
    html = render_worker_page(REPO_ROOT, canonical=True)
    assert 'id="worker-app"' not in html
    assert 'id="worker-sell-work"' not in html
    assert 'id="worker-use-remote-workers"' not in html
    assert 'data-mcel-worker-phase="promoted"' in html
    js = WORKER_JS.read_text(encoding='utf-8')
    assert 'function bindWorkerAutosaveSetting(' not in js
    assert 'function workerStartSettingsPolling(' not in js
    assert 'function renderWorkerNetworkSurface(' not in js
    energy_routes = VIEWPORT_ENERGY_ROUTES.read_text(encoding='utf-8')
    assert "collect_windows_user_activity" in energy_routes
    assert "_worker_local_ai_capacity_snapshot" in energy_routes
    assert "Only when totally idle is selected" in energy_routes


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
    assert '"register-offer"' in (REPO_ROOT / "mcel_apps/worker/application.js").read_text(encoding="utf-8")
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
    bridge_card_end = len(html)
    bridge_card_start = html.index('id="worker-hub-credit-card"')
    bridge_slice = html[bridge_card_start:bridge_card_end]
    assert "Recovery Methods" not in bridge_slice
    assert "Multi-session Key" not in bridge_slice
    assert "Request 1 local dev-chain credit" in html
    assert "Request Faucet Funds" in html
    assert "verified ethers wallet state" in html
    assert '"/api/xlag/dev/faucet"' in js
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
    from main_computer.mcel_worker_application import compile_worker_application
    ir, _ = compile_worker_application(REPO_ROOT)
    ids = {item['id'] for item in ir['intents']}
    assert {'intent:choose-network', 'intent:commit-hub-choice', 'intent:select-destination',
            'intent:disconnect', 'intent:work-now', 'intent:finish-work-now'} <= ids
    js = WORKER_JS.read_text(encoding='utf-8')
    css = WORKER_CSS.read_text(encoding='utf-8')
    dispatch = VIEWPORT_ROUTES.read_text(encoding='utf-8')
    energy_routes = VIEWPORT_ENERGY_ROUTES.read_text(encoding='utf-8')
    assert 'function workerSelectNetworkAndConnectWallet(' not in js
    assert 'function workerStartRuntimeSync(' not in js
    assert 'function workerRenderDestinationMode(' not in js
    assert 'WORKER_NETWORK_ORDER = ["mainnet", "testnet", "test", "dev"]' in js
    assert 'WORKER_NETWORK_NONE = "none"' in js
    assert 'function workerNetworkAuthorizedWalletAddress' in js
    assert 'allowSelectedHubFallback: true' in js
    assert 'workerNetworkBrowserWalletConnectedToSelected' in js
    assert 'work-now-cached-key' in js
    assert 'work-now-no-active-key' in js
    assert 'workerNetworkWalletConnectedToSelected()' in js
    assert 'WORKER_STATUS_MESSAGE_MAX_LENGTH = 260' in js
    assert 'function workerSetSaveStatus' in js
    assert 'function workerUserFacingWalletErrorMessage' in js
    assert 'Wallet signature request was rejected.' in js
    assert '#worker-save-status' in css
    assert 'overflow-wrap: anywhere' in css
    assert 'word-break: break-word' in css
    can_start_body = js[js.index('function workerNetworkCanWorkNow()'):js.index('function workerApplyNetworkPayload', js.index('function workerNetworkCanWorkNow()'))]
    assert 'Boolean(workerActiveMultisessionKey())' not in can_start_body
    assert 'workerNetworkAuthorizedWalletAddress()' in can_start_body
    assert '!workerMultisessionInFlight' in can_start_body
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
