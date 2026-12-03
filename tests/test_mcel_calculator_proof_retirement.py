"""Do not confuse retired host-bound proof with canonical Calculator evidence."""
from pathlib import Path
import pytest
from main_computer import mcel_calculator_browser_observation as browser
from main_computer import mcel_calculator_candidate_evidence as evidence
from main_computer import mcel_calculator_candidate_projection as projection
from main_computer import mcel_calculator_ir_native_proof as proof
from main_computer import mcel_calculator_parity as parity
from main_computer import mcel_host_bound_browser_observation as generic
from main_computer.mcel_app_authoring_profiles import (
    AppAuthoringProfileError, get_app_authoring_profile, registered_app_authoring_profiles,
)
from tools import mcel_cleanup_acceptance as cleanup
ROOT = Path(__file__).resolve().parents[1]


def test_obsolete_observer_refuses_before_io(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('retired observer attempted I/O')
    monkeypatch.setattr(generic, 'build_repository_provenance', forbidden)
    monkeypatch.setattr(generic, '_run_playwright', forbidden)
    profile = browser.CALCULATOR_BROWSER_OBSERVATION_PROFILE
    assert not profile.script_paths
    for require_browser in (False, True):
        with pytest.raises(generic.HostBoundBrowserObservationError, match='CALCULATOR_LEGACY_PROOF_RETIRED'):
            generic.run_host_bound_browser_observation(profile, repo_root=tmp_path, require_browser=require_browser)
        with pytest.raises(browser.CalculatorBrowserObservationError, match='CALCULATOR_LEGACY_PROOF_RETIRED'):
            browser.run_calculator_browser_observation(repo_root=tmp_path, require_browser=require_browser)
    assert not list(tmp_path.iterdir())


def test_legacy_projection_cannot_write(tmp_path):
    with pytest.raises(RuntimeError, match='CALCULATOR_LEGACY_PROOF_RETIRED'):
        projection.project_calculator_candidate(candidate_root=tmp_path, write_candidate=True)
    assert not list(tmp_path.iterdir())


def test_legacy_evidence_cannot_be_reissued_with_injected_runner(tmp_path):
    with pytest.raises(evidence.CalculatorCandidateEvidenceError, match='CALCULATOR_LEGACY_PROOF_RETIRED'):
        evidence.run_calculator_candidate_evidence(repo_root=tmp_path, report_root=tmp_path, browser_probe_runner=lambda *a: {'valid': True})
    assert not list(tmp_path.iterdir())


def test_legacy_parity_and_portable_witness_cannot_issue_pass(tmp_path):
    with pytest.raises(parity.CalculatorParityError, match='CALCULATOR_LEGACY_PROOF_RETIRED'):
        parity.run_calculator_generated_adapter_parity(repo_root=tmp_path)
    with pytest.raises(parity.CalculatorParityError, match='CALCULATOR_LEGACY_PROOF_RETIRED'):
        parity.run_calculator_browser_parity_probe(tmp_path, operation_prefix='portable-equivalence')


def test_legacy_ir_proof_refuses_injected_evidence(tmp_path):
    with pytest.raises(proof.CalculatorIrNativeProofError, match='CALCULATOR_LEGACY_PROOF_RETIRED'):
        proof.run_calculator_ir_native_intent_proof(repo=tmp_path, record=None, observation={'valid': True})


def test_no_legacy_authoring_enrollment_or_reference_exemption():
    assert 'calculator' not in registered_app_authoring_profiles()
    with pytest.raises(AppAuthoringProfileError):
        get_app_authoring_profile('calculator')
    assert not any('calculator' in source for source, _ in cleanup.ALLOWED_REFERENCES)
    for name in ('dom-bindings/calculator.js', 'calculator.js'):
        assert not (ROOT / cleanup.SCRIPT_ROOT / name).exists()
