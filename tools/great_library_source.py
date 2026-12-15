"""Resolve legacy frontend tools through the registered GLR runtime and Git authority.

The runtime binding identifies the package, not necessarily a complete source
checkout. Frontend tools require that package and both React applications to
belong to one independent, supported repository. No sibling-name fallback.
"""
from pathlib import Path

from main_computer.revision_service.service import Git, RevisionError
from main_computer.website_mutation_authority import linked


def _direct_directory(path):
    if (not path.is_absolute() or str(path).startswith(('//', '\\'))
            or path.resolve() != path or any(linked(p) for p in (path, *path.parents))
            or not path.is_dir()):
        raise ValueError(f'Expected direct local source directory: {path}')
    return path


def source_checkout(main_root, *, source_root=None):
    """Return (checkout, runtime). An explicit build path overrides the default.

    A package-only registration is valid for Web Studio but not for these
    full-source tools. Never fall back to the installation or an old sibling.
    """
    main_root = Path(main_root).resolve()
    if source_root is None:
        from main_computer.web_studio_glr_binding import package_root
        runtime = package_root(main_root)
        if runtime.name != 'great-library-runtime':
            raise ValueError('Registered runtime is not in the full Great Library source layout')
        checkout = runtime.parent
    else:
        checkout = Path(source_root).absolute()
        runtime = checkout / 'great-library-runtime'
    _direct_directory(checkout)
    if checkout == main_root or checkout in main_root.parents:
        raise ValueError('Great Library source must have independent repository ownership')
    git = Git()
    for path in (runtime, checkout / 'react-frontend', checkout / 'react-dashboard-main'):
        _direct_directory(path)
        try:
            owner = git.discover_owner(path, ceiling=checkout)
        except RevisionError as exc:
            raise ValueError(f'Great Library source ownership unavailable: {exc}') from exc
        if owner.repository != checkout:
            raise ValueError(f'Great Library source must share one supported repository: {path}')
    return checkout, runtime
