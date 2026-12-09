"""Worker destination page split: SLH is not a blockchain marketplace network.

P1 deliberately does not perform enrollment. The SLH Worker Bank remains the
source of truth for enrolled and connected Workers.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json
import re
import shutil
import subprocess

import pytest

from main_computer.viewport_routes_energy import ViewportEnergyRoutesMixin

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / 'main_computer/web/applications/scripts/mcel-marketplace-worker.js').read_text(encoding='utf-8')


class WorkerViewport(ViewportEnergyRoutesMixin):
    def __init__(self, root: Path):
        self.server = SimpleNamespace(
            debug_root=root,
            config=SimpleNamespace(hub_url='http://127.0.0.1:8871', hub_network='dev', model='sample', hub_timeout_s=1),
            signal=lambda *a, **kw: None,
        )
        self.response = None
        self.request = {}
        self.reasons = []

    def _worker_ui_client_is_local(self):
        return True

    def _read_json(self):
        return dict(self.request)

    def _send_json(self, response, **_kwargs):
        self.response = response

    def _kick_worker_runtime_supervisor(self, reason):
        self.reasons.append(reason)


def test_backend_accepts_slh_as_destination_without_marketplace_profile(tmp_path, monkeypatch):
    view = WorkerViewport(tmp_path)
    # No Stable Hub probe, external HTTP request, wallet operation or enrollment
    # is allowed merely to display the unconfigured SLH destination.
    monkeypatch.setattr(view, '_fetch_hub_status', lambda *_a, **_kw: pytest.fail('SLH is not a Stable Hub'))
    view.request = {'network': 'slh', 'requested_ring': '3'}
    view._handle_worker_network_session_select()
    assert view.response['ok'] is True
    session = view.response['session']
    assert session['selected_network'] == 'slh'
    assert session['profile']['kind'] == 'managed-slh'
    assert session['connection_status'] == 'setup'
    assert 'SLH Worker device setup is incomplete' in session['connection_error']
    assert session['profile']['hub_url'] == ''
    saved = view._load_worker_settings()
    assert saved['selectedNetwork'] == saved['workerAutoConnectNetwork'] == 'slh'
    assert 'worker-network-select' in view.reasons


def test_slh_mode_preserves_inactive_marketplace_preferences(tmp_path, monkeypatch):
    view = WorkerViewport(tmp_path)
    original = view._save_worker_settings({'settings': {
        'selectedNetwork': 'dev', 'workerAutoConnectNetwork': 'dev',
        'sellerCreditsPerToken': '0.003', 'sellerTargetTokens': 512,
        'remoteMode': 'never', 'remoteEnabled': False,
        'models': 'gemma4:26b', 'workerRequestedRing': '2',
    }})
    monkeypatch.setattr(view, '_fetch_hub_status', lambda *_a, **_kw: pytest.fail('unexpected Hub probe'))
    view.request = {'network': 'slh', 'requested_ring': '2'}
    view._handle_worker_network_session_select()
    assert view.response['ok'] is True
    saved = view._load_worker_settings()
    for key in ('sellerCreditsPerToken', 'sellerTargetTokens', 'remoteMode', 'remoteEnabled', 'models'):
        assert saved[key] == original[key], key
    assert saved['selectedNetwork'] == 'slh'


def test_configured_slh_does_not_claim_enrollment_from_saved_url(tmp_path, monkeypatch):
    view = WorkerViewport(tmp_path)
    monkeypatch.setattr(view, '_fetch_hub_status', lambda *_a, **_kw: pytest.fail('SLH is not a Stable Hub'))
    saved = view._save_worker_settings({'settings': {
        'selectedNetwork': 'slh', 'workerAutoConnectNetwork': 'slh',
        'managedSLHUrl': 'https://localhost:8897',
        'managedSLHDeviceId': 'known-device',
        'managedSLHFingerprint': 'a'*64,
        'managedSLHIdentityDir': str(tmp_path / 'device'),
        'sellerEnabled': True,
    }})
    session = view._worker_network_session_payload(saved, check_hub=True)['session']
    assert session['selected_network'] == 'slh'
    assert session['connection_status'] != 'connected'
    assert 'Verify Worker enrollment' in session['connection_error']
    assert session['profile']['hub_url'] == 'https://localhost:8897'


def test_existing_marketplace_profiles_and_wallet_selection_remain_unchanged(tmp_path):
    view = WorkerViewport(tmp_path)
    assert view._worker_network_order() == ['mainnet', 'testnet', 'test', 'dev']
    assert view._normalize_worker_network_key('slh') == 'slh'
    assert view._normalize_worker_network_key('none') == 'none'
    assert view._worker_network_profile_hub_url('dev') == 'http://127.0.0.1:8871'
    assert view._worker_network_profile_hub_url('mainnet') == 'https://mainnet-hub.greatlibrary.io'
    assert view._worker_network_profile_hub_url('slh') == ''


def test_canonical_slh_destination_is_separate_from_wallet_controls():
    from main_computer.mcel_worker_application import compile_worker_application, render_worker_page
    ir, _ = compile_worker_application(ROOT)
    ids = {item['id'] for item in ir['intents']}
    assert {'intent:choose-network', 'intent:save-slh-target', 'intent:request-enrollment'} <= ids
    html = render_worker_page(ROOT, canonical=True)
    assert 'id="worker-slh-panel"' not in html
    assert 'function workerSelectNetworkAndConnectWallet(' not in JS
    assert 'function workerRenderDestinationMode(' not in JS
    assert 'const WORKER_DESTINATIONS = [...WORKER_NETWORK_ORDER, "slh"];' in JS
    assert '["mainnet","testnet","test","dev"].includes(choice)' in html
    # Actual radio selection, no wallet launch, and conditional visibility are
    # exercised through the canonical UI in test_mcel_worker_hub_navigation.py
    # and test_mcel_worker_wallet_compat.py, not a synthetic retired SPA.
