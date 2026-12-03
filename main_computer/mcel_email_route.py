"""MCEL mail operations are admitted exclusively through hardened MC ingress."""
from http import HTTPStatus
import time
from main_computer.mcel_email_profile import ms

from main_computer import gofer_service, mcel_email_public_accounts, mcel_email_read_jobs
from main_computer.hardened_ingress import enabled


def handle_email(handler):
    entered = time.monotonic()
    handler._email_quiet_poll = False
    # ViewportHandler.do_POST has already verified the gateway's body-bound
    # assertion when hardened ingress is enabled. Legacy loopback is NOT auth.
    if not enabled() or getattr(handler.server,'mc_gateway_verifier',None) is None:
        handler._send_json({'ok':False,'error':'EMAIL_REQUIRES_AUTHENTICATED_HTTPS_GATEWAY'},HTTPStatus.FORBIDDEN)
        return
    host=handler.headers.get('Host','')
    if (handler.headers.get('Origin')!='http://'+host
            or handler.headers.get('Sec-Fetch-Site','') not in ('','same-origin','none')
            or handler.headers.get('Content-Type','').split(';')[0].strip()!='application/json'):
        handler._send_json({'ok':False,'error':'EMAIL_ORIGIN_DENIED'},HTTPStatus.FORBIDDEN)
        return
    try:
        length = int(handler.headers.get('Content-Length','0'))
        if not 0 < length <= 2_000_000:
            raise ValueError('INVALID_REQUEST_SIZE')
        payload=handler._read_json()
        if not isinstance(payload,dict): raise ValueError('INVALID_EMAIL_REQUEST')
        action=payload.get('action')
        if length > 150000 and not (action=='send' and isinstance(payload.get('attachments'),list) and payload['attachments']):
            raise ValueError('INVALID_REQUEST_SIZE')
        parsed = time.monotonic() if payload.get('profile') is True else None
        if action!='read-poll':
            handler.server.signal('http-request',method='POST',path='/api/applications/email',email_classified=True)
        if action in ('read-start','read-poll'):
            owner=getattr(handler,'mc_email_owner',None)
            if not owner:
                handler._send_json({'ok':False,'error':'EMAIL_REQUIRES_AUTHENTICATED_HTTPS_GATEWAY'},HTTPStatus.FORBIDDEN)
                return
            result=mcel_email_read_jobs.operation(handler.server.debug_root,payload,owner=owner)
        elif isinstance(action,str) and action.startswith('rfc-'):
            from main_computer import mcel_email_rfc
            owner=getattr(handler,'mc_email_owner',None)
            if not owner:
                handler._send_json({'ok':False,'error':'EMAIL_REQUIRES_AUTHENTICATED_HTTPS_GATEWAY'},HTTPStatus.FORBIDDEN)
                return
            if action.startswith('rfc-cm05-'):
                from main_computer import mcel_email_credentials as credentials
                try:
                    result=credentials.operation(handler.server.debug_root,payload,owner)
                except Exception as exc:
                    from main_computer.mcel_email_managed_servers import safe_error
                    raise gofer_service.GoferError(safe_error(exc)) from None
            elif action.startswith('rfc-cm03-'):
                from main_computer import mcel_email_managed_servers as managed
                try:
                    result=managed.operation(handler.server.debug_root,payload,owner)
                except Exception as exc:
                    raise gofer_service.GoferError(managed.safe_error(exc)) from None
            else:
                result=mcel_email_rfc.operation(handler.server.debug_root,payload,owner)
        else:
            result=mcel_email_public_accounts.operation(handler.server.debug_root,payload)
        # Only routine, successful polls with no provider failure are quiet.
        handler._email_quiet_poll = action=='read-poll' and result.get('ok') is True and not result.get('errors')
        if parsed is not None and action in ('read-start','read-poll') and 'profile' in result:
            result['profile'].update(route_parse_ms=ms(parsed-entered), route_operation_ms=ms(time.monotonic()-parsed))
        handler._send_json(result)
    except ValueError:
        handler._send_json({'ok':False,'error':'INVALID_EMAIL_REQUEST'},HTTPStatus.BAD_REQUEST)
    except gofer_service.GoferError as exc:
        # GoferError messages are closed, static codes; never include provider
        # response bodies, credentials, mailbox content or exception traces.
        handler._send_json({'ok':False,'error':str(exc)},HTTPStatus.SERVICE_UNAVAILABLE)
    except (OSError,KeyError,TypeError,RuntimeError):
        handler._send_json({'ok':False,'error':'GOFER_SERVICE_UNAVAILABLE'},HTTPStatus.SERVICE_UNAVAILABLE)
