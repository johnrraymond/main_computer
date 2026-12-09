"""Host-side qualification harness tests; no CUDA or Docker required."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'docker/njhe04/cerium_smoke.sh'

@pytest.mark.skipif(not shutil.which('bash') or not shutil.which('timeout') or os.name == 'nt', reason='Linux shell fixture')
@pytest.mark.parametrize('mode, expected, code', [
    ('pass', 'PASS_GPU_QUALIFICATION_QWEN_IMPORTER_UNESTABLISHED', 0),
    ('bad_accuracy', 'FRONTIER_BOOTSTRAP_ACCURACY_OR_TIMING', 1),
    ('missing_timing', 'FAIL_MISSING_BOOTSTRAP_EVIDENCE', 1),
    ('compile_fail', 'FRONTIER_STAGE_FAIL', 42),
])
def test_qualification_reporting(tmp_path, mode, expected, code):
    home = tmp_path / 'home'
    (home / '.cache/nanojev-njhe04/cerium/.git').mkdir(parents=True)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    git = bin_dir / 'git'
    git.write_text('#!/bin/bash\ncase "$*" in *rev-parse*) echo 0123456789abcdef0123456789abcdef01234567;; esac\n')
    docker = bin_dir / 'docker'
    docker.write_text('''#!/bin/bash
case "$*" in
  'info '*) echo linux;;
  *nvidia-smi*) echo 'NVIDIA GeForce RTX 3060 Laptop GPU, 6144 MiB, 5000 MiB, mock';;
  *bootstrap.py*)
    [[ "$*" == *CUDA_ARCHITECTURES=86* ]] || exit 90
    if [[ "$MODE" == compile_fail ]]; then exit 42; fi;;
  *bootstrap_runner.py*)
    if [[ "$MODE" == bad_accuracy ]]; then echo 'Max Absolute Error: 2.0e-02, Precision Bits: 5.64'; else echo 'Max Absolute Error: 1.0e-06, Precision Bits: 19.93'; fi
    if [[ "$MODE" != missing_timing ]]; then echo 'Average Execution Time = 25.3 milliseconds'; fi;;
  *'.program'*) [[ "$*" == *CUDA_ARCHITECTURES=86* ]] || exit 91;;
  *'.runner'*) echo 'maximum absolute error: 1.2e-06';;
esac
exit 0
''')
    for p in (git, docker): p.chmod(0o755)
    env = dict(os.environ, HOME=str(home), PATH=f'{bin_dir}:{os.environ["PATH"]}', MODE=mode)
    report_dir = tmp_path / 'report'
    result = subprocess.run(['bash', str(SCRIPT), str(report_dir), 'main', '30', '2', '18g', '1'], env=env, capture_output=True, text=True)
    assert result.returncode == code, result.stdout + result.stderr
    report = json.loads((report_dir / 'report.json').read_text())
    assert report['status'] == expected
    assert report['verified_gpu_examples'] == 4
    assert report['gpu_bootstrap_pass'] == (mode == 'pass')
    assert report['encrypted_full_backbone_pass'] is False
    assert report['automatic_qwen_importer'] == 'NOT_ESTABLISHED'
    if mode == 'pass':
        assert report['bootstrap_max_abs_error'] == 1e-6
        assert report['bootstrap_average_ms'] == 25.3
