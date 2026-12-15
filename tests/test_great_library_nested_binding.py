"""Nested GLR checkout retains independent source ownership."""
import os
from pathlib import Path
import subprocess

import pytest
from main_computer.web_studio_glr_binding import _external


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
    return subprocess.run(['git', '-C', str(root), *args], env=env, check=True,
                          capture_output=True).stdout


@pytest.fixture
def nested(tmp_path):
    root = tmp_path.resolve() / 'main'
    checkout = root / 'runtime/websites/great-library'
    package = checkout / 'great-library-runtime'
    package.mkdir(parents=True)
    git(root, 'init', '-q')
    git(checkout, 'init', '-q')
    (root / '.gitignore').write_text('/runtime/websites/great-library/\n')
    return root, checkout, package


def test_independent_nested_package(nested):
    root, _, package = nested
    assert _external(root, str(package)) == package
    sibling = root.parent / 'external-package'
    sibling.mkdir()
    assert _external(root, str(sibling)) == sibling


def test_unignored_nested_package_refused(nested):
    root, _, package = nested
    (root / '.gitignore').write_text('')
    with pytest.raises(ValueError):
        _external(root, str(package))


def test_parent_tracked_nested_package_refused(nested):
    root, _, package = nested
    # A gitlink in the outer index is deliberately not the independent checkout model.
    git(root, 'update-index', '--add', '--cacheinfo',
        '160000,' + '1' * 40 + ',runtime/websites/great-library')
    with pytest.raises(ValueError, match='tracked'):
        _external(root, str(package))


def test_other_in_tree_locations_refused(nested):
    root, checkout, _ = nested
    other = checkout / 'arbitrary-package'
    other.mkdir()
    with pytest.raises(ValueError):
        _external(root, str(other))
    nonrepo = root / 'runtime/websites/native-site/great-library-runtime'
    nonrepo.mkdir(parents=True)
    with pytest.raises(ValueError):
        _external(root, str(nonrepo))
