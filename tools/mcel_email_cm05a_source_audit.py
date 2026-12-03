"""Read-only CM05A audit of the *exact* Gofer base image source revision.

No account operations, image builds, container restarts, or provider requests.
Only the public Git source at the image's pinned revision is exported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid
import zipfile

from main_computer import gofer_service as g

UPSTREAM = 'https://github.com/cristianadrielbraun/gofer.git'
REVISION = re.compile(r'[0-9a-f]{40}\Z')
ROUTES = {
    'edit_form': 'GET /api/accounts/{id}/edit',
    'test_changes': 'POST /api/accounts/{id}/test-changes',
    'update': 'POST /api/accounts/{id}/edit',
    'test_saved': 'POST /api/accounts/{id}/test',
}
SYMBOLS = re.compile(r'\b(?:handleGetEditAccount|handleTestAccountChanges|handleUpdateAccount|handleTestAccount|UpdateAccount|SetPassword|SetSMTPPassword|UpdatePassword|RestartAccount|StopAccount|StartAccount|ReloadAccount|InvalidateAccount|AccountStore|UserAccountStore)\b')


def pinned_revision():
    raw = g.docker('image', 'inspect', g.IMAGE, allow_missing=True)
    if raw is None:
        raise g.GoferError('CM05A_PINNED_BASE_IMAGE_NOT_LOCAL')
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) != 1:
        raise g.GoferError('CM05A_IMAGE_INSPECTION_INVALID')
    labels = rows[0].get('Config', {}).get('Labels') or {}
    revision = labels.get('org.opencontainers.image.revision', '')
    if not isinstance(revision, str) or not REVISION.fullmatch(revision):
        raise g.GoferError('CM05A_PINNED_SOURCE_REVISION_UNAVAILABLE')
    return revision


def git(source, *args, timeout=300):
    # Never echo subprocess output on error; Git configuration may contain URLs.
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    try:
        proc = subprocess.run(['git', *args], cwd=source, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise g.GoferError('CM05A_GIT_UNAVAILABLE') from None
    if proc.returncode:
        raise g.GoferError('CM05A_PINNED_SOURCE_FETCH_OR_EXPORT_FAILED')
    return proc.stdout


def scan(archive):
    routes = {key: [] for key in ROUTES}
    symbols = []
    with zipfile.ZipFile(archive) as z:
        for name in sorted(z.namelist()):
            if not name.endswith('.go') or not name.startswith('internal/'):
                continue
            for line_no, line in enumerate(z.read(name).decode('utf-8').splitlines(), 1):
                for key, route in ROUTES.items():
                    if '"' + route + '"' in line:
                        routes[key].append({'path': name, 'line': line_no})
                hits = sorted(set(SYMBOLS.findall(line)))
                if hits:
                    symbols.append({'path': name, 'line': line_no, 'symbols': hits})
    return {'routes': routes, 'symbol_locations': symbols,
            'native_mutation_certified': False,
            'semantic_review': 'REQUIRED'}


def audit(root):
    report_dir = Path(root).resolve() / 'runtime' / 'reports' / 'mcel_email_cm05a_source_audit' / uuid.uuid4().hex
    report_dir.mkdir(parents=True, exist_ok=False)
    report_path = report_dir / 'report.json'
    report = {'schema': 'mcel.email.cm05a-source-audit.v1', 'status': 'BLOCKED',
              'base_image': g.IMAGE, 'upstream': UPSTREAM,
              'native_mutation_certified': False, 'live_mutations': False}
    try:
        revision = pinned_revision()
        report['revision'] = revision
        with tempfile.TemporaryDirectory(prefix='mc-cm05a-source-') as temp:
            source = Path(temp)
            git(source, 'init', '--quiet')
            git(source, 'fetch', '--depth=1', UPSTREAM, revision, timeout=900)
            actual = git(source, 'rev-parse', 'FETCH_HEAD').decode('ascii').strip()
            if actual != revision:
                raise g.GoferError('CM05A_PINNED_SOURCE_MISMATCH')
            # git archive reads the fetched commit, not a local working tree.
            # No installed credentials, runtime state, .git or Docker data.
            archive = report_dir / ('gofer-pinned-' + revision[:12] + '.zip')
            git(source, 'archive', '--format=zip', '--output=' + str(archive), revision)
        with archive.open('rb') as stream:
            report['source_sha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
        report['source_archive'] = archive.name
        report.update(scan(archive))
        report['status'] = 'SOURCE_EXPORTED_REVIEW_REQUIRED'
        print('CM05A SOURCE', archive, flush=True)
        for key, rows in report['routes'].items():
            print('CM05A ROUTE', key, 'FOUND' if rows else 'NOT_FOUND', flush=True)
    except g.GoferError as exc:
        code = str(exc)
        report['error'] = code if re.fullmatch(r'[A-Z0-9_]{1,120}', code) else 'CM05A_SOURCE_AUDIT_FAILED'
    except (OSError, ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile):
        report['error'] = 'CM05A_SOURCE_AUDIT_FAILED'
    finally:
        report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        print('CM05A', report['status'], flush=True)
        print('REPORT', report_path, flush=True)
    return 0 if report['status'] == 'SOURCE_EXPORTED_REVIEW_REQUIRED' else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    args = parser.parse_args(argv)
    return audit(args.root)


if __name__ == '__main__':
    raise SystemExit(main())
