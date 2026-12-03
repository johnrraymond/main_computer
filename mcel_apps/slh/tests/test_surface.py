from main_computer.mcel_slh_application import compile_slh_application


def test_surface_is_generated_from_semantics_only():
    ir, plan = compile_slh_application()
    assert not ir["layouts"]
    surface, = ir["surfaces"]
    assert surface["id"] == "surface:slh.slh"
    assert not surface.get("htmlBindings")
    assert plan["policy"] == "mcel.semantic-structure.p3"
    nodes = {node["id"]: node for node in surface["nodes"]}
    assert "surface-node:slh.available-local-identities" in nodes
    for target in ("local", "network"):
        notebook = nodes[f"surface-node:slh.{target}-seh-lifecycle"]
        assert notebook["visibleWhen"]["equals"] == target
        assert [tab["id"] for tab in notebook["tabs"]] == ["configuration", "deployment", "connection", "status", "diagnostics"]
    assert any(region["recipe"] == "collection" for region in plan["regions"])
