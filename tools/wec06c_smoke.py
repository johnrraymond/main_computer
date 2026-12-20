"""One-command live WEC token detection; binary wheels only, no native build."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid

from tools import wec06b_docker as prior

REPO = Path(__file__).resolve().parents[1]
OLD_IMAGE = 'main-computer/wec06b-python-cuda:0.3.37-cu130'
BASE_IMAGE = 'main-computer/wec06c-python-base:cu130'
CUDA_BASE = 'nvidia/cuda:13.0.2-runtime-ubuntu24.04@sha256:6a0e31b59e70890446f2c17356d6efc0d54260090a8c63d6ca7c2ad049db95d2'
WHEEL = 'llama_cpp_python-0.4.10+cu130-cp312-cp312-linux_x86_64.whl'
WHEEL_HASH = 'b48e174db748b78b8186290e3122238f7ba80aa295c1455e5a763ce3e1d9d567'
WHEEL_URL = 'https://github.com/JamePeng/llama-cpp-python/releases/download/v0.4.10-cu130-linux-20261205/' + WHEEL
# The replacement binding explicitly caps NumPy and requires Pillow.
DEPENDENCIES = ('numpy==2.3.2', 'Pillow==11.3.0', 'jinja2==3.1.6',
                'diskcache==5.6.4', 'typing-extensions==4.16.0', 'MarkupSafe==3.0.3')
BASE_RECIPE = f'''FROM {CUDA_BASE}
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates libgomp1 libstdc++6 && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/wec06b
ENV PATH=/opt/wec06b/bin:$PATH
'''
# Provision the binary runtime once, outside the experimental container.
INSTALL = '''import subprocess, sys
from pathlib import Path
import hashlib
wheel_dir = Path('/wheel')
expected = %r
wheel = wheel_dir / %r
with wheel.open('rb') as f:
    if hashlib.file_digest(f, 'sha256').hexdigest() != expected:
        raise RuntimeError('Native wheel hash mismatch')
subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-index', '--no-deps',
                '--only-binary=:all:', '--no-cache-dir', '--find-links=/wheel',
                str(wheel), *%r], check=True)
subprocess.run([sys.executable, '-m', 'pip', 'check'], check=True)
''' % (WHEEL_HASH, WHEEL, DEPENDENCIES)

# Shared by provisioning and each fresh experiment process.
BACKENDS = '''from pathlib import Path
# This pinned wheel uses dynamically loaded backend plugins. Importing the
# core library is not enough to register CUDA or the compatible CPU backend.
import ctypes
import llama_cpp
from llama_cpp._ggml import ggml_backend_load_all_from_path, ggml_backend_reg_count
lib_dir = Path(llama_cpp.__file__).resolve().parent / 'lib'
if not lib_dir.is_dir():
    raise RuntimeError('Packaged backend directory missing: ' + str(lib_dir))
print('WEC06C BACKEND DISCOVERY', lib_dir, flush=True)
llama_cpp.llama_backend_init()
ggml_backend_load_all_from_path(ctypes.c_char_p(str(lib_dir).encode('utf-8')))
print('WEC06C BACKEND REGISTRY', ggml_backend_reg_count(), flush=True)
'''

SETUP = INSTALL + BACKENDS + '''
if not llama_cpp.llama_supports_gpu_offload():
    raise RuntimeError('CUDA runtime qualification failed')
print('WEC06C RUNTIME QUALIFIED', llama_cpp.__version__, flush=True)
'''
# Keep the C3 runtime identity: selective installation produces the same
# pinned environment and qualification. Changing provisioning mechanics
# must not invalidate an already retained C3 image.
RUNTIME_KEY = hashlib.sha256((CUDA_BASE + BASE_RECIPE + WHEEL_URL + SETUP).encode()).hexdigest()
RUNTIME_IMAGE = 'main-computer/wec06c-python-cuda:cu130-' + RUNTIME_KEY[:16]
GUEST = BACKENDS + '''import sys
from tools.wec06b_python_model import load_binding
import json
args = sys.argv[1:]
gpu_layers = int(args[args.index('--gpu-layers') + 1])
print('WEC06C NATIVE PREFLIGHT', json.dumps(load_binding(gpu_layers != 0)[2]), flush=True)
if '--check-runtime' not in args:
    from tools.wec06b_token_detection import main
    sys.exit(main(args))
'''


def parser():
    p = prior.parser()
    p.description = __doc__
    p.set_defaults(gpu_layers=4, tokens_only=True,
                   report_root=Path('runtime/reports/ring3-verification/WEC06C'))
    p.add_argument('--bakeoff', action='store_true', help='Run WEC07AB comparative evidence detection')
    p.add_argument('--semantic', dest='tokens_only', action='store_false',
                   help='Also run the slower semantic-verdict battery')
    p.add_argument('--dont-trust-model-manifest', action='store_true',
                   help='Fully hash the local GGUF and verify it against the manifest digest '
                        '(default: trust the manifest digest and skip full hashing; '
                        'digest is reported as unverified)')
    p.add_argument('--rebuild-runtime', action='store_true',
                   help='Explicitly replace the cached binary runtime (no compilation)')
    p.add_argument('--scheduler', action='store_true',
                   help='Replay/verify the frozen chat bundle under simulated async arrivals')
    p.add_argument('--replays', type=int, default=5,
                   help='Scheduler completions drawn from the bundle (bundle grows to meet demand)')
    p.add_argument('--chats', type=int, default=4, help='Simulated async chat streams')
    p.add_argument('--monitor-workers', type=int, default=1,
                   help='Simulated parallel monitor drain (1-8)')
    p.add_argument('--bundle', type=Path, default=Path('tools/wec_scheduler_bundle.json'),
                   help='Scheduler bundle path (default: checked-in bundle in the repo)')
    p.add_argument('--regenerate', action='store_true',
                   help='Discard and rebuild the scheduler bundle up to --replays entries')
    return p


# The guest source mount (/work) is a staged read-only copy, so the bundle
# cannot be written in place in the repo. It travels through the writable
# reports mount instead: the launcher stages the host bundle there before
# the guest run and copies it back afterwards, even on guest failure, so
# ratchet appends survive a crash.
GUEST_BUNDLE = '/reports/wec_scheduler_bundle.json'


def host_bundle_path(a):
    path = Path(a.bundle)
    return path if path.is_absolute() else (REPO / path if str(path) == 'tools/wec_scheduler_bundle.json'
                                            else Path.cwd() / path)


def inspect_image(docker, image):
    r = subprocess.run([docker, 'image', 'inspect', '--format', '{{.Id}}', image],
                       capture_output=True, text=True)
    if r.returncode == 0:
        identity = r.stdout.strip()
        if not identity.startswith('sha256:'):
            raise RuntimeError('Invalid Docker image identity: ' + repr(identity))
        return identity
    if 'no such image' in r.stderr.lower() or 'no such object' in r.stderr.lower():
        return None
    raise RuntimeError('Docker image inspection failed: ' + r.stderr.strip())



# Docker images get reaped externally (prune/cleanup); a rebuild costs a
# multi-GB pull + wheel install. Preserve the qualified runtime as a tar
# archive under runtime/ and docker-load it before provisioning.
ARCHIVE_DIR = REPO / 'runtime/docker-images'
ARCHIVE_PATH = ARCHIVE_DIR / 'wec06c-runtime.tar'
ARCHIVE_SIDECAR = ARCHIVE_DIR / 'wec06c-runtime.json'


def save_runtime_archive(docker, image_id):
    try:
        if ARCHIVE_PATH.exists() and ARCHIVE_SIDECAR.exists():
            sidecar = json.loads(ARCHIVE_SIDECAR.read_text(encoding='utf-8'))
            if sidecar.get('image_id') == image_id:
                return 'already-archived'
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = ARCHIVE_PATH.with_suffix('.tar.tmp')
        r = subprocess.run([docker, 'save', '-o', str(tmp), RUNTIME_IMAGE],
                           capture_output=True, text=True)
        if r.returncode:
            print('WEC06C ARCHIVE SAVE FAILED (non-fatal)', r.stderr.strip(), flush=True)
            return 'save-failed'
        tmp.replace(ARCHIVE_PATH)
        ARCHIVE_SIDECAR.write_text(json.dumps(
            {'image': RUNTIME_IMAGE, 'image_id': image_id,
             'runtime_key': RUNTIME_KEY, 'size': ARCHIVE_PATH.stat().st_size},
            indent=2) + '\n', encoding='utf-8')
        print('WEC06C ARCHIVE SAVED', ARCHIVE_PATH, ARCHIVE_PATH.stat().st_size, flush=True)
        return 'saved'
    except Exception as exc:  # preservation must never fail the run
        print('WEC06C ARCHIVE SAVE FAILED (non-fatal)', exc, flush=True)
        return 'save-failed'


def load_runtime_archive(docker):
    if not ARCHIVE_PATH.exists():
        return None
    print('WEC06C ARCHIVE LOAD', ARCHIVE_PATH, flush=True)
    r = subprocess.run([docker, 'load', '-i', str(ARCHIVE_PATH)],
                       capture_output=True, text=True)
    if r.returncode:
        print('WEC06C ARCHIVE LOAD FAILED (non-fatal)', r.stderr.strip(), flush=True)
        return None
    return inspect_image(docker, RUNTIME_IMAGE)

def remove_container(docker, name):
    subprocess.run([docker, 'rm', '-f', name], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=False, timeout=20)


def stream(cmd, path, *, container=None):
    print('WEC06C', subprocess.list2cmdline(cmd), flush=True)
    with path.open('w', encoding='utf-8') as log:
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding='utf-8', errors='replace', bufsize=1) as proc:
            try:
                for line in proc.stdout:
                    print(line, end='', flush=True)
                    log.write(line); log.flush()
                return proc.wait()
            except KeyboardInterrupt:
                try:
                    if container: remove_container(cmd[0], container)
                finally:
                    if proc.poll() is None: proc.kill()
                    proc.wait()
                raise


def installed_dependencies(docker, image):
    # Metadata only: never import the defective native library in the base.
    code = """import importlib.metadata as m, json
versions = {}
for name in %r:
    try:
        versions[name] = m.version(name)
    except m.PackageNotFoundError:
        versions[name] = None
print(json.dumps(versions))
""" % ([spec.split('==', 1)[0] for spec in DEPENDENCIES],)
    cmd = [docker, 'run', '--rm', '--pull', 'never', '--network', 'none',
           '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
           '--entrypoint', 'python', image, '-c', code]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError('Base package inventory failed: ' + result.stderr.strip())
    versions = json.loads(result.stdout)
    if not isinstance(versions, dict) or set(versions) != {x.split('==', 1)[0] for x in DEPENDENCIES}:
        raise RuntimeError('Incomplete base package inventory')
    return versions


def missing_dependencies(versions):
    return tuple(spec for spec in DEPENDENCIES
                 if versions[spec.split('==', 1)[0]] != spec.split('==', 1)[1])


def installer_source(required):
    # Always verify the native wheel during provisioning. Matching metadata
    # alone does not establish the provenance of a base's native binary.
    return SETUP.replace(repr(DEPENDENCIES), repr(tuple(required)), 1)


def download_command(docker, image, name, wheels, required):
    return [docker, 'run', '--rm', '--pull', 'never', '--name', name,
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
            *prior.mount(wheels, '/wheel', readonly=False), '--entrypoint', 'python', image,
            '-m', 'pip', 'download', '--only-binary=:all:', '--no-deps', '--no-cache-dir',
            '--dest', '/wheel', WHEEL_URL + '#sha256=' + WHEEL_HASH, *required]


def install_command(docker, image, name, wheels):
    # Keep this container until the successful installation is committed.
    # No network, repository, model or report mounts are available here.
    return [docker, 'run', '--pull', 'never', '--name', name, '--network', 'none',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--gpus', 'all',
            *prior.mount(wheels, '/wheel'), '--entrypoint', 'python', image,
            '-u', '-X', 'faulthandler', '/wheel/wec06c_install.py']


def experiment_command(docker, image, name, source, reports, a):
    # Keep the existing disposable writable layer for runtime scratch space.
    # Dependencies are already installed in the retained image.
    cmd = prior.run_command(docker, image, name, source, reports, a)
    cmd.remove('--read-only')
    i = cmd.index('--tmpfs'); del cmd[i:i+2]
    i = cmd.index(image)
    cmd[i:i] = ['--pull', 'never', '--workdir', '/work', '--entrypoint', 'python']
    i = cmd.index(image)
    cmd[i+1:i+1] = ['-u', '-X', 'faulthandler', '/work/wec06c_guest.py']
    if not a.dont_trust_model_manifest:
        cmd.append('--trust-model-manifest')
    if getattr(a, 'bakeoff', False):
        cmd.append('--bakeoff')
    if getattr(a, 'scheduler', False):
        cmd += ['--scheduler', '--replays', str(a.replays), '--chats', str(a.chats),
                '--monitor-workers', str(a.monitor_workers), '--bundle', GUEST_BUNDLE]
        if a.regenerate:
            cmd.append('--regenerate')
    return cmd


def classify_guest(root, rc, a):
    if rc:
        candidates = list(root.glob('run-*/report.json'))
        return ('BLOCKED', None) if not candidates else ('INCOMPLETE', str(candidates[0].relative_to(root)) if len(candidates)==1 else None)
    if a.check_runtime: return 'RUNTIME_CHECK_PASS', None
    candidates = list(root.glob('run-*/report.json'))
    if len(candidates) != 1: return 'BLOCKED', None
    path = candidates[0]
    guest = json.loads(path.read_text(encoding='utf-8'))
    expected = 'PROBE_PASS' if a.probe_only else 'COMPLETE'
    if (guest.get('schema') == 'mcel-wec06b-python-token-detection-v1' and
            guest.get('live') is True and guest.get('status') == expected and
            (not getattr(a, 'bakeoff', False) or a.probe_only or guest.get('bakeoff', {}).get('complete') is True) and
            (not getattr(a, 'scheduler', False) or a.probe_only or guest.get('scheduler', {}).get('complete') is True)):
        return expected, str(path.relative_to(root))
    return 'INCOMPLETE', str(path.relative_to(root))


def main(argv=None):
    p = parser()
    a = p.parse_args(argv)
    if not (1 <= a.replays <= 1000 and 1 <= a.chats <= 64 and 1 <= a.monitor_workers <= 8):
        p.error('Invalid scheduler limits')
    if a.regenerate and not a.scheduler:
        p.error('--regenerate requires --scheduler')
    root = (a.report_root / (dt.datetime.now(dt.timezone.utc).strftime('run-%Y%m%dT%H%M%SZ-') + uuid.uuid4().hex[:8])).resolve()
    root.mkdir(parents=True)
    report = {'schema': 'mcel-wec06c-smoke-v1', 'status': 'RUNNING', 'phase': 'setup',
              'wheel_url': WHEEL_URL, 'wheel_expected_sha256': WHEEL_HASH,
              'dependencies': DEPENDENCIES, 'native_compilation': False,
              'trust_model_manifest': not a.dont_trust_model_manifest}
    def save():
        tmp = root/'launcher.tmp'
        tmp.write_text(json.dumps(report, indent=2), encoding='utf-8')
        tmp.replace(root/'launcher.json')
    save(); print('WEC06C REPORT', root/'launcher.json', flush=True)
    docker = shutil.which('docker')
    name = 'wec06c-' + uuid.uuid4().hex[:12]
    active = None
    try:
        if not docker: raise RuntimeError('Docker CLI unavailable')
        if subprocess.check_output([docker, 'info', '--format', '{{.OSType}}'], text=True).strip() != 'linux':
            raise RuntimeError('Linux Docker engine required')
        with tempfile.TemporaryDirectory(prefix='wec06c-') as temp:
            temp = Path(temp); source = temp/'source'; wheels = temp/'wheels'
            source.mkdir()
            image = None if a.rebuild_runtime else inspect_image(docker, RUNTIME_IMAGE)
            if not image and not a.rebuild_runtime:
                image = load_runtime_archive(docker)
            report.update(runtime_image_tag=RUNTIME_IMAGE, runtime_key=RUNTIME_KEY,
                          runtime_reused=bool(image), rebuild_runtime_requested=a.rebuild_runtime)
            save()
            if image:
                print('WEC06C REUSE RUNTIME', RUNTIME_IMAGE, image, flush=True)
                report['runtime_archive'] = save_runtime_archive(docker, image)
            else:
                wheels.mkdir()
                print('WEC06C PROVISION RUNTIME', RUNTIME_IMAGE, flush=True)
                base_image = inspect_image(docker, OLD_IMAGE) or inspect_image(docker, BASE_IMAGE)
                if not base_image:
                    context = temp/'base'; context.mkdir()
                    (context/'Dockerfile').write_text(BASE_RECIPE, encoding='utf-8')
                    print('WEC06C existing runtime absent; preparing Python base (packages only)', flush=True)
                    rc = stream([docker, 'build', '--tag', BASE_IMAGE, str(context)], root/'base.log')
                    if rc: raise RuntimeError(f'Python base preparation exited {rc}')
                    base_image = inspect_image(docker, BASE_IMAGE)
                    if not base_image: raise RuntimeError('Prepared image unavailable')
                report['base_image_id'] = base_image
                report.update(phase='base-inventory'); save()
                versions = installed_dependencies(docker, base_image)
                required = missing_dependencies(versions)
                report.update(base_dependencies=versions, dependencies_to_install=required,
                              dependencies_reused=[spec for spec in DEPENDENCIES if spec not in required])
                save()
                print('WEC06C REUSE PACKAGES', ', '.join(report['dependencies_reused']) or '(none)', flush=True)
                print('WEC06C INSTALL PACKAGES', WHEEL, *required, flush=True)
                active = name+'-download'; report.update(phase='wheel-download', container=active); save()
                rc = stream(download_command(docker, base_image, active, wheels, required), root/'setup.log', container=active)
                if rc: raise RuntimeError(f'Binary wheel download exited {rc}; see setup.log')
                active = None
                with (wheels/WHEEL).open('rb') as f:
                    actual = hashlib.file_digest(f, 'sha256').hexdigest()
                if actual != WHEEL_HASH: raise RuntimeError('Downloaded native wheel hash mismatch')
                report['wheel_sha256'] = actual
                report['wheel_files'] = {p.name: prior.base.sha_file(p) for p in sorted(wheels.glob('*.whl'))}
                (wheels/'wec06c_install.py').write_text(installer_source(required), encoding='utf-8')
                active = name+'-install'; report.update(phase='runtime-install', container=active); save()
                rc = stream(install_command(docker, base_image, active, wheels), root/'install.log', container=active)
                if rc: raise RuntimeError(f'Runtime installation/qualification exited {rc}; see install.log')
                # Docker commit excludes bind-mounted wheels; retain only the
                # installed environment. Never replace the previous tag on a failed setup.
                report.update(phase='runtime-publish'); save()
                rc = stream([docker, 'commit', '--change', 'CMD ["--version"]',
                             '--change', 'LABEL org.mcel.wec06c.runtime='+RUNTIME_KEY,
                             active, RUNTIME_IMAGE], root/'commit.log', container=active)
                if rc: raise RuntimeError(f'Runtime image publication exited {rc}; see commit.log')
                remove_container(docker, active); active = None
                image = inspect_image(docker, RUNTIME_IMAGE)
                if not image: raise RuntimeError('Published runtime image unavailable')
                print('WEC06C RETAIN RUNTIME', RUNTIME_IMAGE, image, flush=True)
                report['runtime_archive'] = save_runtime_archive(docker, image)
            report['image_id'] = image
            report['source_sha256'] = prior.stage_source(REPO, source)
            if a.bakeoff:
                rel = 'tools/wec07ab_detection.py'
                data = (REPO/rel).read_bytes()
                (source/rel).write_bytes(data)
                report['source_sha256'][rel] = hashlib.sha256(data).hexdigest()
            bundle_host = None
            if a.scheduler:
                rel = 'tools/wec_scheduler.py'
                data = (REPO/rel).read_bytes()
                (source/rel).write_bytes(data)
                report['source_sha256'][rel] = hashlib.sha256(data).hexdigest()
                bundle_host = host_bundle_path(a)
                staged = root/'wec_scheduler_bundle.json'
                if bundle_host.is_file() and not a.regenerate:
                    staged.write_bytes(bundle_host.read_bytes())
                report.update(bundle_path=str(bundle_host),
                              bundle_entries_before=(len(json.loads(staged.read_text(encoding='utf-8'))['entries'])
                                                     if staged.is_file() else 0))
                save()
                print('WEC06C SCHEDULER BUNDLE', bundle_host,
                      'entries', report['bundle_entries_before'],
                      'replays', a.replays, 'chats', a.chats,
                      'monitor-workers', a.monitor_workers, flush=True)
            (source/'wec06c_guest.py').write_bytes(GUEST.encode('utf-8'))
            report['source_sha256']['wec06c_guest.py'] = hashlib.sha256(GUEST.encode()).hexdigest()
            active = name; report.update(phase='experiment', container=active); save()
            cmd = experiment_command(docker, image, active, source, root, a)
            report['run_command'] = cmd; save()
            print('WEC06C STOP COMMAND: docker rm -f', active, flush=True)
            rc = stream(cmd, root/'guest.log', container=active)
            report['guest_exit_code'] = rc
            if bundle_host is not None:
                staged = root/'wec_scheduler_bundle.json'
                if staged.is_file():
                    # Validate before overwriting the host bundle; appends
                    # from a failed guest run still land (ratchet).
                    entries = json.loads(staged.read_text(encoding='utf-8'))['entries']
                    bundle_host.parent.mkdir(parents=True, exist_ok=True)
                    tmp = bundle_host.with_suffix(bundle_host.suffix + '.tmp')
                    tmp.write_bytes(staged.read_bytes())
                    tmp.replace(bundle_host)
                    report['bundle_entries_after'] = len(entries)
                    print('WEC06C SCHEDULER BUNDLE SAVED', bundle_host,
                          'entries', len(entries), flush=True)
                save()
            if rc:
                signal = {132:'SIGILL',134:'SIGABRT',137:'SIGKILL',139:'SIGSEGV'}.get(rc)
                report['error'] = f'Guest exited {rc}' + (f' ({signal})' if signal else '') + '; see guest.log'
            status, guest = classify_guest(root, rc, a)
            report.update(status=status, guest_report=guest, phase='finished'); save()
            print('WEC06C', status, report.get('error',''), flush=True)
            return 0 if status in ('COMPLETE','PROBE_PASS','RUNTIME_CHECK_PASS') else 2
    except (Exception, KeyboardInterrupt) as exc:
        report.update(status='INCOMPLETE' if report['phase']=='experiment' else 'BLOCKED',
                      error=f'{type(exc).__name__}: {exc}')
        save(); print('WEC06C', report['status'], report['error'], flush=True); return 2
    finally:
        if docker and active:
            try: remove_container(docker, active)
            except (OSError, subprocess.SubprocessError) as exc:
                print('WEC06C cleanup warning:', exc, flush=True)


if __name__ == '__main__':
    raise SystemExit(main())
