from pathlib import Path
import json
from main_computer.mcel_application_authority import audit
ROOT = Path(__file__).resolve().parents[3]
def test_enrolled_without_claiming_full_certification():
    manifest = json.loads((ROOT/'mcel_apps/task-manager/mcel.app.json').read_text())
    assert manifest['conformance']['currentMode'] == 'paired-source-compiled'
    assert manifest['conformance']['missingBridges']
    assert not [x for x in audit(ROOT)['findings'] if x['appId'] == 'task-manager']
