"""BA06B2: Docker-contained Btrfs checkpoint qualification for the BA06A fixture.

No remote calls, model output execution, production storage, or copy fallback.
The fixture ledger is outside the workspace snapshots. Only fixed lab code runs
with mount privileges, and only a newly created regular-file image is formatted.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, closing
import hashlib
from functools import lru_cache
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid

# Direct script execution works inside the self-contained Docker image.
if __package__:
    from . import bastion_recovery as lab
else:
    import bastion_recovery as lab

REPORT_ROOT = Path('runtime/reports/stable-hub-lab/bastion-cow')
SCHEMA = 'ba06b2.docker-btrfs.v1'
DOCKER_BASE_IMAGE = 'python:3.12-slim'
ASSET_BYTES = 4 * 1024 * 1024
IMAGE_BYTES = 512 * 1024 * 1024


import time as _time
_LOG_START = _time.monotonic()


def log(message):
    elapsed = _time.monotonic() - _LOG_START
    stamp = _time.strftime('%H:%M:%S')
    print(f'BASTION_COW [{stamp} +{elapsed:7.1f}s] ' + str(message),
          file=sys.stderr, flush=True)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def command(*args, timeout=90):
    args = [str(a) for a in args]
    proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, 'LC_ALL': 'C'})
    if proc.returncode:
        raise ValueError(f'{args[0]} {args[1]} failed ({proc.returncode}): '
                         f'{proc.stderr.strip() or proc.stdout.strip()}')
    return proc.stdout.strip()


@lru_cache(maxsize=1)
def asset():
    return hashlib.shake_256(b'BA06B immutable fixture asset').digest(ASSET_BYTES)


def bytes_hash(data):
    return hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=1)
def asset_hash():
    return bytes_hash(asset())


def tree_manifest(path):
    result = {}
    for item in sorted(path.rglob('*')):
        rel = item.relative_to(path).as_posix()
        if item.is_symlink():
            raise ValueError(f'Unexpected symlink: {rel}')
        if item.is_dir():
            result[rel + '/'] = 'directory'
        elif item.is_file():
            result[rel] = bytes_hash(item.read_bytes())
        else:
            raise ValueError(f'Unexpected workspace entry: {rel}')
    return result


def expected_manifest(work):
    return {'inputs/': 'directory', 'products/': 'directory',
            'inputs/asset.bin': asset_hash(),
            **{f'products/{node}.txt': bytes_hash(f'{record["value"]}\n'.encode())
               for node, record in work.items()}}


def verify_workspace(path, state):
    actual = tree_manifest(path)
    require(actual == expected_manifest(state['work']),
            f'Workspace and committed ledger diverge at checkpoint {state["checkpoint"]}')
    return actual


def initialize_workspace(path):
    (path / 'inputs').mkdir()
    (path / 'products').mkdir()
    (path / 'inputs' / 'asset.bin').write_bytes(asset())


def advance(db, path):
    before = lab.inspect(db)
    verify_workspace(path, before)
    checkpoint = lab.step(db)
    after = lab.inspect(db)
    for node, record in after['work'].items():
        old = before['work'].get(node)
        if old is None or old['transaction'] != record['transaction']:
            (path / 'products' / f'{node}.txt').write_bytes(f'{record["value"]}\n'.encode())
    for node in before['work'].keys() - after['work'].keys():
        (path / 'products' / f'{node}.txt').unlink()
    verify_workspace(path, after)
    return checkpoint, after


def resume(db, path):
    for _ in range(lab.MAX_STEPS):
        checkpoint, state = advance(db, path)
        if checkpoint is None:
            return state
    raise ValueError('Workspace did not converge')


def probe_write(path):
    with (path / 'inputs' / 'asset.bin').open('r+b') as stream:
        stream.write(b'BA06B isolated write' * 256)
        stream.flush()
        os.fsync(stream.fileno())


class LocalFixtureExecutor:
    """Explicit test-only executor. Never used by native qualification."""
    backend = 'test-local'

    def initialize(self, db, path):
        initialize_workspace(path)

    def advance(self, db, path):
        return advance(db, path)

    def resume(self, db, path):
        return json.loads(command(sys.executable, str(Path(__file__).resolve()), '--resume', db, path))

    def probe(self, path):
        probe_write(path)


class DockerFixtureExecutor:
    """Fresh non-root fixture processes inside the disposable controller container.

    No nested Docker, host paths, or Docker socket. The controller alone mounts
    and snapshots the newly created image. This is a fixed-fixture test, not a
    production sandbox for arbitrary Agent code.
    """
    backend = 'docker'

    def __init__(self, *, uid=65534, gid=65534):
        require(uid != 0 and gid != 0, 'Fixture process must not run as root')
        self.uid, self.gid = uid, gid
        self.invocations = 0

    def _prepare(self, path):
        os.chown(path, self.uid, self.gid)

    def _run(self, path, action, db=None):
        self._prepare(path)
        args = ['setpriv', '--reuid', str(self.uid), '--regid', str(self.gid),
                '--clear-groups', '--inh-caps=-all', '--ambient-caps=-all',
                '--bounding-set=-all', '--no-new-privs', sys.executable, '-u',
                str(Path(__file__).resolve()), '--docker-child', action]
        if db is not None:
            require(db.name == 'work.sqlite3', 'Unexpected fixture ledger filename')
            self._prepare(db.parent)
            self._prepare(db)
            args.append(str(db))
        args.append(str(path))
        self.invocations += 1
        return command(*args, timeout=180)

    def initialize(self, db, path):
        self._run(path, '--workspace-init')

    def advance(self, db, path):
        checkpoint, state = json.loads(self._run(path, '--advance', db))
        return checkpoint, state

    def resume(self, db, path):
        return json.loads(self._run(path, '--resume', db))

    def probe(self, path):
        self._run(path, '--probe-write')


def run_live_bridge(args, bridge, *, timeout=2400, observed=False, message_limit=None):
    """Keep the container offline; service bounded JSON messages over stdio."""
    import queue
    import threading
    limit=message_limit if message_limit is not None else (160 if observed else 80)
    pending=queue.Queue()
    proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,
                          encoding='utf-8',errors='strict',bufsize=1)
    def read():
        try:
            for _ in range(limit+2):
                line=proc.stdout.readline(65537)
                if not line:break
                pending.put(line)
                if len(line)>65536:break
        finally:pending.put(None)
    reader=threading.Thread(target=read,daemon=True);reader.start()
    deadline=time.monotonic()+timeout
    try:
        for _ in range(limit):
            try:line=pending.get(timeout=max(.01,deadline-time.monotonic()))
            except queue.Empty:raise ValueError('Live Btrfs bridge timed out') from None
            require(line is not None and len(line)<=65536,'Live Btrfs bridge stopped or exceeded message limit')
            msg=json.loads(line)
            if set(msg)=={'result'}:
                require(proc.wait(timeout=max(.01,deadline-time.monotonic()))==0,'Live Btrfs controller failed')
                return msg['result']
            require(set(msg)=={'bridge'},'Unexpected Btrfs bridge message')
            result=bridge(msg['bridge'])
            proc.stdin.write(json.dumps({'result':result})+'\n');proc.stdin.flush()
        raise ValueError('Live Btrfs bridge message limit exceeded')
    finally:
        if proc.poll() is None:
            proc.kill();proc.wait(timeout=15)
        reader.join(timeout=5)
        proc.stdin.close();proc.stdout.close()


def docker_qualify(*, rag=False, bridge=None, observed=False):
    """Use the host Docker CLI directly, including on Windows.

    Only fixed fixture modules are sent in the build context. The
    trusted controller needs mount/loop privileges; no host directories or
    Docker socket are mounted, and networking is disabled at runtime.
    """
    require(shutil.which('docker') is not None, 'Docker CLI not found; start Docker Desktop')
    require(command('docker', 'info', '--format', '{{.OSType}}') == 'linux',
            'Docker must be running in Linux container mode')
    token = uuid.uuid4().hex
    image = 'ba06b2-bastion-smoke:' + token
    name = 'ba06b2-controller-' + token
    with tempfile.TemporaryDirectory(prefix='ba06b2-docker-build-') as context:
        build = Path(context)
        modules = ['bastion_cow.py', 'bastion_recovery.py']
        if rag:
            modules.append('bastion_rag.py')
        entrypoint = 'bastion_rag.py' if rag else 'bastion_cow.py'
        for filename in modules:
            shutil.copyfile(Path(__file__).with_name(filename), build / filename)
        if rag:
            # Reuse the existing Monitor scheduler without importing the live Hub
            # stack in this deliberately offline fixture image.
            shutil.copyfile(Path(__file__).resolve().parent.parent / 'byzantine_agent_monitor.py',
                            build / 'byzantine_agent_monitor.py')
            modules.append('byzantine_agent_monitor.py')
        (build / 'Dockerfile').write_text(
            f'FROM {DOCKER_BASE_IMAGE}\n'
            'RUN apt-get update && apt-get install -y --no-install-recommends '
            'btrfs-progs util-linux mount && rm -rf /var/lib/apt/lists/*\n'
            'ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1\n'
            'WORKDIR /opt/fixture\n'
            f'COPY {" ".join(modules)} ./\n'
            f'ENTRYPOINT ["python", "-u", "/opt/fixture/{entrypoint}"]\n', encoding='utf-8')
        log('building self-contained Docker image with Btrfs tools')
        command('docker', 'build', '--tag', image, build, timeout=600)
        try:
            log('starting disposable Docker Btrfs controller (no host mounts, no network)')
            args = ['docker', 'run', '--rm', '--name', name, '--network', 'none',
                    '--privileged', '--env', 'BASTION_COW_CONTROLLER=1',
                    image, '--controller']
            if bridge is None:
                child = subprocess.run(args, stdout=subprocess.PIPE, text=True,
                                       encoding='utf-8', errors='replace', timeout=2400)
                require(child.returncode == 0,
                        f'Docker Btrfs controller failed ({child.returncode}); see preceding diagnostics. '
                        'The Docker Linux kernel must support Btrfs and loop mounts.')
                result = json.loads(child.stdout)
            else:
                require(rag,'Live bridge is restricted to the RAG fixture')
                args.insert(2,'-i');args[-1]='--controller-live-observed' if observed else '--controller-live'
                result=run_live_bridge(args,bridge,observed=True) if observed else run_live_bridge(args,bridge)
            require(result.get('native_docker_btrfs_qualified') is True and result.get('ok') is True,
                    'Docker controller did not return native Btrfs qualification evidence')
            return result
        finally:
            # --rm normally removes the container; on timeout remove only our own.
            try:
                command('docker', 'rm', '-f', name, timeout=30)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                if 'No such container' not in str(exc):
                    log(f'Controller cleanup warning: {exc}')
            try:
                command('docker', 'image', 'rm', image, timeout=90)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                log(f'Image cleanup warning: {exc}')


def copy_ledger(source, dest):
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(dest)) as dst:
        src.backup(dst)


class Btrfs:
    def __init__(self, root):
        self.root = root
        self.subvolumes = []
        require(command('findmnt', '-n', '-o', 'FSTYPE', '-T', root) == 'btrfs',
                'Target is not a mounted Btrfs filesystem; no emulation permitted')
        command('btrfs', 'version')

    def create(self, name):
        dest = self.root / name
        command('btrfs', 'subvolume', 'create', dest)
        self.subvolumes.append(dest)
        return dest

    def sync(self):
        command('btrfs', 'filesystem', 'sync', self.root)

    def snapshot(self, source, name, *, readonly):
        dest = self.root / name
        started = time.perf_counter()
        command('btrfs', 'subvolume', 'snapshot', *(['-r'] if readonly else []), source, dest)
        self.subvolumes.append(dest)
        self.sync()
        elapsed = time.perf_counter() - started
        require(command('btrfs', 'property', 'get', '-ts', dest, 'ro') ==
                ('ro=true' if readonly else 'ro=false'), 'Unexpected snapshot read-only property')
        return dest, elapsed

    def extent_usage(self, path):
        self.sync()
        raw = command('btrfs', 'filesystem', 'du', '--raw', path)
        rows = [line.split(maxsplit=3) for line in raw.splitlines()]
        numeric = [r for r in rows if len(r) == 4 and all(x.isdigit() for x in r[:3])]
        require(len(numeric) == 1, f'Cannot interpret Btrfs extent accounting: {raw}')
        total, exclusive, shared = map(int, numeric[0][:3])
        return {'total_bytes': total, 'exclusive_bytes': exclusive, 'set_shared_bytes': shared}

    def cleanup(self):
        errors = []
        for path in reversed(self.subvolumes):
            try:
                command('btrfs', 'subvolume', 'delete', path)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                errors.append(str(exc))
        if errors:
            raise ValueError('Subvolume cleanup failed: ' + '; '.join(errors))
        self.sync()


def qualification(fs, metadata, executor):
    """Run at every BA06A boundary with an explicitly chosen executor."""
    db = metadata / 'original' / 'work.sqlite3'
    lab.initialize(db)
    workspace = fs.create('workspace')
    executor.initialize(db, workspace)
    captures = []
    for _ in range(lab.MAX_STEPS):
        before = lab.inspect(db)
        manifest = verify_workspace(workspace, before)
        snapshot, seconds = fs.snapshot(workspace, f'checkpoint-{before["checkpoint"]}', readonly=True)
        require(tree_manifest(snapshot) == manifest, 'Snapshot content mismatch')
        captures.append((before['checkpoint'], snapshot, manifest, seconds))
        if executor.advance(db, workspace)[0] is None:
            break
    else:
        raise ValueError('Original fixture failed to converge')
    final = lab.inspect(db)
    require(lab.verify_final(final), 'Original work failed independent evaluator')
    require(len(captures) == len(final['checkpoints']), 'Checkpoint coverage incomplete')
    corrupt = [c for c in captures if c[2].get('products/F.txt') == bytes_hash(b'29\n')]
    require(bool(corrupt), 'Missing corrupted filesystem checkpoint')
    log(f'{len(captures)} read-only snapshots; original work recovered')
    # Prove that unchanged data extents are actually shared and a write to a
    # writable branch does not alter the read-only parent or other snapshots.
    first = captures[0][1]
    probe, _ = fs.snapshot(first, 'cow-probe', readonly=False)
    source_asset = first / 'inputs' / 'asset.bin'
    probe_asset = probe / 'inputs' / 'asset.bin'
    shared_before = fs.extent_usage(probe_asset)
    require(shared_before['total_bytes'] > 0 and
            shared_before['exclusive_bytes'] < shared_before['total_bytes'], 'No shared data extents observed')
    executor.probe(probe)
    shared_after = fs.extent_usage(probe_asset)
    require(shared_after['exclusive_bytes'] > shared_before['exclusive_bytes'],
            'Branch write did not allocate exclusive data extents')
    require(bytes_hash(source_asset.read_bytes()) == captures[0][2]['inputs/asset.bin'] and
            bytes_hash(probe_asset.read_bytes()) != bytes_hash(source_asset.read_bytes()),
            'Branch write leaked into parent or was not applied')
    log('CoW extent sharing and write isolation PASS')
    expected = expected_manifest({n: {'value': v} for n, v in lab.evaluator_expected().items()})
    with lab.open_run(db) as connection:
        original_bans = list(connection.execute('SELECT * FROM bans'))
        original_findings = list(connection.execute('SELECT * FROM findings'))
    checks = []
    for checkpoint, snapshot, manifest, snapshot_seconds in captures:
        branch_db = metadata / f'branch-{checkpoint}' / 'work.sqlite3'
        branch_db.parent.mkdir()
        copy_ledger(db, branch_db)
        with lab.open_run(branch_db) as connection:
            lab.Bastion(connection).rollback(checkpoint)
        branch, restore_seconds = fs.snapshot(snapshot, f'branch-{checkpoint}', readonly=False)
        require(tree_manifest(branch) == manifest, 'Rollback workspace differs from checkpoint')
        started = time.perf_counter()
        resumed = executor.resume(branch_db, branch)
        require(lab.verify_final(resumed) and tree_manifest(branch) == expected,
                f'Recovery failed from checkpoint {checkpoint}')
        require(resumed['checkpoints'][:len(final['checkpoints'])] == final['checkpoints'],
                'Rollback rewrote original ledger history')
        with lab.open_run(branch_db) as connection:
            require(list(connection.execute('SELECT * FROM bans')) == original_bans and
                    set(original_findings) <= set(connection.execute('SELECT * FROM findings')),
                    'Rollback lost established findings or bans')
        checks.append({'checkpoint': checkpoint, 'restart': True, 'rollback': True,
                       'workspace_sha256': lab.digest(manifest), 'execution_backend': executor.backend,
                       'snapshot_seconds': snapshot_seconds, 'restore_seconds': restore_seconds,
                       'recovery_seconds': time.perf_counter()-started})
        log(f'checkpoint {checkpoint}/{len(captures)} restart + rollback PASS')
    require(all(tree_manifest(path) == manifest for _, path, manifest, _ in captures),
            'Historical filesystem snapshot was modified')
    return {'schema': SCHEMA, 'ok': True, 'backend': 'btrfs', 'execution_backend': executor.backend,
            'native_docker_btrfs_qualified': executor.backend == 'docker' and isinstance(fs, Btrfs),
            'fixture_process_invocations': getattr(executor, 'invocations', 0), 'checks': checks,
            'corrupted_checkpoints': [c[0] for c in corrupt], 'final_manifest': expected,
            'extent_usage_before_write': shared_before, 'extent_usage_after_write': shared_after,
            'final_workspace_sha256': lab.digest(expected),
            'scope': 'fixed offline arithmetic fixture; clean checkpoint boundaries; not production isolation'}


def preflight(*tools):
    require(sys.platform.startswith('linux'), 'Docker controller requires a Linux container')
    missing = [tool for tool in tools if not shutil.which(tool)]
    require(not missing, 'Missing tools inside Docker image: ' + ', '.join(missing))


@contextmanager
def workspace_root():
    preflight('btrfs', 'findmnt', 'mkfs.btrfs', 'mount', 'umount', 'setpriv')
    require(os.geteuid() == 0, 'Docker controller requires mount privileges')
    temp = Path(tempfile.mkdtemp(prefix='ba06b2-image-'))
    # Fixture children need traversal, not directory listing or image access.
    temp.chmod(0o711)
    image = temp / 'workspace.img'
    root = temp / 'mount'
    root.mkdir()
    mounted = False
    try:
        with image.open('xb') as stream:
            stream.truncate(IMAGE_BYTES)
        image.chmod(0o600)
        log('formatting new disposable 512 MiB image inside Docker')
        command('mkfs.btrfs', image)
        # Only this newly created regular file is passed to mount. No host disk
        # or pre-existing filesystem is selected, formatted, or removed.
        command('mount', '-t', 'btrfs', '-o', 'loop,nodev,nosuid,noexec', image, root)
        mounted = True
        root.chmod(0o711)
        yield root
    finally:
        if mounted:
            command('umount', root)
        root.rmdir()
        image.unlink(missing_ok=True)
        temp.rmdir()


def native_qualify():
    require(os.environ.get('BASTION_COW_CONTROLLER') == '1',
            'Native qualification must run in the disposable Docker controller')
    with tempfile.TemporaryDirectory(prefix='ba06b2-ledger-') as metadata:
        Path(metadata).chmod(0o711)
        with workspace_root() as root:
            fs = Btrfs(root)
            try:
                result = qualification(fs, Path(metadata), DockerFixtureExecutor())
                result['container_invocations'] = 1
                result['fixture_isolation'] = 'fresh non-root processes in trusted controller; not separate containers'
            finally:
                fs.cleanup()
    return result


def qualify(existing=None, *, report_root=REPORT_ROOT):
    directory = Path(report_root) / uuid.uuid4().hex
    directory.mkdir(parents=True, exist_ok=False)
    report_path = directory / 'report.json'
    try:
        require(existing is None, '--btrfs-root is no longer supported: the filesystem is created inside Docker')
        result = docker_qualify()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        result = {'schema': SCHEMA, 'ok': False, 'backend': 'btrfs', 'execution_backend': 'docker', 'native_docker_btrfs_qualified': False, 'error': str(exc)}
    result['report'] = str(report_path)
    report_path.write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--btrfs-root', help=argparse.SUPPRESS)
    parser.add_argument('--controller', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--resume', nargs=2, metavar=('LEDGER', 'WORKSPACE'), help=argparse.SUPPRESS)
    parser.add_argument('--advance', nargs=2, help=argparse.SUPPRESS)
    parser.add_argument('--workspace-init', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--probe-write', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--docker-child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if args.docker_child:
            target = (args.workspace_init or args.probe_write or
                      (Path(args.advance[1]) if args.advance else None) or
                      (Path(args.resume[1]) if args.resume else None))
            require(target is not None and target.is_dir(), 'Invalid Docker fixture workspace')
            require(os.geteuid() != 0, 'Fixture container unexpectedly runs as root')
            require(command('stat', '-f', '-c', '%T', target) == 'btrfs',
                    'Fixture workspace is not native Btrfs inside Docker')
        if args.workspace_init:
            require(args.docker_child, 'Workspace initialization requires Docker fixture mode')
            initialize_workspace(args.workspace_init)
            return 0
        if args.probe_write:
            require(args.docker_child, 'Probe requires Docker fixture mode')
            probe_write(args.probe_write)
            return 0
        if args.advance:
            require(args.docker_child, 'Advance requires Docker fixture mode')
            print(json.dumps(advance(Path(args.advance[0]), Path(args.advance[1]))))
            return 0
        if args.resume:
            result = resume(Path(args.resume[0]), Path(args.resume[1]))
            print(json.dumps(result))
            return 0
        result = native_qualify() if args.controller else qualify(args.btrfs_root)
        print(json.dumps(result, indent=2))
        return 0 if result['ok'] else 1
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        log(f'FAIL: {exc}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
