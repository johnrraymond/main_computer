"""Run the existing WEC06B in-process logits experiment in a GPU Linux container.

Only the necessary source files, read-only model store (or one explicit GGUF),
and a writable report directory are mounted. No host Python native binding.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid

from tools import wec06a_completion_detection as base

REPO = Path(__file__).resolve().parents[1]
IMAGE = 'main-computer/wec06b-python-cuda:0.3.37-cu130-avx2-sm86'
SOURCE_FILES = (
    'tools/__init__.py', 'tools/wec06a_completion_detection.py',
    'tools/wec06b_python_model.py', 'tools/wec06b_token_detection.py',
    'main_computer/__init__.py', 'main_computer/config.py',
    'main_computer/contract_config.py',
)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    models = p.add_mutually_exclusive_group()
    models.add_argument('--model-store', type=Path)
    models.add_argument('--gguf', type=Path)
    p.add_argument('--gpu-layers', type=int, default=99)
    p.add_argument('--context', type=int, default=base.CONTEXT)
    p.add_argument('--max-tokens', type=int, default=base.OUTPUT_LIMIT)
    p.add_argument('--batch', type=int, default=128)
    p.add_argument('--repeats', type=int, default=1)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--threshold', type=float, default=5.0)
    p.add_argument('--tokens-only', action='store_true')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--check-runtime', action='store_true')
    mode.add_argument('--probe-only', action='store_true')
    p.add_argument('--report-root', type=Path,
                   default=Path('runtime/reports/ring3-verification/WEC06B-docker'))
    return p


def mount(path, destination, *, readonly=True):
    path = Path(path).resolve(strict=True)
    # Docker's --mount has CSV syntax; do not allow ambiguous host paths.
    if any(c in str(path) for c in ',\n\r"'):
        raise ValueError(f'Unsupported bind path: {path}')
    return ['--mount', f'type=bind,source={path},target={destination}' + (',readonly' if readonly else '')]


def stage_source(repo, stage):
    hashes = {}
    for rel in SOURCE_FILES:
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        data = (repo / rel).read_bytes()
        dest.write_bytes(data)
        hashes[rel] = hashlib.sha256(data).hexdigest()
    return hashes


def run_command(docker, image_id, name, source, reports, a):
    cmd = [docker, 'run', '--rm', '--name', name, '--network', 'none',
           '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
           '--read-only', '--tmpfs', '/tmp:rw,nosuid,nodev,size=256m',
           '--env', 'HOME=/tmp', '--env', 'PYTHONDONTWRITEBYTECODE=1',
           '--env', 'PYTHONFAULTHANDLER=1']
    # The CUDA-linked binding needs libcuda.so.1 even for zero offloaded layers.
    cmd += ['--gpus', 'all']
    cmd += mount(source, '/work') + mount(reports, '/reports', readonly=False)
    model_args = []
    if not a.check_runtime:
        if a.gguf is not None:
            if not a.gguf.is_file(): raise ValueError('GGUF override must be a file')
            cmd += mount(a.gguf, '/weights/model.gguf')
            model_args = ['--gguf', '/weights/model.gguf']
        else:
            store = Path(a.model_store or os.getenv('OLLAMA_MODELS') or Path.home()/'.ollama/models').expanduser()
            if not store.is_dir(): raise ValueError(f'Local model store missing: {store}')
            cmd += mount(store, '/weights')
            model_args = ['--model-store', '/weights']
    cmd += [image_id, '--report-root', '/reports', *model_args]
    for opt in ('gpu_layers', 'context', 'max_tokens', 'batch', 'repeats', 'seed', 'threshold'):
        cmd += ['--' + opt.replace('_', '-'), str(getattr(a, opt))]
    for opt in ('tokens_only', 'check_runtime', 'probe_only'):
        if getattr(a, opt): cmd.append('--' + opt.replace('_', '-'))
    return cmd


def stream(cmd, log):
    print('WEC06B DOCKER', subprocess.list2cmdline(cmd), flush=True)
    with log.open('w', encoding='utf-8') as f, subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', bufsize=1) as proc:
        try:
            for line in proc.stdout:
                print(line, end='', flush=True)
                f.write(line); f.flush()
            return proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            raise


def main(argv=None):
    a = parser().parse_args(argv)
    root = (a.report_root / (dt.datetime.now(dt.timezone.utc).strftime('run-%Y%m%dT%H%M%SZ-') + uuid.uuid4().hex[:8])).resolve()
    root.mkdir(parents=True)
    report = {'schema': 'mcel-wec06b-docker-launch-v1', 'status': 'RUNNING',
              'image_tag': IMAGE, 'guest_status': None, 'guest_report': None}
    def save():
        tmp = root/'launcher.tmp'
        tmp.write_text(json.dumps(report, indent=2), encoding='utf-8')
        tmp.replace(root/'launcher.json')
    save(); print('WEC06B DOCKER REPORT', root/'launcher.json', flush=True)
    docker = shutil.which('docker')
    name = 'wec06b-' + uuid.uuid4().hex[:16]
    launched = False
    try:
        if not docker: raise RuntimeError('Docker CLI unavailable')
        os_type = subprocess.check_output([docker, 'info', '--format', '{{.OSType}}'], text=True).strip()
        if os_type != 'linux': raise RuntimeError(f'Expected Linux Docker containers, got {os_type!r}')
        context = REPO/'docker/wec06b'
        report['dockerfile_sha256'] = hashlib.sha256((context/'Dockerfile').read_bytes()).hexdigest()
        build = [docker, 'build', '--tag', IMAGE, str(context)]
        report['build_command'] = build; save()
        if stream(build, root/'build.log') != 0: raise RuntimeError('CUDA image build failed; see build.log')
        image_id = subprocess.check_output([docker, 'image', 'inspect', '--format', '{{.Id}}', IMAGE], text=True).strip()
        if not image_id.startswith('sha256:'): raise RuntimeError('Docker image identity unavailable')
        report['image_id'] = image_id
        with tempfile.TemporaryDirectory(prefix='wec06b-source-') as temp:
            source = Path(temp)
            report['source_sha256'] = stage_source(REPO, source)
            cmd = run_command(docker, image_id, name, source, root, a)
            report['run_command'] = cmd; save()
            launched = True
            rc = stream(cmd, root/'guest.log')
            report['guest_exit_code'] = rc
            if rc != 0:
                signal_name = {132: 'SIGILL', 134: 'SIGABRT', 137: 'SIGKILL', 139: 'SIGSEGV'}.get(rc)
                report['error'] = f'Guest exited {rc}' + (f' ({signal_name})' if signal_name else '') + '; see guest.log'
                print('WEC06B DOCKER', report['error'], flush=True)
            candidates = list(root.glob('run-*/report.json'))
            if len(candidates) == 1:
                guest = json.loads(candidates[0].read_text(encoding='utf-8'))
                report['guest_report'] = str(candidates[0].relative_to(root))
                report['guest_status'] = guest.get('status')
                if guest.get('schema') != 'mcel-wec06b-python-token-detection-v1':
                    raise RuntimeError('Unexpected guest report schema')
            expected = 'PROBE_PASS' if a.probe_only else 'COMPLETE'
            if rc == 0 and a.check_runtime:
                report['status'] = 'RUNTIME_CHECK_PASS'
            elif rc == 0 and len(candidates) == 1 and report['guest_status'] == expected and guest.get('live') is True:
                report['status'] = expected
            else:
                report['status'] = 'BLOCKED' if not candidates or report['guest_status'] == 'BLOCKED' else 'INCOMPLETE'
            save()
            print('WEC06B DOCKER', report['status'], flush=True)
            return 0 if report['status'] in ('RUNTIME_CHECK_PASS', 'PROBE_PASS', 'COMPLETE') else 2
    except (Exception, KeyboardInterrupt) as exc:
        report.update(status='INCOMPLETE' if launched else 'BLOCKED', error=f'{type(exc).__name__}: {exc}')
        save(); print('WEC06B DOCKER', report['status'], report['error'], flush=True)
        return 2
    finally:
        if docker and launched:
            subprocess.run([docker, 'rm', '-f', name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == '__main__':
    raise SystemExit(main())
