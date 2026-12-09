"""NJHE04I: driver-matched CUDA/NCCL profiles and generated-kernel toolchain."""
import argparse
import hashlib
import json
import math
import re
import subprocess
import time
from pathlib import Path

SOURCE = r'''
set -euo pipefail
apt-get update -qq
apt-get install -y --no-install-recommends git ca-certificates
cd /cerium
if [[ ! -d .git ]]; then
    git clone --no-checkout https://github.com/CMU-CAOS/Cerium.git .
    git checkout --detach "$1"
else
    actual=$(git rev-parse HEAD)
    if [[ "$1" != main ]]; then
        wanted=$(git rev-parse "$1")
        [[ "$actual" == "$wanted" ]] || { echo BLOCKED_CACHED_COMMIT_MISMATCH; exit 1; }
    fi
fi
git submodule update --init --recursive
# Export only the small upstream Docker build context, not the checkout.
mkdir -p /reports/upstream-docker
git archive HEAD:docker | tar -x -C /reports/upstream-docker
git rev-parse HEAD > /reports/source_commit.txt
git grep -n -E 'torch[.]export|torch_mlir|import_onnx|from_onnx|from_torch|Qwen3|qwen3' -- cerium benchmarks examples > /reports/frontend-candidates.txt || true
'''
NATIVE = r'''
for py in 3.10 3.12; do
    cmake -S /cerium -B /cerium/build -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE=/usr/bin/python${py} -DPython3_LIBRARY=/usr/lib/python${py} -DCERIUM_DEBUG_EXEC=OFF -DCERIUM_DEBUG_COMPILER=OFF -DCMAKE_CUDA_ARCHITECTURES=86
    cmake --build /cerium/build --target all --parallel "$1"
done
CERIUM_IN_CONTAINER=1 bash ./activate_cerium_venv.sh
'''
# Resolve the compiler inside the selected image, not on Windows or in the
# upstream Makefile. Command-line make assignments override its NVCC default.
NVCC_SETUP = r'''
nvcc=$(command -v nvcc) || { echo BLOCKED_NVCC_NOT_FOUND; exit 1; }
nvcc=$(readlink -f "$nvcc")
[[ -x "$nvcc" ]] || { echo BLOCKED_NVCC_NOT_EXECUTABLE; exit 1; }
version=$("$nvcc" --version)
printf '%s\n' "$version"
expected=${NJHE_CUDA_TOOLKIT%.*}
[[ "$expected" =~ ^[0-9]+\.[0-9]+$ ]] || { echo BLOCKED_CUDA_PROFILE_INVALID; exit 1; }
[[ "$version" == *"release $expected,"* ]] || { echo BLOCKED_NVCC_PROFILE_MISMATCH; exit 1; }
printf 'NJHE04 NVCC %s (CUDA %s)\n' "$nvcc" "$expected"
'''
COMPILE = NVCC_SETUP + r'''
cd /cerium/examples
/cerium/venv_cerium/bin/python3 -m "examples.$1.program" --gpus 1
shopt -s nullglob
root="$1/outputs/$1"
dirs=("$root"/*_1gpus)
((${#dirs[@]} > 0))
for dir in "${dirs[@]}"; do
    name="${dir##*/}"
    make -j1 build_dir output_dir "FNAME=$name" "DIRNAME=$root" CUDA_ARCHITECTURES=86 "NVCC=$nvcc"
    make -j"$2" all "FNAME=$name" "DIRNAME=$root" CUDA_ARCHITECTURES=86 "NVCC=$nvcc"
    mkdir -p "$root/compiled/$name"
    cp -a "$dir/output/." "$root/compiled/$name/"
done
'''
EVALUATE = 'cd /cerium/examples; /cerium/venv_cerium/bin/python3 -m "examples.$1.runner" --gpus 1'
BOOT_COMPILE = NVCC_SETUP + r'''
cd /cerium/benchmarks/bootstrap_32K
/cerium/venv_cerium/bin/python3 bootstrap.py --gpus 1
name=bootstrap_32Kslots_33levels_1gpus
make -j1 build_dir output_dir "FNAME=$name" DIRNAME=outputs CUDA_ARCHITECTURES=86 "NVCC=$nvcc"
make -j"$1" all "FNAME=$name" DIRNAME=outputs CUDA_ARCHITECTURES=86 "NVCC=$nvcc"
mkdir -p "outputs/compiled/$name"
cp -a "outputs/$name/output/." "outputs/compiled/$name/"
'''
BOOT_EVAL = 'cd /cerium/benchmarks/bootstrap_32K; /cerium/venv_cerium/bin/python3 -u bootstrap_runner.py --gpus 1'

# Explicit candidate pairs from NVIDIA's Ubuntu 22.04 CUDA package archive.
# Older toolkits are experimental Cerium ports, not upstream-certified builds.
CUDA_PROFILES = (
    ('13.3.0', '2.30.7-1+cuda13.3'),
    ('13.2.0', '2.30.4-1+cuda13.2'),
    ('13.1.1', '2.29.3-1+cuda13.1'),
    ('13.0.3', '2.28.9-1+cuda13.0'),
    ('12.9.1', '2.30.7-1+cuda12.9'),
    ('12.4.1', '2.27.7-1+cuda12.4'),
)

def select_cuda_profile(text):
    m = re.search(r'CUDA Version:\s*(\d+)\.(\d+)', text)
    if not m:
        raise Failure('BLOCKED_DRIVER_CUDA_VERSION_UNKNOWN')
    available = tuple(map(int, m.groups()))
    for cuda, nccl in CUDA_PROFILES:
        if tuple(map(int, cuda.split('.')[:2])) <= available:
            return cuda, nccl, '.'.join(m.groups())
    raise Failure('BLOCKED_NO_DRIVER_MATCHED_CUDA_PROFILE')

def adapt_dockerfile(path, cuda, nccl):
    original = path.read_text(encoding='utf-8')
    expected = ('nvidia/cuda:13.3.0-devel-ubuntu22.04',
                'libnccl2=2.30.7-1+cuda13.3',
                'libnccl-dev=2.30.7-1+cuda13.3')
    replacements = (f'nvidia/cuda:{cuda}-devel-ubuntu22.04',
                    f'libnccl2={nccl}', f'libnccl-dev={nccl}')
    if any(original.count(x) != 1 for x in expected):
        raise Failure('BLOCKED_UPSTREAM_DOCKERFILE_DRIFT')
    path.with_name('Dockerfile.upstream.txt').write_text(original, encoding='utf-8')
    for a, b in zip(expected, replacements):
        original = original.replace(a, b)
    path.write_text(original, encoding='utf-8')

class Failure(Exception):
    def __init__(self, status, code=1):
        self.status, self.code = status, code
        super().__init__(status)

class Smoke:
    def __init__(self, args):
        self.args = args
        self.report_dir = Path(args.report).resolve()
        self.report_dir.mkdir(parents=True, exist_ok=True)
        self.volume = 'nanojev-njhe04-cerium-' + hashlib.sha256(args.revision.encode()).hexdigest()[:16]
        self.name = 'nanojev-njhe04-cerium-' + self.report_dir.name.removeprefix('cerium-').lower()
        self.report = dict(schema='nanojev.he04.cerium.v1', status='RUNNING', stage='initialization', source_commit='', image='', verified_gpu_examples=0, gpu_bootstrap_pass=False, bootstrap_max_abs_error=None, bootstrap_average_ms=None, cuda_architecture=86, security_audit='NOT_PERFORMED', target='Qwen/Qwen3-0.6B', encrypted_full_backbone_pass=False, automatic_qwen_importer='NOT_ESTABLISHED', production_modified=False, orchestration='host_docker_cli', source_volume=self.volume, requested_revision=args.revision, stages=[])

    def save(self):
        tmp = self.report_dir / 'report.json.tmp'
        tmp.write_text(json.dumps(self.report, indent=2), encoding='utf-8')
        tmp.replace(self.report_dir / 'report.json')

    def cleanup(self):
        try:
            subprocess.run(['docker', 'rm', '-f', self.name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def stage(self, name, argv, container=False):
        self.report['stage'] = name
        self.save()
        print('NJHE04 CERIUM', name, flush=True)
        start = time.monotonic()
        path = self.report_dir / (name + '.log')
        code = 1
        reason = 'FRONTIER_STAGE_FAIL'
        try:
            with path.open('wb') as log:
                try:
                    code = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=self.args.seconds, check=False).returncode
                except subprocess.TimeoutExpired:
                    code, reason = 124, 'FRONTIER_TIME_OR_MEMORY_LIMIT'
                    log.write(b'\nNJHE04 stage time budget exceeded\n')
                except OSError as exc:
                    code, reason = 1, 'BLOCKED_DOCKER_CLI' if name == 'docker_engine' else 'FRONTIER_STAGE_FAIL'
                    log.write(str(exc).encode('utf-8', errors='replace'))
        finally:
            if container:
                self.cleanup()
        elapsed = time.monotonic() - start
        if code in (124, 137):
            reason = 'FRONTIER_TIME_OR_MEMORY_LIMIT'
        entry = dict(stage=name, exit_code=code, seconds=elapsed, status='PASS' if code == 0 else 'FAIL')
        if code:
            with path.open('rb') as log:
                log.seek(max(0, path.stat().st_size - 8192))
                entry['diagnostic_tail'] = log.read().decode('utf-8', errors='replace')
            print(entry['diagnostic_tail'], flush=True)
        self.report['stages'].append(entry)
        with (self.report_dir / 'timing.tsv').open('a', encoding='utf-8') as timing:
            timing.write(f'{name}\t{code}\t{elapsed:.3f}\n')
        self.save()
        if code:
            raise Failure(reason, code)
        return path

    def container(self, name, image, command, *, gpu=False, offline=False, reports=False, workdir=True, extra=()):
        argv = ['docker', 'run', '--rm', '--init', '--name', self.name, '--memory', self.args.memory, '--memory-swap', self.args.memory, '--mount', f'type=volume,source={self.volume},target=/cerium']
        if reports:
            argv += ['--mount', f'type=bind,source={self.report_dir},target=/reports']
        if workdir:
            argv += ['-w', '/cerium', '-e', 'PYTHONPATH=/cerium:/cerium/build/cerium/python', '-e', 'LD_LIBRARY_PATH=/cerium/build/cerium/runtime']
        if gpu:
            argv += ['--gpus', 'device=0']
        if offline:
            argv += ['--network', 'none']
        return self.stage(name, argv + list(extra) + [image] + list(command), container=True)

    def execute(self):
        self.save()
        code = 0
        try:
            path = self.stage('docker_engine', ['docker', 'info', '--format', '{{.OSType}}'])
            if path.read_text(encoding='utf-8').strip() != 'linux':
                raise Failure('BLOCKED_LINUX_DOCKER')
            # Probe the existing driver through a neutral Linux image before any CUDA build.
            driver = self.stage('driver_probe', ['docker', 'run', '--rm', '--name', self.name, '--gpus', 'device=0', '--network', 'none', 'ubuntu:24.04', 'nvidia-smi'], container=True)
            cuda, nccl, reported = select_cuda_profile(driver.read_text(errors='replace'))
            self.volume += '-cuda' + cuda.replace('.', '-')
            self.report.update(driver_cuda_version=reported, cuda_toolkit=cuda, nccl_package=nccl, source_volume=self.volume, upstream_cuda_profile=(cuda == '13.3.0'))
            self.save()
            print(f'NJHE04 CERIUM CUDA profile {cuda} NCCL {nccl} (driver reports {reported})', flush=True)
            self.container('cuda_base_preflight', f'nvidia/cuda:{cuda}-base-ubuntu22.04', ['nvidia-smi'], gpu=True, offline=True, workdir=False)
            self.container('source_checkout', 'ubuntu:24.04', ['bash', '-euc', SOURCE, 'bash', self.args.revision], reports=True, workdir=False)
            commit = (self.report_dir / 'source_commit.txt').read_text().strip()
            if not re.fullmatch(r'[0-9a-f]{40}', commit):
                raise Failure('BLOCKED_SOURCE_COMMIT_INVALID')
            self.report['source_commit'] = commit
            image = 'nanojev-njhe04-cerium:' + commit[:12] + '-cuda' + cuda
            adapt_dockerfile(self.report_dir / 'upstream-docker' / 'Dockerfile', cuda, nccl)
            self.report['image'] = image
            self.save()
            if not self.args.no_build:
                self.stage('image_build', ['docker', 'build', '-t', image, str(self.report_dir / 'upstream-docker')])
            else:
                self.stage('image_reuse', ['docker', 'image', 'inspect', image, '--format', '{{.Id}}'])
            self.container('gpu_visibility', image, ['nvidia-smi', '--query-gpu=name,memory.total,memory.free,driver_version', '--format=csv'], gpu=True, offline=True, workdir=False)
            toolkit_env = ('-e', f'NJHE_CUDA_TOOLKIT={cuda}')
            self.container('generated_toolchain_preflight', image, ['bash', '-euc', NVCC_SETUP], offline=True, extra=toolkit_env)
            if not self.args.no_build:
                self.container('native_build', image, ['bash', '-euc', NATIVE, 'bash', str(self.args.threads)])
            for example in ('addition', 'rotation', 'relinearization', 'rescale'):
                self.container('compile_' + example, image, ['bash', '-euc', COMPILE, 'bash', example, str(self.args.threads)], offline=True, extra=toolkit_env)
                log = self.container('evaluate_' + example, image, ['bash', '-euc', EVALUATE, 'bash', example], gpu=True, offline=True)
                if not re.search(r'maximum absolute error: [0-9]', log.read_text(errors='replace')):
                    raise Failure('FAIL_MISSING_NUMERICAL_EVIDENCE')
                self.report['verified_gpu_examples'] += 1
                self.save()
            self.container('compile_bootstrap', image, ['bash', '-euc', BOOT_COMPILE, 'bash', str(self.args.threads)], offline=True, extra=toolkit_env)
            log = self.container('evaluate_bootstrap', image, ['bash', '-euc', BOOT_EVAL], gpu=True, offline=True, extra=('-e', 'CERIUM_RUNTIME_NUM_ITERS=3'))
            self.report['stage'] = 'verify_bootstrap'
            content = log.read_text(errors='replace')
            error = re.findall(r'^Max Absolute Error:\s*([^,\s]+)', content, re.M)
            ms = re.findall(r'Average Execution Time\s*=\s*([^\s]+)\s+milliseconds', content)
            if not error or not ms:
                raise Failure('FAIL_MISSING_BOOTSTRAP_EVIDENCE')
            try:
                e, t = float(error[-1]), float(ms[-1])
            except ValueError:
                raise Failure('FAIL_MISSING_BOOTSTRAP_EVIDENCE')
            if not (math.isfinite(e) and math.isfinite(t) and 0 <= e <= 0.001 and 0 < t < 1e12):
                raise Failure('FRONTIER_BOOTSTRAP_ACCURACY_OR_TIMING')
            self.report.update(gpu_bootstrap_pass=True, bootstrap_max_abs_error=e, bootstrap_average_ms=t, stage='full_qwen_import', status='PASS_GPU_QUALIFICATION_QWEN_IMPORTER_UNESTABLISHED')
            (self.report_dir / 'full_qwen_import.log').write_text('GPU qualification passed; automatic Qwen importer and full encrypted backbone not established.\n')
        except Failure as exc:
            self.report['status'], code = exc.status, exc.code
        except KeyboardInterrupt:
            self.cleanup()
            self.report['status'], code = 'INTERRUPTED', 130
        except Exception as exc:
            self.report['status'], code = 'FRONTIER_STAGE_FAIL', 1
            self.report['exception'] = repr(exc)
            print(repr(exc), flush=True)
        finally:
            self.save()
            print(f'NJHE04 CERIUM {self.report["status"]} stage={self.report["stage"]} exit={code} report={self.report_dir}', flush=True)
        return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report')
    parser.add_argument('--revision', default='main')
    parser.add_argument('--seconds', type=int, default=1800)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--memory', default='18g')
    parser.add_argument('--no-build', action='store_true')
    args = parser.parse_args()
    return Smoke(args).execute()

if __name__ == '__main__':
    raise SystemExit(main())
