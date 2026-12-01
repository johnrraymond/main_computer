from pathlib import Path
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from tools.mcel_code_editor_functional_parity_frob import run

REPO = Path(__file__).resolve().parents[3]

def test_canonical_browser_source_is_not_legacy_spa():
    page = render_semantic_page("code-editor", REPO, promoted=True)
    assert 'id="mcel-workbench-ir"' in page
    assert 'McelSemanticOperationalRuntime.mount' in page
    assert 'McelTerminalPort' in page
    assert '<meta name="color-scheme" content="dark">' in page
    assert 'installMainComputerCodeEditorRuntime' not in page
    assert 'Semantic application ready' in page

def test_canonical_browser_functional_oracle():
    result = run(REPO)
    assert result["status"] == "PASS_ISOLATED", result["browser"].get("error")
    assert result["summary"]["browserCases"] >= 70
    assert result["summary"]["browserMismatches"] == 0
    assert not result["missingMandatoryScenarios"]
    assert not result["intentCoverage"]["sourceOnly"]
