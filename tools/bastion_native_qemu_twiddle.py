"""Standalone Windows QEMU CPU accelerator benchmark; no guest image required."""
import argparse
import json
import queue
import statistics
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path


def boot_sector(iterations):
    # 16-bit real mode, 32-bit operand overrides. Debug console at port E9.
    # Emit S, run a dependent accumulator loop, check result, emit P or F.
    code = bytearray.fromhex('fa b0 53 e6 e9 66 31 c0 66 b9')
    code += struct.pack('<I', iterations)
    code += bytes.fromhex('66 40 66 49 75 fa 66 3d')
    code += struct.pack('<I', iterations)
    code += bytes.fromhex('75 04 b0 50 eb 02 b0 46 e6 e9 ba f4 00 b0 10 ee f4 eb fd')
    return bytes(code).ljust(510, b'\0') + b'\x55\xaa'


def run(qemu, image, accel, timeout):
    cmd = [str(qemu), '-machine', 'q35', '-accel', accel, '-smp', '1', '-m', '128',
           '-display', 'none', '-monitor', 'none', '-serial', 'none', '-no-reboot',
           '-drive', f'file={image},format=raw,if=ide', '-boot', 'c',
           '-debugcon', 'stdio', '-device', 'isa-debug-exit,iobase=0xf4,iosize=0x04']
    events = queue.Queue()
    with tempfile.TemporaryFile() as err:
        launch = time.perf_counter()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err)
        def reader():
            while True:
                b = p.stdout.read(1)
                events.put((b, time.perf_counter()))
                if not b:
                    return
        threading.Thread(target=reader, daemon=True).start()
        start = None
        try:
            while True:
                b, stamp = events.get(timeout=max(0.01, timeout - (time.perf_counter()-launch)))
                if b == b'S':
                    start = stamp
                elif b == b'P' and start is not None:
                    rc = p.wait(timeout=10)
                    if rc != 33:
                        raise RuntimeError(f'unexpected exit {rc}')
                    return {'boot_seconds': start-launch, 'cpu_seconds': stamp-start, 'exit_code': rc}
                elif b in (b'F', b''):
                    raise RuntimeError(f'guest failed: {b!r}')
        except (queue.Empty, RuntimeError, subprocess.TimeoutExpired) as exc:
            err.seek(0)
            raise RuntimeError(f'{accel}: {exc}; stderr={err.read().decode(errors="replace")}') from exc
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--qemu', type=Path, default=Path(r'C:\Program Files\qemu\qemu-system-x86_64.exe'))
    ap.add_argument('--iterations', type=int, default=500_000_000)
    ap.add_argument('--repeats', type=int, default=3)
    ap.add_argument('--timeout', type=float, default=120)
    a = ap.parse_args()
    if not 1 <= a.iterations <= 0xffffffff or a.repeats < 1:
        ap.error('iterations must be 1..4294967295 and repeats >= 1')
    results = {'iterations': a.iterations, 'tcg': [], 'whpx': []}
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / 'bench.img'
        image.write_bytes(boot_sector(a.iterations).ljust(1024*1024, b'\0'))
        for i in range(a.repeats):
            for accel in (('tcg', 'whpx') if i % 2 == 0 else ('whpx', 'tcg')):
                print(f'RUN {i+1}/{a.repeats} {accel}', flush=True)
                r = run(a.qemu, image, accel, a.timeout)
                results[accel].append(r)
                print(json.dumps(r), flush=True)
    med = {k: statistics.median(r['cpu_seconds'] for r in results[k]) for k in ('tcg','whpx')}
    results['median_cpu_seconds'] = med
    results['whpx_speedup'] = med['tcg']/med['whpx']
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
