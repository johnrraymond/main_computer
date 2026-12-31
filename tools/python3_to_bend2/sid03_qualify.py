"""SID03F behavioral lab qualification for partitioned service ELFs.

Runs the newest built ELF for a service inside the enrolled Docker guest,
drives its declared entry surface (the service ``main`` CLI) with
deterministic inputs, and compares exit code, stdout, and the final stderr
line against a Python oracle executing the same source entry module with
the same inputs in an identical disposable directory.

    python -u -m tools.python3_to_bend2 compile --service slh --qualify

Receipts land under runtime/reports/python3_to_bend2_qualify/.  This is
lab qualification of the exercised entry cases, not certification and not
whole-service semantic equivalence: server paths that need enrolled state
(SLH ready service, bound SEH client traffic, Hub serving) are named as
limitations in the receipt rather than silently skipped.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
SID03_REPORTS = 'runtime/reports/python3_to_bend2_sid03'
QUALIFY_REPORTS = 'runtime/reports/python3_to_bend2_qualify'
BUILT_SUFFIX = '_PARTITIONED_ELF_BUILT_NOT_CERTIFIED'
ENTRY_MODULES = {
    'slh': 'main_computer.slh.organization_service',
    'stable_hub': 'main_computer.stable_hub',
    'seh': 'main_computer.seh.relay',
}
LIMITATIONS = [
    'entry CLI surface only; no enrolled-state server traffic',
    'SLH ready service (bootstrap, TLS listener) not exercised',
    'SEH bound client/SLH websocket traffic not exercised',
    'Stable Hub serving path not exercised; identity projection only',
    'stderr compared by final line; traceback frames are implementation detail',
]

TOPOLOGY = {
    'kind': 'main_computer.stable_hub_topology.v1',
    'cluster_id': 'qual-cluster',
    'network': {'network_key': 'dev', 'network_kind': 'dev', 'chain_id': '1',
                'chain_rpc_url': 'http://127.0.0.1:1'},
    'storage': {'backend': 'foundationdb', 'cluster_file': 'fdb.cluster',
                'namespace': 'qual', 'api_version': 740},
    'entry_urls': ['https://hub.example.invalid'],
    'hubs': [
        {'hub_id': 'qual-hub1', 'hub_url': 'https://qual-hub1.example.invalid',
         'public_url': 'https://qual-hub1.example.invalid',
         'roles': ['entry', 'execution']},
        {'hub_id': 'qual-hub2', 'hub_url': 'https://qual-hub2.example.invalid',
         'public_url': 'https://qual-hub2.example.invalid',
         'roles': ['entry', 'execution']},
    ],
}

ORACLE_WRAPPER = (
    "import runpy,sys;"
    "module=sys.argv[1];sys.argv=['service-elf']+sys.argv[2:];"
    "runpy.run_module(module,run_name='__main__')"
)


def _digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def resolve_built(root, service):
    """Newest built-ELF SID03 run for the service, or None."""
    base = Path(root) / SID03_REPORTS
    if not base.is_dir():
        return None
    rows = []
    for folder in base.iterdir():
        receipt = folder / 'report.json'
        if not folder.is_dir() or not receipt.is_file():
            continue
        try:
            report = json.loads(receipt.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if report.get('service', 'slh') != service:
            continue
        if not str(report.get('status', '')).endswith(BUILT_SUFFIX):
            continue
        rows.append((receipt.stat().st_mtime, folder, report))
    if not rows:
        return None
    rows.sort(key=lambda row: row[0], reverse=True)
    return rows[0][1], rows[0][2]


def _parent_created():
    try:
        import psutil
        return psutil.Process(os.getpid()).create_time()
    except Exception:
        stat = Path('/proc/self/stat').read_text().rsplit(')', 1)[1].split()
        start_ticks = int(stat[19])
        btime = next(int(line.split()[1]) for line in
                     Path('/proc/stat').read_text().splitlines()
                     if line.startswith('btime '))
        return btime + start_ticks / os.sysconf('SC_CLK_TCK')


def _bound_key_env():
    """Deterministic P-256 public key, base64 PEM, as SEH enrollment sets."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.derive_private_key(1, ec.SECP256R1())
    pem = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(pem).decode('ascii')


def cases_for(service):
    """Deterministic entry cases: name, argv, env, kind.

    kind 'exit' runs to completion; 'http' starts a server, probes
    /healthz and /readyz, then terminates it; 'listen' starts a server,
    waits for its listening line and an open port, then terminates it.
    ``{port}`` in argv is replaced with a free loopback port per run.
    """
    if service == 'stable_hub':
        return [
            ('print-identity',
             ['--topology', 'topology.json', '--hub-id', 'qual-hub1',
              '--print-identity'], {}, 'exit'),
            ('unknown-hub-id',
             ['--topology', 'topology.json', '--hub-id', 'nope',
              '--print-identity'], {}, 'exit'),
            ('missing-topology',
             ['--topology', 'absent.json', '--hub-id', 'qual-hub1',
              '--print-identity'], {}, 'exit'),
            ('help', ['--help'], {}, 'exit'),
        ]
    if service == 'seh':
        return [
            ('invalid-bound-key',
             ['--host', '127.0.0.1', '--port', '{port}'],
             {'SEH_SLH_PUBLIC_KEY_B64': '!!!'}, 'exit'),
            ('unbound-health',
             ['--host', '127.0.0.1', '--port', '{port}'],
             {'SEH_SLH_PUBLIC_KEY_B64': ''}, 'http'),
            ('bound-listening',
             ['--host', '127.0.0.1', '--port', '{port}'],
             {'SEH_SLH_PUBLIC_KEY_B64': _bound_key_env()}, 'listen'),
        ]
    if service == 'slh':
        return [
            ('help', ['--help'], {}, 'exit'),
            ('missing-parent-args', ['run', '--state-dir', 'slh-state'],
             {}, 'exit'),
            ('no-controller',
             ['run', '--state-dir', 'slh-state', '--parent-pid', '0',
              '--parent-created', '1'], {}, 'exit'),
            ('uninitialized-state',
             ['run', '--state-dir', 'slh-state',
              '--parent-pid', str(os.getpid()),
              '--parent-created', repr(_parent_created())], {}, 'exit'),
        ]
    raise ValueError('unknown service ' + service)


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _prepare(cwd):
    (cwd / 'topology.json').write_text(json.dumps(TOPOLOGY), encoding='utf-8')
    (cwd / 'slh-state').mkdir(exist_ok=True)


def _normalize(text, cwd, root, port):
    text = text.replace(str(cwd), '<cwd>').replace(str(root), '<root>')
    if port:
        text = text.replace(str(port), '<port>')
    return text


def _result(exit_code, stdout, stderr, cwd, root, port, probes=None):
    lines = [line for line in stderr.splitlines() if line.strip()]
    return {
        'exit': exit_code,
        'stdout': _normalize(stdout, cwd, root, port),
        'stderr_last': _normalize(lines[-1], cwd, root, port) if lines else '',
        'probes': probes or {},
    }


def _trace_summary(cwd, timeout):
    trace = Path(cwd) / 'bridge-trace.jsonl'
    if not trace.is_file():
        return f'timed out after {timeout}s; no bridge trace'
    events, targets, pending = {}, {}, 0
    for line in trace.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        events[row.get('event')] = events.get(row.get('event'), 0) + 1
        if row.get('event') == 'submit':
            targets[row.get('target')] = targets.get(row.get('target'), 0) + 1
        pending = row.get('pending', pending)
    top = sorted(targets.items(), key=lambda kv: -kv[1])[:5]
    return (f'timed out after {timeout}s; bridge events={events} '
            f'pending={pending} top_targets={top}')


def _run_once(cmd, executable, env, cwd, root, kind, timeout):
    port = _free_port() if any('{port}' in a for a in cmd) else None
    cmd = [a.replace('{port}', str(port)) if port else a for a in cmd]
    _prepare(cwd)
    full_env = dict(os.environ)
    full_env.pop('PY3_SERVICE_SOURCE_ROOT', None)
    full_env['PYTHONPATH'] = str(root)
    full_env.update(env)
    if kind == 'exit':
        try:
            proc = subprocess.run(cmd, cwd=cwd, env=full_env,
                                  capture_output=True, encoding='utf-8',
                                  timeout=timeout, executable=executable)
        except subprocess.TimeoutExpired:
            raise TimeoutError(_trace_summary(cwd, timeout)) from None
        return _result(proc.returncode, proc.stdout, proc.stderr,
                       cwd, root, port)
    proc = subprocess.Popen(cmd, cwd=cwd, env=full_env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            encoding='utf-8', executable=executable)
    probes = {}
    try:
        deadline = time.monotonic() + timeout
        listening = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=1):
                    listening = True
                    break
            except OSError:
                time.sleep(0.1)
        probes['listening'] = listening
        if listening and kind == 'http':
            for path in ('/healthz', '/readyz'):
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                try:
                    conn.request('GET', path)
                    resp = conn.getresponse()
                    probes[path] = [resp.status,
                                    resp.read().decode('utf-8', 'replace')]
                except OSError as exc:
                    probes[path] = ['error', type(exc).__name__]
                finally:
                    conn.close()
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
    stdout, stderr = proc.communicate()
    return _result('server', stdout, stderr, cwd, root, port, probes)


def compare(expected, actual):
    """Exact comparison; any field drift is a named mismatch."""
    mismatches = [key for key in ('exit', 'stdout', 'stderr_last', 'probes')
                  if expected.get(key) != actual.get(key)]
    return mismatches


def run_qualification(root, service, build_folder, report, *,
                      oracle_argv=None, elf_argv=None, timeout=120,
                      cases=None):
    """Drive ELF and oracle through the service cases; return receipt."""
    root = Path(root).resolve()
    build_folder = Path(build_folder).resolve()
    elf = build_folder / 'full' / 'linked.bin'
    receipt = {
        'schema': 'py2bend.sid03f-qualification.v1',
        'service': service,
        'build_run': str(build_folder),
        'build_status': report.get('status'),
        'production_promotion': False,
        'limitations': LIMITATIONS,
        'cases': [],
    }
    if not elf.is_file():
        receipt['status'] = f'{service.upper()}_ELF_QUALIFICATION_BLOCKED'
        receipt['diagnostic'] = 'linked ELF missing: ' + str(elf)
        return receipt
    receipt['elf_sha256'] = _digest(elf)
    recorded = (report.get('binary') or {}).get('sha256')
    receipt['elf_digest_matches_build'] = recorded in (None, receipt['elf_sha256'])
    if not receipt['elf_digest_matches_build']:
        receipt['status'] = f'{service.upper()}_ELF_QUALIFICATION_BLOCKED'
        receipt['diagnostic'] = 'linked ELF digest differs from build receipt'
        return receipt
    elf.chmod(0o755)
    module = ENTRY_MODULES[service]
    timed_out = False
    for name, args, env, kind in (cases if cases is not None
                                  else cases_for(service)):
        if timed_out:
            row = {'name': name, 'kind': kind, 'status': 'FAIL',
                   'diagnostic': 'skipped after earlier case timeout'}
            receipt['cases'].append(row)
            print('QUALIFY', service, name, 'FAIL', row['diagnostic'],
                  flush=True)
            continue
        oracle_cmd = (oracle_argv(args) if oracle_argv else
                      [sys.executable, '-c', ORACLE_WRAPPER, module, *args])
        elf_cmd = (elf_argv(args) if elf_argv else
                   ['service-elf', *args])
        row = {'name': name, 'kind': kind}
        try:
            with tempfile.TemporaryDirectory(prefix='qual-oracle-') as td:
                expected = _run_once(oracle_cmd, sys.executable, env,
                                     Path(td), root, kind, timeout)
            with tempfile.TemporaryDirectory(prefix='qual-elf-') as td:
                actual = _run_once(elf_cmd, str(elf), env, Path(td), root,
                                   kind, timeout)
            row['expected'] = expected
            row['actual'] = actual
            row['mismatches'] = compare(expected, actual)
            row['status'] = 'FAIL' if row['mismatches'] else 'PASS'
        except Exception as exc:
            row['status'] = 'FAIL'
            row['diagnostic'] = f'{type(exc).__name__}: {exc}'
            if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
                timed_out = True
        receipt['cases'].append(row)
        print('QUALIFY', service, name, row['status'],
              ','.join(row.get('mismatches', [])) or row.get('diagnostic', ''),
              flush=True)
    passed = sum(1 for row in receipt['cases'] if row['status'] == 'PASS')
    receipt['passed'] = passed
    receipt['total'] = len(receipt['cases'])
    receipt['status'] = (f'{service.upper()}_ELF_QUALIFIED_NOT_CERTIFIED'
                         if passed == receipt['total'] and passed
                         else f'{service.upper()}_ELF_QUALIFICATION_FAILED')
    return receipt


def main(argv=None, *, root=ROOT):
    parser = argparse.ArgumentParser(
        prog='python -m tools.python3_to_bend2 compile --qualify',
        description='Behavioral lab qualification of the newest built '
                    'service ELF against the Python oracle.')
    parser.add_argument('--service', choices=('slh', 'stable_hub', 'seh'),
                        default='slh')
    parser.add_argument('--run', type=Path,
                        help='retained SID03 build run; default resolves the '
                             'newest built ELF for the service')
    parser.add_argument('--timeout', type=int, default=120)
    parser.add_argument('--keep-runs', type=int, default=1,
                        help='retained runs kept per service; older qualify '
                             'receipts for the service are pruned after '
                             'each qualify (at least 3 receipts kept)')
    args = parser.parse_args(argv)
    if args.keep_runs < 1:
        parser.error('--keep-runs must be at least 1')
    root = Path(root).resolve()
    if os.environ.get('PY2BEND_EXECUTION_BACKEND') != 'docker-v1':
        from .docker_toolchain import route_campaign
        tail = ['--service', args.service, '--timeout', str(args.timeout),
                '--keep-runs', str(args.keep_runs)]
        if args.run is not None:
            tail += ['--run', str(args.run)]
        routed = route_campaign('sid03_qualify', tail)
        if routed is not None:
            return routed
    if args.run is not None:
        build_folder = (root / args.run).resolve() \
            if not args.run.is_absolute() else args.run
        report = json.loads((build_folder / 'report.json')
                            .read_text(encoding='utf-8'))
    else:
        resolved = resolve_built(root, args.service)
        if resolved is None:
            print('QUALIFY', args.service,
                  'NO_BUILT_ELF: compile the service first', flush=True)
            return 2
        build_folder, report = resolved
    print('QUALIFY', args.service, 'build resolved:',
          build_folder.relative_to(root)
          if build_folder.is_relative_to(root) else build_folder, flush=True)
    receipt = run_qualification(root, args.service, build_folder, report,
                                timeout=args.timeout)
    folder = root / QUALIFY_REPORTS / ('run-' + uuid.uuid4().hex[:16])
    folder.mkdir(parents=True, exist_ok=False)
    (folder / 'report.json').write_text(
        json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print('QUALIFY', receipt['status'],
          f"{receipt.get('passed', 0)}/{receipt.get('total', 0)}", flush=True)
    print('REPORT', folder / 'report.json', flush=True)
    # Receipts are evidence, pass or fail, so retention runs either way;
    # the just-written receipt and the newest few always survive.
    from .compile_service import prune_reports
    prune_reports(root, args.service, keep=args.keep_runs,
                  protect=(folder,), kinds=('qualify',))
    return 0 if receipt['status'].endswith('_ELF_QUALIFIED_NOT_CERTIFIED') else 2


if __name__ == '__main__':
    raise SystemExit(main())
