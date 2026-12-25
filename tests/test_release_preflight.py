from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_release_diagnosis():
    spec = importlib.util.spec_from_file_location("release_diagnosis", ROOT / "tools" / "release_diagnosis.py")
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_default_release_critical_tests_exist() -> None:
    preflight = load_release_diagnosis()

    for relative in preflight.RELEASE_CRITICAL_TESTS:
        assert (ROOT / relative).exists(), relative


def test_build_steps_uses_read_only_health_and_focused_pytest() -> None:
    preflight = load_release_diagnosis()

    steps = preflight.build_steps(ROOT, python_executable="python", max_source_bytes=123)

    assert [step.name for step in steps] == ["source-health", "release-critical-tests"]
    assert steps[0].command == (
        "python",
        "tools/project_diagnosis.py",
        "--stage",
        "simple",
        "--max-source-bytes",
        "123",
        "--verbose",
    )
    assert steps[1].command[:3] == ("python", "-m", "pytest")
    assert "tests/test_prod_command_script.py" in steps[1].command
    assert "tests/test_project_health_check.py" in steps[1].command
    assert "tests/test_executor_preflight.py" in steps[1].command
    assert "tests/test_viewport_onlyoffice.py" in steps[1].command
    assert steps[1].command[-1] == "-v"


def test_build_steps_can_include_executor_diagnosis() -> None:
    preflight = load_release_diagnosis()

    steps = preflight.build_steps(
        ROOT,
        python_executable="python",
        include_health=False,
        include_pytest=False,
        include_executor=True,
    )

    assert [step.name for step in steps] == ["executor-preflight"]
    assert steps[0].command == ("python", "tools/executor_diagnosis.py")


def test_run_preflight_reports_failure_from_any_step(monkeypatch) -> None:
    preflight = load_release_diagnosis()

    def fake_run_step(step, *, cwd, timeout):
        return preflight.StepResult(
            name=step.name,
            command=step.command,
            returncode=1 if step.name == "release-critical-tests" else 0,
            stdout="",
            stderr="boom" if step.name == "release-critical-tests" else "",
            elapsed_s=0.01,
        )

    monkeypatch.setattr(preflight, "run_step", fake_run_step)

    report = preflight.run_preflight(ROOT)

    assert report.ok is False
    assert len(report.steps) == 2
    assert report.steps[0].ok is True
    assert report.steps[1].ok is False


def test_main_supports_json_output_and_skip_pytest(monkeypatch, capsys) -> None:
    preflight = load_release_diagnosis()

    def fake_run_step(step, *, cwd, timeout):
        return preflight.StepResult(
            name=step.name,
            command=step.command,
            returncode=0,
            stdout="",
            stderr="",
            elapsed_s=0.01,
        )

    monkeypatch.setattr(preflight, "run_step", fake_run_step)

    code = preflight.main(["--repo-root", str(ROOT), "--skip-pytest", "--json"])

    assert code == 0
    output = capsys.readouterr().out
    assert '"ok": true' in output
    assert '"source-health"' in output
    assert "release-critical-tests" not in output


def test_main_can_include_executor_diagnosis(monkeypatch, capsys) -> None:
    preflight = load_release_diagnosis()

    def fake_run_step(step, *, cwd, timeout):
        return preflight.StepResult(
            name=step.name,
            command=step.command,
            returncode=0,
            stdout="",
            stderr="",
            elapsed_s=0.01,
        )

    monkeypatch.setattr(preflight, "run_step", fake_run_step)

    code = preflight.main(["--repo-root", str(ROOT), "--skip-health", "--skip-pytest", "--include-executor", "--json"])

    assert code == 0
    output = capsys.readouterr().out
    assert '"executor-preflight"' in output
    assert '"tools/executor_diagnosis.py"' in output


def test_write_release_evidence_report_records_preflight_and_source_manifest(tmp_path) -> None:
    preflight = load_release_diagnosis()
    (tmp_path / "main_computer").mkdir()
    (tmp_path / "main_computer" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "release_reports").mkdir()
    (tmp_path / "release_reports" / "old.json").write_text("{}", encoding="utf-8")
    (tmp_path / "runtime" / "deployments" / "dev").mkdir(parents=True)
    (tmp_path / "runtime" / "deployments" / "dev" / "latest.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("home = /private/path\n", encoding="utf-8")
    (tmp_path / ".tmp").mkdir()
    (tmp_path / ".tmp" / "scratch.txt").write_text("temporary\n", encoding="utf-8")
    (tmp_path / "aider.log").mkdir()
    (tmp_path / "aider.log" / "aider.log").write_text("local log\n", encoding="utf-8")
    (tmp_path / ".prod.lock").write_text("locked\n", encoding="utf-8")
    (tmp_path / "worker.pid").write_text("123\n", encoding="utf-8")
    (tmp_path / "debug_assets" / "rga").mkdir(parents=True)
    (tmp_path / "debug_assets" / "rga" / "gremlin_stdout.txt").write_text("local output\n", encoding="utf-8")
    (tmp_path / "revision_control" / "snapshots").mkdir(parents=True)
    (tmp_path / "revision_control" / "snapshots" / "old_stderr.txt").write_text("old output\n", encoding="utf-8")
    (tmp_path / "contracts" / "cache").mkdir(parents=True)
    (tmp_path / "contracts" / "cache" / "solidity-files-cache.json").write_text("{}", encoding="utf-8")
    (tmp_path / "main_computer" / ".main_computer_browser_profile" / "Default").mkdir(parents=True)
    (tmp_path / "main_computer" / ".main_computer_browser_profile" / "Default" / "Cookies").write_text(
        "browser local state\n",
        encoding="utf-8",
    )
    (tmp_path / "tools" / "patching" / "reports").mkdir(parents=True)
    (tmp_path / "tools" / "patching" / "reports" / "aider_stdout.txt").write_text("old patch output\n", encoding="utf-8")

    report = preflight.PreflightReport(
        ok=True,
        repo_root=str(tmp_path),
        elapsed_s=0.2,
        steps=(
            preflight.StepResult(
                name="source-health",
                command=(str(Path.home() / "dsl" / ".venv" / "Scripts" / "python.exe"), "tools/project_diagnosis.py"),
                returncode=0,
                stdout=f"PASS from {tmp_path}\\runtime\\deployments\\dev\\latest.json\n",
                stderr=f"venv={tmp_path / '.venv'}\n",
                elapsed_s=0.1,
            ),
        ),
    )

    report_path = preflight.write_release_evidence_report(
        tmp_path,
        report,
        created_at=dt.datetime(2026, 5, 10, 12, 34, 56, tzinfo=dt.timezone.utc),
    )

    assert report_path.name == "rc-20260510-123456Z.json"
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["schema"] == "main-computer.release-candidate-report.v1"
    assert data["release_status"] == "diagnostic-only"
    assert data["source_manifest_unchanged"] is False
    assert data["repo"] == {"name": tmp_path.name, "root": "."}
    assert data["python"] == {
        "implementation": preflight.platform.python_implementation(),
        "version": preflight.platform.python_version(),
    }
    assert data["preflight"]["ok"] is True
    assert data["preflight"]["repo_root"] == "."
    assert data["preflight"]["steps"][0]["command"] == ["python", "tools/project_diagnosis.py"]
    assert "stdout" not in data["preflight"]["steps"][0]
    assert "stderr" not in data["preflight"]["steps"][0]
    assert "repo_root" not in data
    assert "executable" not in data["python"]
    assert data["source_manifest_scope"] == "clean-source-exclusions-applied"
    assert data["source_manifest_policy"]["name"] == "clean-release-source"
    assert "clean_source_exclusions" not in data
    assert "real production deploy command is not implemented" in data["known_not_release_ready_exclusions"]

    serialized = json.dumps(data, sort_keys=True)
    assert str(tmp_path) not in serialized
    assert r"C:\Users" not in serialized
    assert r"\Users\\" not in serialized
    assert "C:/Users" not in serialized
    assert "/home/" not in serialized
    assert "Scripts\\\\python.exe" not in serialized
    assert ".venv" not in serialized
    assert ".prod.lock" not in serialized
    assert "runtime/deployments/dev/latest.json" not in serialized
    assert "contracts/cache/solidity-files-cache.json" not in serialized
    assert "main_computer/.main_computer_browser_profile" not in serialized
    assert "release_reports/" not in serialized
    assert "stdout" not in serialized
    assert "stderr" not in serialized

    manifest_paths = {item["path"] for item in data["source_manifest"]["files"]}
    assert "main_computer/__init__.py" in manifest_paths
    assert "release_reports/old.json" not in manifest_paths
    assert "runtime/deployments/dev/latest.json" not in manifest_paths
    assert ".venv/pyvenv.cfg" not in manifest_paths
    assert ".tmp/scratch.txt" not in manifest_paths
    assert "aider.log/aider.log" not in manifest_paths
    assert ".prod.lock" not in manifest_paths
    assert "worker.pid" not in manifest_paths
    assert "debug_assets/rga/gremlin_stdout.txt" not in manifest_paths
    assert "revision_control/snapshots/old_stderr.txt" not in manifest_paths
    assert "contracts/cache/solidity-files-cache.json" not in manifest_paths
    assert "main_computer/.main_computer_browser_profile/Default/Cookies" not in manifest_paths
    assert "tools/patching/reports/aider_stdout.txt" not in manifest_paths
    assert report_path.relative_to(tmp_path).as_posix() not in manifest_paths


def test_release_evidence_avoids_windows_wmi_platform_helpers(monkeypatch, tmp_path) -> None:
    preflight = load_release_diagnosis()
    (tmp_path / "main_computer").mkdir()
    (tmp_path / "main_computer" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")

    def fail_platform_call(*args, **kwargs):
        raise AssertionError("release evidence must not call WMI-backed platform helpers")

    monkeypatch.setattr(preflight.platform, "platform", fail_platform_call)
    monkeypatch.setattr(preflight.platform, "system", fail_platform_call)
    monkeypatch.setattr(preflight.platform, "release", fail_platform_call)

    evidence = preflight.build_release_evidence(
        tmp_path,
        preflight.PreflightReport(ok=True, repo_root=str(tmp_path), elapsed_s=0.0, steps=()),
        created_at=dt.datetime(2026, 5, 10, 12, 34, 56, tzinfo=dt.timezone.utc),
    )

    assert evidence["platform"]["platform"]
    assert evidence["platform"]["system"]
    assert "source_manifest" in evidence


def test_main_can_write_release_report(monkeypatch, capsys, tmp_path) -> None:
    preflight = load_release_diagnosis()

    def fake_run_step(step, *, cwd, timeout):
        return preflight.StepResult(
            name=step.name,
            command=step.command,
            returncode=0,
            stdout="fixture stdout",
            stderr="fixture stderr",
            elapsed_s=0.01,
        )

    monkeypatch.setattr(preflight, "run_step", fake_run_step)

    code = preflight.main(
        [
            "--repo-root",
            str(tmp_path),
            "--skip-pytest",
            "--write-report",
            "--report-dir",
            "reports",
        ]
    )

    assert code == 0
    output = capsys.readouterr().out
    assert "Release report:" in output
    report_files = list((tmp_path / "reports").glob("rc-*.json"))
    assert len(report_files) == 1
    receipt=json.loads(report_files[0].read_text())
    assert 'stdout' not in receipt['preflight']['steps'][0]
    detail=tmp_path/'runtime/reports/release-preflight-diagnostics'/report_files[0].stem/'observations.json'
    diagnostic=json.loads(detail.read_text())
    assert diagnostic['certification_evidence'] is False
    assert diagnostic['steps'][0]['stdout']=='fixture stdout'
    assert diagnostic['steps'][0]['stderr']=='fixture stderr' 


def test_preflight_reports_manifest_and_individual_stage_progress(tmp_path, monkeypatch):
    preflight = load_release_diagnosis()
    messages = []
    def execute(step, *, cwd, timeout):
        return preflight.StepResult(step.name, step.command, int(step.name == 'source-health'), '', '', 0.1)
    monkeypatch.setattr(preflight, 'run_step', execute)
    report = preflight.run_preflight(tmp_path, bind_source=True, progress=messages.append)
    assert not report.ok and report.source_manifest_before_sha256
    assert messages[0] == 'source manifest baseline BEGIN'
    assert any(m.startswith('RC01 SOURCE scope=full-portable-manifest') for m in messages)
    phases = [m for m in messages if not m.startswith('RC01 SOURCE')]
    assert phases[1].startswith('source manifest baseline END')
    assert phases[2] == 'source-health BEGIN'
    assert phases[3].startswith('source-health FAIL')
    assert phases[4] == 'release-critical-tests BEGIN'
    assert phases[5].startswith('release-critical-tests PASS')


def test_preflight_timeout_preserves_subprocess_bytes(monkeypatch, tmp_path):
    import sys
    preflight = load_release_diagnosis()
    # Streaming runner: a real child that prints then hangs past timeout.
    # Output before the kill is preserved so the stuck point is visible.
    command = (sys.executable, '-c', "print('out', flush=True); import time; time.sleep(30)")
    result = preflight.run_step(preflight.PreflightStep('fixture', command), cwd=tmp_path, timeout=2)
    assert result.returncode == 124 and 'out' in result.stdout
    assert 'Timed out' in result.stderr


def test_full_manifest_retains_package_only_inputs_and_bounds(tmp_path):
    import pytest
    from tools.release_harness_source import scan
    preflight = load_release_diagnosis()
    for name in ('main_computer/a.py','nanojev/experiment.bin','notes.txt','runtime/generated.bin'):
        p=tmp_path/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b'abc')
    manifest=preflight.build_source_manifest(tmp_path)
    assert {r['path'] for r in manifest['files']}=={'main_computer/a.py','nanojev/experiment.bin','notes.txt'}
    with pytest.raises(ValueError,match='SOURCE_BYTE_LIMIT'):
        scan(tmp_path,full_manifest=True,max_bytes=3,progress=lambda _:None)
    with pytest.raises(ValueError,match='SOURCE_SCAN_TIME_LIMIT'):
        scan(tmp_path,full_manifest=True,time_limit=-1,progress=lambda _:None)


def test_preflight_runs_all_steps_when_manifest_unavailable(tmp_path, monkeypatch):
    preflight=load_release_diagnosis()
    calls=[]
    def unavailable(*a,**kw):
        raise ValueError('SOURCE_SCAN_TIME_LIMIT')
    def execute(step,**kw):
        calls.append(step.name)
        return preflight.StepResult(step.name,step.command,0,'','',0.01)
    monkeypatch.setattr(preflight,'build_source_manifest',unavailable)
    monkeypatch.setattr(preflight,'run_step',execute)
    report=preflight.run_preflight(tmp_path,bind_source=True)
    evidence=preflight.build_release_evidence(tmp_path,report)
    assert calls==['source-health','release-critical-tests']
    assert evidence['functional_result']=='PASS'
    assert evidence['release_status']=='diagnostic-only'
    assert evidence['source_manifest'] is None
    assert evidence['source_manifest_unchanged'] is False
    assert 'SOURCE_SCAN_TIME_LIMIT' in evidence['source_manifest_baseline_error']
    assert 'SOURCE_SCAN_TIME_LIMIT' in evidence['source_manifest_final_error']


def test_full_manifest_prunes_local_experiments_before_reading(tmp_path):
    from tools.release_harness_source import scan
    preflight = load_release_diagnosis()
    inputs = ('main_computer/a.py', 'nanojev/weights.cfg', 'game_projects/game/config.json',
              'py2bend/source.bend', 'unclassified-root/data.bin',
              'tools/graphify-vs-website-editor-rag-artifacts/source.py')
    for name in inputs:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'abc')
    baseline = scan(tmp_path, full_manifest=True, max_bytes=64, progress=lambda _: None)
    artifacts = ('.venv-diagram/Lib/site-packages/scipy/data.bin',
                 'tools/.venv-other/Lib/data.bin', 'VENV_research/Lib/data.bin',
                 'graphify-vs-website-editor-rag-artifacts/run/baseline/model_call.json')
    for name in artifacts:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'x' * 128)
        assert not preflight.should_include_in_source_manifest(p, tmp_path)
    assert scan(tmp_path, full_manifest=True, max_bytes=64, progress=lambda _: None) == baseline
    assert {row['path'] for row in baseline['files']} == set(inputs)
    # Real package inputs must still change the digest, regardless of root.
    for name in inputs:
        p = tmp_path / name
        p.write_bytes(b'xyz')
        assert scan(tmp_path, full_manifest=True, max_bytes=64, progress=lambda _: None) != baseline
        p.write_bytes(b'abc')
    # Unknown large files still block; this is not the narrow working-source scan.
    (tmp_path / 'unclassified-root/data.bin').write_bytes(b'x' * 128)
    import pytest
    with pytest.raises(ValueError, match='SOURCE_BYTE_LIMIT.*unclassified-root/data.bin'):
        scan(tmp_path, full_manifest=True, max_bytes=64, progress=lambda _: None)


def test_preflight_admits_stable_source_despite_local_artifact_churn(tmp_path, monkeypatch):
    from tools import release_certification_checks as checks
    preflight = load_release_diagnosis()
    source = tmp_path / 'pyproject.toml'
    source.write_text('[project]\n')
    output = tmp_path / 'graphify-vs-website-editor-rag-artifacts/run/result.json'
    output.parent.mkdir(parents=True)
    output.write_text('before')
    def execute(step, **kw):
        output.write_text(step.name)
        return preflight.StepResult(step.name, step.command, 0, '', '', 0.01)
    monkeypatch.setattr(preflight, 'run_step', execute)
    report = preflight.run_preflight(tmp_path, bind_source=True)
    evidence = preflight.build_release_evidence(tmp_path, report)
    assert evidence['source_manifest_unchanged'] is True
    assert evidence['release_status'] == 'candidate-preflight-passed'
    assert checks.valid_preflight(evidence, tmp_path)
    source.write_text('[project]\nversion="0.1.0"\n')
    changed = preflight.build_release_evidence(tmp_path, report)
    assert changed['source_manifest_unchanged'] is False
    assert not checks.valid_preflight(changed, tmp_path)


# F3G1B9A: a single generated-artifact policy, not a narrower portable scope.
def test_generated_artifact_policy_shared_by_both_scanners(tmp_path):
    from tools.release_harness_source import scan
    from tools import release_diagnosis as preflight

    sources = (
        'tools/worker_browser_acceptance/package.json',
        'tools/worker_browser_acceptance/package-lock.json',
        'tools/worker_browser_acceptance/test.mjs',
        'tools/worker_browser_acceptance/fixtures/receipt.json',
        'tools/build/source.py', 'tools/dist/source.py', 'tools/cache/source.py',
        'tools/env/source.py', 'tools/.cache/source.py',
        'tools/test-results/source.py', 'tools/playwright-report/source.py',
        'contracts/src/contract.sol', 'deploy/local-platform/config.yml',
    )
    package_only = ('nanojev/source.py', 'game_projects/game/config.json',
                    'py2bend/source.bend', 'unknown-root/data.bin')
    artifacts = (
        'tools/worker_browser_acceptance/node_modules/dependency/huge.js',
        'tools/worker_browser_acceptance/NODE_MODULES/dependency/huge.js',
        'tools/worker_browser_acceptance/.cache-synpress/wallet/cache.bin',
        'tools/worker_browser_acceptance/.cache/browser.bin',
        'tools/worker_browser_acceptance/test-results/result.json',
        'tools/worker_browser_acceptance/playwright-report/index.html',
        'tools/worker_browser_acceptance/blob-report/report.zip',
        'tools/pkg.egg-info/PKG-INFO', 'tools/.eggs/cache.bin',
        'tools/htmlcov/index.html', '.foundationdb/native-client/fdb.dll',
        'tools/chat_console_shared_variables/local.json',
        'tools/spreadsheets/local.bin',
        'contracts/out/generated.json', 'contracts/broadcast/receipt.json',
        'deploy/local-platform/generated/compose.yml',
        'deploy/scheduler-lab/output/report.json',
        'generated_component_docs/work/generated.md',
        'generated_component_docs/archive/generated.md',
        'generated_component_docs/graph.json',
        'generated_component_docs/doc-build.json',
        'generated_component_docs/doc-health.json',
        'supercut_smoke_output/report.json',
        'graphify-decision-suite-full-run-20260730T230049Z.zip',
        'graphify-vs-website-editor-rag-report.json',
        'tests/env/Lib/site-packages/local.bin',
    )

    def write(name, data):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    for name in sources + package_only:
        write(name, b'x')
    # A directory named env alone is not sufficient evidence of a venv.
    baseline = scan(tmp_path, full_manifest=True, max_bytes=64, progress=lambda _: None)
    working = scan(tmp_path, max_bytes=64, include_file_digests=True, progress=lambda _: None)
    assert set(working['file_digests']) == set(sources)
    assert {r['path'] for r in baseline['files']} == set(sources + package_only)
    write('tests/env/pyvenv.cfg', b'home = test-fixture\n')
    write('tests/env/Scripts/python.exe', b'fixture')
    for name in artifacts:
        write(name, b'x' * 128)
    # A budget smaller than even one artifact proves we do not hash its bytes.
    assert scan(tmp_path, full_manifest=True, max_bytes=64, progress=lambda _: None) == baseline
    after = scan(tmp_path, max_bytes=64, include_file_digests=True, progress=lambda _: None)
    assert after['file_digests'] == working['file_digests']
    for name in artifacts + ('tests/env/pyvenv.cfg', 'tests/env/Scripts/python.exe'):
        assert not preflight.should_include_in_source_manifest(tmp_path / name, tmp_path), name
    for name in sources + package_only:
        p = tmp_path / name
        assert preflight.should_include_in_source_manifest(p, tmp_path), name
        p.write_bytes(b'y')
        assert scan(tmp_path, full_manifest=True, max_bytes=64, progress=lambda _: None) != baseline
        p.write_bytes(b'x')


def test_preflight_unknown_large_source_remains_blocking(tmp_path):
    import pytest
    from tools.release_harness_source import scan
    for name in ('tools/build/source.bin', 'tools/dist/source.bin', 'tools/cache/source.bin',
                 'tools/env/source.bin', 'tools/graphify-vs-website-editor-rag-report.json'):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'x' * 128)
        for full in (False, True):
            with pytest.raises(ValueError, match='SOURCE_BYTE_LIMIT'):
                scan(tmp_path, full_manifest=full, max_bytes=64, progress=lambda _: None)
        p.unlink()


def test_root_local_state_and_nested_exports_do_not_invalidate_preflight(tmp_path, monkeypatch):
    from tools import release_diagnosis as d
    from tools.release_harness_source import scan

    def write(name, data='fixture'):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data)
        return p

    sources = ('main_computer/app.py', 'tests/fixtures/reports/example.json',
               'tools/worker_settings.json', 'tools/worker_browser_acceptance/package-lock.json',
               'nanojev/source.py', 'game_projects/game/source.py', 'unknown-root/source.bin')
    for name in sources:
        write(name)
    local = ('.main-computer/stable-hub-lab/local.json', '.main_computer/local.json',
             '.allfather-hub-propagate-checkpoints/mainnet.json', '.smoke-runs/run/worktree/app.py',
             'aider_web_context/context.txt', 'main_computer_test/main_computer/app.py',
             'reports/flog/report.json', 'patch_metadata/verification.json',
             'worker_live_session_ai/run_fixture.log', 'compute_credits/session.json',
             'local.secrets', 'worker_settings.json', 'main_computer_heartbeat.out.log',
             'main_computer_viewport.err.log', 'fault-hook-trace.jsonl',
             'ollama-provider-twiddle.jsonl', 'graphify-smoke-report.json',
             'graphify-vs-website-editor-rag-report.zip', 'main_computer/worker_multisession_keys.json')
    baseline = d.build_source_manifest(tmp_path)
    def run(step, **kwargs):
        for name in local:
            write(name, 'generated')
        return d.StepResult(step.name, step.command, 0, '', '', .01)
    monkeypatch.setattr(d, 'run_step', run)
    working = scan(tmp_path, include_file_digests=True, progress=lambda _: None)['file_digests']
    report = d.run_preflight(tmp_path, bind_source=True)
    evidence = d.build_release_evidence(tmp_path, report)
    assert evidence['release_status'] == 'candidate-preflight-passed'
    assert evidence['source_manifest'] == baseline
    assert evidence['source_manifest_drift'] == {'status':'UNCHANGED', 'added_paths':[], 'removed_paths':[], 'modified_paths':[]}
    assert scan(tmp_path, include_file_digests=True, progress=lambda _: None)['file_digests'] == working
    for name in local:
        assert not d.should_include_in_source_manifest(tmp_path/name, tmp_path)
    assert {r['path'] for r in baseline['files']} == set(sources)


def test_preflight_exact_drift_paths_and_unverified_baseline(tmp_path, monkeypatch):
    from tools import release_diagnosis as d
    import dataclasses
    (tmp_path/'removed.py').write_text('removed')
    (tmp_path/'modified.py').write_text('before')
    (tmp_path/'unchanged.py').write_text('constant')
    def run(step, **kwargs):
        if step.name == 'source-health':
            (tmp_path/'removed.py').unlink()
            (tmp_path/'modified.py').write_text('after!')
            (tmp_path/'added.py').write_text('added')
        return d.StepResult(step.name, step.command, 0, '', '', .01)
    monkeypatch.setattr(d, 'run_step', run)
    report = d.run_preflight(tmp_path, bind_source=True)
    evidence = d.build_release_evidence(tmp_path, report)
    assert evidence['release_status'] == 'diagnostic-only'
    assert evidence['source_manifest_unchanged'] is False
    assert evidence['source_manifest_drift'] == {'status':'CHANGED', 'added_paths':['added.py'],
                'removed_paths':['removed.py'], 'modified_paths':['modified.py']}
    for incomplete in (dataclasses.replace(report, source_manifest_baseline=None),
                       dataclasses.replace(report, source_manifest_before_sha256='0'*64)):
        evidence = d.build_release_evidence(tmp_path, incomplete)
        assert evidence['source_manifest_drift']['status'] == 'UNVERIFIED'
        assert evidence['release_status'] == 'diagnostic-only'
    assert d.source_manifest_drift({'files':[]}, evidence['source_manifest'])['status'] == 'UNVERIFIED'



def test_source_scans_allow_slow_filesystems_but_remain_bounded(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import pytest
    from tools import release_harness_source as source
    (tmp_path/'main_computer').mkdir()
    (tmp_path/'main_computer/a.py').write_bytes(b'abc')
    for full in (True, False):
        ticks = iter(range(0, 100000, 35))
        monkeypatch.setattr(source, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
        progress = []
        manifest = source.scan(tmp_path, full_manifest=full, progress=progress.append)
        assert manifest['file_count'] == 1
        assert source.TIME_LIMIT == 900 and source.PROCESS_TIMEOUT > source.TIME_LIMIT
        assert float(progress[-1].split('elapsed=')[1].split('s')[0]) > 120
        ticks = iter(range(0, 100000, 301))
        monkeypatch.setattr(source, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
        with pytest.raises(ValueError, match=r'SOURCE_SCAN_TIME_LIMIT: .*limit=900s'):
            source.scan(tmp_path, full_manifest=full, progress=lambda _: None)
