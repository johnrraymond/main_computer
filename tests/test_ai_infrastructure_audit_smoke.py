import ast
import json
from pathlib import Path
from tools.ai_infrastructure_audit_smoke import audit, import_edges, main, markdown


def write(root, rel, text=''):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf-8')


def fixture(root):
    write(root, 'main_computer/viewport_server.py', 'from main_computer.rag_assisted_thinking_v4 import run\n')
    write(root, 'main_computer/providers/base.py', 'class LLMProvider: pass\n')
    write(root, 'main_computer/rag_assisted_thinking_v4.py', 'from . import rag_assisted_thinking_v3\ndef run(): pass\n')
    write(root, 'main_computer/rag_assisted_thinking_v3.py', 'from .rag_assisted_thinking_v2 import seam\n')
    write(root, 'main_computer/rag_assisted_thinking_v2.py', 'def seam(): pass\n')
    write(root, 'main_computer/rag_assisted_thinking.py', 'raise RuntimeError("never execute")\n')
    write(root, 'tests/test_rag_assisted_thinking_v4.py', 'from main_computer.rag_assisted_thinking_v4 import run\n')
    write(root, 'tools/mcp_smoke.py', 'import mcp\n')
    write(root, 'runtime/ignored.py', 'not valid python!')


def test_reachable_older_versions_and_test_evidence(tmp_path):
    fixture(tmp_path)
    r = audit(tmp_path)
    assert r['status'] == 'PASS_AUDIT_REVIEW_REQUIRED'
    rows = {x['path']: x for x in r['inventory']}
    old = rows['main_computer/rag_assisted_thinking_v2.py']
    assert old['classification'] == 'REACHABLE_DEPENDENCY'
    assert old['entrypoint_import_chain'][-1] == old['path']
    assert len(old['entrypoint_import_chain']) == 4
    orphan = rows['main_computer/rag_assisted_thinking.py']
    assert orphan['classification'] == 'NO_STATIC_CALLERS_FOUND'
    assert 'before retirement' in orphan['action']
    assert rows['main_computer/rag_assisted_thinking_v4.py']['direct_test_imports'] == ['tests/test_rag_assisted_thinking_v4.py']
    assert r['version_families'][0]['internal_dependencies']
    assert r['checks']['functional_acceptance'] == 'NOT_RUN'
    assert 'runtime/ignored.py' not in rows


def test_mcp_smoke_not_production_authority(tmp_path):
    fixture(tmp_path)
    r = audit(tmp_path)
    mcp = next(c for c in r['capabilities'] if c['id'] == 'external_tools')
    assert mcp['authority_candidates'] == []
    assert 'tools/mcp_smoke.py' in mcp['additional_probe_candidates']
    assert r['external_package_imports']['mcp'] == ['tools/mcp_smoke.py']
    assert 'MCP adapter' in markdown(r)


def test_reports_and_incomplete_parse(tmp_path):
    fixture(tmp_path)
    assert main(['--root', str(tmp_path)]) == 0
    report, = (tmp_path / 'runtime/reports/ai_infrastructure_audit_smoke').glob('*/report.json')
    assert json.loads(report.read_text(encoding='utf-8'))['schema'] == 'mc.ai-infrastructure-audit.v1'
    assert report.with_name('summary.md').exists()
    write(tmp_path, 'main_computer/broken.py', 'def invalid(:')
    r = audit(tmp_path)
    assert r['status'] == 'INCOMPLETE'
    assert r['parse_errors'][0]['path'] == 'main_computer/broken.py'


def test_literal_dynamic_and_relative_imports():
    modules = {'main_computer.a': 'a.py', 'main_computer.b': 'b.py', 'main_computer.c': 'c.py'}
    tree = ast.parse('from . import b\nimportlib.import_module("main_computer.c")\n')
    assert import_edges(tree, 'main_computer.a', 'main_computer', modules) == {'b.py': [1], 'c.py': [2]}


def historical_copies(root):
    for suffix in ('bundle/files', 'extracted/main_computer_test', 'undo_bundle/files', 'undo_files'):
        write(root, f'tools/patching/reports/new_patch_runs/old/{suffix}/main_computer/rag_fake.py', 'def broken(:')
    write(root, 'backup/main_computer/rag_fake.py', 'def broken(:')
    write(root, 'main_computer/reports/archive/rag_fake.py', 'def broken(:')


def test_archive_scope_excludes_historical_copies(tmp_path):
    fixture(tmp_path)
    before = audit(tmp_path)
    historical_copies(tmp_path)
    after = audit(tmp_path)
    assert after['scope'] == before['scope']
    assert after['inventory'] == before['inventory']
    assert after['parse_errors'] == []
    assert after['scope']['source_selection'] == 'source_archive_allowlist'


def test_git_scope_excludes_tracked_history_and_ignored_source(tmp_path):
    import shutil
    import subprocess
    import pytest
    if not shutil.which('git'):
        pytest.skip('Git unavailable')
    fixture(tmp_path)
    historical_copies(tmp_path)
    write(tmp_path, '.gitignore', 'main_computer/rag_ignored.py\n')
    write(tmp_path, 'main_computer/rag_ignored.py', 'def broken(:')
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    subprocess.run(['git', '-C', str(tmp_path), 'add', '-A'], check=True)
    write(tmp_path, 'main_computer/rag_new_patch.py', 'def run(): pass\n')
    r = audit(tmp_path)
    assert r['scope']['source_selection'] == 'git_index_and_nonignored_worktree'
    assert r['parse_errors'] == []
    assert r['status'] == 'PASS_AUDIT_REVIEW_REQUIRED'
    rows = {x['path'] for x in r['inventory']}
    assert 'main_computer/rag_new_patch.py' in rows
    assert 'main_computer/rag_ignored.py' not in rows
    assert not any('rag_fake.py' in p for p in rows)


def test_active_source_warnings_recorded_not_printed(tmp_path, capsys):
    fixture(tmp_path)
    write(tmp_path, 'main_computer/rag_warning.py', 'path = "\\q"\n')
    r = audit(tmp_path)
    assert r['status'] == 'PASS_AUDIT_REVIEW_REQUIRED'
    assert any(w['path'] == 'main_computer/rag_warning.py' for w in r['parse_warnings'])
    assert capsys.readouterr().err == ''
