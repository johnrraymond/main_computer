"""Plan/restore local data or recover an interrupted pre-start operation."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from uuid import uuid4
from main_computer.bootstrap import data_recovery as R


def report_command(action, fn):
    report = Path('runtime/reports/install-recovery') / (action.lower() + '-' + uuid4().hex + '.json')
    record = {'schema':'mc.install-recovery-command.v1','action':action,'started_at':R.now(),
              'financial_replay':False, 'status':'FAIL'}
    print(f'MC {action} report={report.absolute()}', flush=True)
    try:
        record['result'] = fn()
        record['status'] = 'PASS'
    except Exception as exc:
        record['error'] = f'{type(exc).__name__}: {exc}'
        if isinstance(exc, R.CommittedRestoreError):
            record['result'] = exc.committed_result
            record['data_committed'] = True
            record['startup_verified'] = False
    record['finished_at'] = R.now()
    R.atomic_json(report, record)
    print(json.dumps(record, indent=2), flush=True)
    print(f'MC {action} {record["status"]} report={report.absolute()}', flush=True)
    return 0 if record['status'] == 'PASS' else 1


def main(argv=None, *, lifecycle_factory=R.WindowsLifecycle):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', choices=('debug','safe','unleashed'))
    p.add_argument('--root', type=Path)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--backup', type=Path)
    group.add_argument('--recover', action='store_true')
    p.add_argument('--portable', action='store_true', help='restore portable document owners only to a different installation')
    p.add_argument('--apply', action='store_true', help='execute; without this flag only preflight')
    a = p.parse_args(argv)
    if not a.mode and not a.root:
        p.error('select --mode or --root')
    if a.portable and a.recover:
        p.error('--portable requires --backup')
    def execute():
        root = R.resolve_target(a.mode, a.root)
        mode = R.identity(root)['mode']
        if a.recover:
            return R.recover_interrupted(root, lifecycle_factory(root, mode) if a.apply else None, apply=a.apply)
        if a.apply:
            return R.restore_apply(root, a.backup.absolute(), lifecycle_factory(root, mode), portable=a.portable)
        return {**R.restore_plan(root, a.backup.absolute(), portable=a.portable), 'writes':False}
    return report_command('RESTORE', execute)


if __name__ == '__main__':
    raise SystemExit(main())
