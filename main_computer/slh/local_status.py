"""Local status presentation, independent of the LMS listener and controller."""
from __future__ import annotations
from .authority import SLHAuthority, SLHError
from .organization_state import OrganizationConfigError, organization_status, read_config
from .ports import DEFAULT_SLH_API_HOST


def local_status(authority: SLHAuthority, port: int, controller=None) -> dict:
    # Deployment/activation can hold controller._lock through remote I/O.
    # This read-only endpoint must not reacquire that mutation lock merely to
    # decide whether to consult the live controller status. Configuration is
    # committed using atomic replace, so reading it needs no controller lock.
    organization = organization_status(authority.directory)
    if controller is not None and authority.initialized():
        try:
            enabled = read_config(controller.directory)['enabled']
        except OrganizationConfigError as exc:
            # Preserve the original controller.config() failure contract.
            raise SLHError('ORGANIZATION_CONFIG_ERROR', 409) from exc
        if enabled:
            organization = controller.status()
    return {
        'schema': 'main-computer.slh-local-status.v1',
        'local_service': {'state': 'running', 'binding': 'loopback',
                          'host': DEFAULT_SLH_API_HOST, 'port': port},
        'initialization': authority.status(),
        'administrator_enrollment': authority.administrator_enrollment_status(),
        'organization_service': organization,
    }
