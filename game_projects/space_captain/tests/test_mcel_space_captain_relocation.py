"""GCR01B2: game Python source ownership and compatibility with the platform."""
from pathlib import Path
import importlib
import pytest

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / 'game_projects/space_captain'

@pytest.mark.parametrize('name', ['host', 'play', 'holodeck', 'preparation', 'origins_replay', 'standings'])
def test_canonical_game_module(name):
    stem = 'mcel_space_captain_' + name
    module = importlib.import_module('game_projects.space_captain.' + stem)
    assert Path(module.__file__).resolve() == PACKAGE / (stem + '.py')
    assert not (ROOT / 'main_computer' / (stem + '.py')).exists()


def test_game_asset_and_native_paths():
    from game_projects.space_captain import mcel_space_captain_host as host
    from game_projects.space_captain import mcel_space_captain_play as play
    assert host.ROOT == ROOT
    assert host.GAME_ROOT == ROOT / 'game_projects/webgl-demo'
    assert (ROOT / host.VIS).is_file()
    assert play.PLAY_JS.is_file()
    assert play.NATIVE_AUTHORITY.is_file()
    assert play.CAPTAIN_SURFACE.is_file()
    assert play.ADVISER_ROOT == ROOT / 'nanojev'


@pytest.mark.parametrize("stem", ['mcel_space_captain_action_audit', 'mcel_space_captain_adviser_probe', 'mcel_space_captain_calibrate', 'mcel_space_captain_closed_loop', 'mcel_space_captain_game_surface', 'mcel_space_captain_inference_selftest', 'mcel_space_captain_origins_intelligence', 'mcel_space_captain_origins_math', 'mcel_space_captain_origins_replay', 'mcel_space_captain_origins_smoke', 'mcel_space_captain_perf', 'mcel_space_captain_play_test', 'mcel_space_captain_preparation_smoke', 'mcel_space_captain_question_calibrate', 'mcel_space_captain_semantic_mine', 'mcel_space_captain_shuttle_smoke', 'mcel_space_captain_smoke'])
def test_game_runner_canonical_location(stem):
    module = importlib.import_module("game_projects.space_captain.tools." + stem)
    assert Path(module.__file__).resolve() == PACKAGE / "tools" / (stem + ".py")
    assert not (ROOT / "tools" / (stem + ".py")).exists()


def test_game_fixture_location():
    assert (PACKAGE / "tests/fixtures/space_captain_live_votes_v1.json").is_file()
    assert not (ROOT / "tests/fixtures/space_captain_live_votes_v1.json").exists()
