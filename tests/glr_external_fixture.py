"""Package-dependent acceptance uses an explicit installation registration."""
from pathlib import Path
from main_computer.web_studio_glr_binding import package_root, register

ROOT = Path(__file__).resolve().parents[1]


def bind_test_package(root):
    source = package_root(ROOT)
    if Path(root).resolve() != ROOT:
        register(root, str(source), write=True)
    return source
