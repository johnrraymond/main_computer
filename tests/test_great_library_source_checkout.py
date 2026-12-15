"""GLR10B4: binding is the default; source ownership must be independent."""
import json
import subprocess
from pathlib import Path

import pytest

from main_computer.web_studio_glr_binding import RELATIVE, SCHEMA
from tools.great_library_source import source_checkout
from tools import great_library_site_build as build


def git_init(path):
    subprocess.run(['git', '-C', str(path), 'init', '-q'], check=True)


def checkout(path):
    for name in ('great-library-runtime', 'react-frontend', 'react-dashboard-main'):
        (path / name).mkdir(parents=True)
    git_init(path)
    return path


def bind(main, source):
    path = main / RELATIVE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'schema': SCHEMA, 'path': str(source / 'great-library-runtime')}), encoding='utf-8')


@pytest.fixture
def layout(tmp_path):
    main = tmp_path.resolve() / 'main_computer'
    main.mkdir(); git_init(main)
    (main / '.gitignore').write_text('/runtime/websites/independent/\n', encoding='utf-8')
    nested = checkout(main / 'runtime/websites/independent')
    old = checkout(main.parent / 'Backend-Frontend')
    bind(main, nested)
    return main, nested, old


def test_bound_nested_wins_over_sibling(layout):
    main, nested, _ = layout
    assert source_checkout(main) == (nested, nested / 'great-library-runtime')


def test_external_bound_checkout_still_works(layout):
    main, _, old = layout
    bind(main, old)
    assert source_checkout(main) == (old, old / 'great-library-runtime')


def test_missing_binding_never_falls_back_to_existing_sibling(layout):
    main, _, old = layout
    (main / RELATIVE).unlink()
    with pytest.raises(ValueError, match='not registered'):
        source_checkout(main)
    # An explicit build source remains supported, subject to ownership checks.
    assert source_checkout(main, source_root=old)[0] == old


def test_child_repository_refused(layout):
    main, nested, _ = layout
    git_init(nested / 'react-frontend')
    with pytest.raises(ValueError, match='share one supported repository'):
        source_checkout(main)


def test_unsupported_repository_refused(layout):
    main, _, old = layout
    bind(main, old)
    (old / '.git/objects/info/alternates').write_text('untrusted\n', encoding='utf-8')
    with pytest.raises(ValueError, match='share one supported repository'):
        source_checkout(main)


def test_package_only_binding_refused_for_frontends(layout):
    main, nested, _ = layout
    (nested / 'react-dashboard-main').rmdir()
    with pytest.raises(ValueError, match='direct local source directory'):
        source_checkout(main)


def test_build_cli_uses_registered_source(monkeypatch, layout):
    main, nested, _ = layout
    monkeypatch.setattr(build, '__file__', str(main / 'tools/great_library_site_build.py'))
    monkeypatch.setattr('sys.argv', ['build', '--deployment', '10000000-0000-4000-8000-000000000001'])
    calls = []
    monkeypatch.setattr(build, 'build', lambda root, deployment: calls.append((root, deployment)))
    build.main()
    assert calls == [(nested, '10000000-0000-4000-8000-000000000001')]


@pytest.mark.parametrize('tool_name', ['great_library_public_frontend', 'great_library_author_frontend'])
def test_frontend_entrypoints_use_bound_checkout_before_startup(monkeypatch, layout, tool_name):
    import importlib
    from main_computer import container_runtime
    main, nested, old = layout
    tool = importlib.import_module('tools.' + tool_name)
    monkeypatch.setattr(tool, 'REPO', main)
    # Only the obsolete sibling has dependencies. Correct routing must refuse
    # startup rather than touch it or launch a container.
    for site in ('react-frontend', 'react-dashboard-main'):
        start = old / site / 'node_modules/react-scripts/scripts/start.js'
        start.parent.mkdir(parents=True)
        start.touch()
    def unexpected(*args, **kwargs):
        pytest.fail('container startup must not be attempted')
    monkeypatch.setattr(container_runtime, 'resolve_container_runtime', unexpected)
    assert tool.main(['--check-only']) == 1
    report_path, = (main / 'runtime/reports/great_library_runtime').glob('*/report.json')
    report = json.loads(report_path.read_text(encoding='utf-8'))
    assert report['source_checkout'] == str(nested)
    assert report['checks']['source-checkout']['status'] == 'PASS'
    assert 'Install' in report['reason']
