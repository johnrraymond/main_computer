"""Keep deployment executors out of the resident organization-service closure."""
from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ENTRY = 'main_computer.slh.organization_service'
OPERATOR_ONLY = {
    'tools.seh_control.git_deployment',
    'tools.coolify_hub_service',
    'tools.seh_control.commands',
    'tools.seh_control.dns_probe',
    'tools.slh_seh_connector',
    'tools.seh_harness',
    'main_computer.slh.organization_controller',
    'main_computer.slh.local_service',
    'main_computer.slh.seh_deployment_management',
}


def _static_closure(entry):
    """Conservative imports, including function-local imports and packages.

    The desktop root's documented lazy __getattr__ is not a runtime import
    edge; otherwise this walk does not discard conditional imports.
    """
    index = {}
    for directory in ('main_computer', 'tools'):
        for path in (ROOT / directory).rglob('*.py'):
            rel = path.relative_to(ROOT).as_posix()
            name = rel[:-3].replace('/', '.').removesuffix('.__init__')
            index[name] = path
    seen, queue = set(), [entry]
    while queue:
        name = queue.pop()
        if name in seen or name not in index:
            continue
        seen.add(name)
        path = index[name]
        parts = name.split('.')
        queue.extend('.'.join(parts[:i]) for i in range(1, len(parts)))
        tree = ast.parse(path.read_text(encoding='utf-8-sig'), filename=str(path))
        if name == 'main_computer':
            tree.body = [node for node in tree.body
                         if not (isinstance(node, ast.FunctionDef) and node.name == '__getattr__')]
        package = name if path.name == '__init__.py' else name.rpartition('.')[0]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                queue.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    parent = package.split('.')
                    if node.level > len(parent):
                        continue
                    base = '.'.join(parent[:len(parent)-node.level+1] +
                                    ([node.module] if node.module else []))
                else:
                    base = node.module or ''
                queue.append(base)
                queue.extend(base + '.' + alias.name for alias in node.names)
    return seen


def test_organization_runtime_does_not_link_operator_executors():
    closure = _static_closure(ENTRY)
    assert not (OPERATOR_ONLY & closure), sorted(OPERATOR_ONLY & closure)
    assert not {name for name in closure if name == 'tools.fdb_control'
                or name.startswith('tools.fdb_control.')}
    assert {'tools.seh_control.runtime_authority',
            'tools.seh_control.identity',
            'tools.seh_control.deployment_state',
            'tools.coolify_client',
            'tools.coolify_credentials',
            'main_computer.slh.seh_lms_ipc',
            'main_computer.slh.seh_service_identity'} <= closure


def test_operator_authority_uses_shared_verification_and_transport():
    from tools import coolify_client, coolify_hub_service
    from tools.seh_control import git_deployment, runtime_authority, dns_probe, hostname
    from tools import slh_seh_connector
    from main_computer.slh import seh_service_identity, local_service, local_status
    from main_computer.slh import seh_deployment_management, seh_management_api

    for name in ('SEHGitError', 'SEHRemoteUnreachable', '_canonical_selection',
                 '_operational_binding', '_registered_application',
                 '_verify_canonical_source', '_verify_application_placement',
                 '_trust_snapshot', '_diagnostic_env_value'):
        assert getattr(git_deployment, name) is getattr(runtime_authority, name)
    assert coolify_hub_service.CoolifyClient is coolify_client.CoolifyClient
    assert coolify_hub_service.CoolifyResponse is coolify_client.CoolifyResponse
    assert coolify_hub_service.CoolifyHubDeployError is coolify_client.CoolifyHubDeployError
    assert dns_probe.domain_hosts is hostname.domain_hosts
    assert slh_seh_connector.service_identity is seh_service_identity.service_identity
    assert local_service.local_status is local_status.local_status
    assert seh_deployment_management.management_request is seh_management_api.management_request
    assert seh_deployment_management.SEHManagementRefused is seh_management_api.SEHManagementRefused
