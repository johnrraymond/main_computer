"""Shared fixed-route contract; execution is supplied by the loopback LMS.

Importing this module never imports the local deployment manager or tools.
"""
from __future__ import annotations

_LOCAL = '/v1/local/seh/deployment'
_DIRECT = '/v1/org/admin/seh/deployment'


class SEHManagementRefused(ValueError):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code, self.status = code, status


def management_request(manager, method: str,
                       path: str, body: dict) -> dict:
    """Same backend contract on local and directly authenticated ORG-SLH.

    The SEH-restricted HTTPS listener must NEVER call this router.
    """
    suffix = None
    for prefix in (_LOCAL, _DIRECT):
        if path == prefix or path.startswith(prefix + '/'):
            suffix = path[len(prefix):]
            break
    if suffix is None:
        raise SEHManagementRefused('SEH_MANAGEMENT_ROUTE_NOT_FOUND', 404)
    dispatch = {
        ('GET', ''): manager.inspect,
        ('POST', '/controllers'): manager.register,
        ('POST', '/selection'): manager.select,
        ('POST', '/harness'): manager.harness,
    }
    if method == 'GET' and suffix == '/operations':
        if body:
            raise SEHManagementRefused('INVALID_SEH_MANAGEMENT_REQUEST',400)
        return manager.operation_snapshot()
    if method == 'POST' and suffix.startswith('/operations/') and suffix.endswith('/cancel'):
        if body:
            raise SEHManagementRefused('INVALID_SEH_MANAGEMENT_REQUEST',400)
        return manager.cancel_operation(suffix[len('/operations/'):-len('/cancel')])
    if method == 'GET' and suffix.startswith('/operations/'):
        if body:
            raise SEHManagementRefused('INVALID_SEH_MANAGEMENT_REQUEST',400)
        return manager.operation_status(suffix[len('/operations/'):])
    operation = dispatch.get((method, suffix))
    if operation is None:
        raise SEHManagementRefused('SEH_MANAGEMENT_ROUTE_NOT_FOUND', 404)
    return operation(body)
