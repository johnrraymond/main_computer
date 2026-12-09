"""MCA09A: enrollment is not certification or physical retirement."""
from pathlib import Path
import json
from main_computer.mcel_application_authority import audit
from main_computer.mcel_wallet_application import compile_wallet_application
from tools.mcel_requirements_registry import build_registry, build_lab_payload
from tools.mcel_sanity_check import _extract_browser_payload, _normalise_payload_for_freshness

ROOT = Path(__file__).resolve().parents[1]


def test_wallet_canonical_surface_and_mandatory_enrollment():
    ir, _ = compile_wallet_application(ROOT)
    assert ir['application']['appId'] == 'wallet'
    assert [surface['id'] for surface in ir['surfaces']] == ['surface:wallet.wallet']
    report = audit(ROOT)
    assert not [finding for finding in report['findings'] if finding['appId'] == 'wallet']
    bindings = json.loads((ROOT / 'main_computer/mcel_acceptance_bindings.json').read_text(encoding='utf-8'))['bindings']
    binding = next(b for b in bindings if b['id'] == 'wallet.binding.acceptance.canonical-treasury')
    assert binding['appId'] == 'wallet'
    assert all((ROOT / selector).is_file() for selector in binding['selectors'])


def test_wallet_requirements_projection_is_source_derived():
    registry = build_registry(ROOT)
    assert registry.valid
    actual = _extract_browser_payload((ROOT / 'main_computer/web/applications/scripts/mcel-requirements-registry.js').read_text(encoding='utf-8'))
    expected = build_lab_payload(registry)
    for key in ('app_contracts', 'app_comparison_seeds'):
        assert actual[key]['wallet'] == expected[key]['wallet']
    contract = actual['app_contracts']['wallet']
    assert contract['current_runtime_status'] == 'scope-limited-semantic-runtime'
    assert contract['contract_complete'] is False
