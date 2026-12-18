"""Candidate lifecycle used by the existing release acceptance CLI.

No receipt is promoted to certification evidence by this module. The selected
candidate's existing producers and validators retain that responsibility.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import venv

from tools import f3g1b9d_release_candidate as rc

READY = rc.RECEIPT.with_name('python-ready')


def select_root(source, requested=None):
    source = rc.git_root(source)
    if (source / rc.RECEIPT).is_file():
        root = source
        if requested is not None:
            rc.require(Path(requested).expanduser().resolve() == root,
                       'CANNOT_SELECT_ANOTHER_CANDIDATE_FROM_CANDIDATE')
        return root
    root = (Path(requested).expanduser() if requested is not None else
            source.parent / (source.name + '-rc-' + rc.VERSION)).resolve()
    rc.require(root != source and source not in root.parents and root not in source.parents,
               'CANDIDATE_MUST_BE_OUTSIDE_DEVELOPMENT_TREE')
    return root


def select(source, requested=None, commit=None, *, allow_create=False):
    source = rc.git_root(source)
    root = select_root(source, requested)
    if root.exists():
        record = rc.verify(root)
        if commit is not None:
            selected = rc.git(source, 'rev-parse', '--verify', '--end-of-options', commit + '^{commit}')
            rc.require(record['commit'] == selected,
                       'CANDIDATE_ALREADY_PINNED_TO_DIFFERENT_COMMIT; select a new --candidate-root')
    else:
        rc.require(allow_create, 'NO_FROZEN_CANDIDATE; run certification or --prepare-candidate first')
        # Default to exact working source, even when Git is clean. Explicit
        # revision selection remains available for committed-only candidates.
        record = (rc.create_working(source, root) if commit is None
                  else rc.create(source, root, commit))
    print(f'RELEASE_HARNESS CANDIDATE root={root} commit={record["commit"]} '
          f'manifest={record["portable_manifest_sha256"]}', flush=True)
    if 'working_capture' in record:
        capture = record['working_capture']
        print(f'RELEASE_HARNESS WORKING_SOURCE base={capture["base_commit"]} files={capture["file_count"]}', flush=True)
    print(f'RELEASE_HARNESS REPORTS {root / "runtime/reports/release_acceptance" / rc.VERSION}', flush=True)
    return root


def python_ready(root, *, provision):
    """Set up once, using only the selected candidate's requirements.

    The marker means setup completed, not that dependencies are release-qualified.
    A failed install never proceeds to the certification authorities.
    """
    marker = root / READY
    if not marker.exists():
        rc.require(provision, 'CANDIDATE_ENVIRONMENT_NOT_PREPARED; use --prepare-candidate')
        with rc.operation_lock(root):
            rc.verify(root)
            if not marker.exists():
                print(f'RELEASE_HARNESS PREPARE_ENVIRONMENT {root / ".venv"}', flush=True)
                rc.require((root/'requirements.txt').is_file(), 'CANDIDATE_REQUIREMENTS_MISSING')
                if not (root/'.venv').exists():
                    # venv uses the current base interpreter, not its site packages.
                    venv.EnvBuilder(with_pip=True).create(root/'.venv')
                python, env = rc.candidate_python(root)
                subprocess.run([python, '-m', 'pip', '--isolated', '--disable-pip-version-check', '--no-input', 'install', '-r', 'requirements.txt'],
                               cwd=root, env=env, check=True)
                subprocess.run([python, '-m', 'pip', '--isolated', '--disable-pip-version-check', 'check'], cwd=root, env=env, check=True)
                rc.verify(root)
                with marker.open('x', encoding='utf-8') as stream:
                    stream.write('candidate-local requirements installed and pip check passed\n')
    return rc.candidate_python(root)


def dispatch(source, args, *, cert_args):
    """Run a candidate operation; report-only/status cannot create or install."""
    inspection = bool(args.candidate_status or args.report_only or args.write_review_template
                      or args.approve_release)
    try:
        root = select(source, args.candidate_root, args.candidate_commit, allow_create=not inspection)
        if args.candidate_status:
            print('RELEASE_HARNESS ENVIRONMENT', 'PREPARED' if (root/READY).is_file() else 'NOT_PREPARED', flush=True)
            return 0
        # Review evidence must remain inside the frozen checkout. Relative paths
        # refer to that checkout, not to the calling development repository.
        review = (root / args.review).resolve()
        rc.require(review.is_relative_to(root), 'REVIEW_MUST_BE_INSIDE_CANDIDATE')
        python_ready(root, provision=not inspection)
        if args.prepare_candidate:
            print('RELEASE_HARNESS CANDIDATE_PREPARED', flush=True)
            return 0
        if args.preflight:
            return rc.run(root, 'preflight', ['--timeout', str(args.preflight_timeout)])
        if args.build_installer:
            return rc.run(root, 'installer')
        return rc.run(root, 'certify', cert_args)
    except KeyboardInterrupt as exc:
        if not getattr(exc, 'release_harness_footer_printed', False):
            print('RELEASE_HARNESS INTERRUPTED', file=sys.stderr, flush=True)
        return 130
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        if not getattr(exc, 'release_harness_footer_printed', False):
            print(f'RELEASE_HARNESS BLOCKED {exc}', file=sys.stderr, flush=True)
        return 2
