"""Preview or execute migration-compatible rollback of a managed installation."""
from __future__ import annotations
import argparse
from pathlib import Path
from main_computer.bootstrap import data_recovery as R, software_rollback as S
from main_computer.bootstrap.install_root import managed_installs_root
from tools.install_restore import report_command


def main(argv=None, *, lifecycle_factory=R.WindowsLifecycle, metadata_factory=S.WindowsMetadata):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('debug','safe','unleashed'))
    p.add_argument('--root',type=Path)
    group=p.add_mutually_exclusive_group()
    group.add_argument('--journal',type=Path,help='immediate predecessor upgrade journal; default from installed record')
    group.add_argument('--recover',action='store_true',help='recover an interrupted rollback before startup')
    p.add_argument('--apply',action='store_true',help='execute; otherwise preview only')
    a=p.parse_args(argv)
    if not (a.mode or a.root): p.error('select --mode or --root')
    if a.recover and not a.root: p.error('--recover requires the exact --root, even if temporarily absent')
    def execute():
        if a.recover:
            root=a.root.absolute(); R.check_ancestry(root)
            if root.parent.resolve()!=managed_installs_root().resolve():
                raise RuntimeError('ROLLBACK_MANAGED_SLOT_REQUIRED')
            _,_,_,_,record=S.active_record(root)
            mode=record['current']['mode']
            if a.mode and a.mode!=mode: raise RuntimeError('ROLLBACK_MODE_MISMATCH')
            return S.recover(root,lifecycle_factory(root,mode) if a.apply else None,
                             metadata_factory(root) if a.apply else None,execute=a.apply)
        with S.step('resolve-installation', root=a.root or a.mode):
            root=R.resolve_target(a.mode,a.root)
        if root.parent.resolve()!=managed_installs_root().resolve():
            raise RuntimeError('ROLLBACK_MANAGED_SLOT_REQUIRED')
        metadata=metadata_factory(root)
        if a.apply:
            return S.apply(root,lifecycle_factory(root,R.identity(root)['mode']),metadata,a.journal)
        plan=S.plan(root,a.journal); metadata.capture(plan)
        return S.summary(plan)
    def visible_execute():
        action = ('recover-' if a.recover else '') + ('apply' if a.apply else 'preview')
        with S.progress_session(), S.step(action, root=a.root or a.mode):
            return execute()
    return report_command('ROLLBACK',visible_execute)


if __name__=='__main__':
    raise SystemExit(main())
