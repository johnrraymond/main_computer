"""Resident LMS adapters; never linked into the native organization listener."""
from .api import SLHAPI
from .authority import SLHError
from .seh_management_api import management_request, SEHManagementRefused


def organization_control_request(c, op, b, token):
    if op=='local_services':return {'organization_service':c.status(),'local_service':'running'}
    if op=='local_org_config':return c.config()
    if op=='local_org_configure':return c.configure(b)
    if op=='local_org_reconfigure_enable':return c.reconfigure_and_enable(b)
    if op=='local_org_enable':return c.enable()
    if op=='local_org_disable':return c.disable()
    if op=='local_org_stop':return c.stop()
    if op=='local_org_restart':return c.restart()
    if op=='local_seh_activate':return c.activate_seh(
        execute=b.get('execute') is True,
        expected_generation=b.get('approve_generation'), token=token)
    if op=='local_seh_status':return c.seh_status()
    if op=='local_seh_disconnect':
        if b:
            raise SLHError('INVALID_SEH_CONNECTION_OPERATION', 400)
        return c.disconnect_seh()
    raise SLHError('ENDPOINT_NOT_FOUND',404)


def deployment_request(manager, method, path, body):
    try:
        return management_request(manager, method, path, body)
    except SEHManagementRefused as exc:
        raise SLHError(exc.code, exc.status) from None


class ResidentSLHAPI(SLHAPI):
    """Wire the local-only control providers without importing them in SLHAPI."""
    def __init__(self, authority, *, organization_controller=None,
                 seh_deployment_manager=None, **kwargs):
        local_control_provider = None if organization_controller is None else (
            lambda op, body, token: organization_control_request(organization_controller, op, body, token))
        deployment_provider = None if seh_deployment_manager is None else (
            lambda method, path, body: deployment_request(seh_deployment_manager, method, path, body))
        super().__init__(authority, local_control_provider=local_control_provider,
                         deployment_provider=deployment_provider, **kwargs)
