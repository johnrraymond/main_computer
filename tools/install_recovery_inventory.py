"""Report managed installation recovery points and their logical storage usage."""
import argparse
from pathlib import Path
from main_computer.bootstrap import data_recovery as R, recovery_inventory as I
from tools.install_restore import report_command


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('debug','safe','unleashed'))
    p.add_argument('--root',type=Path)
    p.add_argument('--backup-directory',type=Path,action='append',default=[])
    a=p.parse_args(argv)
    if not (a.mode or a.root): p.error('select --mode or --root')
    def execute():
        with I.Progress('RECOVERY INVENTORY') as progress:
            return I.inventory(R.resolve_target(a.mode,a.root),progress,backup_dirs=a.backup_directory)
    return report_command('RECOVERY-INVENTORY',execute)


if __name__=='__main__': raise SystemExit(main())
