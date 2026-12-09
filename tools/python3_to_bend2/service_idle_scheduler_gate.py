"""A/B native partition mailbox gate. Same compiled objects, different driver.

No production services, credentials, deployment or Python server fallback.
The Python process is only an independent loopback HTTP/WebSocket client.
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import statistics
import subprocess
import tempfile
import time
import uuid

from . import b03v6_blocker_smoke as v6
from . import b03v_link_acceptance as link
from .declaration_order import reorder_bend_declarations
from .service_continuation_gc import instrument
from .service_objects import Compiler
from .docker_guest import atomic_json

SOURCE = '''from http import HTTPStatus

# Force a nested request through three worker evaluators and back to root.
def root_echo(value):
    return value

def remote_three(value):
    return root_echo(value)

def remote_two(value):
    return remote_three(value)

def remote_one(value):
    return remote_two(value)

def main():
    from websockets.sync.server import serve
    def handler(ws):
        if ws.request.path == "/stop":
            ws.send("stopping")
            ws.close()
            server.shutdown()
            return
        ws.close(code=1008, reason="UNKNOWN_ROUTE")
    def request(conn, req):
        if req.path == "/healthz":
            return conn.respond(HTTPStatus.OK, remote_one("ok"))
        return None
    with serve(handler, "127.0.0.1", 0, process_request=request,
               compression=None, max_size=4096, max_queue=4, open_timeout=8,
               ping_interval=None, close_timeout=0) as server:
        print(server.socket.getsockname()[1], flush=True)
        server.serve_forever()
    return "stopped"
'''
FORCED = {link.name('idle_scheduler_fixture', 'remote_'+name): i
          for i, name in enumerate(('one', 'two', 'three'), 1)}
ROOT = v6.ROOT


def prepare(folder):
    folder.mkdir(parents=True, exist_ok=True)
    code = Compiler(SOURCE, 'idle_scheduler_fixture.py', share_helpers=False).compile(entry=True)
    code = reorder_bend_declarations(instrument(code))
    (folder/'fixture.py').write_text(SOURCE, encoding='utf-8')
    manifest = v6.plan_files(folder, code, forced=FORCED)
    v6.verify_plan(folder, code, manifest)
    if len(manifest['parts']) != 4:
        raise ValueError('expected root plus three worker partitions')
    return code, manifest


def cpu_seconds(pid):
    # /proc/<pid>/stat, unlike /proc/<pid>/task/<tid>/stat, aggregates
    # threads; rsplit tolerates spaces/parentheses in the executable name.
    fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')


def idle(pid, seconds):
    before = cpu_seconds(pid)
    start = time.monotonic()
    time.sleep(seconds)
    elapsed = time.monotonic() - start
    used = cpu_seconds(pid) - before
    return {'wall_seconds': elapsed, 'cpu_seconds': used, 'cpu_cores': used/elapsed}


def get(port):
    start = time.monotonic()
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
    try:
        c.request('GET', '/healthz', headers={'Connection': 'close'})
        response = c.getresponse()
        body = response.read()
        if response.status != 200 or body != b'ok':
            raise ValueError(f'HTTP witness mismatch: {response.status} {body!r}')
    finally:
        c.close()
    return time.monotonic() - start


def exact(sock, length):
    data = b''
    while len(data) < length:
        chunk = sock.recv(length-len(data))
        if not chunk:
            raise ValueError('truncated shutdown witness')
        data += chunk
    return data


def stop(port):
    # The fixture owns shutdown; no SIGTERM is accepted as a passing result.
    key = base64.b64encode(os.urandom(16))
    with socket.create_connection(('127.0.0.1', port), timeout=5) as s:
        s.sendall(b'GET /stop HTTP/1.1\r\nHost: local\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: '+key+b'\r\n\r\n')
        header = b''
        while not header.endswith(b'\r\n\r\n'):
            header += exact(s, 1)
            if len(header) > 16384:
                raise ValueError('oversized upgrade response')
        accept = base64.b64encode(hashlib.sha1(key+b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
        if not header.startswith(b'HTTP/1.1 101 ') or b'Sec-WebSocket-Accept: '+accept+b'\r\n' not in header:
            raise ValueError('shutdown upgrade mismatch')
        if exact(s, 2) != b'\x81\x08' or exact(s, 8) != b'stopping':
            raise ValueError('shutdown response mismatch')
        if exact(s, 2) != b'\x88\x02' or exact(s, 2) != b'\x03\xe8':
            raise ValueError('shutdown close mismatch')


def p95(values):
    return sorted(values)[(95*len(values)+99)//100-1]


def probe(binary, folder, env, seconds):
    folder.mkdir(parents=True)
    with (folder/'stdout.log').open('wb') as out, (folder/'stderr.log').open('wb') as err:
        process = subprocess.Popen([str(binary), *v6.RTS], cwd=folder, env=env, stdout=out, stderr=err)
        try:
            deadline = time.monotonic()+15
            while True:
                lines = (folder/'stdout.log').read_text().splitlines()
                if lines and lines[0].isdigit():
                    port = int(lines[0]); break
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError('listener not ready')
                time.sleep(.05)
            get(port)  # warm all three workers, including root callback
            time.sleep(.25)
            first = idle(process.pid, seconds)
            wake = get(port)
            start = time.monotonic()
            with ThreadPoolExecutor(max_workers=6) as pool:
                times = list(pool.map(lambda _: get(port), range(60)))
            duration = time.monotonic()-start
            time.sleep(.25)
            second = idle(process.pid, seconds)
            wake2 = get(port)
            stop(port)
            if process.wait(timeout=15) != 0:
                raise RuntimeError('native shutdown failed')
        finally:
            if process.poll() is None:
                process.kill(); process.wait(timeout=5)
    lines = (folder/'stdout.log').read_text().splitlines()
    stderr = (folder/'stderr.log').read_text()
    if lines != [str(port), 'OK:S7:stopped'] or stderr:
        raise ValueError(f'native output mismatch: {lines!r}, {stderr[-4000:]}')
    receipt = dict(line.split() for line in (folder/'bridge-receipt.txt').read_text().splitlines())
    trace = [json.loads(line) for line in (folder/'bridge-trace.jsonl').read_text().splitlines()]
    tickets = {}
    for row in trace:
        tickets.setdefault(row['ticket'], []).append(row['event'])
    if not tickets or any(events != ['submit','claim','reply','collect'] for events in tickets.values()):
        raise ValueError('mailbox ticket lifecycle mismatch')
    owners = {row['to'] for row in trace if row['event']=='claim'}
    if owners != {0,1,2,3}:
        raise ValueError(f'not all evaluator owners were exercised: {owners}')
    return {'status':'PASS','idle_samples':[first,second],
            'idle_cpu_cores':sum(s['cpu_seconds'] for s in (first,second))/sum(s['wall_seconds'] for s in (first,second)),
            'wake_seconds':[wake,wake2], 'requests':len(times), 'workers':6,
            'concurrent_wall_seconds':duration,'latency_p95_seconds':p95(times),
            'latency_max_seconds':max(times),'latency_median_seconds':statistics.median(times),
            'owners':sorted(owners),'tickets':len(tickets),'receipt':receipt,
            'shutdown':'CLEAN','binary_sha256':v6.split.digest(binary)}


def compare(before, after):
    # Deliberately refuse to certify a speedup if the idle problem is not
    # reproduced. Thresholds are scoped to this four-evaluator probe.
    old, new = before['idle_cpu_cores'], after['idle_cpu_cores']
    checks = {'baseline_reproduced':old >= .10,
              'idle_cpu_reduction_40_percent':new <= old*.60,
              'idle_cpu_under_half_core':new <= .50,
              'wake_under_one_second':max(after['wake_seconds']) <= 1,
              'concurrent_p95_under_one_second':after['latency_p95_seconds'] <= 1,
              'concurrent_max_under_three_seconds':after['latency_max_seconds'] < 3,
              'concurrent_60_under_ten_seconds':after['requests']==60 and after['concurrent_wall_seconds'] <= 10,
              'concurrent_p95_no_material_regression':after['latency_p95_seconds'] <= max(.1, before['latency_p95_seconds']*2+.02)}
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--idle-seconds', type=float, default=6)
    parser.add_argument('--source-only', action='store_true')
    args = parser.parse_args(argv)
    if not 3 <= args.idle_seconds <= 30:
        parser.error('idle-seconds must be between 3 and 30')
    if not args.source_only:
        from .docker_toolchain import route_campaign
        routed = route_campaign('service_idle_scheduler_gate', argv)
        if routed is not None:
            return routed
    folder = ROOT/'runtime/reports/service-idle-scheduler'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    report = {'status':'FAIL','scope':'FOUR_EVALUATOR_LOOPBACK_A_B_ONLY',
              'production_promotion':False,'publication':False,'stages':{}}
    def save(): atomic_json(folder/'report.json',report)
    save()
    try:
        code, manifest = prepare(folder/'parts')
        report.update(source_sha256=v6.part.sha(code), partitions=len(manifest['parts']),
                      driver_sha256=manifest['driver_sha256'], legacy_driver_sha256=v6.LEGACY_DRIVER_SHA256)
        save()
        if args.source_only:
            report['status']='SOURCE_EMITTED_NOT_NATIVE_CERTIFIED'; save(); print(report['status'],folder/'report.json',flush=True); return 0
        if v6.split.digest(v6.LEGACY_DRIVER)!=v6.LEGACY_DRIVER_SHA256:
            raise ValueError('legacy driver provenance mismatch')
        cc = '/usr/bin/clang-19'; bend = shutil.which('bend')
        if not bend or not Path(cc).is_file():
            raise RuntimeError('certified native toolchain unavailable')
        env = dict(os.environ)
        for k in ('B03V6_REFUSE_REPLY','PY3_SERVICE_SOURCE_ROOT','PY3_SERVICE_GC_TRACE','PY3_SERVICE_TRACE','LD_LIBRARY_PATH'):
            env.pop(k,None)
        env.update(BENDRTS='',BEND_NO_TELEMETRY='1')
        budget = 16*2**30
        parts = folder/'parts'
        built = v6.build_all(parts, manifest, bend, cc, env, budget)
        report['build_status']=built['status']; save()
        if built['status']!='COMPLETE_ELF_BUILT_NOT_CERTIFIED':
            raise RuntimeError('candidate partition build failed; see parts/build.json')
        v6.verify_plan(parts, code, manifest)
        # A/B link uses the exact same compiled object bytes. Only driver.o
        # differs. The legacy driver is never a candidate build authority.
        objects = [parts/f'part{p["id"]:03}'/'part.o' for p in manifest['parts']]
        hashes = [v6.split.digest(x) for x in objects]
        report['object_sha256']=hashes; save()
        legacy = folder/'legacy-link'; legacy.mkdir()
        shutil.copy2(parts/'b03v6_parts.h', legacy/'b03v6_parts.h')
        shutil.copy2(v6.LEGACY_DRIVER, legacy/'driver.c')
        for label, cmd in [('LEGACY_DRIVER',[cc,'-std=c11','-O0','-fno-lto','-c',str(legacy/'driver.c'),'-o',str(legacy/'driver.o')]),
                           ('LEGACY_LINK',[cc,'-fno-lto',str(legacy/'driver.o'),*map(str,objects),'-lpthread','-lm','-ldl','-o',str(legacy/'linked.bin')])]:
            result = v6.bake.budget_stage(legacy,report,label,cmd,cwd=legacy,env=env,budget=budget)
            if result['status']!='PASS': raise RuntimeError(label+' failed')
        if [v6.split.digest(x) for x in objects]!=hashes:
            raise ValueError('shared object drift')
        # Use temporary Linux-local execution dirs for both arms, avoiding
        # bind-mount trace I/O bias. Persist the peer and ticket evidence.
        with tempfile.TemporaryDirectory(prefix='py2bend-idle-') as temp:
            for label, binary in [('legacy',legacy/'linked.bin'),('candidate',parts/'linked.bin')]:
                work=Path(temp)/label
                try:
                    report[label]=probe(binary,work,env,args.idle_seconds)
                    print('IDLE SCHEDULER',label,json.dumps(report[label]),flush=True)
                finally:
                    if work.is_dir(): shutil.copytree(work,folder/label)
                    save()
        report['checks']=compare(report['legacy'],report['candidate'])
        report['status']='NATIVE_IDLE_SCHEDULER_DIFFERENTIAL_PASS' if all(report['checks'].values()) else 'NATIVE_IDLE_SCHEDULER_PERFORMANCE_FAIL'
    except Exception as exc:
        report['diagnostic']=f'{type(exc).__name__}: {exc}'
    save()
    print('IDLE SCHEDULER',report['status'],folder/'report.json',report.get('diagnostic',''),flush=True)
    return 0 if report['status']=='NATIVE_IDLE_SCHEDULER_DIFFERENTIAL_PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
