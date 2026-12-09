"""Canonical Wallet routing and surviving shared signing/backend contracts."""
from pathlib import Path
from main_computer.mcel_wallet_application import compile_wallet_application, render_wallet_page
from main_computer.mcel_worker_application import render_worker_page
ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "main_computer/web/applications"
VIEWPORT_ROUTE_DISPATCH = ROOT / "main_computer/viewport_route_dispatch.py"
VIEWPORT_ROUTES_ENERGY = ROOT / "main_computer/viewport_routes_energy.py"


def test_wallet_app_is_registered_as_a_standalone_application():
    shell = (WEB.parent / "applications.html").read_text(encoding="utf-8")
    routing = (WEB / "scripts/app-routing.js").read_text(encoding="utf-8")
    bindings = (WEB / "scripts/dom-bindings.js").read_text(encoding="utf-8")
    assert 'href="/applications/wallet" data-app="wallet"' in shell
    assert '"wallet"' in routing.split('const semanticCanonicalApps = new Set(', 1)[1].split(');', 1)[0]
    assert 'window.location.assign(applicationPath(normalizedApp))' in routing
    assert 'initWalletApp' not in routing and 'walletApp.style' not in routing
    for retired in ('apps/wallet.html', 'styles/wallet.css', 'scripts/wallet.js', 'scripts/dom-bindings/wallet.js'):
        assert not (WEB / retired).exists(), retired
        assert '@include applications/' + retired not in shell + bindings
    assert shell.count('ethers@6.16.0/dist/ethers.umd.min.js') == 1  # MCEL Lab dependency


def test_desktop_wallet_selection_navigates_without_legacy_mount():
    import shutil
    import subprocess
    import pytest
    node = shutil.which('node')
    if not node:
        pytest.skip('Node is required to exercise the desktop navigation')
    scripts = WEB / 'scripts'
    probe = r"""
const fs = require('fs'), vm = require('vm'), assert = require('node:assert/strict');
const path = require('path');
const routes = fs.readFileSync(path.join(process.argv[1], 'app-routing.js'), 'utf8');
const nav = fs.readFileSync(path.join(process.argv[1], 'dom-bindings/navigation.js'), 'utf8');
const targets = [];
const context = vm.createContext({document:{querySelector:()=>null}, window:{location:{pathname:'/applications', assign:p=>targets.push(p)}}});
// Run the real navigation and setActiveApp definitions, but not the unrelated shell startup.
const end = routes.indexOf('    ensureApplicationWidgets();', routes.indexOf('function setActiveApp('));
assert.ok(end > 0);
vm.runInContext(nav, context);
vm.runInContext(routes.slice(0,end) + '\nsetActiveApp("wallet");', context);
assert.deepEqual(targets,['/applications/wallet']);
"""
    completed = subprocess.run([node, '-e', probe, str(scripts)], capture_output=True, text=True, timeout=15)
    assert completed.returncode == 0, completed.stderr


def test_wallet_ui_is_canonical_treasury_without_retired_admin_panels():
    ir, _ = compile_wallet_application(ROOT)
    assert ir['application']['appId'] == 'wallet'
    page = render_wallet_page(ROOT)
    assert 'McelSemanticWalletPorts.create' in page
    assert 'wallet-agent-credit-form' not in page and 'wallet-dns-control-form' not in page
    assert 'function initWalletApp(' not in page
    assert 'walletAppState' not in page
    assert next(s for s in ir['states'] if s['id'] == 'state:view')['schema']['enum'] == [
        'portfolio', 'wallet-details', 'transfer', 'organization-slh', 'history']


def test_worker_uses_dom_independent_signing_library():
    source = (WEB / 'scripts/mcel-wallet-msk-signing.js').read_text(encoding='utf-8')
    assert 'window.MainComputerWalletLibrary =' in source
    assert 'requestMultiSessionKeySignature' in source and 'revokeMultiSessionKeySignature' in source
    for forbidden in ('document.', 'fetch(', 'wallet_switchEthereumChain', 'wallet_addEthereumChain',
                      'wallet_revokePermissions', 'initWalletApp', 'walletAppState', 'walletAgentCredit', 'walletDnsControl'):
        assert forbidden not in source
    page = render_worker_page(ROOT, canonical=True)
    assert source.strip() in page
    assert 'function initWorkerWalletAuthority()' in page
    assert 'function initWalletApp(' not in page


def test_wallet_agent_credit_grant_api_contract_is_routed_to_hub_admin_issue() -> None:
    dispatch = VIEWPORT_ROUTE_DISPATCH.read_text(encoding="utf-8")
    energy = VIEWPORT_ROUTES_ENERGY.read_text(encoding="utf-8")

    assert 'route_path == "/api/applications/wallet/agent-credit-grants"' in dispatch
    assert "self._handle_wallet_agent_credit_grants_load()" in dispatch
    assert "self._handle_wallet_agent_credit_grant_create()" in dispatch

    assert "def _handle_wallet_agent_credit_grants_load" in energy
    assert "def _handle_wallet_agent_credit_grant_create" in energy
    assert "def _post_wallet_agent_credit_grant_to_hub" in energy
    assert '"/api/hub/v1/credits/admin/issue"' in energy
    assert '"source": "wallet_agent_credit_grant"' in energy
    assert '"agent_credit_grant": True' in energy
    assert "credits must be between 1 and 100" in energy


def test_wallet_dns_control_profile_api_contract_supports_cloudflare_and_self_hosted_dns() -> None:
    dispatch = VIEWPORT_ROUTE_DISPATCH.read_text(encoding="utf-8")
    energy = VIEWPORT_ROUTES_ENERGY.read_text(encoding="utf-8")

    assert 'route_path == "/api/applications/wallet/dns-control"' in dispatch
    assert "self._handle_wallet_dns_control_profiles_load()" in dispatch
    assert "self._handle_wallet_dns_control_profile_save()" in dispatch

    assert "def _handle_wallet_dns_control_profiles_load" in energy
    assert "def _handle_wallet_dns_control_profile_save" in energy
    assert "wallet_dns_control_profiles.json" in energy
    assert "provider_mode must be either cloudflare or self-hosted" in energy
    assert '"cloudflare_dns_records"' in energy
    assert '"self_hosted_authoritative_zone"' in energy
    assert '"wallet_owned_dns_profile"' in energy
    assert "Store provider API tokens outside the browser" in energy
    assert "self-hosted DNS requires nameserver_host or admin_url" in energy
