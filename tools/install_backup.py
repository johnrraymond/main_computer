"""Create or plan a verified, ACL-protected installation data backup."""
from __future__ import annotations
import argparse
from pathlib import Path
from main_computer.bootstrap import data_recovery as R
from tools.install_restore import report_command


def main(argv=None, *, lifecycle_factory=R.WindowsLifecycle):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', choices=('debug','safe','unleashed'))
    p.add_argument('--root', type=Path)
    p.add_argument('--destination', required=True, type=Path)
    p.add_argument('--check', action='store_true', help='read-only coverage preview; no stop or snapshot')
    a = p.parse_args(argv)
    if not a.mode and not a.root:
        p.error('select --mode or --root')
    def execute():
        root = R.resolve_target(a.mode, a.root)
        if a.check:
            R.require_no_package_collision(root, R.BACKUP_NAMES)
            return {'identity':R.identity(root), 'destination':str(a.destination.absolute()), 'writes':False,
                    'owners':[{'owner':o.name,'path':o.path,'policy':o.policy,'exists':(root/o.path).exists()} for o in R.BACKUP_OWNERS],
                    'exclusions':R.EXCLUSIONS}
        return R.backup_create(root, a.destination, lifecycle_factory(root, R.identity(root)['mode']))
    return report_command('BACKUP', execute)


if __name__ == '__main__':
    raise SystemExit(main())
