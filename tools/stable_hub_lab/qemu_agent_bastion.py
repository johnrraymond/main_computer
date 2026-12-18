"""BA06D7B: Docker carries QEMU; the fixed RAG Agent owns guest Btrfs.

Reuse the BA07A1 runtime builder and BA06D7 bounded Hub bridge. No host
filesystem mounts are exposed to the guest; the raw disk is its only writable
persistent storage. The host owns the Hub and actual verification authority.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

from tools import qemu_python_execution_smoke as base
from . import bastion_cow as cow

DISK_BYTES = 512 * 1024 * 1024
MEMORY_MB = 768
SCHEMA = 'ba06d7b.qemu-agent-bastion.v1'


def command_for(docker, image, runtime, disk_dir, name):
    return [str(docker), 'run', '--rm', '-i', '--name', name, '--network', 'none',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only',
            '--tmpfs', '/tmp:rw,nosuid,nodev,noexec,size=32m', '--memory', '1280m', '--cpus', '2',
            '-v', f'{runtime.resolve()}:/mc/runtime:ro',
            '-v', f'{disk_dir.resolve()}:/mc/disk:rw', image,
            '-accel', 'tcg', '-machine', 'q35', '-cpu', 'max', '-smp', '1', '-m', str(MEMORY_MB)+'M',
            '-display', 'none', '-monitor', 'none', '-no-reboot', '-nic', 'none',
            '-serial', 'file:/mc/disk/guest-console.log',
            '-chardev', 'stdio,id=agentbridge,signal=off',
            '-device', 'virtio-serial-pci,id=agentserial',
            '-device', 'virtserialport,bus=agentserial.0,chardev=agentbridge,name=mc.agent.bridge',
            '-kernel', '/mc/runtime/vmlinuz', '-initrd', '/mc/runtime/initramfs.cpio.gz',
            '-append', 'console=ttyS0 rdinit=/sbin/mc-qemu-agent-init panic=-1',
            '-drive', 'file=/mc/disk/workspace.img,format=raw,if=virtio,cache=writeback']


def validate_result(result, schedule=None):
    expected = {'ok':True, 'backend':'btrfs', 'execution_backend':'qemu-guest',
                'native_qemu_btrfs_qualified':True, 'native_docker_btrfs_qualified':False,
                'guest_device':'/dev/vda', 'command_mode':True, 'original_committed':9,
                'invalidated_step':6, 'restored_position':5, 'corrected_committed':15,
                'restart_new_retrieval_calls':0, 'production_security_qualification':False}
    if schedule is not None:
        for key in ('ok','original_committed','invalidated_step','restored_position'):expected.pop(key)
        expected['execution_completed']=True
        cow.require(type(result.get('workspace_accepted')) is bool and result.get('ok') is result['workspace_accepted'],'Missing final evaluator result')
        actual=[(r['from_position'],r['position'],len(r['invalidated_transactions'])) for r in result.get('recoveries',[])]
        planned=[(g['discovery'],min(g['faults'])-1,len(g['faults'])) for g in schedule if g['discovery'] is not None]
        cow.require(actual==planned,'Observed recovery does not match configured experiment')
        cow.require(result['workspace_accepted']==all(g['discovery'] is not None for g in schedule),'Unexpected independent evaluation')
    for key, value in expected.items():
        cow.require(result.get(key) == value, f'QEMU Agent qualification missing {key}={value!r}')
    cow.require(re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',
                            str(result.get('filesystem_uuid',''))) is not None, 'Missing guest filesystem UUID')
    cow.require(type(result.get('retained_subvolumes')) is int and result['retained_subvolumes'] >= 20,
                'Missing retained COW checkpoint evidence')
    cow.require(len(result.get('restart_checks', [])) == 16, 'Missing logical restart evidence')
    return result


def qualify(*, bridge, report_root, schedule=None):
    """One guest for the full original and corrected conversation; no fallback."""
    root = Path(report_root).resolve(); root.mkdir(parents=True, exist_ok=False)
    runtime, disk_dir, context = [root / name for name in ('runtime','disk','build')]
    for directory in (runtime, disk_dir, context): directory.mkdir()
    disk = disk_dir / 'workspace.img'
    token = uuid.uuid4().hex
    name = 'ba06d7b-agent-' + token
    builder = 'ba06d7b-agent-guest:' + token
    image = 'main-computer-qemu-agent-bastion:runtime'
    report_path = root / 'backend.json'
    evidence = {'schema':SCHEMA, 'status':'RUNNING', 'backend':'docker-tcg', 'disk_path':str(disk),
                'disk_bytes':DISK_BYTES, 'container':name, 'production_security_qualification':False}
    docker = None
    def report():
        temp = report_path.with_suffix('.tmp')
        temp.write_text(json.dumps(evidence, indent=2)+'\n', encoding='utf-8'); temp.replace(report_path)
    report()
    try:
        docker = base.command_path(None, ('docker.exe','docker'))
        source = base.repo_root() / 'docker/qemu-python-smoke'
        for filename in ('Dockerfile.agent-bastion-guest','build_guest_runtime.sh','agent_bastion_init.sh','agent_bastion_guest.py'):
            shutil.copyfile(source/filename, context/filename)
        for filename in ('bastion_rag.py','bastion_cow.py','bastion_recovery.py'):
            shutil.copyfile(Path(__file__).with_name(filename), context/filename)
        shutil.copyfile(Path(__file__).resolve().parent.parent/'byzantine_agent_monitor.py', context/'byzantine_agent_monitor.py')
        # Normalize shell scripts for Windows checkouts before packing Linux init.
        for filename in ('build_guest_runtime.sh','agent_bastion_init.sh'):
            path = context/filename; path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n'))
        major_minor = f'{sys.version_info.major}.{sys.version_info.minor}'
        cow.log('BA06D7B building QEMU Agent guest')
        cow.command(docker, 'build', '-f', context/'Dockerfile.agent-bastion-guest', '--build-arg',
                    f'PYTHON_MAJOR_MINOR={major_minor}', '-t', builder, context, timeout=900)
        cow.command(docker, 'run', '--rm', '--network', 'none', '-v', f'{runtime}:/out', builder, timeout=900)
        evidence['runtime'] = base.load_runtime_metadata(runtime)
        cow.require(evidence['runtime'].get('python_major_minor') == major_minor, 'Guest Python mismatch')
        cow.command(docker, 'build', '-f', source/'Dockerfile.qemu-runtime', '-t', image, source, timeout=900)
        image_id = cow.command(docker, 'image', 'inspect', image, '--format', '{{.Id}}')
        cow.require(re.fullmatch(r'sha256:[0-9a-f]{64}', image_id) is not None, 'Missing QEMU image identity')
        with disk.open('xb') as handle: handle.truncate(DISK_BYTES)
        argv = command_for(docker, image_id, runtime, disk_dir, name)
        evidence.update(qemu_image_id=image_id, command=argv); report()
        cow.log(f'BA06D7B starting QEMU Agent; disk={disk}')
        result = validate_result(cow.run_live_bridge(argv, bridge, observed=True, timeout=7200, **({'message_limit':768} if schedule is not None else {})),schedule)
        cow.require(disk.stat().st_size == DISK_BYTES, 'Workspace disk size changed')
        remaining = cow.command(docker, 'ps', '-a', '--filter', f'name=^/{name}$', '--format', '{{.Names}}')
        cow.require(not remaining, 'QEMU carrier was not removed')
        evidence.update(status='PASS', workspace_accepted=result.get('ok'), filesystem_uuid=result['filesystem_uuid'], container_removed=True,
                        retained_subvolumes=result['retained_subvolumes'], disk_retained=True)
        result.update(qemu_bastion={**evidence, 'report':str(report_path)}, disk_retained=True)
        # Keep the private disk and console; generated build/runtime are reproducible.
        shutil.rmtree(runtime); shutil.rmtree(context)
        return result
    except BaseException as exc:
        evidence.update(status='FAIL', error=f'{type(exc).__name__}: {exc}', disk_retained=disk.exists())
        raise
    finally:
        if docker:
            for argv in ((docker,'rm','-f',name),(docker,'image','rm',builder)):
                try: cow.command(*argv, timeout=30)
                except (ValueError,OSError,subprocess.SubprocessError): pass
        report()
