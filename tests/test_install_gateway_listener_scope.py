"""RC04M2A: local gateway actions must not interpret neighboring listeners."""
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from main_computer.bootstrap import upgrade
from main_computer.gateway_domains import domain
from tools import mcel_gateway_domains as gateway, mcel_onlyoffice_deployment as tool

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / 'scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1'
HELPER = ROOT / 'scripts/windows/installer-post-verification.ps1'


@pytest.fixture
def windows_inventory(monkeypatch):
    # Reproduce the actual failure: two distinct Windows PIDs on the primary
    # heartbeat port, with Debug still owning its normal listener.
    rows = [{'LocalPort': 8766, 'OwningProcess': 40},
            {'LocalPort': 8766, 'OwningProcess': 41},
            {'LocalPort': 28875, 'OwningProcess': 80},
            {'LocalPort': 28875, 'OwningProcess': 80}]
    queries = []
    def run(argv, **kwargs):
        queries.append(argv[-1])
        # Intentionally return out-of-scope rows to exercise the Python guard
        # as well as verifying the PowerShell query contains the correct ports.
        return SimpleNamespace(returncode=0, stdout=json.dumps(rows), stderr='')
    monkeypatch.setattr(tool.subprocess, 'run', run)
    monkeypatch.setattr(tool, 'listening', lambda port: any(x['LocalPort'] == port for x in rows))
    return rows, queries


def test_debug_inventory_ignores_primary_ambiguity(windows_inventory):
    rows, queries = windows_inventory
    assert tool.process_listeners(domain('debug').ports) == {28875: 80}
    assert '-in 28865,28866,28867,28875}' in queries[-1]
    assert '8766' not in queries[-1]
    with pytest.raises(RuntimeError, match='AMBIGUOUS_LISTENER_OWNERSHIP_8766.*40,41'):
        tool.process_listeners()  # global transitions remain strict


def test_target_ambiguity_is_not_ignored(windows_inventory):
    rows, _ = windows_inventory
    rows.append({'LocalPort': 28875, 'OwningProcess': 81})
    with pytest.raises(RuntimeError, match='AMBIGUOUS_LISTENER_OWNERSHIP_28875.*80,81'):
        tool.process_listeners(domain('debug').ports)


def test_safe_is_independent_and_primary_is_not(windows_inventory):
    assert tool.process_listeners(domain('safe').ports) == {}
    with pytest.raises(RuntimeError, match='AMBIGUOUS_LISTENER_OWNERSHIP_8766'):
        tool.process_listeners(domain('dev').ports)


def test_upgrade_and_provisioning_share_scoped_inventory(windows_inventory, tmp_path, monkeypatch):
    rows, queries = windows_inventory
    root = tmp_path / 'debug'
    processes = {80: {'argv': ['python','-m','main_computer.auth_bootstrap_service_deployment','--root',str(root)]}}
    monkeypatch.setattr(tool, 'process_inventory', lambda: dict(processes))
    assert upgrade._replacement_activity(root, 'debug') == {80}
    with pytest.raises(RuntimeError, match='GATEWAY_DOMAIN_LISTENERS_STILL_RUNNING_debug'):
        gateway.owner_stopped(root, 'debug')
    # Normal shutdown releases only Debug. The same primary ambiguity remains.
    rows[:] = [row for row in rows if row['LocalPort'] != 28875]
    processes.clear()
    upgrade.require_replacement_stopped(root, 'debug')
    assert len(rows) == 2
    assert all('-in 28865,28866,28867,28875}' in q for q in queries)


def test_foreign_target_pid_remains_refused(windows_inventory, tmp_path, monkeypatch):
    monkeypatch.setattr(tool, 'process_inventory', lambda: {})
    with pytest.raises(RuntimeError, match='INSTALL_REPLACEMENT_FOREIGN_LISTENER: port=28875 pid=80'):
        upgrade._replacement_activity(tmp_path, 'debug')


def test_document_server_start_uses_lane_scope(windows_inventory, tmp_path, monkeypatch):
    rows, queries = windows_inventory
    rows[:] = [row for row in rows if row['LocalPort'] != 28875]
    state = tmp_path / 'state'
    policy = {'mode':'hardened','primary':'debug','gateway_domain':'debug',
              'roots':{'debug':str(tmp_path)},'image_id':'sha256:fixture','image_tag':'latest'}
    monkeypatch.setattr(tool.d,'read_policy',lambda _:policy)
    monkeypatch.setattr(tool.d,'verify_source',lambda *a:None)
    monkeypatch.setattr(tool,'image_id',lambda _:policy['image_id'])
    calls=[]
    monkeypatch.setattr(tool,'compose',lambda *a,**kw:calls.append(a[3]))
    monkeypatch.setattr(tool,'docs_ready',lambda *a:None)
    tool.configure_docker(state,tmp_path,'start')
    assert calls == [['up','-d','--pull','never']]
    assert '-in 28865,28866,28867,28875}' in queries[-1]


def test_scope_does_not_accept_unregistered_port(windows_inventory):
    with pytest.raises(RuntimeError, match='UNKNOWN_GATEWAY_LISTENER_PORT'):
        tool.process_listeners([80])


def test_wrapper_uses_terminal_exception_not_runtime_environment_setting():
    source=BUILDER.read_text(encoding='utf-8-sig')
    section=source.split('function Get-BootstrapFailureResult {',1)[1].split('$result = Get-BootstrapFailureResult',1)[0]
    assert 'ContainerRuntimeResolutionError' in section
    assert 'MAIN_COMPUTER_CONTAINER_RUNTIME=' not in section
    assert "$exceptions[$exceptions.Count - 1]" in section
    assert "'bootstrap-result.json'" in source
    helper=HELPER.read_text(encoding='utf-8-sig')
    assert "'bootstrap-result.json'" in helper
    assert "$record['bootstrap_result'] = $result" in helper
    assert 'reason=$($result.failure_code)' in helper
    assert 'stderr=$($result.stderr)' in helper


@pytest.mark.skipif(not (shutil.which('powershell.exe') or shutil.which('pwsh')), reason='native PowerShell unavailable')
def test_actual_generated_powershell_classifier(tmp_path):
    # Execute the same function embedded in the generated installer wrapper.
    body=BUILDER.read_text(encoding='utf-8-sig').split('function Get-BootstrapFailureResult {',1)[1].split('$result = Get-BootstrapFailureResult',1)[0]
    cases = [
        (1, 'MAIN_COMPUTER_CONTAINER_RUNTIME=docker', 'RuntimeError: AMBIGUOUS_LISTENER_OWNERSHIP_8766 pids=40,41', 1, 'AMBIGUOUS_LISTENER_OWNERSHIP_8766'),
        (1, 'MAIN_COMPUTER_CONTAINER_RUNTIME=docker', 'main_computer.container_runtime.ContainerRuntimeResolutionError: unavailable', 43, 'ContainerRuntimeResolutionError'),
        (1, 'MAIN_COMPUTER_CONTAINER_RUNTIME=docker', 'RuntimeError: Archive verification failed: hash mismatch', 61, 'INSTALL_ARCHIVE_FAILED'),
        (1, 'MAIN_COMPUTER_CONTAINER_RUNTIME=docker', 'RuntimeError: VALIDATION_FAILED revision=3', 1, 'VALIDATION_FAILED'),
        (1, 'MAIN_COMPUTER_CONTAINER_RUNTIME=docker', 'unclassified failure', 1, 'BOOTSTRAP_FAILED'),
        (0, 'MAIN_COMPUTER_CONTAINER_RUNTIME=docker', '', 0, 'PASS'),
        (1, '', 'main_computer.container_runtime.ContainerRuntimeResolutionError: previous exception\nRuntimeError: UPGRADE_STATE_COPY_FAILED', 1, 'UPGRADE_STATE_COPY_FAILED'),
    ]
    def quote(s): return "'"+s.replace("'","''")+"'"
    script=tmp_path/'classifier.ps1'
    commands=[f'Get-BootstrapFailureResult -ChildExitCode {c} -Output {quote(out)} -ErrorOutput {quote(err)} | ConvertTo-Json -Compress' for c,out,err,_,_ in cases]
    script.write_text("$ErrorActionPreference='Stop'\nfunction Get-BootstrapFailureResult {"+body+'\n'+'\n'.join(commands), encoding='utf-8-sig')
    exe=shutil.which('powershell.exe') or shutil.which('pwsh')
    result=subprocess.run([exe,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(script)],capture_output=True,text=True,check=True)
    observed=[json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert [(x['child_exit_code'],x['wrapper_exit_code'],x['failure_code']) for x in observed] == [(c,code,reason) for c,_,_,code,reason in cases]
