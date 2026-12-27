"""Standard service compile command.

One command compiles a service end to end: emission, prune/partition plan,
prerequisite probes, partitioned native build, and link. Retained-run
receipts stay the integrity trail, but resolving which receipt to build or
reuse is this module's job, not the operator's.

    python -u -m tools.python3_to_bend2 compile --service slh

Explicit ``--run``/``--resume`` paths remain accepted and are passed through
unchanged, so the standard command can be proven against a known retained
build before it is trusted to resolve receipts itself. ``--emit-only`` stops
after emission; ``--source-only`` stops after plan verification.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
B03D_REPORTS = 'runtime/reports/python3_to_bend2_b03d'
SID03_REPORTS = 'runtime/reports/python3_to_bend2_sid03'
EMITTED = 'SERVICE_ENTRY_EMITTED_NOT_CERTIFIED'
REUSABLE_SID03_SUFFIXES = (
    '_PARTITIONED_ELF_BUILT_NOT_CERTIFIED',
    '_COMPONENT_BUILT_NOT_LINKED_NOT_CERTIFIED',
)


def _reports(root, relative):
    base = Path(root) / relative
    if not base.is_dir():
        return []
    rows = []
    for folder in base.iterdir():
        receipt = folder / 'report.json'
        if not folder.is_dir() or not receipt.is_file():
            continue
        try:
            report = json.loads(receipt.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        rows.append((receipt.stat().st_mtime, folder, report))
    return sorted(rows, key=lambda row: row[0], reverse=True)


def resolve_emission(root, service='slh'):
    """Newest retained SLH emission whose source still matches the tree.

    Returns the run folder, or None when every retained emission has drifted
    (or none exists) and a fresh emission is required. Drift is decided by
    the same retained-receipt verifier the native build itself uses.
    """
    from . import b03v_split_native_smoke as split

    for _mtime, folder, report in _reports(root, B03D_REPORTS):
        if report.get('service', 'stable_hub') != service or report.get('status') != EMITTED:
            continue
        try:
            split.retained(root, folder)
        except Exception:
            continue
        return folder
    return None


def resolve_resume(root):
    """Newest SID03 run holding reusable native objects, or None.

    Reuse itself stays exact-hash gated inside the build; naming a run here
    only offers its objects as candidates.
    """
    for _mtime, folder, report in _reports(root, SID03_REPORTS):
        if report.get('status','').endswith(REUSABLE_SID03_SUFFIXES):
            return folder
    return None


def _emit(root, service='slh'):
    from . import b03d_compile

    folder = Path(root) / B03D_REPORTS / f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    report = b03d_compile.run(root, folder, source_only=True, service_name=service, without_temporal=(service=='stable_hub'))
    print('REPORT', folder / 'report.json', flush=True)
    if report['status'] != EMITTED:
        raise SystemExit(
            f"COMPILE emission failed: {report['status']} {report.get('diagnostic', '')}".rstrip())
    return folder


def _relative(root, folder):
    folder = Path(folder)
    if not folder.is_absolute():
        return str(folder)
    return str(folder.resolve().relative_to(Path(root).resolve()))


def main(argv=None, *, root=ROOT, emit=None, sid03_main=None, qualify_main=None):
    parser = argparse.ArgumentParser(
        prog='python -m tools.python3_to_bend2 compile',
        description='Compile a service to a native ELF end to end. '
                    'Receipts are resolved automatically unless supplied.')
    parser.add_argument('--service', choices=('slh','stable-hub','seh'), default='slh',
                        help='service to compile')
    parser.add_argument('--run', type=Path,
                        help='retained B03D emission to build; default resolves the newest '
                             'emission matching current source, emitting fresh on drift')
    parser.add_argument('--resume', type=Path,
                        help='retained SID03 run offering exact-hash object reuse; '
                             'default resolves the newest reusable run')
    parser.add_argument('--emit-only', action='store_true',
                        help='stop after service emission')
    parser.add_argument('--source-only', action='store_true',
                        help='stop after partition plan verification, without native tools')
    parser.add_argument('--fresh', action='store_true',
                        help='force a fresh emission instead of reusing a matching retained one')
    parser.add_argument('--probe-weak-memo-values', type=int, nargs='?', const=3,
                        metavar='PART',
                        help='probe one part (default 3) with experimental weak-value '
                             'memo tables against the cached/resolved build; '
                             'success is <SERVICE>_COMPONENT_BUILT_NOT_LINKED_NOT_CERTIFIED')
    parser.add_argument('--qualify', action='store_true',
                        help='behaviorally qualify the newest built ELF for '
                             'the service against the Python oracle in the '
                             'Docker guest (SID03F); does not rebuild')
    parser.add_argument('--budget-gib', type=float, default=None,
                        help='native stage memory budget in GiB (default: campaign default)')
    args = parser.parse_args(argv)
    service = args.service.replace('-','_')
    root = Path(root).resolve()

    if args.qualify:
        if qualify_main is None:
            from .sid03_qualify import main as qualify_main
        return qualify_main(['--service', service], root=root)

    if args.run is not None:
        run_folder = args.run
        print('COMPILE emission supplied:', _relative(root, run_folder), flush=True)
    elif args.fresh:
        print('COMPILE emission: fresh (--fresh)', flush=True)
        run_folder = (emit or _emit)(root, service)
    else:
        run_folder = resolve_emission(root, service)
        if run_folder is None:
            print('COMPILE emission: no retained emission matches current source; emitting fresh',
                  flush=True)
            run_folder = (emit or _emit)(root, service)
        else:
            print('COMPILE emission resolved:', _relative(root, run_folder), flush=True)

    if args.emit_only:
        print('COMPILE', EMITTED, flush=True)
        return 0

    if args.resume is not None:
        resume_folder = args.resume
        print('COMPILE resume supplied:', _relative(root, resume_folder), flush=True)
    elif args.probe_weak_memo_values is not None:
        # A probe measures one part of the current plan; a retained run from
        # an older plan is a different recipe and must not gate it.
        resume_folder = None
        print('COMPILE probe: no resume; measuring current plan part', flush=True)
    else:
        resume_folder = resolve_resume(root)
        if resume_folder is None:
            print('COMPILE resume: no reusable prior run; full native build', flush=True)
        else:
            print('COMPILE resume resolved:', _relative(root, resume_folder),
                  '(exact-hash reuse only)', flush=True)

    sid03_argv = ['--service', service, '--run', _relative(root, run_folder)]
    if resume_folder is not None:
        sid03_argv += ['--resume', _relative(root, resume_folder)]
    if args.source_only:
        sid03_argv.append('--source-only')
    if args.budget_gib is not None:
        sid03_argv += ['--budget-gib', str(args.budget_gib)]
    if args.probe_weak_memo_values is not None:
        sid03_argv += ['--weak-memo-values', '--probe-part', str(args.probe_weak_memo_values)]

    if sid03_main is None:
        from .sid03_bounded_native import main as sid03_main
    return sid03_main(sid03_argv)


if __name__ == '__main__':
    raise SystemExit(main())
