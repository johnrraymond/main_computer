"""Bounded recovery from future-dated APT release metadata in a build guest.

Like Gofer's clock-aware credential checks, observe the clock in the guest
that performs validation. Never adjust the clock or weaken APT validation.
"""
from __future__ import annotations

import os
import re
import subprocess
import time

MAX_ATTEMPTS = 4
MAX_RETRY_SECONDS = 180
FUTURE = re.compile(r'^E: Release file for .+? is not valid yet \(invalid for another ([^)]+)\)\.', re.M)
DURATION = re.compile(r'(\d+)\s*(min|s|h|d)')
UNITS = {'s': 1, 'min': 60, 'h': 3600, 'd': 86400}


def future_wait(output: str) -> int | None:
    """Return largest reported wait only for recognized future-date errors."""
    errors = [line for line in output.splitlines() if line.startswith('E:')]
    if not errors:
        return None
    waits = []
    for line in errors:
        match = FUTURE.match(line)
        if not match:
            return None
        value = match.group(1).strip()
        parts = DURATION.findall(value)
        if not parts or DURATION.sub('', value).strip():
            return None
        waits.append(sum(int(n) * UNITS[unit] for n, unit in parts))
    return max(waits) + 2  # allow for integer rounding in APT's message


def main() -> int:
    start = time.monotonic()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f'BC04B APT attempt={attempt} container_unix_seconds={time.time():.3f}', flush=True)
        result = subprocess.run(
            ['apt-get', '-o', 'APT::Update::Error-Mode=any', 'update'],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding='utf-8', errors='replace',
            env={**os.environ, 'LC_ALL': 'C'},
        )
        print(result.stdout, end='' if result.stdout.endswith('\n') else '\n', flush=True)
        if result.returncode == 0:
            return 0
        delay = future_wait(result.stdout)
        remaining = MAX_RETRY_SECONDS - (time.monotonic() - start)
        if delay is None or attempt == MAX_ATTEMPTS or delay > remaining:
            print('BC04B APT FAIL: non-clock error or retry budget exhausted; validation unchanged', flush=True)
            return result.returncode
        print(f'BC04B APT CLOCK RETRY wait_seconds={delay} remaining_seconds={remaining:.1f}', flush=True)
        time.sleep(delay)
    raise AssertionError('unreachable')


if __name__ == '__main__':
    raise SystemExit(main())
