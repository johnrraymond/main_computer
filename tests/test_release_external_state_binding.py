"""Bound external operator Mother state for release certification."""

from __future__ import annotations

from pathlib import Path

from tools.release_acceptance import FA01_LIVE_PROOFS, mother_state_binding


def _usable_state(root: Path) -> Path:
    state = root / "runtime" / "state"
    (state / "mother" / "evidence").mkdir(parents=True)
    manifest = state / "mother" / "private-recovery" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}\n", encoding="utf-8")
    return state


def test_binding_absent_is_named_not_usable(tmp_path):
    binding = mother_state_binding(tmp_path)
    assert binding["bound"] is False
    assert binding["usable"] is False
    assert binding["evidence_present"] is False
    assert binding["private_state_committed"] is False


def test_binding_present_is_usable(tmp_path):
    state = _usable_state(tmp_path / "operator")
    binding = mother_state_binding(tmp_path / "candidate", state)
    assert binding["bound"] is True
    assert binding["usable"] is True


def test_fa01_live_proof_set_is_the_topology_dependent_set():
    assert set(FA01_LIVE_PROOFS) == {
        "fa01-public-mainnet",
        "fa01-public-testnet",
        "fa01-topology-finality",
        "fa01-all-hubs",
    }
