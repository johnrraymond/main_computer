from pathlib import Path
from main_computer.mcel_web_studio_application import compile_web_studio

ROOT=Path(__file__).resolve().parents[3]

def test_foundation_has_only_project_authority():
    ir=compile_web_studio(ROOT)
    assert ir['application']['appId']=='web-studio'
    assert {c['id'] for c in ir['capabilities']} == {'capability:project-reader','capability:project-writer'}
    assert len(ir['intents']) == 34 and len(ir['effects']) == 33
