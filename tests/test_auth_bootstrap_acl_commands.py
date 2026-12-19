"""Bounded ACL commands and native private-file repair; no real user state."""
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from main_computer import auth_bootstrap as auth
from main_computer import auth_windows_acl as acl

OWNER = 'S-1-5-21-1-2-3-1001'


def test_acl_command_captures_complete_output_and_nonzero_exit():
    result = auth._command([sys.executable, '-I', '-S', '-c',
        'import sys; print("first"); print("second"); print("error", file=sys.stderr); sys.exit(7)'])
    assert result.returncode == 7
    assert result.stdout.splitlines() == ['first', 'second']
    assert result.stderr.splitlines() == ['error']


def test_acl_command_retains_deadline_and_noninteractive_input():
    result = auth._command([sys.executable, '-I', '-S', '-c',
        'import sys; print(repr(sys.stdin.read()))'])
    assert result.returncode == 0 and result.stdout.strip() == "''"
    with pytest.raises(subprocess.TimeoutExpired):
        auth._command([sys.executable, '-I', '-S', '-c', 'import time; time.sleep(10)'], timeout=0.2)


def test_private_file_repair_uses_native_verification_and_fails_closed(tmp_path, monkeypatch):
    file = tmp_path / 'key'
    file.write_bytes(b'disposable')
    monkeypatch.setattr(auth, 'os', SimpleNamespace(name='nt', environ=os.environ))
    monkeypatch.setattr(auth, '_sid', lambda: OWNER)
    monkeypatch.setattr(acl, 'already_private', lambda *a, **kw: False)
    repair = Mock()
    monkeypatch.setattr(acl, 'protect_private_file', repair)
    monkeypatch.setattr(auth, '_command', Mock(side_effect=AssertionError('unexpected ACL subprocess')))
    auth._protect(file, directory=False)
    repair.assert_called_once_with(file, OWNER)
    repair.side_effect = PermissionError('native verification failed')
    with pytest.raises(PermissionError, match='native verification failed'):
        auth._protect(file, directory=False)
    auth._command.assert_not_called()


def test_directory_legacy_repair_requires_final_acl_verification(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, 'os', SimpleNamespace(name='nt', environ=os.environ))
    monkeypatch.setattr(auth, '_sid', lambda: OWNER)
    monkeypatch.setattr(acl, 'already_private', lambda *a, **kw: False)
    allowed = '\n'.join([OWNER, 'S-1-5-18', 'S-1-5-32-544']) + '\n'
    command = Mock(side_effect=[SimpleNamespace(returncode=0, stdout=allowed),
        SimpleNamespace(returncode=0), SimpleNamespace(returncode=0, stdout=allowed+'S-1-1-0\n')])
    monkeypatch.setattr(auth, '_command', command)
    with pytest.raises(PermissionError, match='AUTH_BOOTSTRAP_ACL_NOT_PRIVATE'):
        auth._protect(tmp_path, directory=True)
    assert command.call_count == 3
    assert command.call_args_list[0].kwargs['env']['MC_BOOTSTRAP_ACL_TARGET'] == str(tmp_path)
    assert command.call_args_list[2].kwargs['env']['MC_BOOTSTRAP_ACL_TARGET'] == str(tmp_path)


@pytest.mark.skipif(os.name != 'nt', reason='requires native Windows DACL APIs')
def test_real_private_file_repair_without_acl_subprocess(tmp_path, monkeypatch):
    root = auth._private_folder(tmp_path / 'private')
    owner = auth._sid()
    if owner in {'S-1-5-18', 'S-1-5-32-544'}:
        pytest.skip('special account uses legacy policy')
    file = root / 'key'
    file.write_bytes(b'disposable')
    result = auth._command(['icacls.exe', str(file), '/grant', '*S-1-1-0:R'])
    assert result.returncode == 0
    assert not acl.already_private(file, owner, directory=False)
    monkeypatch.setattr(auth, '_command', Mock(side_effect=AssertionError('unexpected ACL subprocess')))
    auth._protect(file, directory=False)
    assert acl.already_private(file, owner, directory=False)
    assert file.read_bytes() == b'disposable'
