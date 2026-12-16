from pathlib import Path
import pytest
from main_computer.bootstrap import upgrade as U, install_data_contract as C
from main_computer.bootstrap.install_root import copy_clean_tree


def put(root, name, contents):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(contents.encode())
    return p


def fixture(tmp_path, *, legacy=False):
    source = tmp_path / 'payload'
    old = tmp_path / 'slot'
    put(old, 'main_computer/app.py', 'old')
    put(old, 'main_computer/retired.py', 'old only')
    U.atomic_json(old/'scripts/windows/post-install-manifest.json', {'schema':'mc.post-install-manifest.v1','build_id':'1'*32,'files':U.package_inventory(old)})
    if not legacy:
        U.write_inventory(old, U.package_inventory(old))
    put(old, 'runtime/state/slh/identity.json', 'identity')
    put(old, 'runtime/start_stop/main-computer-launcher.json', 'old launcher')
    put(old, 'runtime/service_supervisor/state.json', 'old pid')
    put(old, 'runtime/main-computer-runtime.json', 'my config')
    put(old, 'revision_control/index.json', 'revision')
    put(old, 'documents/my.txt', 'user doc')
    put(old, '.main_computer/worker_multisession_keys.json', 'keys')
    put(source, 'main_computer/app.py', 'new')
    U.atomic_json(source/C.PATH,C.declaration())
    U.atomic_json(source/'scripts/windows/post-install-manifest.json', {'schema':'mc.post-install-manifest.v1','build_id':'2'*32,'files':U.package_inventory(source)})
    put(source, 'runtime/main-computer-runtime.json', 'default')
    return source, old


@pytest.mark.parametrize('legacy', [False, True])
def test_upgrade_preserves_actual_state_and_replaces_code(tmp_path, legacy):
    source, old = fixture(tmp_path, legacy=legacy)
    tx = U.Upgrade(source, old)
    tx.prepare()
    assert (old / 'main_computer/app.py').read_bytes() == b'new'
    assert not (old / 'main_computer/retired.py').exists()
    assert (old / 'scripts/windows/post-install-manifest.json').read_bytes() == (source/'scripts/windows/post-install-manifest.json').read_bytes()
    assert U.read_json(old/C.PATH)==C.declaration()
    assert (old / 'runtime/main-computer-runtime.json').read_bytes() == b'my config'
    assert (old / 'runtime/state/slh/identity.json').read_bytes() == b'identity'
    assert (old / 'revision_control/index.json').read_bytes() == b'revision'
    assert (old / 'documents/my.txt').read_bytes() == b'user doc'
    assert (old / '.main_computer/worker_multisession_keys.json').read_bytes() == b'keys'
    assert not (old / 'runtime/start_stop/main-computer-launcher.json').exists()
    assert not (old / 'runtime/service_supervisor/state.json').exists()
    previous = Path(tx.record['previous'])
    assert (previous / 'main_computer/retired.py').read_bytes() == b'old only'
    assert (previous / 'runtime/state/slh/identity.json').read_bytes() == b'identity'
    assert Path(tx.record['archive']).is_file()
    assert (old / U.PENDING).exists()
    assert tx.record['legacy_inventory'] is legacy
    assert 'main_computer/retired.py' in tx.record['legacy_software_or_ambiguous_paths_archived'] if legacy else not tx.record['legacy_software_or_ambiguous_paths_archived']
    tx.complete()
    assert U.verify_carried_state(old, tx.journal)['status'] == 'INSTALLED_AWAITING_VERIFICATION'
    assert not tx.lock.exists() and not (old / U.PENDING).exists()


def test_modified_package_not_overwritten(tmp_path):
    source, old = fixture(tmp_path)
    put(old, 'main_computer/app.py', 'local edit')
    tx = U.Upgrade(source, old)
    with pytest.raises(RuntimeError, match='UPGRADE_MODIFIED_PACKAGE_FILE'):
        tx.prepare()
    assert (old / 'main_computer/app.py').read_bytes() == b'local edit'
    assert tx.record['status'] == 'FAILED_BEFORE_REPLACEMENT'
    assert not tx.lock.exists()


@pytest.mark.parametrize('legacy', [False, True])
def test_user_file_collision_refused(tmp_path, legacy):
    source, old = fixture(tmp_path, legacy=legacy)
    put(source, 'documents/my.txt', 'shipped')
    tx = U.Upgrade(source, old)
    with pytest.raises(RuntimeError, match='UPGRADE_USER_DATA_COLLISION'):
        tx.prepare()
    assert (old / 'documents/my.txt').read_bytes() == b'user doc'


def test_drift_refused_before_move(tmp_path):
    source, old = fixture(tmp_path)
    calls = []
    def quiescent():
        calls.append(True)
        if len(calls) == 2:
            put(old, 'documents/my.txt', 'changed')
    tx = U.Upgrade(source, old, quiescent=quiescent)
    with pytest.raises(RuntimeError, match='UPGRADE_SOURCE_STATE_CHANGED'):
        tx.prepare()
    assert (old / 'documents/my.txt').read_bytes() == b'changed'
    assert (old / 'main_computer/app.py').read_bytes() == b'old'


def test_bootstrap_failure_and_explicit_prestart_recovery(tmp_path):
    source, old = fixture(tmp_path)
    tx = U.Upgrade(source, old)
    tx.prepare()
    tx.fail()
    assert tx.record['status'] == 'RECOVERY_REQUIRED'
    with pytest.raises(RuntimeError, match='UPGRADE_INSTALLER_STILL_RUNNING'):
        U.restore_before_start(old, apply=True, pid_alive=lambda _: True)
    plan = U.restore_before_start(old, pid_alive=lambda _: False)
    assert not plan['writes'] and (old / 'main_computer/app.py').read_bytes() == b'new'
    assert U.restore_before_start(old, apply=True, pid_alive=lambda _: False)['status'] == 'RESTORED_PRESTART'
    assert (old / 'main_computer/app.py').read_bytes() == b'old'
    assert (old / 'documents/my.txt').read_bytes() == b'user doc'
    assert (old / 'runtime/start_stop/main-computer-launcher.json').read_bytes() == b'old launcher'
    assert (Path(plan['quarantine']) / 'main_computer/app.py').read_bytes() == b'new'
    assert not tx.lock.exists()


def test_recovery_does_not_restore_after_start_boundary(tmp_path):
    source, old = fixture(tmp_path)
    tx = U.Upgrade(source, old)
    tx.prepare(); tx.complete()
    tx.lock.write_text(str(tx.journal))  # simulate stale lock after completion
    with pytest.raises(RuntimeError, match='PRESTART_MARKER_REQUIRED'):
        U.restore_before_start(old, apply=True, pid_alive=lambda _: False)
    assert (old / 'main_computer/app.py').read_bytes() == b'new'


def test_corrupt_state_refused_before_completion(tmp_path):
    source, old = fixture(tmp_path)
    tx = U.Upgrade(source, old)
    tx.prepare()
    put(old, 'documents/my.txt', 'corrupted')
    with pytest.raises(RuntimeError, match='UPGRADE_CARRIED_STATE_MISMATCH'):
        tx.complete()
    assert tx.lock.exists() and (old / U.PENDING).exists()


@pytest.mark.parametrize('action,exists', [('new', True), ('upgrade', False), ('fresh', False)])
def test_selection_race_refused(action, exists):
    with pytest.raises(RuntimeError, match='REOPEN_SETUP'):
        U.validate_action(action, exists)


def test_new_never_archives_appearing_target(tmp_path):
    source, old = fixture(tmp_path)
    with pytest.raises(RuntimeError, match='INSTALL_TARGET_APPEARED'):
        copy_clean_tree(source, old, require_absent=True)
    assert (old / 'main_computer/app.py').read_bytes() == b'old'


def test_ui_selection_reaches_python_and_pending_guard():
    root = Path(__file__).resolve().parents[1]
    builder = (root/'scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1').read_text()
    bootstrap = (root/'bootstrap-main-computer-python-windows.ps1').read_text()
    launcher = (root/'scripts/main-computer-start-stop.ps1').read_text()
    assert builder.index('Page custom ModePage') < builder.index('Page custom ExistingInstallPage') < builder.index('Page custom ContainerRuntimePage')
    assert 'StrCpy $InstallAction "upgrade"' in builder and 'StrCpy $InstallAction "fresh"' in builder
    assert '-InstallAction "$InstallAction"' in builder
    assert '"-InstallAction", $InstallAction' in builder
    assert '"--install-action", $InstallAction' in bootstrap
    assert 'INSTALL_UPGRADE_RECOVERY_REQUIRED' in launcher


def test_recovery_point_tamper_refused(tmp_path):
    source, old = fixture(tmp_path)
    tx = U.Upgrade(source, old)
    tx.prepare(); tx.fail()
    put(Path(tx.record['previous']), 'documents/my.txt', 'damaged')
    with pytest.raises(RuntimeError, match='UPGRADE_RECOVERY_POINT_CHANGED'):
        U.restore_before_start(old, apply=True, pid_alive=lambda _: False)
    assert (old / 'main_computer/app.py').read_bytes() == b'new'


@pytest.fixture
def replacement_lane(tmp_path, monkeypatch):
    from main_computer import gateway_domains as G, onlyoffice_deployment as D
    from main_computer.bootstrap import process as P
    from tools import mcel_onlyoffice_deployment as T, mcel_gateway_domains as M
    root = tmp_path / 'debug'
    dev = tmp_path / 'dev'
    root.mkdir(); dev.mkdir()
    put(root, 'stop_v2.bat', 'old stop')
    put(root, 'scripts/main-computer-start-stop.ps1', 'old helper')
    listeners = {8875: 1, 28875: 2, 28866: 3}
    processes = {
        1: {'argv': ['python', '-m', 'main_computer.auth_bootstrap_service_deployment', '--root', str(dev)]},
        2: {'argv': ['python', '-m', 'main_computer.auth_bootstrap_service_deployment', '--root', str(root)]},
        3: {'argv': ['python', '-B', '-m', 'main_computer.cli', 'heartbeat', '--workspace', str(root)]},
        4: {'argv': ['python', '-m', 'main_computer.service_supervisor', '--root', str(root)]},
    }
    policy = {'mode': 'hardened', 'primary': 'debug', 'gateway_domain': 'debug', 'roots': {'debug': str(root)}}
    calls = []
    monkeypatch.setattr(G, 'installed_mode', lambda r: 'debug')
    monkeypatch.setattr(D, 'state_path', lambda r: root)
    monkeypatch.setattr(D, 'read_policy', lambda p: policy)
    monkeypatch.setattr(T, 'process_listeners', lambda ports=None: {p: pid for p, pid in listeners.items() if ports is None or p in ports})
    monkeypatch.setattr(T, 'process_inventory', lambda: dict(processes))
    monkeypatch.setattr(T, 'listening', lambda p: p in listeners)
    # Use the production owner_stopped with mocked Windows inventories.
    def stop(argv, **kw):
        calls.append((argv, kw))
        for pid in (2, 3, 4): processes.pop(pid, None)
        for p in (28875, 28866): listeners.pop(p, None)
    monkeypatch.setattr(P, 'run_command', stop)
    return root, listeners, processes, policy, calls


def test_running_upgrade_stops_only_selected_installation(replacement_lane):
    root, listeners, processes, policy, calls = replacement_lane
    U.stop_selected_installation(root, 'debug')
    assert calls == [(['cmd.exe', '/d', '/c', 'stop_v2.bat', '--no-docker'], {'cwd': root, 'timeout_seconds': None})]
    assert listeners == {8875: 1} and set(processes) == {1}
    U.stop_selected_installation(root, 'debug')
    assert len(calls) == 1  # already stopped is a no-op


def test_foreign_listener_refused_without_stop(replacement_lane):
    root, listeners, processes, policy, calls = replacement_lane
    listeners[28875] = 1
    with pytest.raises(RuntimeError, match='INSTALL_REPLACEMENT_FOREIGN_LISTENER'):
        U.stop_selected_installation(root, 'debug')
    assert not calls and 1 in processes


def test_unknown_listener_pid_refused(replacement_lane):
    root, listeners, processes, policy, calls = replacement_lane
    listeners[28875] = 123
    with pytest.raises(RuntimeError, match='INSTALL_REPLACEMENT_FOREIGN_LISTENER'):
        U.stop_selected_installation(root, 'debug')
    assert not calls


def test_wrong_gateway_owner_refused_without_stop(replacement_lane):
    root, listeners, processes, policy, calls = replacement_lane
    policy['primary'] = 'dev'
    with pytest.raises(RuntimeError, match='INSTALL_REPLACEMENT_GATEWAY_OWNER_UNVERIFIED'):
        U.stop_selected_installation(root, 'debug')
    assert not calls


def test_stopper_failure_never_allows_replacement(replacement_lane, monkeypatch):
    from main_computer.bootstrap import process as P
    root, listeners, processes, policy, calls = replacement_lane
    def fail(*a, **k):
        raise RuntimeError('stop failed')
    monkeypatch.setattr(P, 'run_command', fail)
    with pytest.raises(RuntimeError, match='stop failed'):
        U.stop_selected_installation(root, 'debug')
    assert listeners[28875] == 2


def test_successful_stop_exit_with_live_children_is_refused(replacement_lane, monkeypatch):
    from main_computer.bootstrap import process as P
    root, listeners, processes, policy, calls = replacement_lane
    def partial(*a, **k):
        listeners.pop(28875); listeners.pop(28866)
        processes.pop(2); processes.pop(4)  # leftover heartbeat with no listener
    monkeypatch.setattr(P, 'run_command', partial)
    with pytest.raises(RuntimeError, match='INSTALL_REPLACEMENT_PROCESSES_STILL_RUNNING'):
        U.stop_selected_installation(root, 'debug')
    assert 1 in processes


def test_confirmed_replacement_not_builder_preflight_owns_shutdown():
    root = Path(__file__).resolve().parents[1]
    cli = (root/'main_computer/bootstrap/cli.py').read_text()
    helper = (root/'scripts/windows/installer-post-verification.ps1').read_text()
    builder = (root/'scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1').read_text()
    body = cli.split('def main(', 1)[1].split('def _perform_install(', 1)[0]
    assert body.index('validate_action(action, install_root.exists())') < body.index("if os.name == 'nt' and action in ('upgrade', 'fresh'):") < body.index('stop_selected_installation(install_root, mode_key)') < body.index('result = _perform_install(')
    assert body.index('UPGRADE_PRIOR_ENVIRONMENT_REQUIRED') < body.index('stop_selected_installation(install_root, mode_key)')
    guard = helper.split('function Assert-DebugInstallTarget {', 1)[1].split('function Confirm-DebugPreservation', 1)[0]
    assert 'Get-NetTCPConnection' not in guard and 'Stop-Process' not in guard
    runtime_page = builder.split('Function ContainerRuntimePage\n',1)[1].split('FunctionEnd',1)[0]
    assert runtime_page.index('${If} $ExistingSlotAtSelection == "1"') < runtime_page.index('${If} $InstallAction == "upgrade"') < runtime_page.index('${OrIf} $InstallAction == "fresh"') < runtime_page.index('Setup will stop this installation after you confirm.')
    assert runtime_page.index('$InstallAction == "maintenance"') < runtime_page.index('Setup will stop this installation after you confirm.')
    assert 'VERIFY_INSTALL_DEBUG_RUNNING' not in helper
