"""MCA11A: source and enrollment only; no real service or credential operation."""
import json
import runpy
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_slh_package_checks_are_collected_in_live_test_tree():
    # The root conftest intentionally excludes package directories from discovery.
    for path in sorted((ROOT / "mcel_apps/slh/tests").glob("test_*.py")):
        namespace = runpy.run_path(str(path))
        for name, test in namespace.items():
            # Imported repository tests run via pytest with their fixtures.
            if (name.startswith("test_") and callable(test)
                    and getattr(test, "__module__", None) == namespace["__name__"]):
                test()


def test_slh_registered_without_claiming_live_certification():
    from tools.mcel_requirements_registry import build_registry
    registry = build_registry(ROOT)
    assert registry.valid, registry.errors
    assert registry.by_id()["slh"].fields["current_runtime_status"] == "structural-only"
    assert "slh.acceptance.canonical-operations" in registry.by_id()
    scripts = ROOT / "main_computer/web/applications/scripts"
    script = """
const fs=require('fs'),vm=require('vm');const c={};c.window=c;
for(const n of ['mcel-app-surface-registry.js','mcel-requirements-registry.js'])
 vm.runInNewContext(fs.readFileSync(process.argv[1]+'/'+n,'utf8'),c);
console.log(JSON.stringify({policy:c.McelAppSurfaceRegistry.listConformanceRequiredApps(),contract:c.McelRequirementsRegistry.getAppContract('slh')}));
"""
    data = json.loads(subprocess.check_output(["node", "-e", script, str(scripts)], text=True))
    assert "slh" in data["policy"]
    assert data["contract"]["current_runtime_status"] == "structural-only"
    assert data["contract"]["mutation_intent_count"] >= 1
    bindings = json.loads((ROOT / "main_computer/mcel_acceptance_bindings.json").read_text(encoding="utf-8"))["bindings"]
    matches = [b for b in bindings if b["appId"] == "slh"]
    assert not matches, "SLH must have exactly one binding authority, in its package"
    package = ROOT / "mcel_apps/slh"
    manifest = json.loads((package / "mcel.app.json").read_text(encoding="utf-8"))
    payload = json.loads((package / manifest["tests"]["acceptanceBindings"]).read_text(encoding="utf-8"))
    assert payload["appId"] == "slh"
    assert len(payload["bindings"]) == 1
    binding = payload["bindings"][0]
    assert binding["acceptanceContractId"] == "slh.acceptance.canonical-operations"
    assert set(binding["selectors"]) == {
        path.relative_to(package).as_posix()
        for path in (package / "tests").glob("test_*.py")
    }
