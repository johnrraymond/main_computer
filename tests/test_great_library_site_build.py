import json
from pathlib import Path
import pytest
from tools import great_library_site_build as tool

DEPLOYMENT = "10000000-0000-4000-8000-000000000001"


def roots(tmp_path):
    sites = [tmp_path / "react-frontend", tmp_path / "react-dashboard-main"]
    for site in sites:
        script = site / "node_modules/react-scripts/scripts/build.js"
        script.parent.mkdir(parents=True)
        script.touch()
        (site / "build").mkdir()
        (site / "build/glr-release.json").write_text("stale")
    return sites


def test_build_scope_and_no_commerce(tmp_path, monkeypatch):
    sites = roots(tmp_path)
    monkeypatch.setattr(tool.shutil, "which", lambda _: "node")
    monkeypatch.setenv("REACT_APP_GLR_COMMERCE", "1")
    calls = []
    def run(args, *, cwd, env, check):
        assert check and env["REACT_APP_GLR_COMMERCE"] == "0"
        assert env["REACT_APP_GLR_NETWORK_SCOPE"] == "local-persistent"
        assert env["REACT_APP_GLR_DEPLOYMENT"] == DEPLOYMENT
        assert env["GENERATE_SOURCEMAP"] == "false"
        assert env["PUBLIC_URL"] == "/"
        (cwd / "build/index.html").write_text("html")
        calls.append(cwd)
    monkeypatch.setattr(tool.subprocess, "run", run)
    tool.build(tmp_path, DEPLOYMENT)
    assert calls == sites
    for site in sites:
        assert json.loads((site / "build/glr-release.json").read_text())["deployment_id"] == DEPLOYMENT


def test_failed_second_build_does_not_leave_admitted_artifacts(tmp_path, monkeypatch):
    sites = roots(tmp_path)
    monkeypatch.setattr(tool.shutil, "which", lambda _: "node")
    def run(args, *, cwd, **kwargs):
        if cwd == sites[1]:
            raise RuntimeError("failed build")
        (cwd / "build/index.html").write_text("html")
    monkeypatch.setattr(tool.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="failed build"):
        tool.build(tmp_path, DEPLOYMENT)
    assert all(not (site / "build/glr-release.json").exists() for site in sites)
