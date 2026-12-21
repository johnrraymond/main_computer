from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application

def test_paired_source():
    result = compile_dsl_application(Path(__file__).resolve().parents[1] / 'application.js')
    assert result.valid, result.diagnostics
    assert result.normalized_ir['application']['appId'] == 'byzantine-scheduler'
    assert not result.normalized_ir['layouts']
