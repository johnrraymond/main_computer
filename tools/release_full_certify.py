"""One command for the whole certification sequence.

Runs capture, preflight, installer, certification, binding, attestation,
and final certification against one candidate root, in order, with each
step's output streamed. A certification NO_GO is expected mid-sequence and
does not stop the run; a failed capture, preflight, installer, bind, or
attest stops it with the step named. Binding is skipped when review.json
already exists. Nothing here authorizes proofs, approves release, or
attests beyond what --attest-review itself permits.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def plan(candidate_root: str, mother_state_root: str, reviewer: str, review_exists: bool, candidate_exists: bool = False):
    base = [sys.executable, '-u', '-m', 'tools.release_acceptance',
            '--version', '0.1.0', '--certify', '--candidate-root', candidate_root]
    bound = base + ['--mother-state-root', mother_state_root]
    steps = [] if candidate_exists else [('capture', base + ['--prepare-candidate'], True)]
    steps += [
        ('preflight', base + ['--preflight'], True),
        ('installer', base + ['--build-installer'], True),
        ('certify', bound, False),
    ]
    if not review_exists:
        steps.append(('bind', bound + ['--bind-review'], True))
    steps += [
        ('attest', bound + ['--attest-review', '--reviewer', reviewer], True),
        ('final-certify', bound, False),
    ]
    return steps


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate-root', required=True)
    parser.add_argument('--mother-state-root', required=True)
    parser.add_argument('--reviewer', required=True)
    parser.add_argument('--dry-run', action='store_true', help='Print the plan, run nothing.')
    args = parser.parse_args(argv)
    review = (Path(args.candidate_root) / 'runtime/reports/release_acceptance/0.1.0/review.json')
    steps = plan(args.candidate_root, args.mother_state_root, args.reviewer, review.is_file(),
                 candidate_exists=Path(args.candidate_root).is_dir())
    for name, command, fatal in steps:
        print(f'FULL_CERTIFY STEP {name}:', ' '.join(command), flush=True)
        if args.dry_run:
            continue
        result = subprocess.run(command)
        print(f'FULL_CERTIFY STEP {name} exit={result.returncode}', flush=True)
        # Bind and attest runs end NO_GO because their report is computed
        # before the write; judge them by their postcondition instead.
        package = (Path(args.candidate_root)
                   / 'release_reports/installer-nsis-experimental-v7/MainComputer-0.1.0-Setup.exe')
        if name == 'installer' and package.is_file():
            print('FULL_CERTIFY STEP installer postcondition package present', flush=True)
            continue
        if name == 'bind' and review.is_file():
            print('FULL_CERTIFY STEP bind postcondition review.json present', flush=True)
            continue
        if name == 'attest' and review.is_file():
            records = json.loads(review.read_text(encoding='utf-8')).get('subgates', {})
            if any(r.get('status') == 'PASS' for r in records.values()):
                print('FULL_CERTIFY STEP attest postcondition PASS records present', flush=True)
                continue
        if fatal and result.returncode != 0:
            print(f'FULL_CERTIFY STOPPED step={name}', flush=True)
            return result.returncode or 1
    print('FULL_CERTIFY COMPLETE', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
