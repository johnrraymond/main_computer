from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application
ROOT = Path(__file__).resolve().parents[1]
def test_canonical_pair_compiles():
    report = compile_dsl_application(ROOT / 'application.js', write_candidate=False)
    assert report.valid and report.app_id == 'file-explorer'
    ir = report.normalized_ir
    assert len(ir['intents']) == 9
    assert any(i['id']=='intent:open-repository' for i in ir['intents'])
    assert {x['id'] for x in ir['capabilities']} == {'capability:filesystem-read', 'capability:application-navigation'}
    assert 'application.html' in {Path(x['path']).name for x in ir['provenance']['frontend']['sourceFiles']}
