from pathlib import Path
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app

REPO = Path(__file__).resolve().parents[3]

def test_explicit_source_write_and_consequential_lanes_are_bound_to_effect_authority():
    ir = compile_semantic_app("code-editor", REPO)
    intents = {i["id"]: i for i in ir["intents"]}
    effects = {e["id"]: e for e in ir["effects"]}
    expected = {"save-source": ("source-write", "source-writer"), "apply-reviewed-change": ("source-write", "review-applier"), "run-aider": ("consequential", "aider-control"), "archive-aider-context": ("consequential", "aider-control"), "reset-aider-context": ("consequential", "aider-control"), "load-aider-archive": ("consequential", "aider-control")}
    assert {i["id"].removeprefix("intent:") for i in intents.values() if i["risk"] in {"source-write", "consequential"}} == set(expected)
    for name, (risk, cap) in expected.items():
        i = intents["intent:"+name]; assert i["risk"] == risk
        assert len(i["effectRefs"]) == 1
        e = effects[i["effectRefs"][0]["ref"]]
        assert e["risk"] == risk and e["authority"] == {"ref":"capability:"+cap}
        assert e["owner"] == {"ref":i["id"]}
    assert len(effects) == 36
    assert all(not i.get("effectRefs") and i["risk"] == "local-state" for i in intents.values() if i["operationKind"] == "interaction")
