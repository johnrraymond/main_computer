"""Provision and migrate the production Windows gateway domains.

No service is stopped by this module. Existing private authority files are never
copied, regenerated, deleted or moved. Migration is an explicit stopped-owner
policy transition; installer refresh is an explicit stopped-slot transition.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from main_computer import onlyoffice_deployment as d
from main_computer.gateway_domains import domain, installed_mode, read_record, same_path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = (
    'deploy/onlyoffice-hardened-nginx.conf', 'deploy/onlyoffice-editor-host.html',
    'deploy/onlyoffice-editor-host.js', 'deploy/onlyoffice-workbook-capabilities.js',
    'deploy/onlyoffice-workbook-plugin/config.json',
    'deploy/onlyoffice-workbook-plugin/index.html', 'deploy/onlyoffice-workbook-plugin/probe.js',
    'docker-compose.onlyoffice.hardened.yml',
)
FILES = (
    'main_computer/gateway_domains.py', 'main_computer/auth_bootstrap.py',
    'main_computer/auth_bootstrap_service.py', 'main_computer/auth_bootstrap_service_deployment.py',
    'main_computer/auth_hostnames.py', 'main_computer/auth_windows_acl.py',
    'main_computer/hardened_ingress.py', 'main_computer/onlyoffice_deployment.py',
    'main_computer/onlyoffice_secure_runtime.py', 'main_computer/viewport_routes_onlyoffice.py',
    'main_computer/viewport_server.py', 'main_computer/heartbeat.py',
    'main_computer/service_supervisor.py', 'main_computer/app_control.py',
    'main_computer/web/applications/scripts/mcel-onlyoffice-port.js',
    'tools/mcel_gateway_domains.py', 'tools/mcel_onlyoffice_deployment.py',
    'docker-compose.onlyoffice.yml', 'scripts/main-computer-start-stop.ps1',
    'scripts/open-main-computer-browser.ps1', 'start_v2.bat', 'stop_v2.bat',
    *ASSETS,
)
MANIFEST = 'scripts/windows/post-install-manifest.json'


def fingerprint(root):
    for rel in FILES:
        p = root / rel
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):
            raise RuntimeError('GATEWAY_REQUIRED_SOURCE_MISSING_' + rel)
    result = d.file_hashes(root, FILES)
    path = root / MANIFEST
    if path.exists():
        manifest = read_record(path)
        files = manifest.get('files')
        if manifest.get('schema') != 'mc.post-install-manifest.v1' or not isinstance(files, dict) or not files:
            raise RuntimeError('INVALID_INSTALLER_MANIFEST')
        if not set(FILES) <= set(files):
            raise RuntimeError('INSTALLER_GATEWAY_MANIFEST_INCOMPLETE')
        for rel, digest in files.items():
            p = root / rel
            if (not isinstance(rel, str) or not p.is_file() or p.is_symlink()
                    or not p.resolve().is_relative_to(root.resolve())
                    or not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest)
                    or d.file_hashes(root, (rel,))[rel] != digest):
                raise RuntimeError('INSTALLER_SOURCE_INTEGRITY_FAILED')
    return result


def owner_stopped(root, mode):
    from tools import mcel_onlyoffice_deployment as tool
    ports = set(domain(mode).ports)
    if ports & set(tool.process_listeners(ports)) or any(tool.listening(p) for p in ports):
        raise RuntimeError('GATEWAY_DOMAIN_LISTENERS_STILL_RUNNING_' + mode)
    # A dormant listener is not proof the supervisor cannot resurrect it.
    for row in tool.process_inventory().values():
        argv = row.get('argv', [])
        modules = {'main_computer.app_control', 'main_computer.service_supervisor',
                   'main_computer.auth_bootstrap_service_deployment', 'main_computer.auth_bootstrap_service'}
        if not modules.intersection(argv):
            continue
        if '--root' not in argv:
            raise RuntimeError('UNVERIFIED_MC_PROCESS_ROOT')
        index = argv.index('--root') + 1
        if index >= len(argv) or same_path(argv[index], root):
            raise RuntimeError('GATEWAY_DOMAIN_SUPERVISOR_STILL_RUNNING_' + mode)


def prepare(root: Path, *, installation=False, base=None):
    """Installer creates or updates the stopped slot; normal start never repins."""
    from tools import mcel_onlyoffice_deployment as tool
    root = root.resolve()
    base = base or d.state_path()
    mode = installed_mode(root)
    if not mode:
        raise RuntimeError('MANAGED_INSTALLATION_RECORD_REQUIRED')
    spec = domain(mode)
    state = spec.state(base)
    shared = d.read_policy(base)
    if spec.name != 'primary' and shared and shared['mode'] == 'hardened' and mode in shared['roots']:
        raise RuntimeError('LEGACY_SHARED_GATEWAY_MIGRATION_REQUIRED')
    with tool.transition_lock(state):
        current = d.read_policy(state)
        if current and current['mode'] == 'hardened':
            if current['primary'] != mode or not same_path(current['roots'].get(mode, ''), root):
                if installation and spec.name == 'primary' and mode == 'unleashed':
                    fingerprint(root)
                    return {**current, 'pending_owner':mode}
                raise RuntimeError('GATEWAY_DOMAIN_OWNED_BY_ANOTHER_INSTALLATION')
            if current.get('gateway_domain') != spec.name:
                raise RuntimeError('LEGACY_SHARED_GATEWAY_MIGRATION_REQUIRED')
            if not installation:
                d.verify_source(current, root)
                return current
        elif current:
            raise RuntimeError('EXPLICIT_LEGACY_POLICY_REQUIRES_OPERATOR_TRANSITION')
        owner_stopped(root, mode)
        fp = fingerprint(root)
        # Pin the local document-server image, not the primary's deployment.
        # For a stopped installation refresh retain its previous image pin.
        image_tag = current.get('image_tag', 'latest') if current else 'latest'
        image = current['image_id'] if current else None
        # Installation does not require Docker to be running. Initial image
        # resolution is done by the normal start after runtime readiness.
        tool.prepare_secrets(state)
        policy = {'schema':1, 'mode':'hardened', 'gateway_domain':spec.name,
                  'primary':mode, 'roots':{mode:str(root)}, 'fingerprint':fp,
                  'image_tag':image_tag, 'image_id':image}
        tool.private_write(state, d.POLICY_NAME, policy)
        return policy


def pin_initial_image(state, root, policy):
    from tools import mcel_onlyoffice_deployment as tool
    if policy.get('image_id'):
        return policy
    with tool.transition_lock(state):
        current = d.read_policy(state)
        if current != policy:
            raise RuntimeError('GATEWAY_POLICY_CHANGED_DURING_START')
        if current.get('gateway_domain') not in ('primary','debug','safe'):
            raise RuntimeError('DOCUMENTSERVER_IMAGE_PIN_REQUIRED')
        owner_stopped(root, current['primary'])
        # Only fetch an absent image on first provisioning, never replace a
        # pinned image or retag an already present image.
        tag=current['image_tag']
        for ref in ('onlyoffice/documentserver:'+tag,'nginx:1.27-alpine'):
            present=subprocess.run(['docker','image','inspect',ref],capture_output=True,timeout=30)
            if present.returncode:
                print('MC GATEWAY fetching missing initial image '+ref,flush=True)
                subprocess.run(['docker','pull',ref],check=True)
        value = {**current, 'image_id':tool.image_id(tag)}
        tool.private_write(state, d.POLICY_NAME, value)
        return value


def migration_plan(base):
    current = d.read_policy(base)
    if not current or current['mode'] != 'hardened':
        return None, {'status':'NO_SHARED_HARDENED_POLICY', 'writes':False}
    owner = current['primary']
    others = sorted(set(current['roots']) - {owner})
    return current, {'status':'MIGRATION_REQUIRED' if others or not current.get('gateway_domain') else 'ALREADY_MIGRATED',
                     'primary':owner, 'primary_root':current['roots'][owner],
                     'detach':others, 'writes':False,
                     'preserve_primary_authority':True, 'secondary_refresh_required':others}


def migrate(base, *, apply=False):
    from tools import mcel_onlyoffice_deployment as tool
    current, plan = migration_plan(base)
    if not apply or plan['status'] != 'MIGRATION_REQUIRED':
        return plan
    with tool.transition_lock(base):
        if d.read_policy(base) != current:
            raise RuntimeError('GATEWAY_POLICY_CHANGED_DURING_MIGRATION')
        # Do not alter a live shared gateway or a live old secondary. No
        # process is terminated and no certificate/session data is edited.
        for mode, location in current['roots'].items():
            owner_stopped(Path(location), mode)
        owner = current['primary']
        root = Path(current['roots'][owner])
        if not (root/'main_computer/gateway_domains.py').is_file():
            raise RuntimeError('PRIMARY_ROOT_MUST_HAVE_RC03_SOURCE')
        if owner == 'dev':
            d.verify_source(current, root)
            fp = current['fingerprint']
        else:
            fp = fingerprint(root)
        backup = base / 'onlyoffice-deployment.pre-gateway-domains.json'
        if backup.exists():
            if read_record(backup) != current:
                raise RuntimeError('EXISTING_MIGRATION_BACKUP_MISMATCH')
        else:
            tool.private_write(base, backup.name, current)
        new = {**current, 'gateway_domain':'primary', 'roots':{owner:str(root)}, 'fingerprint':fp}
        tool.private_write(base, d.POLICY_NAME, new)
        return {**plan, 'status':'MIGRATED_START_PRIMARY_NORMALLY', 'writes':True, 'backup':str(backup)}


def select_primary(base, root, *, apply=False):
    """Explicit ownership handover; never switch a live primary or erase state."""
    from tools import mcel_onlyoffice_deployment as tool
    root=root.resolve()
    mode=installed_mode(root) or 'dev'
    if mode not in ('dev','unleashed'):
        raise RuntimeError('PRIMARY_OWNER_MODE_REQUIRED')
    current=d.read_policy(base)
    if not current or current.get('gateway_domain')!='primary':
        raise RuntimeError('PRIMARY_MIGRATION_REQUIRED')
    old=current['primary']; oldroot=Path(current['roots'][old])
    fp=fingerprint(root)
    plan={'status':'PRIMARY_SELECTION_READY','old':old,'new':mode,'root':str(root),'writes':False}
    if not apply: return plan
    with tool.transition_lock(base):
        if d.read_policy(base)!=current: raise RuntimeError('GATEWAY_POLICY_CHANGED_DURING_SELECTION')
        owner_stopped(oldroot,old)
        owner_stopped(root,mode)
        # Retain the old policy and all existing authority/session files.
        import uuid
        tool.private_write(base,'onlyoffice-deployment.previous-'+uuid.uuid4().hex+'.json',current)
        tool.private_write(base,d.POLICY_NAME,{**current,'primary':mode,'roots':{mode:str(root)},'fingerprint':fp})
        return {**plan,'status':'PRIMARY_SELECTED','writes':True}


def dedicated_compose(root, state, policy):
    """Derive a separate docs origin from the shipped hardened deployment assets.

    Preserve the incumbent configuration. Only known canonical host/port
    literals are rewritten; no secret is stored in the derived compose file.
    """
    from main_computer.auth_bootstrap import _private_folder, _replace_private
    spec = domain(policy['primary'])
    if spec.name == 'primary':
        raise RuntimeError('DEDICATED_DOCS_DOMAIN_REQUIRED')
    d.verify_source(policy, root)
    target = _private_folder(state/'docs-domain')
    for rel in ASSETS:
        if rel.endswith('.yml'):
            continue
        path = root / rel
        if not path.is_file():
            raise RuntimeError('HARDENED_DOCUMENTSERVER_ASSET_MISSING')
        out = target / Path(rel).relative_to('deploy')
        if out.parent != target:
            _private_folder(out.parent)
        text = path.read_text(encoding='utf-8')
        text = text.replace('onlyoffice.main-computer.localhost', spec.docs_host)
        for lane in ('debug','safe'):
            text = text.replace(lane+'.main-computer.localhost:8875',
                                lane+'.main-computer.localhost:'+str(domain(lane).gateway_port))
        _replace_private(out, text.encode())
    # Match the existing real hardened cutover's explicit bind mounts.
    pairs = [('onlyoffice-hardened-nginx.conf','/etc/nginx/conf.d/default.conf'),
             ('onlyoffice-editor-host.html','/etc/nginx/mc-editor/host.html'),
             ('onlyoffice-editor-host.js','/etc/nginx/mc-editor/host.js'),
             ('onlyoffice-workbook-capabilities.js','/etc/nginx/mc-editor/workbook-capabilities.js'),
             ('onlyoffice-workbook-plugin','/etc/nginx/mc-editor/workbook-plugin')]
    mounts = [(target/src,dest) for src,dest in pairs] + [
        (state/'tls-cert-localhost.pem','/etc/nginx/tls/cert.pem'),
        (state/'tls-key-localhost.pem','/etc/nginx/tls/key.pem')]
    for src,_ in mounts:
        if not src.exists():
            raise RuntimeError('HARDENED_DOCUMENTSERVER_MOUNT_MISSING')
    overlay = {'services':{'docs-https':{'image':'nginx:1.27-alpine','restart':'no',
        'depends_on':['onlyoffice'], 'ports':[f'127.0.0.1:{spec.docs_https_port}:443'],
        'volumes':[{'type':'bind','source':str(src.resolve()),'target':dst,'read_only':True} for src,dst in mounts]}}}
    path = target/'compose.json'
    _replace_private(path, (json.dumps(overlay,indent=2)+'\n').encode())
    return path


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('provision','migration','source-check','select-primary'))
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--apply', action='store_true')
    args = p.parse_args(argv)
    try:
        if args.action == 'source-check':
            missing=[rel for rel in FILES if not (args.root/rel).is_file()]
            if missing:
                for rel in missing: print('MC GATEWAY MISSING '+rel,flush=True)
                return 1
            print('MC GATEWAY SOURCE PASS files='+str(len(fingerprint(args.root))),flush=True)
        elif args.action == 'select-primary':
            print(json.dumps(select_primary(d.state_path(),args.root,apply=args.apply),indent=2))
        elif args.action == 'migration':
            print(json.dumps(migrate(d.state_path(), apply=args.apply), indent=2))
        else:
            if not args.apply:
                p.error('provision requires --apply')
            policy = prepare(args.root, installation=True)
            print('MC GATEWAY PRIMARY_SELECTION_REQUIRED' if policy.get('pending_owner') else 'MC GATEWAY DOMAIN PROVISIONED '+policy['gateway_domain'], flush=True)
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        message = str(exc)
        print('MC GATEWAY BLOCKED '+(message if re.fullmatch(r'[A-Za-z0-9_./-]+',message) else type(exc).__name__), file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
