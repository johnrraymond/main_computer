from pathlib import Path
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app
from main_computer.mcel_knowledge.workspace_plan import plan_workspace, verify_workspace_plan

REPO = Path(__file__).resolve().parents[3]

def test_code_editor_semantic_surface_and_plan_are_source_bound():
    ir = compile_semantic_app("code-editor", REPO)
    surface, = ir["surfaces"]
    editors = [n for n in surface["nodes"] if n["nodeKind"] == "document-editor"]
    assert len(editors) == 1
    assert editors[0]["externalJob"]["launchIntent"] == {"ref":"intent:run-aider"}
    assert not ir["layouts"]
    plan = plan_workspace(ir)
    verify_workspace_plan(ir, plan)
    assert plan["documentWorkbench"]["schema"] == "mcel.document-workbench.v1"
