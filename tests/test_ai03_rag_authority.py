"""AI03 acceptance: one orchestration authority, independent request behavior."""
from concurrent.futures import ThreadPoolExecutor
import ast
import json
from pathlib import Path
import threading

from main_computer.ai.rag import control, orchestration
from main_computer.models import ChatResponse
from tools.ai_infrastructure_audit_smoke import files

ROOT = Path(__file__).resolve().parents[1]
LEGACY = {"rag_assisted_thinking", "rag_assisted_thinking_v2", "rag_assisted_thinking_v3", "rag_assisted_thinking_v4"}


def test_no_active_import_of_retired_rag_modules():
    violations = []
    for _, path in files(ROOT):
        # AI01 selects tracked/nonignored sources and rejects patch history.
        path = Path(path)
        if not path.is_absolute():
            path = ROOT / path
        if path.suffix != ".py" or path.stem in LEGACY and path.parent == ROOT / "main_computer":
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if "rag_assisted_thinking" not in text:
            continue
        for node in ast.walk(ast.parse(text, filename=str(path))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                names = [module] + [f"{module}.{a.name}" if module else a.name for a in node.names]
            elif isinstance(node, ast.Call) and node.args:
                fn = node.func
                if ((isinstance(fn, ast.Name) and fn.id in {"__import__", "import_module"}) or
                    (isinstance(fn, ast.Attribute) and fn.attr == "import_module")):
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        names = [arg.value.lstrip(".")]
            if any(n in LEGACY or n in {f"main_computer.{x}" for x in LEGACY} for n in names):
                violations.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert not violations, violations


def test_concurrent_v3_and_v4_requests_keep_retrieval_local(tmp_path):
    # Two V4 calls must overlap at the provider, and V3 must still receive
    # whole-file context. The old V4 global patch/lock could not satisfy this.
    barrier = threading.Barrier(3, timeout=15)
    names = ("run_rag_harness", "read_retrieved_context", "build_retrieval_queries", "evaluate_retrieval_quality")
    originals = {name: getattr(control, name) for name in names}

    class Provider:
        name = "fixture"
        model = "fixture"
        def __init__(self):
            self.think = None
            self.payload = None
        def chat(self, messages):
            self.payload = json.loads(messages[-1].content)
            assert all(getattr(control, name) is original for name, original in originals.items())
            barrier.wait()
            return ChatResponse(content=json.dumps({"ok": True, "action": "answer", "summary": "fixture", "answer": "fixture", "citations": [], "files": [], "commands": [], "warnings": []}), provider=self.name, model=self.model)

    def run(i, mode):
        repo = tmp_path / f"repo_{i}"
        repo.mkdir()
        marker = f"unique_marker_{i}"
        (repo / "sample.py").write_text(f"def {marker}():\n    return '{marker}'\n" + "\n".join(f"NOISE_{n} = {n}" for n in range(200)), encoding="utf-8")
        provider = Provider()
        cls = orchestration.RagAssistedThinkingV4Policy if mode.endswith("v4") else orchestration.RagAssistedThinkingV3Policy
        result = orchestration.run_rag_assisted_thinking_request(prompt=f"Explain the code function {marker} in sample.py.", queries=[marker, "sample.py"], repo_dir=repo, provider=provider, run_id=f"run_{i}", policy=cls(docker_enabled=False), mode=mode)
        assert result.ok, result.as_dict()
        assert result.as_dict()["mode"] == mode
        assert result.as_dict()["version"] == ("4.0" if mode.endswith("v4") else "3.0")
        assert ("optimizations" in result.as_dict()) == mode.endswith("v4")
        context = provider.payload["rag_context"]
        assert context
        assert all((item.get("context_kind") == "retrieved_chunk") == mode.endswith("v4") for item in context)
        assert marker in json.dumps(context)
        assert all(f"unique_marker_{j}" not in json.dumps(context) for j in range(3) if j != i)

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(run, i, f"rag_assisted_thinking_v{v}") for i, v in enumerate((4, 3, 4))]
        for future in futures:
            future.result(timeout=30)
    assert all(getattr(control, name) is original for name, original in originals.items())
