"""Same migration smoke scenarios under pytest; no separate implementation."""
from pathlib import Path
import pytest
from tools.install_migration_smoke import scenarios


@pytest.mark.parametrize('name', tuple(scenarios(Path('.'))))
def test_migration_contract(tmp_path, name):
    scenarios(tmp_path)[name]()
