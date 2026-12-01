from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_semantic_other_apps_host import render_semantic_page

REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "mcel_apps/code-editor/application.js"

def test_code_editor_pair_and_canonical_projection_are_deterministic():
    a = compile_dsl_application(SOURCE, write_candidate=False)
    b = compile_dsl_application(SOURCE, write_candidate=False)
    assert a.valid and b.valid
    assert a.semantic_fingerprint == b.semantic_fingerprint
    assert a.normalized_ir == b.normalized_ir
    assert len(a.normalized_ir["intents"]) == 39
    assert len(a.normalized_ir["capabilities"]) == 13
    assert render_semantic_page("code-editor", REPO, promoted=True) == render_semantic_page("code-editor", REPO, promoted=True)
