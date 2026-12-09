from pathlib import Path
from main_computer.mcel_application_packages import build_application_package_catalog
ROOT = Path(__file__).resolve().parents[3]
def test_chat_console_package():
    catalog = build_application_package_catalog(ROOT)
    assert catalog.ok, [p.errors for p in catalog.packages if not p.valid]
    assert 'chat-console' in {p.directory_name for p in catalog.packages}
