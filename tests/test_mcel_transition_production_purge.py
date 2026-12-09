"""MCA14E: retired production paths are not an application fallback."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]


def test_relocated_sources_are_not_production_assets():
    ledger = json.loads((ROOT / 'tools/mcel_application_retirement_ledger.json').read_text(encoding='utf-8'))
    relocated = [r for r in ledger['retired'] if r.get('relocatedTo')]
    assert len(relocated) == 3
    for row in relocated:
        assert not (ROOT / row['path']).exists()
        assert (ROOT / row['relocatedTo']).is_file()
    shell = (ROOT / 'main_computer/web/applications.html').read_text(encoding='utf-8')
    assert 'mcel-task-manager-semantic-shadow.js' not in shell
    for name in ('mcel-reactivity-shadow-plugin.js', 'mcel-task-manager-notebook-candidate-ir.js'):
        assert shell.count('@include applications/scripts/' + name + ' -->') == 1


def test_historical_auditors_are_tools_not_application_dependencies():
    from tools import historical_mcel_code_editor_reconciliation as audit
    from tools import historical_mcel_source_authority as shadow
    from tools import mcel_code_editor_reconciliation_audit as audit_cli
    from tools import mcel_source_authority_shadow as shadow_cli
    assert audit.ROOT == shadow.ROOT == ROOT
    assert audit_cli.evaluate_reconciliation is audit.evaluate_reconciliation
    assert shadow_cli.evaluate_source_authority is shadow.evaluate_source_authority
    assert audit.evaluate_source_authority is shadow.evaluate_source_authority


def test_hosted_shadow_retired_without_network():
    from tools import mcel_patch13_live_adoption_frob as adoption
    from tools import mcel_patch13_continuity_frob as continuity
    assert adoption.hosted('not-a-url')['status'] == 'RETIRED'
    assert continuity.hosted('not-a-url')['status'] == 'RETIRED'
