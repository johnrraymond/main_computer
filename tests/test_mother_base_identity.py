"""Creation gate: installation generates an empty-but-workable base Mother identity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.mother_state import generate_base_identity, main


def _root(tmp_path: Path) -> Path:
    return tmp_path / "runtime" / "state"


def test_generate_base_creates_valid_empty_private_state(tmp_path):
    root = _root(tmp_path)
    receipt = generate_base_identity(root, write=True)
    assert receipt["target"] == "generated"
    assert receipt["write_performed"] is True
    assert receipt["generation"] == 1
    assert receipt["networks"] == []
    assert receipt["mutation_authority"] is None
    mother = root / "mother"
    for name in ("actions", "evidence", "networks", "generations", "objects", "locks"):
        assert (mother / name).is_dir()
    saved = json.loads((mother / "base-identity-receipt.json").read_text(encoding="utf-8"))
    assert saved["identity_id"] == receipt["identity_id"]
    # Production reader validates the generated state.
    assert main(["validate", "--runtime-state-root", str(root)]) == 0


def test_generate_base_is_idempotent_and_preserves_identity(tmp_path):
    root = _root(tmp_path)
    first = generate_base_identity(root, write=True)
    second = generate_base_identity(root, write=True)
    assert second["target"] == "already-committed"
    assert second["write_performed"] is False
    assert second["identity_id"] == first["identity_id"]
    assert second["content_sha256"] == first["content_sha256"]


def test_generate_base_dry_run_writes_nothing(tmp_path):
    root = _root(tmp_path)
    receipt = generate_base_identity(root, write=False)
    assert receipt["target"] == "absent"
    assert receipt["write_performed"] is False
    assert not (root / "mother" / "identity.private.yaml").exists()


def test_generate_base_refuses_partial_state(tmp_path):
    root = _root(tmp_path)
    mother = root / "mother"
    mother.mkdir(parents=True)
    (mother / "identity.private.yaml").write_text("kind: partial\n", encoding="utf-8")
    with pytest.raises(ValueError, match="already contains data"):
        generate_base_identity(root, write=True)


def test_generate_base_identities_differ_across_installs(tmp_path):
    first = generate_base_identity(_root(tmp_path / "a"), write=True)
    second = generate_base_identity(_root(tmp_path / "b"), write=True)
    assert first["identity_id"] != second["identity_id"]
