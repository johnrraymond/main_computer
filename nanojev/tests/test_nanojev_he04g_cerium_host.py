"""Exercise the host Docker orchestration without Docker or CUDA."""
import argparse
import importlib.util
import json
import subprocess
import os
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

PATH = Path(__file__).resolve().parents[1] / 'docker/njhe04/cerium_host.py'
spec = importlib.util.spec_from_file_location('cerium_host', PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

@pytest.mark.parametrize('mode,expected,exit_code', [
    ('pass', 'PASS_GPU_QUALIFICATION_QWEN_IMPORTER_UNESTABLISHED', 0),
    ('bad_accuracy', 'FRONTIER_BOOTSTRAP_ACCURACY_OR_TIMING', 1),
    ('missing_timing', 'FAIL_MISSING_BOOTSTRAP_EVIDENCE', 1),
    ('timeout', 'FRONTIER_TIME_OR_MEMORY_LIMIT', 124),
    ('compile_fail', 'FRONTIER_STAGE_FAIL', 42),
    ('no_build', 'PASS_GPU_QUALIFICATION_QWEN_IMPORTER_UNESTABLISHED', 0),
    ('non_linux', 'BLOCKED_LINUX_DOCKER', 1),
    ('missing_docker', 'BLOCKED_DOCKER_CLI', 1),
])
def test_host_pipeline(tmp_path, mode, expected, exit_code):
    root = tmp_path / 'cerium-test-run'
    args = argparse.Namespace(report=str(root), revision='main', seconds=30, threads=2, memory='18g', no_build=mode=='no_build')
    smoke = mod.Smoke(args)
    calls = []
    def fake_run(argv, **kwargs):
        calls.append(argv)
        assert argv[0] == 'docker'
        if argv[1] == 'rm':
            assert argv == ['docker', 'rm', '-f', smoke.name]
            return subprocess.CompletedProcess(argv, 0)
        output = kwargs['stdout']
        code = 0
        text = ''
        if argv[1] == 'info':
            if mode == 'missing_docker': raise FileNotFoundError('docker')
            text = 'windows\n' if mode == 'non_linux' else 'linux\n'
        elif argv[1] == 'run' and 'ubuntu:24.04' in argv and argv[-1] == 'nvidia-smi':
            assert argv[argv.index('--gpus')+1] == 'device=0'
            text = 'CUDA Version: 13.2\n'
        elif argv[1] == 'run':
            assert f'type=volume,source={smoke.volume},target=/cerium' in argv
            assert '--privileged' not in argv and not any('docker.sock' in x for x in argv)
            assert argv[argv.index('--name')+1] == smoke.name
            if mod.SOURCE in argv:
                assert any(x.endswith('target=/reports') for x in argv)
                (root / 'source_commit.txt').write_text('0123456789abcdef0123456789abcdef01234567\n')
                (root / 'upstream-docker').mkdir()
                (root / 'upstream-docker' / 'Dockerfile').write_text('FROM nvidia/cuda:13.3.0-devel-ubuntu22.04\nRUN apt-get install libnccl2=2.30.7-1+cuda13.3 libnccl-dev=2.30.7-1+cuda13.3\n')
            elif 'nvidia-smi' in argv or mod.EVALUATE in argv or mod.BOOT_EVAL in argv:
                assert argv[argv.index('--gpus')+1] == 'device=0'
                assert argv[argv.index('--network')+1] == 'none'
                if mod.EVALUATE in argv: text = 'maximum absolute error: 1.2e-06\n'
                if mod.BOOT_EVAL in argv:
                    text = 'Max Absolute Error: 2e-2, Precision Bits: 5.64\n' if mode == 'bad_accuracy' else 'Max Absolute Error: 1e-6, Precision Bits: 19.93\n'
                    if mode != 'missing_timing': text += 'Average Execution Time = 25.3 milliseconds\n'
            elif mod.NVCC_SETUP in argv:
                assert 'NJHE_CUDA_TOOLKIT=13.2.0' in argv
                assert '--gpus' not in argv
            elif mod.BOOT_COMPILE in argv:
                assert 'NJHE_CUDA_TOOLKIT=13.2.0' in argv
                assert 'CUDA_ARCHITECTURES=86' in mod.BOOT_COMPILE
                if mode == 'compile_fail': code = 42
                if mode == 'timeout': raise subprocess.TimeoutExpired(argv, 30)
            elif mod.COMPILE in argv:
                assert 'NJHE_CUDA_TOOLKIT=13.2.0' in argv
                assert 'CUDA_ARCHITECTURES=86' in mod.COMPILE
        output.write(text.encode())
        return subprocess.CompletedProcess(argv, code)
    with patch.object(mod.subprocess, 'run', side_effect=fake_run):
        assert smoke.execute() == exit_code
    report = json.loads((root/'report.json').read_text())
    assert report['status'] == expected
    assert report['encrypted_full_backbone_pass'] is False
    assert report['gpu_bootstrap_pass'] == (mode in ('pass','no_build'))
    assert all(c[0]=='docker' for c in calls)
    if mode == 'no_build':
        assert not any(c[1]=='build' or mod.NATIVE in c for c in calls)
        assert any(c[1:3]==['image','inspect'] for c in calls)
    if mode in ('pass','no_build','timeout','compile_fail','missing_timing','bad_accuracy'):
        assert report['verified_gpu_examples'] == 4
    if mode in ('pass','no_build'):
        assert report['bootstrap_max_abs_error'] == 1e-6
        assert report['bootstrap_average_ms'] == 25.3


def test_powershell_launcher_routes_directly_to_host_python():
    code = PATH.with_name('run-cerium.ps1').read_text().lower()
    assert 'cerium_host.py' in code
    assert 'wsl.exe' not in code and 'wslpath' not in code and '$distro' not in code
    assert '& $py @runnerargs' in code


@pytest.mark.parametrize('driver,cuda,nccl', [
    ('13.5','13.3.0','2.30.7-1+cuda13.3'),
    ('13.2','13.2.0','2.30.4-1+cuda13.2'),
    ('13.1','13.1.1','2.29.3-1+cuda13.1'),
    ('13.0','13.0.3','2.28.9-1+cuda13.0'),
    ('12.9','12.9.1','2.30.7-1+cuda12.9'),
    ('12.8','12.4.1','2.27.7-1+cuda12.4'),
])
def test_profile(driver,cuda,nccl):
    assert mod.select_cuda_profile('CUDA Version: '+driver) == (cuda,nccl,driver)

@pytest.mark.parametrize('text', ['no driver', 'CUDA Version: 11.8'])
def test_profile_blocked(text):
    with pytest.raises(mod.Failure): mod.select_cuda_profile(text)

def test_dockerfile_adaptation(tmp_path):
    p = tmp_path / 'Dockerfile'
    orig = 'FROM nvidia/cuda:13.3.0-devel-ubuntu22.04\nRUN apt-get install libnccl2=2.30.7-1+cuda13.3 libnccl-dev=2.30.7-1+cuda13.3\n'
    p.write_text(orig)
    mod.adapt_dockerfile(p,'12.9.1','2.30.7-1+cuda12.9')
    assert '12.9.1-devel' in p.read_text() and p.read_text().count('+cuda12.9') == 2
    assert p.with_name('Dockerfile.upstream.txt').read_text() == orig
    with pytest.raises(mod.Failure): mod.adapt_dockerfile(p,'12.9.1','2.30.7-1+cuda12.9')


@pytest.mark.skipif(not all(shutil.which(x) for x in ('bash','make','readlink')), reason='requires GNU build tools')
@pytest.mark.parametrize('bootstrap', [False, True])
def test_generated_make_uses_selected_nvcc(tmp_path, bootstrap):
    # Run the actual orchestration shell with GNU make, a hardcoded upstream
    # default, and a fake CUDA compiler. No Docker or GPU is needed here.
    tree = tmp_path / 'cerium'
    directory = tree / ('benchmarks/bootstrap_32K' if bootstrap else 'examples')
    directory.mkdir(parents=True)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    nvcc = bin_dir / 'nvcc'
    nvcc.write_text('#!/bin/bash\nif [[ "$1" == --version ]]; then echo "release 13.0, V13.0.3"; else printf "%s\\n" "$*" >> "$NVCC_LOG"; fi\n')
    nvcc.chmod(0o755)
    python = tree / 'venv_cerium/bin/python3'
    python.parent.mkdir(parents=True)
    relative = 'outputs/bootstrap_32Kslots_33levels_1gpus' if bootstrap else 'addition/outputs/addition/main_1gpus'
    python.write_text(f'#!/bin/bash\nmkdir -p {relative}\n')
    python.chmod(0o755)
    (directory / 'Makefile').write_text('NVCC=/usr/local/cuda-13.3/bin/nvcc\n.PHONY: build_dir output_dir all\nbuild_dir output_dir:\n\tmkdir -p $(DIRNAME)/$(FNAME)/output\nall:\n\t$(NVCC) --fake-build $(CUDA_ARCHITECTURES)\n\ttouch $(DIRNAME)/$(FNAME)/output/test.so\n')
    env = dict(os.environ, PATH=str(bin_dir)+os.pathsep+os.environ['PATH'], NJHE_CUDA_TOOLKIT='13.0.3', NVCC_LOG=str(tmp_path/'nvcc.log'))
    script = (mod.BOOT_COMPILE if bootstrap else mod.COMPILE).replace('/cerium/', str(tree)+'/')
    args = ['2'] if bootstrap else ['addition','2']
    result = subprocess.run(['bash','-euc',script,'bash',*args],env=env,capture_output=True,text=True,check=True)
    assert f'NJHE04 NVCC {nvcc} (CUDA 13.0)' in result.stdout
    assert (tmp_path/'nvcc.log').read_text().strip() == '--fake-build 86'
    assert (directory / Path(relative).parent / 'compiled' / Path(relative).name / 'test.so').is_file()
    env['NJHE_CUDA_TOOLKIT'] = '13.3.0'
    failed = subprocess.run(['bash','-euc',script,'bash',*args],env=env,capture_output=True,text=True)
    assert failed.returncode != 0 and 'BLOCKED_NVCC_PROFILE_MISMATCH' in failed.stdout
    assert (tmp_path/'nvcc.log').read_text().strip() == '--fake-build 86'
