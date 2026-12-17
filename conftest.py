from __future__ import annotations

from pathlib import Path
from typing import Any


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _is_live_game_test_path(path: Path, root: Path) -> bool:
    """Return True only for game_projects/<project>/tests/** paths."""

    game_projects = root / "game_projects"
    if not _is_relative_to(path, game_projects):
        return False

    relative = path.relative_to(game_projects)
    parts = relative.parts
    return len(parts) >= 2 and parts[1] == "tests"


def pytest_ignore_collect(collection_path: Any, config: Any) -> bool:
    """Only collect live platform and game-project test suites.

    The repository can contain historical snapshots, patch bundles, undo bundles,
    executor workspaces, and other generated artifacts with files named test_*.py.
    Those files are not active tests.  Live tests are limited to the top-level
    tests/ tree and game_projects/<project>/tests/ trees.
    """

    root = Path(str(config.rootpath)).resolve()
    path = Path(str(collection_path)).resolve()
    live_tests = root / "tests"

    if path == live_tests or _is_relative_to(path, live_tests):
        return False

    if _is_live_game_test_path(path, root):
        return False

    # Permit pytest to reach game_projects/<project>/tests during root collection.
    game_projects = root / "game_projects"
    if path.is_dir() and _is_relative_to(path, game_projects):
        if len(path.relative_to(game_projects).parts) <= 1:
            return False

    # Keep this root conftest importable, but do not let pytest collect any other
    # top-level or generated test-looking files outside the live test roots.
    if path == root / "conftest.py":
        return False

    return True


def pytest_sessionstart(session: Any) -> None:
    """Materialize ignored MCEL browser build artifacts for active tests."""

    if not (Path(__file__).resolve().parent / "main_computer").is_dir():
        return

    from main_computer.mcel_application_build import ensure_mcel_browser_build

    ensure_mcel_browser_build(Path(__file__).resolve().parent)
