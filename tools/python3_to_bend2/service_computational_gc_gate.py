"""Isolated native computational GC differential; no SLH launch or publication."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import time
import uuid

from .build import compile_native, unpack_native
from .declaration_order import reorder_bend_declarations
from .service_continuation_gc import instrument
from .service_objects import Compiler
from .docker_guest import atomic_json

ROOT = Path(__file__).resolve().parents[2]
SOURCE = 'main_computer/multisession_key_signing.py'
# Keep each eager native range below the 4096-slot sequence limit.
# Preserve the complete 10000 x 3 workload and both loop types.
PROBES = '''
def gc_hash(value):
    return keccak256(value.encode("ascii")).hex()

def gc_churn(n):
    total = 0
    start = 0
    while start < n:
        stop = min(start + 1000, n)
        for i in range(start, stop):
            j = 0
            while j < 3:
                total += i + j
                j += 1
        start = stop
    return total

def gc_caller(n):
    return ([7, 8], gc_churn(n))
'''


def prepare(root):
    path = root / SOURCE
    raw = path.read_bytes()
    ns = runpy.run_path(str(path))
    # Disposable deterministic ECDSA fixture: private scalar 1, nonce 2.
    # Never used for a wallet, network request, or production signature.
    message = 'computational GC differential'
    point = ns['_point_multiply'](2, ns['_SECP256K1_G'])
    order = ns['_SECP256K1_N']; r = point[0] % order
    e = int.from_bytes(ns['personal_sign_message_hash'](message), 'big')
    s = ((e + r) * pow(2, -1, order)) % order
    signature = '0x' + r.to_bytes(32, 'big').hex() + s.to_bytes(32, 'big').hex() + bytes([27 + (point[1] & 1)]).hex()
    address = '0x7e5f4552091a69125d5dfcb7b8c2659029395bdf'
    assert ns['recover_personal_sign_address'](message, signature) == address
    values = ['', 'abc', 'x' * 136, 'y' * 273]
    cases = [('gc_hash', [v]) for v in values] + [('gc_caller', [10000]), ('recover_personal_sign_address', [message, signature])]
    expected = ['OK:S64:' + ns['keccak256'](v.encode('ascii')).hex() for v in values]
    assert expected[0] == 'OK:S64:c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470'
    expected += ['OK:T[L[I7;I8;]I' + str(sum(i+j for i in range(10000) for j in range(3))) + ';]', 'OK:S42:' + address]
    # Probe-only emission, then the identical production continuation pass.
    # Do not intern before discovering the original loop entry ABI.
    code = Compiler(raw.decode('utf-8-sig'), SOURCE, share_helpers=False).compile(cases=cases, probe_source=PROBES)
    code = reorder_bend_declarations(instrument(code))
    assert path.read_bytes() == raw
    return code, expected, hashlib.sha256(raw).hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-only', action='store_true')
    p.add_argument('--timeout', type=int, default=1200)
    a = p.parse_args(argv)
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed = route_campaign('service_computational_gc_gate', argv)
        if routed is not None: return routed
    folder = ROOT/'runtime/reports/computational-gc'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    report = {'status': 'FAIL', 'production_promotion': False, 'publication': False}
    try:
        code, expected, source_hash = prepare(ROOT)
        (folder/'program.bend').write_bytes(code.encode())
        report.update(expected=expected, source_sha256=source_hash,
                      endurance={'outer_iterations': 10000, 'inner_iterations': 3, 'range_chunk': 1000},
                      known_limitations=['Native range is eager and bounded by sequence capacity; lazy range is outside this GC gate.'],
                      bend_sha256=hashlib.sha256(code.encode()).hexdigest())
        if a.source_only:
            report['status'] = 'SOURCE_EMITTED_NOT_NATIVE_CERTIFIED'
        else:
            build_started = time.monotonic()
            result = compile_native(code, 'bend', False, a.timeout)
            report['compile_seconds'] = time.monotonic() - build_started
            (folder/'compiler.stderr.log').write_text(result.stderr)
            binary, compiler, digest = unpack_native(result)
            exe = folder/'program.bin'; exe.write_bytes(binary); exe.chmod(0o700)
            env = dict(os.environ, PY3_SERVICE_GC_TRACE='1', PY3_SERVICE_FAILURE_TRACE='1'); env.pop('PY3_SERVICE_SOURCE_ROOT', None)
            execution_started = time.monotonic()
            proc = subprocess.run([str(exe)], cwd=folder, env=env, capture_output=True, text=True, timeout=a.timeout)
            report['native_execution_seconds'] = time.monotonic() - execution_started
            (folder/'stdout.log').write_text(proc.stdout); (folder/'stderr.log').write_text(proc.stderr)
            actual = proc.stdout.splitlines()
            traces = [line for line in proc.stderr.splitlines() if line.startswith(('SEH_ACTIVE_GC ', 'SEH_IDLE_GC '))]
            other = [line for line in proc.stderr.splitlines() if line not in traces]
            report.update(actual=actual, exit=proc.returncode, gc_collections=len(traces), unexpected_stderr=other, binary_sha256=digest, compiler_sha256=compiler)
            if actual != expected:
                first = next((i for i, (got, want) in enumerate(zip(actual, expected)) if got != want), min(len(actual), len(expected)))
                labels = ['keccak_empty', 'keccak_abc', 'keccak_136', 'keccak_273', 'nested_caller_endurance', 'ethereum_recovery']
                report['first_missing_or_mismatched_case'] = labels[first] if first < len(labels) else 'unexpected_extra_output'
            if proc.returncode == 0 and actual == expected and len(traces) > 1 and not other:
                report['status'] = 'NATIVE_COMPUTATIONAL_GC_DIFFERENTIAL_PASS'
    except Exception as exc:
        report['diagnostic'] = f'{type(exc).__name__}: {exc}'
    atomic_json(folder/'report.json', report)
    print('COMPUTATIONAL GC', report['status'], folder/'report.json', report.get('diagnostic',''), flush=True)
    return 0 if report['status'] in ('NATIVE_COMPUTATIONAL_GC_DIFFERENTIAL_PASS', 'SOURCE_EMITTED_NOT_NATIVE_CERTIFIED') else 1

if __name__ == '__main__': raise SystemExit(main())
