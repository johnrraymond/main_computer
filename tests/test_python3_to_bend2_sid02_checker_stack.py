from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import shutil
import sys

import pytest
from tools.python3_to_bend2 import docker_toolchain as d
from tools.python3_to_bend2 import b03_native_diagnostic as diag

@pytest.mark.parametrize("module,tail,wants_stack", [
    ("b03d_compile", ["--service","slh","--native"], True),
    ("b03d_compile", ["--service","slh"], False),
    ("b03_native_diagnostic", ["--run","runtime/reports/previous"], True),
    ("b03v_split_native_smoke", ["--run","runtime/reports/previous"], True),
    ("proof_current_seh", [], False),
])
def test_stack_scope(tmp_path,module,tail,wants_stack):
    folder=d.run_folder(tmp_path,"run")
    args=SimpleNamespace(target="module",memory=None,cpus=4,pids=1024)
    cmd=d.container_args(tmp_path,folder,"sha256:"+"a"*64,module,tail,args)
    assert ("--ulimit" in cmd) is wants_stack
    assert (f"{d.CHECKER_JSC_ENV}={d.CHECKER_JSC_STACK_BYTES}" in cmd) is wants_stack
    if wants_stack:
        assert cmd[cmd.index("--ulimit")+1] == "stack=67108864:67108864"
        assert d.CHECKER_JSC_STACK_BYTES == 33554432
    assert cmd[cmd.index("--network")+1]=="none"
    assert cmd[cmd.index("--cap-drop")+1]=="ALL"
    assert cmd[cmd.index("--security-opt")+1]=="no-new-privileges"
    assert any("target=/workspace,readonly" in x for x in cmd)
    assert cmd[cmd.index("--memory")+1] == ("8g" if module=="proof_current_seh" else "20g")

@pytest.mark.parametrize("tamper", [None,"source","bend","integrity"])
def test_retained_slh_selection_and_integrity(tmp_path,monkeypatch,tamper):
    root=tmp_path/"repo"; root.mkdir()
    previous=root/"previous"; (previous/"actual_slh").mkdir(parents=True)
    src=root/"x.py"; src.write_bytes(b"pass\n")
    code=b"def main() -> U64:\n  0\n"
    bend=previous/"actual_slh/program.bend"; bend.write_bytes(code)
    digest=lambda data:hashlib.sha256(data).hexdigest()
    manifest={"service":"slh","entry":"main_computer/slh/organization_service.py",
              "source_integrity":"PASS","actual_entry":{"bend_sha256":digest(code),
              "source_sha256":{"x.py":digest(src.read_bytes())}}}
    if tamper=="source": src.write_bytes(b"changed")
    if tamper=="bend": bend.write_bytes(b"changed")
    if tamper=="integrity": manifest["source_integrity"]="FAIL"
    (previous/"report.json").write_text(json.dumps(manifest))
    calls=[]
    def prepare(actual,deadline):
        calls.append(actual)
        raise RuntimeError("fixture stops before native launch")
    monkeypatch.setattr(diag,"prepare",prepare)
    result=diag.run(root,previous,root/"diag",timeout=10)
    assert result["status"]=="FAILED"
    if tamper is None:
        assert calls==[code.decode()]
        assert result["service"]=="slh" and result["source_integrity"]=="PASS"
    else:
        assert not calls
