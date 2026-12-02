"""MCA14C: detach only the retired, read-only desktop shadow."""
from pathlib import Path
import hashlib
import shutil

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'main_computer/web'
SHELL = WEB / 'applications.html'
SCRIPTS = WEB / 'applications/scripts'
SHADOW = 'mcel-task-manager-semantic-shadow.js'
RETAIN = ('mcel-reactivity-shadow-plugin.js', 'mcel-task-manager-notebook-candidate-ir.js')


def test_only_semantic_shadow_is_detached_and_source_preserved():
    text = SHELL.read_text(encoding='utf-8')
    assert f'@include applications/scripts/{SHADOW}' not in text
    for name in RETAIN:
        assert text.count(f'@include applications/scripts/{name} -->') == 1
        assert (SCRIPTS / name).is_file()
    assert not (SCRIPTS / SHADOW).exists()
    assert hashlib.sha256((ROOT / 'tools/fixtures/mcel_task_manager_retired_shadow/mcel-task-manager-semantic-shadow.js').read_text(encoding='utf-8').encode()).hexdigest() == '1a32be87cec69f759f63e45dde8cd9442b9684b359665198fcd573c2c5a67d44'


def test_expanded_desktop_does_not_publish_retired_shadow():
    from main_computer.viewport_pages import APPLICATIONS_INDEX_HTML
    assert 'global.McelTaskManagerSemanticShadow=Object.freeze' not in APPLICATIONS_INDEX_HTML
    assert 'window.McelTaskManagerNotebookCandidate = Object.freeze' in APPLICATIONS_INDEX_HTML
    assert 'MCELReactivityShadowOracle' in APPLICATIONS_INDEX_HTML


def test_historical_shadow_still_runs_in_explicit_offline_fixture():
    from tools.mcel_patch13_live_adoption_frob import offline_browser
    result = offline_browser(shutil.which('chromium'))
    assert result['status'] == 'PASS', result
