"""CM01: verify a registered Coolify controller without deploying resources.

Example: python -m tools.mcel_email_coolify_acceptance --host coolify-b
No interactive credential or placement prompts. Mother is the source of
registered infrastructure credentials; Email owns the discovery and probe.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import secrets

from main_computer.mcel_email_rfc import Coolify, RFCError, require
from main_computer.mcel_email_coolify import discover, environments, select, registered_controller, verify_project, verify_server


def choose(rows, label, explicit=None, name=None):
    kind = label.upper()
    if explicit is not None:
        row = select(rows, explicit, kind)
        require(name is None or row['name'] == name,
                'EMAIL_RFC_COOLIFY_' + kind + '_SELECTION_MISMATCH')
        return row['uuid']
    if name is not None:
        rows = [row for row in rows if row['name'] == name]
    if label == 'server':
        rows = [row for row in rows if row.get('is_usable') is not False
                and row.get('is_reachable') is not False]
    require(bool(rows), 'EMAIL_RFC_COOLIFY_' + kind + '_EMPTY')
    require(len(rows) == 1, 'EMAIL_RFC_COOLIFY_' + kind + '_AMBIGUOUS')
    return rows[0]['uuid']


def selection_args(args, hints, kind, network=None):
    uid = getattr(args, kind+'_uuid')
    name = getattr(args, kind+'_name')
    # Explicit selectors are permitted for this non-mutating acceptance probe.
    # Otherwise prefer registered placement over guessing from inventory.
    if uid is not None or name is not None:
        return uid, name
    uid = hints.get(kind+'_uuid')
    name = hints.get(kind+'_name') or (hints.get('project_name_hint') if kind == 'project' else None)
    if uid is not None or name is not None:
        return uid, name
    # Match SEH prepare() placement defaults, without importing or modifying SEH.
    # CM01 only verifies existing placement; it must never create an environment.
    if kind == 'project':
        return None, 'My first project'
    if kind == 'environment':
        require(network in ('mainnet', 'testnet', 'test', 'dev'),
                'EMAIL_RFC_COOLIFY_CONTROLLER_INVALID')
        return None, f'{network}-hubs'
    return None, None


def campaign(args, url, token, hints, report):
    # The origin and token come exclusively from the verified Mother registry.
    # As in SEH, respect the operator's registered HTTP/HTTPS origin.
    client = Coolify(url, token, registered_controller=True)
    report['management_transport'] = client.management_transport
    report['stage'] = 'inventory'
    result = discover(client)
    report['inventory'] = result
    report['checks']['inventory'] = 'PASS'
    if args.inventory_only:
        report['stage'] = 'complete'
        return
    selectors = {kind: selection_args(args, hints, kind, report['network'])
                 for kind in ('server', 'project', 'environment')}
    report['placement_selectors'] = {kind: {'uuid': uid, 'name': name}
                                     for kind, (uid, name) in selectors.items()}
    report['stage'] = 'select-server-project'
    sid = choose(result['servers'], 'server', *selectors['server'])
    pid = choose(result['projects'], 'project', *selectors['project'])
    report['stage'] = 'GET /api/v1/projects/{uuid}'
    project = verify_project(client, select(result['projects'], pid, 'PROJECT'))
    report['stage'] = 'GET /api/v1/projects/{uuid}/environments'
    envs = environments(client, pid, result['projects'])
    report['environments'] = envs
    report['stage'] = 'select-environment'
    eid = choose(envs, 'environment', *selectors['environment'])
    report['stage'] = 'GET /api/v1/servers/{uuid}'
    server = verify_server(client, select(result['servers'], sid, 'SERVER'))
    report['selection'] = {'server': server, 'project': project,
                           'environment': select(envs, eid, 'ENVIRONMENT')}
    report['checks']['placement'] = 'PASS'
    report['stage'] = 'complete'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--host', required=True, help='Registered Coolify controller (e.g. coolify-b)')
    parser.add_argument('--network', choices=('mainnet','testnet','test','dev'),
                        help='Exact registry network; otherwise resolve unique host across networks')
    parser.add_argument('--runtime-state-root', type=Path, default=Path('runtime/state'))
    parser.add_argument('--inventory-only', action='store_true')
    for kind in ('server', 'project', 'environment'):
        parser.add_argument('--'+kind+'-uuid')
        parser.add_argument('--'+kind+'-name')
    args = parser.parse_args(argv)
    if not re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}', args.host):
        parser.error('--host must name a registered coolify-* controller')
    if args.inventory_only and any(getattr(args, k+'_'+v) is not None
                                  for k in ('server','project','environment') for v in ('uuid','name')):
        parser.error('inventory-only cannot select placement')
    tag = secrets.token_hex(12)
    report = {'schema': 'mcel.email.coolify-acceptance.v1', 'run_id': tag,
              'network': None, 'requested_network': args.network, 'controller': args.host,
              'scope': 'inventory-only' if args.inventory_only else 'discovery-and-placement',
              'status': 'INCOMPLETE', 'checks': {}, 'deployment': 'NOT_REQUESTED',
              'remote_resource_mutations': False, 'terminal_authority': 'NOT_CERTIFIED',
              'deployment_authority': 'NOT_CERTIFIED', 'stage': 'registered-controller'}
    path = Path.cwd() / 'runtime' / 'reports' / 'mcel_email_coolify_acceptance' / tag / 'report.json'
    try:
        url, token, hints, generation, network = registered_controller(
            args.runtime_state_root, args.network, args.host, tag)
        report['network'] = network
        print('CM01 controller', args.host, 'network', network, flush=True)
        report['controller_generation'] = generation
        report['checks']['registered-controller'] = 'PASS'
        campaign(args, url, token, hints, report)
        report['status'] = 'PASS'
    except (Exception, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, RFCError) else ''
        report['error'] = code if re.fullmatch(r'EMAIL_RFC_[A-Z0-9_]{1,140}', code) else type(exc).__name__
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)
    for key, value in report['checks'].items():
        print('CM01', key, value)
    print('CM01', report['status'], report.get('error', ''))
    if report['status'] != 'PASS':
        print('CM01 failed-stage', report['stage'])
    if report.get('error') == 'EMAIL_RFC_COOLIFY_CONTROLLER_NETWORK_AMBIGUOUS':
        print('Specify --network mainnet|testnet|test|dev to disambiguate the controller.')
    print('REPORT', path)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
