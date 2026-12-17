"""Host owns interruption; errors retain their original phase and traceback."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from game_projects.space_captain import mcel_space_captain_play as play
from game_projects.space_captain.tools import mcel_space_captain_game_surface as game


@pytest.mark.parametrize('platform', ['win32', 'linux'])
def test_native_isolated_from_console(monkeypatch, platform):
    proc = Mock()
    proc.stdout = iter([])
    popen = Mock(return_value=proc)
    monkeypatch.setattr(play.sys, 'platform', platform)
    monkeypatch.setattr(play.subprocess, 'CREATE_NEW_PROCESS_GROUP', 512, raising=False)
    monkeypatch.setattr(play.subprocess, 'Popen', popen)
    play.Native()
    kwargs = popen.call_args.kwargs
    if platform == 'win32':
        assert kwargs['creationflags'] == 512 and 'start_new_session' not in kwargs
    else:
        assert kwargs['start_new_session'] is True and 'creationflags' not in kwargs


@pytest.mark.parametrize('error,cleanup,expected', [
    (KeyboardInterrupt(), False, 'NATIVE_PLAY_REPLAY_VERIFIED'),
    (OSError(22, 'Invalid argument'), False, 'BLOCKED'),
    (OSError(22, 'Invalid argument'), True, 'BLOCKED'),
])
def test_main_preserves_shutdown_and_failure_evidence(tmp_path, monkeypatch, error, cleanup, expected):
    native = Mock(); native.proc.poll.return_value = None
    if cleanup: native.close.side_effect = OSError(5, 'cleanup failure')
    session = Mock(); session.failed = False; session.verify.return_value = 0
    server = Mock(); server.serve_forever.side_effect = error
    host = SimpleNamespace(server=server, url='http://127.0.0.1:12345/')
    monkeypatch.setattr(game, 'ROOT', tmp_path)
    monkeypatch.setattr(play, 'Native', lambda: native)
    monkeypatch.setattr(play, 'load_surface', lambda: SimpleNamespace(project=None, changed=None))
    monkeypatch.setattr(game, 'Session', lambda *args, **kwargs: session)
    monkeypatch.setattr(game, 'Host', lambda *args, **kwargs: host)
    monkeypatch.setattr(game, 'measured_audit', lambda _: {})
    rc = game.main([])
    report = json.loads(next(tmp_path.rglob('report.json')).read_text())
    assert report['status'] == expected
    assert rc == (expected == 'BLOCKED')
    server.server_close.assert_called_once()
    native.close.assert_called_once()
    if isinstance(error, KeyboardInterrupt):
        session.verify.assert_called_once()
        assert report['stopReason'] == 'keyboard-interrupt' and report['failure'] is None
    else:
        session.verify.assert_not_called()
        assert report['failure']['phase'] == 'http.serve'
        assert report['failure']['errno'] == 22
        assert 'Traceback' in report['failure']['traceback']
        assert report['error'] == 'OSError: [Errno 22] Invalid argument'
    assert len(report['cleanupErrors']) == int(cleanup)
    if cleanup: assert report['cleanupErrors'][0]['phase'] == 'shutdown.native'
