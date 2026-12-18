from pathlib import Path
import json
import pytest
from tools import wec06b_docker as d


def test_readonly_model_and_source_mounts(tmp_path):
    source, reports, weights = (tmp_path/x for x in ('source', 'reports', 'weights'))
    for p in (source, reports, weights): p.mkdir()
    a = d.parser().parse_args(['--model-store', str(weights), '--tokens-only', '--repeats', '3'])
    cmd = d.run_command('docker', 'sha256:test', 'wec06b-test', source, reports, a)
    assert '--gpus' in cmd and cmd[cmd.index('--gpus')+1] == 'all'
    assert '--privileged' not in cmd and '-p' not in cmd
    assert cmd[cmd.index('--network')+1] == 'none'
    mounts = [cmd[i+1] for i, x in enumerate(cmd) if x == '--mount']
    assert len(mounts) == 3
    assert any('target=/work,readonly' in x for x in mounts)
    assert any('target=/weights,readonly' in x for x in mounts)
    assert any(x.endswith('target=/reports') for x in mounts)
    assert cmd[cmd.index('--model-store')+1] == '/weights'
    assert cmd[cmd.index('--repeats')+1] == '3'
    assert '--tokens-only' in cmd


def test_runtime_check_does_not_need_model(tmp_path):
    a = d.parser().parse_args(['--check-runtime', '--model-store', str(tmp_path/'missing')])
    cmd = d.run_command('docker', 'sha256:test', 'wec06b-test', tmp_path, tmp_path, a)
    assert cmd.count('--mount') == 2
    assert '--check-runtime' in cmd and '--model-store' not in cmd


def test_single_file_override_and_cpu_explicit(tmp_path):
    model = tmp_path/'a.gguf'; model.touch()
    a = d.parser().parse_args(['--gguf', str(model), '--probe-only', '--gpu-layers', '0'])
    cmd = d.run_command('docker', 'sha256:test', 'wec06b-test', tmp_path, tmp_path, a)
    assert cmd[cmd.index('--gpus')+1] == 'all'
    assert cmd[cmd.index('--gpu-layers')+1] == '0'
    assert 'PYTHONFAULTHANDLER=1' in cmd
    assert any(x.endswith('target=/weights/model.gguf,readonly') for x in cmd)
    assert cmd[cmd.index('--gguf')+1] == '/weights/model.gguf'
    assert '--probe-only' in cmd


def test_staging_preserves_exact_source_and_no_other_files(tmp_path):
    src = tmp_path/'src'; dst = tmp_path/'dst'
    for rel in d.SOURCE_FILES:
        p = src/rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(rel)
    (src/'unrelated.txt').write_text('not mounted')
    hashes = d.stage_source(src, dst)
    assert set(hashes) == set(d.SOURCE_FILES)
    assert {str(p.relative_to(dst)).replace('\\','/') for p in dst.rglob('*') if p.is_file()} == set(d.SOURCE_FILES)
    assert all((dst/rel).read_bytes() == (src/rel).read_bytes() for rel in hashes)


def test_missing_docker_reports_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(d.shutil, 'which', lambda _: None)
    assert d.main(['--report-root', str(tmp_path), '--check-runtime']) == 2
    report = json.loads(next(tmp_path.glob('*/launcher.json')).read_text())
    assert report['status'] == 'BLOCKED' and report['guest_report'] is None


@pytest.mark.parametrize('guest_status,live,rc,expected', [
    ('PROBE_PASS', True, 0, 'PROBE_PASS'),
    ('PROBE_PASS', False, 0, 'INCOMPLETE'),
    ('BLOCKED', False, 2, 'BLOCKED'),
    ('RUNNING', True, 137, 'INCOMPLETE'),
    (None, False, 0, 'BLOCKED'),
])
def test_launcher_requires_actual_guest_evidence(tmp_path, monkeypatch, guest_status, live, rc, expected):
    monkeypatch.setattr(d.shutil, 'which', lambda _: 'docker')
    monkeypatch.setattr(d.subprocess, 'check_output', lambda cmd, **kw: 'linux' if cmd[1]=='info' else 'sha256:test')
    monkeypatch.setattr(d.subprocess, 'run', lambda *a, **kw: None)
    monkeypatch.setattr(d, 'stage_source', lambda *args: {})
    def fake_stream(cmd, log):
        if cmd[1] == 'build': return 0
        if guest_status:
            sub = log.parent/'run-test'; sub.mkdir()
            (sub/'report.json').write_text(json.dumps({'schema':'mcel-wec06b-python-token-detection-v1', 'status':guest_status, 'live':live}))
        return rc
    monkeypatch.setattr(d, 'stream', fake_stream)
    assert d.main(['--probe-only','--model-store',str(tmp_path),'--report-root',str(tmp_path)]) == (0 if expected=='PROBE_PASS' else 2)
    assert json.loads(next(tmp_path.glob('*/launcher.json')).read_text())['status'] == expected


def test_source_build_target_and_no_precompiled_binding():
    recipe = (d.REPO/'docker/wec06b/Dockerfile').read_text()
    assert 'AS builder' in recipe and 'COPY --from=builder' in recipe
    assert '--no-binary=llama-cpp-python llama-cpp-python==0.3.37' in recipe
    for flag in ('GGML_NATIVE=OFF', 'GGML_AVX2=ON', 'GGML_AVX512=OFF',
                 'GGML_CPU_ALL_VARIANTS=OFF', 'CMAKE_CUDA_ARCHITECTURES=86'):
        assert flag in recipe
    assert 'avx2-sm86' in d.IMAGE


def test_illegal_instruction_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(d.shutil, 'which', lambda _: 'docker')
    monkeypatch.setattr(d.subprocess, 'check_output', lambda cmd, **kw: 'linux' if cmd[1]=='info' else 'sha256:test')
    monkeypatch.setattr(d.subprocess, 'run', lambda *a, **kw: None)
    monkeypatch.setattr(d, 'stage_source', lambda *args: {})
    monkeypatch.setattr(d, 'stream', lambda cmd, log: 0 if cmd[1]=='build' else 132)
    assert d.main(['--check-runtime','--report-root',str(tmp_path)]) == 2
    report = json.loads(next(tmp_path.glob('*/launcher.json')).read_text())
    assert report['guest_exit_code'] == 132
    assert 'SIGILL' in report['error'] and 'SIGILL' in capsys.readouterr().out
