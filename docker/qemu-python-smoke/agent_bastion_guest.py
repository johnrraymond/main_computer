"""Run the unchanged guide-command Agent against the guest's private disk.

Only the fixed, newly allocated /dev/vda can be formatted. No shell or arbitrary
Worker program is admitted. The root-owned ledger is outside COW subvolumes.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

import bastion_cow as cow
import bastion_rag as rag

DEVICE = Path('/dev/vda')
ROOT = Path('/mnt/agent-bastion')
DISK_BYTES = 512 * 1024 * 1024


class QemuWriter(rag.DockerWriter):
    """Reuse the exact bounded non-root command execution contract."""
    backend = 'qemu-guest'


@contextmanager
def guest_disk():
    cow.preflight('btrfs', 'findmnt', 'mkfs.btrfs', 'mount', 'umount', 'setpriv')
    cow.require(os.geteuid() == 0, 'Guest controller requires mount privileges')
    for _ in range(100):
        if DEVICE.exists():
            break
        time.sleep(0.1)
    cow.require(DEVICE.exists() and stat.S_ISBLK(DEVICE.stat().st_mode), 'Missing guest virtual block device')
    cow.require(not Path('/dev/vdb').exists(), 'Unexpected second virtio block device')
    cow.require(int(Path('/sys/class/block/vda/size').read_text()) * 512 == DISK_BYTES,
                'Unexpected guest workspace size')
    with DEVICE.open('rb') as disk:
        cow.require(disk.read(1024 * 1024) == bytes(1024 * 1024), 'Refusing to format a nonblank disk')
    ROOT.mkdir(parents=True, exist_ok=True)
    cow.command('mkfs.btrfs', '-f', DEVICE)
    cow.command('mount', '-t', 'btrfs', '-o', 'nodev,nosuid,noexec', DEVICE, ROOT)
    try:
        cow.require(cow.command('findmnt', '-n', '-o', 'SOURCE', '-T', ROOT) == str(DEVICE),
                    'Guest workspace is not mounted from vda')
        fs_info = cow.command('btrfs', 'filesystem', 'show', ROOT)
        match = re.search(r'uuid:\s*([0-9a-f-]{36})', fs_info, re.I)
        cow.require(match is not None, 'Missing filesystem UUID')
        ROOT.chmod(0o711)
        workspace = ROOT / 'workspaces'; workspace.mkdir(mode=0o711)
        metadata = ROOT / 'metadata'; metadata.mkdir(mode=0o700)
        yield cow.Btrfs(workspace), metadata, match.group(1).lower()
        cow.command('btrfs', 'filesystem', 'sync', ROOT)
    finally:
        cow.command('umount', ROOT)


def main():
    bridge = rag.ControllerBridge()
    schedule = bridge({'op':'review-plan'})['schedule']
    if schedule is not None:schedule={int(k):v for k,v in schedule.items()}
    with guest_disk() as (fs, metadata, fs_uuid):
        writer = QemuWriter()
        writer.filesystem_uuid = fs_uuid
        result = rag.qualification(fs, metadata, writer, bridge=bridge,
            observe=lambda event: bridge({'op':'observe', 'event':event}), command_mode=True, schedule=schedule)
        cow.require(result.get('ok') is True or (schedule is not None and result.get('execution_completed') is True), 'Guest Agent recovery failed')
        # Retain real original/recovered snapshots and the ledger for audit.
        # Btrfs cleanup would delete the computational history being tested.
        result.update(native_qemu_btrfs_qualified=True, guest_device=str(DEVICE),
                      filesystem_uuid=fs_uuid, retained_subvolumes=len(fs.subvolumes),
                      production_security_qualification=False)
    # Publish success only after the guest has synced and unmounted its disk.
    print(json.dumps({'result':result}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'BA06D7B guest failure: {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
        raise
