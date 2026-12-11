from types import SimpleNamespace
import pytest
from tools import nanojev_space_captain as launch


@pytest.fixture
def calls(monkeypatch):
    seen = []
    def load(name):
        def main(args):
            seen.append((name, args))
            return 17
        return SimpleNamespace(main=main)
    monkeypatch.setattr(launch, 'import_module', load)
    return seen


def test_atomic_math_default(calls):
    assert launch.main(['--root', 'r']) == 17
    assert calls == [('tools.nanojev_space_captain_planner', ['--root', 'r', '--seed', '62027018', '--turns', '12', '--width', '4', '--neural-influence', '0.0'])]


@pytest.mark.parametrize('extra,module,suffix', [
    (['--bundles'], 'nanojev_sc15h_acceptance', ['--bundles', 'on']),
    (['--bundles', '--adaptive-horizon'], 'nanojev_sc15k_hybrid', []),
    ([], 'nanojev_sc14b_experiment', []),
])
def test_delegates_original_authority(calls, extra, module, suffix):
    args = ['--root', 'r', '--base', 'b', '--seed', '7', '--turns', '2', '--width', '3', '--neural-influence', '5', '--verify']
    assert launch.main(args + extra) == 17
    assert calls == [('tools.' + module, ['--root', 'r', '--seed', '7', '--turns', '2', '--width', '3', '--neural-influence', '5.0', '--base', 'b', '--verify'] + suffix)]


@pytest.mark.parametrize('extra', [
    ['--adaptive-horizon'], ['--dependency-slots'], ['--shadow-intention'],
    ['--neural-influence', '10'], ['--width', '1'], ['--turns', '31'], ['--seed', str(2**31)],
])
def test_refuses_unqualified_or_invalid_modes_before_import(calls, extra):
    with pytest.raises(SystemExit) as exc:
        launch.main(['--root', 'r'] + extra)
    assert exc.value.code == 2
    assert calls == []
