"""WS09A: acceptance evidence, not permission to retire the incumbent."""
from pathlib import Path
import hashlib
import json
import re
import shutil
from tempfile import TemporaryDirectory

import pytest

from main_computer.website_project_manifest import read_website_project_files
from main_computer.web_studio_preview import capture
from tools import mcel_application_conformity as conformity, mcel_mount_inventory

ROOT = Path(__file__).resolve().parents[1]


def inventory_bytes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file() and not p.is_symlink()}


@pytest.mark.parametrize('site', ['hub-site', 'johnrraymond'])
def test_existing_site_observation_and_snapshot_preserve_artifacts(tmp_path, site):
    # Never execute, edit, deploy or even open a write path on the real projects.
    source = ROOT / 'runtime/websites' / site
    assert source.is_dir(), f'Missing compatibility witness: {site}'
    # Remove copied website data when the test finishes, even on failure.
    with TemporaryDirectory(dir=tmp_path) as folder:
        disposable = Path(folder)
        copy = disposable / 'runtime/websites' / site
        shutil.copytree(source, copy, symlinks=True)
        before = inventory_bytes(copy)
        observation = read_website_project_files(disposable, site)
        assert observation['site']['id'] == site
        assert re.fullmatch(r'[a-f0-9]{64}', observation['revision'])
        for name, field in [('index.html','html'), ('style.css','css'), ('script.js','js'), ('builder.json','builder'), ('runtime.js','runtime_js')]:
            assert name in before and observation[field] == (copy/name).read_text(encoding='utf-8')
        files, digest = capture(disposable, site, observation['revision'], {}, 'saved')
        assert re.fullmatch(r'[a-f0-9]{64}', digest)
        for name in ('index.html','style.css','script.js','runtime.js'):
            assert files[name] == (copy/name).read_bytes()
        assert 'site.json' not in files and 'builder.json' not in files
        assert all(not n.startswith('.main-computer/') for n in files)
        assert inventory_bytes(copy) == before


@pytest.mark.parametrize('app', ['web-studio', 'revision-control'])
def test_existing_conformity_probe_mount_and_exit(app):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    inventory = mcel_mount_inventory.inventory(ROOT)
    assert not inventory['errors']
    assert not conformity.adapter_problems(inventory)
    row = next(r for r in inventory['applications'] if r['appId'] == app)
    assert row['classification'] == 'semantic'
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            result = conformity.probe(browser, row, ROOT)
        finally:
            browser.close()
    assert not result['deviations'], result
    for key in ('directExit', 'persistedThenExit'):
        assert not result[key]['pageErrors'], result[key]


def test_ws09_gate_ledger_preserves_all_requirements():
    doc = ROOT / 'pretty_docs/web-studio/ws09-operational-convergence.md'
    gates = re.findall(r'^\| ((?:WB|WS)-A\d+) \|', doc.read_text(encoding='utf-8'), re.M)
    assert gates == [f'WB-A{i:02}' for i in range(1,36)] + [f'WS-A{i}' for i in range(36,41)]
    index = json.loads((ROOT/'pretty_docs/index.json').read_text(encoding='utf-8'))
    assert (ROOT/'pretty_docs/web-studio/README.md').read_text(encoding='utf-8').count('ws09-operational-convergence.md') == 1
    assert sum(1 for entry in index['documents'] if entry['path']=='web-studio/ws09-operational-convergence.md') == 1
