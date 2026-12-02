"""Email-specific Coolify placement contract (CM01).

No deployment or persistent credential writes. The functions are usable by a
native configuration pane and by the operator harness. Deliberately independent
of SLH; the RFC client permits registered management origins using the SEH
HTTP/HTTPS convention while retaining strict unregistered URL handling.
"""
from __future__ import annotations

from main_computer.mcel_email_rfc import UUID, require, validated

SCHEMA = 'mcel.email.coolify-discovery.v1'


def _items(client, raw, key):
    """Project only UI-safe fields, refusing ambiguous or malformed inventory."""
    if isinstance(raw, dict):
        raw = raw.get(key, raw.get('data'))
    require(isinstance(raw, list), 'EMAIL_RFC_COOLIFY_INVENTORY_INVALID')
    rows = []
    seen = set()
    for item in raw:
        require(isinstance(item, dict), 'EMAIL_RFC_COOLIFY_INVENTORY_INVALID')
        uid = validated(item.get('uuid'), UUID, 'EMAIL_RFC_COOLIFY_INVENTORY_INVALID')
        name = item.get('name')
        require(isinstance(name, str) and 0 < len(name.strip()) <= 256
                and len(name) <= 256 and name.isprintable(),
                'EMAIL_RFC_COOLIFY_INVENTORY_INVALID')
        # Never project a reflected credential, even into an operator report.
        require(client.token not in uid and client.token not in name,
                'EMAIL_RFC_COOLIFY_INVENTORY_INVALID')
        require(uid not in seen, 'EMAIL_RFC_COOLIFY_INVENTORY_AMBIGUOUS')
        seen.add(uid)
        row = {'uuid': uid, 'name': name}
        if key == 'servers':
            for flag in ('is_reachable', 'is_usable'):
                value = item.get(flag)
                require(value is None or type(value) is bool,
                        'EMAIL_RFC_COOLIFY_INVENTORY_INVALID')
                row[flag] = value
        rows.append(row)
    return sorted(rows, key=lambda row: (row['name'].casefold(), row['uuid']))


def inventory(client):
    """Authenticated discovery, without requiring a server selection."""
    return {
        'servers': _items(client, client.request('GET', '/servers'), 'servers'),
        'projects': _items(client, client.request('GET', '/projects'), 'projects'),
    }


def select(rows, uid, kind):
    """Exact UUID, never infer placement from duplicate display names."""
    validated(uid, UUID, 'EMAIL_RFC_COOLIFY_CONTEXT_INVALID')
    matches = [row for row in rows if row['uuid'] == uid]
    require(len(matches) == 1, 'EMAIL_RFC_COOLIFY_' + kind + '_NOT_FOUND')
    return matches[0]


def environments(client, project_uuid, projects):
    select(projects, project_uuid, 'PROJECT')
    return _items(client, client.request('GET', '/projects/' + project_uuid + '/environments'),
                  'environments')


def verify_project(client, row):
    """Verify the selected project by UUID, matching SEH's placement read."""
    uid = validated(row['uuid'], UUID, 'EMAIL_RFC_COOLIFY_CONTEXT_INVALID')
    raw = client.request('GET', '/projects/' + uid)
    require(isinstance(raw, dict) and raw.get('uuid') == uid and
            raw.get('name') == row['name'], 'EMAIL_RFC_COOLIFY_PROJECT_UNVERIFIED')
    return row


def verify_server(client, row):
    """Verify selected server identity and usability without shell execution."""
    uid = validated(row['uuid'], UUID, 'EMAIL_RFC_COOLIFY_CONTEXT_INVALID')
    raw = client.request('GET', '/servers/' + uid)
    require(isinstance(raw, dict) and raw.get('uuid') == uid and
            raw.get('name') == row['name'], 'EMAIL_RFC_COOLIFY_SERVER_UNVERIFIED')
    for flag in ('is_usable', 'is_reachable'):
        require(raw.get(flag) is None or type(raw[flag]) is bool,
                'EMAIL_RFC_COOLIFY_SERVER_UNVERIFIED')
        require(row.get(flag) is not False and raw.get(flag) is not False,
                'EMAIL_RFC_COOLIFY_SERVER_UNUSABLE')
        settings = raw.get('settings')
        if isinstance(settings, dict):
            require(settings.get(flag) is None or type(settings[flag]) is bool,
                    'EMAIL_RFC_COOLIFY_SERVER_UNVERIFIED')
            require(settings.get(flag) is not False, 'EMAIL_RFC_COOLIFY_SERVER_UNUSABLE')
    return row


def discover(client, *, project_uuid=None, environment_uuid=None):
    """UI-shaped response; selected placement is revalidated on every call.

    Follow SEH's read-only placement contract. No arbitrary host-shell endpoint
    is assumed. Successful placement is not proof of terminal or deployment
    permissions; those remain separate lifecycle gates.
    """
    require(environment_uuid is None or project_uuid is not None,
            'EMAIL_RFC_COOLIFY_PROJECT_REQUIRED')
    if project_uuid is not None:
        validated(project_uuid, UUID, 'EMAIL_RFC_COOLIFY_CONTEXT_INVALID')
    if environment_uuid is not None:
        validated(environment_uuid, UUID, 'EMAIL_RFC_COOLIFY_CONTEXT_INVALID')
    result = {'schema': SCHEMA, 'ok': True, **inventory(client), 'environments': [],
              'selection': {}, 'authority': {'inventory': 'VERIFIED', 'terminal': 'NOT_REQUESTED'},
              'placement': 'NOT_SELECTED', 'deployment': 'NOT_REQUESTED'}
    selection = result['selection']
    if client.server is not None:
        server = select(result['servers'], client.server, 'SERVER')
        require(server['is_usable'] is not False and server['is_reachable'] is not False,
                'EMAIL_RFC_COOLIFY_SERVER_UNUSABLE')
        selection['server'] = server
    if project_uuid is not None:
        selection['project'] = verify_project(client, select(result['projects'], project_uuid, 'PROJECT'))
        result['environments'] = environments(client, project_uuid, result['projects'])
    if environment_uuid is not None:
        selection['environment'] = select(result['environments'], environment_uuid, 'ENVIRONMENT')
    if client.server is not None:
        verify_server(client, selection['server'])
    if set(selection) == {'server', 'project', 'environment'}:
        result['placement'] = 'VERIFIED'
    return result


def registered_controller(runtime_state_root, network, host, run_id):
    """Resolve a named infrastructure controller, never a copied SEH identity.

    Mother owns the verified source state. Email only consumes its existing
    reader and token resolution convention; neither SEH nor SLH is imported.
    Credentials are returned privately to the caller, not the UI/report.
    """
    import json
    import re
    from tools.mother.common.models import OperationIdentity
    from tools.mother.common.paths import MotherPaths
    from tools.mother.common.private_state import read_private_state
    from tools.fdb_control.common.privates import _resolve_token

    supported = ('mainnet', 'testnet', 'test', 'dev')
    require((network is None or network in supported) and
            isinstance(host, str) and re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}', host),
            'EMAIL_RFC_COOLIFY_CONTROLLER_INVALID')
    paths = MotherPaths(runtime_state_root=runtime_state_root).resolve_private_state_paths()
    op = OperationIdentity(operation_id='email-cm01-'+run_id,
                           request_id='email-cm01-'+run_id, network=network or 'mainnet',
                           operation_kind='MOTHER-OP-DIAGNOSE')
    try:
        verified = read_private_state(paths, operation=op)
        document = json.loads(verified.canonical_object_bytes.decode('utf-8'))
        networks = document['networks']
        if not isinstance(networks, dict):
            raise ValueError('invalid network registry')
    except Exception:
        require(False, 'EMAIL_RFC_COOLIFY_CONTROLLER_STATE_UNVERIFIED')

    # Mother verifies the whole private document, not just the operation's
    # network label. Search only network-controller registrations, never
    # SEH-owned copies. Explicit network selection is strictly scoped.
    matches = []
    for scope in (supported if network is None else (network,)):
        body = networks.get(scope, {})
        require(isinstance(body, dict), 'EMAIL_RFC_COOLIFY_CONTROLLER_STATE_UNVERIFIED')
        coolify = body.get('coolify', {})
        require(isinstance(coolify, dict), 'EMAIL_RFC_COOLIFY_CONTROLLER_STATE_UNVERIFIED')
        controllers = coolify.get('controllers', {})
        require(isinstance(controllers, dict), 'EMAIL_RFC_COOLIFY_CONTROLLER_STATE_UNVERIFIED')
        if host in controllers:
            matches.append((scope, controllers[host]))
    require(bool(matches), 'EMAIL_RFC_COOLIFY_CONTROLLER_NOT_FOUND')
    # Count disabled entries too: never silently switch to another network.
    require(len(matches) == 1, 'EMAIL_RFC_COOLIFY_CONTROLLER_NETWORK_AMBIGUOUS')
    resolved_network, raw = matches[0]
    require(isinstance(raw, dict), 'EMAIL_RFC_COOLIFY_CONTROLLER_INVALID')
    require(raw.get('enabled', True) is True, 'EMAIL_RFC_COOLIFY_CONTROLLER_DISABLED')
    url = next((raw[k] for k in ('url','coolify_url','api_url','base_url') if raw.get(k)), None)
    try:
        token, _ = _resolve_token(raw, 'email-source', base_dir=paths.identity_file.parent)
    except Exception:
        require(False, 'EMAIL_RFC_COOLIFY_TOKEN_UNAVAILABLE')
    require(bool(token), 'EMAIL_RFC_COOLIFY_TOKEN_UNAVAILABLE')
    hints = {k: raw[k] for k in ('server_uuid', 'project_uuid', 'environment_uuid',
                                 'server_name', 'project_name', 'project_name_hint',
                                 'environment_name') if raw.get(k)}
    return url, token, hints, verified.binding.generation, resolved_network
