"""Host-side checks; no test double is native QEMU qualification evidence."""
import json
from pathlib import Path

import pytest

from tools.stable_hub_lab import qemu_agent_bastion as qemu


def result():
    return dict(ok=True, backend='btrfs', execution_backend='qemu-guest',
                native_qemu_btrfs_qualified=True, native_docker_btrfs_qualified=False,
                guest_device='/dev/vda', command_mode=True, original_committed=9,
                invalidated_step=6, restored_position=5, corrected_committed=15,
                restart_new_retrieval_calls=0, production_security_qualification=False,
                filesystem_uuid='12dd24cc-28b4-4667-a676-ab64250ac5c0',
                retained_subvolumes=70, restart_checks=[{}]*16)


def test_carrier_has_no_guest_filesystem_or_network_authority(tmp_path):
    runtime, disk = tmp_path/'runtime', tmp_path/'disk'
    args = qemu.command_for('docker','sha256:'+64*'a',runtime,disk,'lab')
    assert '--privileged' not in args and '--device' not in args
    assert args[args.index('--network')+1] == 'none'
    assert args[args.index('--cap-drop')+1] == 'ALL'
    assert '--read-only' in args and '-i' in args
    assert [args[i+1] for i,v in enumerate(args) if v=='-v'] == [f'{runtime}:/mc/runtime:ro',f'{disk}:/mc/disk:rw']
    assert 'file=/mc/disk/workspace.img,format=raw,if=virtio,cache=writeback' in args
    assert 'virtserialport,bus=agentserial.0,chardev=agentbridge,name=mc.agent.bridge' in args
    assert 'file:/mc/disk/guest-console.log' in args
    assert not any(v in args for v in ('-virtfs','-fsdev','-netdev','-fw_cfg'))


@pytest.mark.parametrize('change',[
    {'native_qemu_btrfs_qualified':False}, {'native_docker_btrfs_qualified':True},
    {'execution_backend':'docker'}, {'filesystem_uuid':'fake'}, {'restored_position':6},
    {'restart_new_retrieval_calls':1}, {'retained_subvolumes':0}, {'guest_device':'/dev/sda'},
    {'command_mode':False}, {'production_security_qualification':True},
])
def test_missing_native_or_rewind_evidence_fails_closed(change):
    with pytest.raises(ValueError):qemu.validate_result({**result(),**change})


def test_backend_retains_disk_and_uses_original_bridge(tmp_path,monkeypatch):
    monkeypatch.setattr(qemu.base,'command_path',lambda *a:'docker')
    monkeypatch.setattr(qemu.base,'load_runtime_metadata',lambda path:{'python_major_minor':f'{qemu.sys.version_info.major}.{qemu.sys.version_info.minor}'})
    commands=[]
    def command(*args,**kwargs):
        commands.append(args)
        return 'sha256:'+64*'a' if args[1:3]==('image','inspect') else ''
    monkeypatch.setattr(qemu.cow,'command',command)
    bridge=lambda msg:{'received':msg}
    def run(args, actual_bridge, **kwargs):
        assert actual_bridge is bridge and kwargs['observed'] is True
        assert (tmp_path/'run/disk/workspace.img').stat().st_size==qemu.DISK_BYTES
        assert actual_bridge({'op':'observe'})=={'received':{'op':'observe'}}
        return result()
    monkeypatch.setattr(qemu.cow,'run_live_bridge',run)
    report=qemu.qualify(bridge=bridge,report_root=tmp_path/'run')
    assert report['native_qemu_btrfs_qualified'] and report['disk_retained']
    assert (tmp_path/'run/disk/workspace.img').exists()
    assert not (tmp_path/'run/runtime').exists()
    assert json.loads((tmp_path/'run/backend.json').read_text())['status']=='PASS'
    assert not any('--privileged' in command for command in commands)


def test_no_docker_records_failure_without_substitute(tmp_path,monkeypatch):
    def missing(*args):raise qemu.base.SmokeError('Docker unavailable')
    monkeypatch.setattr(qemu.base,'command_path',missing)
    with pytest.raises(qemu.base.SmokeError):qemu.qualify(bridge=lambda msg: {},report_root=tmp_path/'run')
    report=json.loads((tmp_path/'run/backend.json').read_text())
    assert report['status']=='FAIL' and not report['disk_retained']
