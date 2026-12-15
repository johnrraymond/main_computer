"""Unified acceptance for the fixed, read-only documentation workload.

Explicit one-shot local Worker execution; offline Requester contract tests.
No remote dispatch, paid work, arbitrary prompts or automated approval.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import uuid

from tools import lra04a_documentation_recovery as evidence
from tools import lra04c_review_lifecycle as reviews
from tools import lra04d_documentation_integration as local

TESTS = (
    'tests/test_lra03c1d_model_parser.py',
    'tests/test_lra04a_documentation_recovery.py',
    'tests/test_lra04b_documentation_interruption.py',
    'tests/test_lra04c_review_lifecycle.py',
    'tests/test_lra04d_documentation_integration.py',
    'tests/test_lra05a_requester_documentation.py',
    'tests/test_lra05b_acceptance.py',
)


def verified_local(root: Path, state: dict) -> dict:
    if state['stage'] not in ('REVIEW_PENDING', 'COMPLETE'):
        raise ValueError('Local task does not have an accepted result')
    result = json.loads(state['result'])
    if result.get('correction') != local.smoke.EXPECTED:
        raise ValueError('Unexpected stored correction')
    path = (root / result['report']).resolve()
    expected = (root / 'runtime/reports/agents/LRA03D').resolve()
    if (path.name != 'report.json' or path.parent.parent != expected
            or not re.fullmatch(r'\d{8}T\d{12}Z', path.parent.name)):
        raise ValueError('Unexpected stored report location')
    with path.open('rb') as stream:
        raw = stream.read(local.LIMIT + 1)
    if len(raw) > local.LIMIT or hashlib.sha256(raw).hexdigest() != result['evidence_sha256']:
        raise ValueError('Stored report size or digest mismatch')
    evidence.validate(raw)
    report = json.loads(raw)
    if report.get('prompt') != local.smoke.PROMPT or report.get('returncode') != 0:
        raise ValueError('Unexpected prompt or Worker exit')
    return {'stage': state['stage'], 'report': result['report'],
            'evidence_sha256': result['evidence_sha256'], 'correction': result['correction'],
            'review_method': state['review_method'], 'model': report['actual_model']}


def local_step(root: Path, *, execute: bool) -> dict:
    db, attempt = local.locations(root)
    state = reviews.begin(db, local.TASK, local.BRIEF)
    mode = 'reused_committed_result'
    if state['stage'] == 'WAITING_RESULT':
        if attempt.exists():
            mode = 'recovered_existing_report'
            state = local.collect(root)
        elif execute:
            mode = 'new_explicit_local_execution'
            state = local.run(root)
        else:
            return {'status': 'PENDING', 'mode': 'no_execution_requested', 'stage': state['stage']}
    return {'status': 'PASS', 'mode': mode, **verified_local(root, state)}


def save(path: Path, report: dict) -> None:
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as out:
        json.dump(report, out, indent=2)
        out.write('\n')
    temp.replace(path)


def acceptance(root: Path, *, execute: bool = False) -> tuple[Path, dict]:
    folder = root / 'runtime/reports/agents/LRA05B' / (dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8])
    folder.mkdir(parents=True, exist_ok=False)
    path = folder / 'report.json'
    report = {'schema': 'lra05b-bounded-acceptance-v1', 'status': 'RUNNING',
              'scope': 'fixed_local_documentation_and_offline_requester_contract',
              'offline_regression': {'status': 'PENDING'}, 'local_worker': {'status': 'PENDING'},
              'live_hub': {'status': 'NOT_TESTED'}, 'settlement': {'status': 'NOT_TESTED'},
              'paid_requests': 0, 'source_modified': False, 'automatic_approval': False}
    print('REPORT', path, flush=True)
    save(path, report)
    try:
        log = folder / 'regression.log'
        with log.open('wb') as out:
            proc = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--confcutdir=tests', *TESTS],
                                  cwd=root, stdout=out, stderr=subprocess.STDOUT, timeout=180, check=False)
        report['offline_regression'] = {'status': 'PASS' if proc.returncode == 0 else 'FAIL',
                                        'returncode': proc.returncode, 'log': str(log.relative_to(root)),
                                        'requester_evidence': 'synthetic_fixtures_only'}
        save(path, report)
        print('OFFLINE REGRESSION', report['offline_regression']['status'], flush=True)
        if proc.returncode != 0:
            raise ValueError('Offline regressions failed; see regression.log')
        report['local_worker'] = local_step(root, execute=execute)
        report['status'] = ('PASS_BOUNDED_LOCAL_AND_OFFLINE' if report['local_worker']['status'] == 'PASS'
                            else 'OFFLINE_PASS_LOCAL_PENDING')
    except KeyboardInterrupt:
        report['status'] = 'INTERRUPTED'
    except Exception as exc:
        report['status'] = 'FAIL'
        report['error'] = f'{type(exc).__name__}: {exc}'
    save(path, report)
    return path, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute-local', action='store_true', help='Explicitly authorize one fixed local Worker call if no prior attempt exists')
    args = parser.parse_args()
    _, report = acceptance(Path(__file__).resolve().parents[1], execute=args.execute_local)
    print(json.dumps(report, indent=2), flush=True)
    return 0 if report['status'].startswith('PASS_') or report['status'] == 'OFFLINE_PASS_LOCAL_PENDING' else 1


if __name__ == '__main__':
    raise SystemExit(main())
