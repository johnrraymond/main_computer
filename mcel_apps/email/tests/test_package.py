from pathlib import Path
from main_computer.mcel_scaffolding.package_validator import validate_package_path


def test_email_package_structure():
    result = validate_package_path(Path(__file__).resolve().parents[1], expected_app_id="email")
    assert result.ok, result.errors
