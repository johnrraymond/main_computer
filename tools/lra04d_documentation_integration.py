"""One explicitly started, fixed local pagination review, with durable handoff.

No arbitrary prompts, repository access, automatic retries, paid work or source edits.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from tools import lra03d_engineering_closeout as smoke
from tools import lra04a_documentation_recovery as evidence
from tools import lra04c_review_lifecycle as reviews

TASK = 'pagination-worker-integration'
BRIEF = 'Review the fixed pagination documentation example through LRA03D.'
LIMIT = 256 * 1024


def locations(root: Path):
    reports = root / 'runtime/reports/agents'
    return reports / 'LRA04C/reviews.sqlite3', reports / 'LRA04D' / TASK


def collect(root: Path):
    db, attempt = locations(root)
    state = reviews.status(db, TASK)
    if state['brief'] != BRIEF:
        raise ValueError('Unexpected task brief')
    if state['stage'] != 'WAITING_RESULT':
        return state
    with (attempt / 'stdout.log').open('rb') as stream:
        header = stream.readline(8193).decode('utf-8').strip()
    if len(header) > 8192 or not header.startswith('REPORT '):
        raise ValueError('Worker report location is not available')
    path = Path(header[7:]).resolve()
    expected_root = (root / 'runtime/reports/agents/LRA03D').resolve()
    if (path.name != 'report.json' or path.parent.parent != expected_root
            or not re.fullmatch(r'\d{8}T\d{12}Z', path.parent.name)):
        raise ValueError('Unexpected fixed Worker report location')
    with path.open('rb') as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('Worker report exceeds size limit')
    evidence.validate(raw)
    report = json.loads(raw)
    if report.get('prompt') != smoke.PROMPT or report.get('returncode') != 0:
        raise ValueError('Unexpected fixed Worker task or exit status')
    result = json.dumps({'correction': smoke.EXPECTED,
                         'report': str(path.relative_to(root.resolve()).as_posix()),
                         'evidence_sha256': hashlib.sha256(raw).hexdigest(),
                         'verification': 'fixed_pagination_arithmetic'}, sort_keys=True)
    return reviews.record(db, TASK, result)


def run(root: Path):
    db, attempt = locations(root)
    state = reviews.begin(db, TASK, BRIEF)
    if state['stage'] != 'WAITING_RESULT':
        return state
    # Exclusive directory creation prevents two launches of this fixed task.
    # An abandoned attempt is retained; never silently rerun a model call.
    try:
        attempt.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise ValueError('Attempt already exists; use collect or status, not a second execution') from exc
    print('WORKER START', attempt, flush=True)
    with (attempt / 'stdout.log').open('wb') as stdout, (attempt / 'stderr.log').open('wb') as stderr:
        proc = subprocess.run([sys.executable, '-u', '-m', 'tools.lra03d_engineering_closeout'],
                              cwd=root, stdout=stdout, stderr=stderr,
                              timeout=smoke.TIMEOUT + 60, check=False)
    if proc.returncode != 0:
        raise ValueError(f'Fixed Worker task exited {proc.returncode}; inspect attempt logs')
    return collect(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['run', 'collect', 'status'])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        state = (run(root) if args.action == 'run' else collect(root) if args.action == 'collect'
                 else reviews.status(locations(root)[0], TASK))
        print(json.dumps(state, indent=2), flush=True)
        return 0
    except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        print('FAIL:', exc, flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
