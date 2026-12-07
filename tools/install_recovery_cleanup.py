"""Preview or retire one verified redundant superseded safety ZIP."""
import argparse
from pathlib import Path
from main_computer.bootstrap import data_recovery as R, recovery_inventory as I
from tools.install_restore import report_command


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('debug','safe','unleashed'))
    p.add_argument('--root',type=Path)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--candidate',type=Path)
    g.add_argument('--recover',action='store_true')
    p.add_argument('--apply',action='store_true',help='explicitly authorize the single deletion or lock recovery')
    a=p.parse_args(argv)
    if not (a.mode or a.root): p.error('select --mode or --root')
    def execute():
        with I.Progress('RECOVERY CLEANUP') as progress:
            root=R.resolve_target(a.mode,a.root)
            if a.recover: return I.recover(root,progress,apply=a.apply)
            return I.cleanup(root,a.candidate,progress,apply=a.apply)
    return report_command('RECOVERY-CLEANUP',execute)


if __name__=='__main__': raise SystemExit(main())
