"""Inspect carried upgrade state or recover an interrupted pre-start upgrade.

No completed or started installation can be downgraded by this command.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path

from main_computer.bootstrap.install_root import is_managed_install_root, safe_name
from main_computer.bootstrap.python_runtime import tool_paths
from main_computer.bootstrap.upgrade import (atomic_json, journal_for_root, previous_tree,
    read_json, restore_before_start, verify_carried_state, check_ancestry)


def restore_metadata(root, record):
    from main_computer import onlyoffice_deployment as d
    from main_computer.gateway_domains import domain, same_path
    from tools import mcel_onlyoffice_deployment as tool
    old = read_json(root / 'runtime/main-computer-install.json')
    mode = record['mode']
    if old.get('mode') != mode or not same_path(old.get('install_root', ''), root):
        raise RuntimeError('UPGRADE_RESTORE_IDENTITY_MISMATCH')
    state = domain(mode).state(d.state_path())
    prior = record.get('previous_gateway_policy')
    with tool.transition_lock(state):
        current = d.read_policy(state)
        if current != prior:
            if not current or current.get('primary') != mode or not same_path(current.get('roots', {}).get(mode, ''), root):
                raise RuntimeError('UPGRADE_RESTORE_FOREIGN_GATEWAY_POLICY')
            if prior is not None:
                if prior.get('mode') == 'hardened' and prior.get('primary') == mode:
                    d.verify_source(prior, root)
                tool.private_write(state, d.POLICY_NAME, prior)
            else:
                (state / d.POLICY_NAME).unlink()
    instance = Path(old['instance_root'])
    allowed = {str(instance / 'manifests/main-computer-install.json'),
               str(tool_paths().manifests / f"{safe_name(old['instance_name'])}-{mode}.json")}
    for name, original in record.get('previous_external_manifests', {}).items():
        if name not in allowed:
            raise RuntimeError('UPGRADE_RESTORE_FOREIGN_MANIFEST')
        p = Path(name)
        check_ancestry(p)
        if p.exists():
            current = read_json(p)
            if current == original:
                continue
            if not same_path(current.get('install_root', ''), root) or current.get('mode') != mode:
                # A different lane may have legitimately updated a shared record.
                continue
        if original is not None:
            atomic_json(p, original)
        elif p.exists():
            p.unlink()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('verify', 'recover'))
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--journal', type=Path)
    p.add_argument('--apply', action='store_true')
    a = p.parse_args(argv)
    try:
        check_ancestry(a.root.absolute())
        root = a.root.resolve()
        if not is_managed_install_root(root):
            raise RuntimeError('MANAGED_INSTALLATION_REQUIRED')
        if a.action == 'verify':
            if a.apply or not a.journal:
                p.error('verify requires --journal and is read-only')
            r = verify_carried_state(root, a.journal)
            print('MC UPGRADE STATE PASS files=' + str(len(r['carried_files'])), flush=True)
        else:
            if a.journal:
                p.error('recover uses the active interrupted-upgrade journal')
            _, record = journal_for_root(root)
            previous = previous_tree(root, record)
            old = read_json(previous / 'runtime/main-computer-install.json')
            if old.get('mode') != record.get('mode') or Path(old.get('install_root','')).resolve() != root:
                raise RuntimeError('UPGRADE_RECOVERY_IDENTITY_MISMATCH')
            if os.name != 'nt' and a.apply:
                raise RuntimeError('WINDOWS_RECOVERY_REQUIRED')
            from tools.mcel_gateway_domains import owner_stopped
            result = restore_before_start(root, apply=a.apply,
                quiescent=lambda: owner_stopped(root, record['mode']),
                restore_policy=lambda r: restore_metadata(root, r))
            print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print('MC UPGRADE BLOCKED ' + str(exc), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
