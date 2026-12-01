"""A retired eight-intent proof must never certify the paired-source editor."""
from types import SimpleNamespace
from pathlib import Path
import pytest
from main_computer import mcel_code_editor_ir_native_proof as proof

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize("kwargs,match", [({}, "RETIRED_HOST_BOUND_PROOF"), ({"browser_probe_runner": lambda: None}, "substituted browser")])
def test_old_proof_fails_closed(kwargs, match):
    with pytest.raises(proof.CodeEditorIrNativeProofError, match=match):
        proof.run_code_editor_ir_native_intent_proof(repo=ROOT, record=SimpleNamespace(app_id="code-editor"), **kwargs)
