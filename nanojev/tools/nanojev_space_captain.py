"""Forward expanded-universe launcher; SC18 atomic mathematics by default.

No planning, scoring, execution or checkpoint authority lives here. Historical
SC14B, SC15H1 and SC15K entry points remain unchanged for source-bound replay.
"""
from __future__ import annotations

import argparse
from importlib import import_module
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--base', type=Path)
    parser.add_argument('--seed', type=int, default=62027018)
    parser.add_argument('--turns', type=int, default=12)
    parser.add_argument('--width', type=int, default=4)
    parser.add_argument('--neural-influence', type=float, choices=(0., 5.), default=0.)
    parser.add_argument('--bundles', action='store_true', help='Opt in to the existing SC15H1 objective and executor path.')
    parser.add_argument('--adaptive-horizon', action='store_true', help='With --bundles, use SC15K matched 4/8-tick frontier evaluation.')
    parser.add_argument('--verify', action='store_true', help='Verify with the same authority as the original run; use the original mode flags.')
    parser.add_argument('--legacy-atomic', action='store_true', help='Explicitly select historical SC14B atomic math.')
    parser.add_argument('--legacy-wide', action='store_true', help='Explicitly opt in to the unqualified arithmetic-mean Wide path for historical research.')
    parser.add_argument('--faculty-audit', type=Path, help='Audit a recorded campaign with evidence-governed faculty dispatch, no game execution.')
    parser.add_argument('--faculty-live', action='store_true', help='Actually capture native faculty readouts in shadow mode.')
    parser.add_argument('--faculty-semantic', action='store_true', help='Include the optional native semantic holdout witnesses.')
    parser.add_argument('--faculty-evidence-dir', type=Path)
    a = parser.parse_args(argv)
    if a.faculty_audit:
        if a.neural_influence or a.bundles or a.adaptive_horizon or a.verify or a.legacy_wide or a.legacy_atomic:
            parser.error('faculty audit cannot be combined with game execution or legacy Wide')
        args=['--root',str(a.root),'--archive',str(a.faculty_audit)]
        if a.faculty_live: args.append('--run')
        if a.faculty_semantic: args.append('--include-semantic')
        if a.faculty_evidence_dir: args+=['--evidence-dir',str(a.faculty_evidence_dir)]
        return import_module('tools.nanojev_sc16d_faculty').main(args)
    if a.faculty_live or a.faculty_semantic or a.faculty_evidence_dir:
        parser.error('faculty flags require --faculty-audit')
    if a.neural_influence and not (a.legacy_wide or a.verify):
        parser.error('generic Wide arithmetic mean is unqualified; use --legacy-wide only for explicit historical research, or --faculty-audit for faculty shadow qualification')
    if a.legacy_wide and not a.neural_influence:
        parser.error('--legacy-wide requires nonzero --neural-influence')
    if a.legacy_atomic and a.bundles:
        parser.error('--legacy-atomic cannot be combined with --bundles')
    if a.adaptive_horizon and not a.bundles:
        parser.error('--adaptive-horizon requires --bundles')
    if not 1 <= a.turns <= 30 or not 2 <= a.width <= 12 or not -(2**31) <= a.seed < 2**31:
        parser.error('turns must be 1..30, width 2..12 and seed a signed 32-bit integer')
    args = ['--root', str(a.root), '--seed', str(a.seed), '--turns', str(a.turns),
            '--width', str(a.width), '--neural-influence', str(a.neural_influence)]
    if a.base is not None:
        args += ['--base', str(a.base)]
    if a.verify:
        args.append('--verify')
    if a.adaptive_horizon:
        module = 'nanojev_sc15k_hybrid'
    elif a.bundles:
        module = 'nanojev_sc15h_acceptance'
        args += ['--bundles', 'on']
    else:
        # Historical recordings retain their original source-bound authority.
        recording = a.root / 'plan.json'
        if recording.is_file():
            import json
            try:
                schema = json.loads(recording.read_text(encoding='utf-8'))['payload']['schema']
            except (ValueError, KeyError, TypeError, OSError) as e:
                parser.error(f'invalid recording: {e}')
            if schema == 'sc14b.space-captain.network.v1':
                module = 'nanojev_sc14b_experiment'
            elif schema == 'sc18.space-captain.atomic-security.v1' and not (a.legacy_atomic or a.neural_influence):
                module = 'nanojev_space_captain_planner'
            else:
                parser.error('recording schema or requested atomic mode is incompatible')
        elif a.legacy_atomic or a.neural_influence:
            module = 'nanojev_sc14b_experiment'
        else:
            module = 'nanojev_space_captain_planner'
    # Lazy dispatch: atomic runs do not import any bundle code through this entry point.
    # SC18 reuses the existing checkpoint chain with version-bound security receipts.
    return import_module('tools.' + module).main(args)


if __name__ == '__main__':
    raise SystemExit(main())
