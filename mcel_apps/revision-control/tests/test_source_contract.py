from pathlib import Path
from main_computer.mcel_revision_control_application import compile_revision_control


def test_paired_revision_control_contract():
    ir=compile_revision_control(Path(__file__).resolve().parents[3])
    assert ir['application']['appId']=='revision-control'
    assert not ir['layouts']
    assert len(ir['effects'])==112
