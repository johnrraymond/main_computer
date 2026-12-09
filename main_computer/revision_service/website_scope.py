"""Website-scoped Revision Control context; no repository enrollment or Git writes.

A scope is a functional selection, not an additional permission grant. All
execution remains subject to the existing Revision Service admission laws.
"""
import os
import re
from .service import fail
from main_computer.website_mutation_authority import authority
from .history import historical_path
from main_computer.website_project_manifest import (
    WebsiteProjectError, load_website_project, _website_revision,
)

SITE = re.compile(r'[a-z0-9][a-z0-9-]{1,62}[a-z0-9]\Z')


def resolve(service, site, project_id=None, revision=None):
    if not isinstance(site, str) or not SITE.fullmatch(site) or service.main_root is None:
        fail('INVALID_WEBSITE_SCOPE', 'An exact website identity is required.')
    root = service.main_root
    expected = root / 'runtime' / 'websites' / site
    try:
        with authority(root):
            project = load_website_project(root, site)
            for path in (expected, expected.parent, expected.parent.parent):
                if path.is_symlink() or getattr(path.lstat(), 'st_file_attributes', 0) & 0x400:
                    fail('WEBSITE_SCOPE_INDIRECT', 'Indirect website paths are not admitted.', 403)
            if project.path != expected or expected.resolve() != expected:
                fail('WEBSITE_SCOPE_INDIRECT', 'Website path does not match its canonical identity.', 403)
            observed = _website_revision(project)
    except (WebsiteProjectError, OSError, ValueError) as exc:
        fail('WEBSITE_SCOPE_UNAVAILABLE', str(exc), 404)
    if revision is not None and revision != observed:
        fail('STALE_WEBSITE_REVISION', 'Saved website changed; reload Web Studio before handoff.', 412)
    # Find the nearest actual repository boundary, never an unrelated checkout.
    repo = next((p for p in (expected, *expected.parents)
                 if (p / '.git').exists() or (p / '.git').is_symlink()), None)
    if repo is None:
        fail('WEBSITE_REPOSITORY_MISSING', 'The actual website files are not in a Git repository.', 404)
    repo = service.boundary(str(repo))
    service.git.require(repo)
    with service.db() as db:
        row = db.execute('SELECT * FROM projects WHERE path_key=?', (os.path.normcase(str(repo)),)).fetchone()
        if row is None:
            fail('WEBSITE_REPOSITORY_UNREGISTERED', 'Register the actual containing repository in Revision Control first.', 404)
        row, actual = service.record(db, row['id'])
        if actual != repo or (project_id is not None and project_id != row['id']):
            fail('WEBSITE_REPOSITORY_MISMATCH', 'Website does not belong to the addressed repository.', 403)
        registered = service.public(row)
    prefix = '' if repo == expected else expected.relative_to(repo).as_posix()
    # Do not offer an empty, ignored website as if it had revision coverage.
    args = ['--literal-pathspecs', 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--']
    if prefix:
        args.append(prefix)
    _, admitted = service.git.run(repo, *args)
    if not admitted:
        fail('WEBSITE_NOT_VERSIONED', 'No tracked or non-ignored website files; review repository exclusions explicitly.', 409)
    return {'site_id': site, 'project_id': registered['id'], 'project': registered,
            'path_prefix': prefix, 'revision': observed}


def contains(scope, path, *, directory=False):
    path = historical_path(path)
    prefix = scope['path_prefix']
    return not prefix or path.startswith(prefix + '/') or (directory and path == prefix)


def require_path(scope, path, *, directory=False):
    if not contains(scope, path, directory=directory):
        fail('WEBSITE_PATH_OUTSIDE_SCOPE', 'Path is outside the selected website.', 403)
    return path


def admitted_change(scope, row):
    # Never offer a rename that would mutate an unrelated path.
    other = row.get('original_path') or row.get('old_path')
    prefix=scope['path_prefix']
    if prefix and (not row['path'].startswith(prefix + '/') or other and not other.startswith(prefix + '/')):
        return False
    return contains(scope, row['path']) and (not other or contains(scope, other))


def admit_intent(scope, value):
    kind = value.get('kind')
    if kind in ('preserve_selected_work', 'reverse_revision'):
        paths = value.get('paths')
        if paths is None and 'digest' in value:
            paths = [row['path'] for row in value.get('evidence', {}).get('selected', [])]
        if not isinstance(paths, list) or not paths:
            fail('INVALID_WEBSITE_SCOPE', 'Exact selected paths required.')
        for path in paths:
            require_path(scope, path)
    elif kind in ('preserve_precise_work', 'restore_historical_file'):
        require_path(scope, value.get('path'))
        if value.get('historical_path') is not None:
            require_path(scope, value['historical_path'])
    else:
        fail('WEBSITE_SCOPE_OPERATION_REFUSED', 'Open the full repository explicitly for repository-wide operations.', 403)
