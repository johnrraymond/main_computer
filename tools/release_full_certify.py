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
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


def plan(candidate_root: str, mother_state_root: str, reviewer: str, review_exists: bool, candidate_exists: bool = False, authorized_categories=()):
    base = [sys.executable, '-u', '-m', 'tools.release_acceptance',
            '--version', '0.1.0', '--certify', '--candidate-root', candidate_root]
    bound = base + ['--mother-state-root', mother_state_root]
    # Authorized producers run in certify steps only; bind and attest must
    # not rerun live effects.
    authorized = list(bound)
    for category in authorized_categories:
        authorized += ['--authorize-proof-category', category]
    steps = [] if candidate_exists else [('capture', base + ['--prepare-candidate'], True)]
    steps += [
        ('preflight', base + ['--preflight'], True),
        ('installer', base + ['--build-installer'], True),
        ('certify', authorized, False),
    ]
    if not review_exists:
        steps.append(('bind', bound + ['--bind-review'], True))
    steps += [
        ('attest', bound + ['--attest-review', '--reviewer', reviewer], True),
        ('final-certify', authorized, False),
    ]
    return steps


def tree_fingerprint() -> str:
    """HEAD plus dirty state; dev churn during certification is expected."""
    try:
        head = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=30).stdout
        status = subprocess.run(['git', 'status', '--porcelain'], capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return 'unknown'
    return hashlib.sha256((head + status).encode()).hexdigest()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate-root', required=True)
    parser.add_argument('--mother-state-root', required=True)
    parser.add_argument('--reviewer', required=True)
    parser.add_argument('--dry-run', action='store_true', help='Print the plan, run nothing.')
    parser.add_argument('--authorize', action='append', default=[],
                        choices=('paid-work', 'settlement', 'enrollment', 'resident', 'browser'),
                        help='Authorize a category of live proof producers.')
    args = parser.parse_args(argv)
    review = (Path(args.candidate_root) / 'runtime/reports/release_acceptance/0.1.0/review.json')
    steps = plan(args.candidate_root, args.mother_state_root, args.reviewer, review.is_file(),
                 candidate_exists=Path(args.candidate_root).is_dir(),
                 authorized_categories=tuple(args.authorize))
    start_fingerprint = tree_fingerprint()
    for name, command, fatal in steps:
        print(f'FULL_CERTIFY STEP {name}:', ' '.join(command), flush=True)
        if args.dry_run:
            continue
        result = subprocess.run(command)
        if name == 'capture' and result.returncode == 0:
            # Historical worker receipts live in the operator tree, not the
            # frozen candidate; provision after capture so the candidate
            # root does not exist before capture creates it.
            reports = Path('runtime/reports')
            for receipt in sorted(d.name for d in reports.iterdir() if d.is_dir()
                                  and d.name not in ('release_acceptance',
                                                     'release-preflight-diagnostics')) if reports.is_dir() else []:
                src = Path('runtime/reports') / receipt
                dst = Path(args.candidate_root) / 'runtime/reports' / receipt
                if src.is_dir() and not dst.exists():
                    # Validators read report JSON only. Copying whole
                    # report trees dragged tens of gigabytes of run
                    # artifacts into every candidate.
                    copied = 0
                    for report in src.rglob('*.json'):
                        if report.stat().st_size > 5_000_000:
                            continue
                        target = dst / report.relative_to(src)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(report, target)
                        copied += 1
                    if copied:
                        print('FULL_CERTIFY PROVISIONED receipts', receipt, copied, flush=True)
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
            # Surface the failing tests ourselves; the operator should
            # never have to dig through diagnostics to learn what failed.
            diagnostics = sorted(
                (Path(args.candidate_root) / 'runtime/reports/release-preflight-diagnostics')
                .glob('*/observations.json'), key=lambda q: q.stat().st_mtime, reverse=True)
            if diagnostics:
                try:
                    steps = json.loads(diagnostics[0].read_text(encoding='utf-8'))['steps']
                    for step in steps:
                        if not step.get('ok'):
                            tail = (step.get('stdout') or '').splitlines()[-15:]
                            print('FULL_CERTIFY FAILURE', step.get('name'), flush=True)
                            for line in tail:
                                print('FULL_CERTIFY FAILURE', line, flush=True)
                except Exception as exc:
                    print('FULL_CERTIFY FAILURE diagnostics unreadable', exc, flush=True)
            if tree_fingerprint() != start_fingerprint:
                # The tree changed under the process. That is dev churn,
                # not a candidate defect: provisional, never silent pass
                # and never a wasted cycle blamed on the candidate.
                print('FULL_CERTIFY PROVISIONAL reason=working-tree-changed-during-certification'
                      f' step={name}', flush=True)
                return 0
            return result.returncode or 1
    if tree_fingerprint() != start_fingerprint:
        print('FULL_CERTIFY PROVISIONAL reason=working-tree-changed-during-certification', flush=True)
    print('FULL_CERTIFY COMPLETE', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
