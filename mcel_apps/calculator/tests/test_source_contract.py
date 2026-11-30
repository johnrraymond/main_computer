from pathlib import Path
from main_computer.mcel_calculator_expanded_host import compile_expanded
from main_computer.mcel_scaffolding.package_validator import validate_package_path

ROOT = Path(__file__).resolve().parents[3]

def test_calculator_canonical_paired_package():
    result = validate_package_path(ROOT / "mcel_apps/calculator")
    assert result.ok, result.errors
    ir = compile_expanded(ROOT)
    assert ir["application"]["appId"] == "calculator"
    assert {i["id"] for i in ir["intents"]} == {"intent:" + name for name in (
        "evaluate", "draw-graph", "evaluate-symbolic", "clear-symbolic",
        "edit-graph-expression", "calculator-chat", "switch-mode")}
    assert {e["risk"] for e in ir["effects"]} == {"external-read"}
    assert not ir["layouts"]
