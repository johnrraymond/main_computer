from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application

ROOT = Path(__file__).resolve().parents[1]

def test_canonical_pair_compiles():
    report = compile_dsl_application(ROOT / "application.js", write_candidate=False)
    assert report.valid and report.app_id == "task-manager"
    ir = report.normalized_ir
    assert len(ir["intents"]) == 19
    assert {x["id"] for x in ir["capabilities"]} == {"capability:monitor", "capability:task-control", "capability:task-scheduling"}
    assert "application.html" in {Path(x["path"]).name for x in ir["provenance"]["frontend"]["sourceFiles"]}
