"""MCEL mail operations are admitted exclusively through hardened MC ingress."""
from http import HTTPStatus

from main_computer import gofer_service, mcel_email_public_accounts, mcel_email_read_jobs
from main_computer.hardened_ingress import enabled


def handle_email(handler):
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
        if not 0 < int(handler.headers.get('Content-Length','0')) <= 150000:
            raise ValueError('INVALID_REQUEST_SIZE')
        payload=handler._read_json()
        if not isinstance(payload,dict): raise ValueError('INVALID_EMAIL_REQUEST')
        if payload.get('action') in ('read-start','read-poll'):
            owner=getattr(handler,'mc_email_owner',None)
            if not owner:
                handler._send_json({'ok':False,'error':'EMAIL_REQUIRES_AUTHENTICATED_HTTPS_GATEWAY'},HTTPStatus.FORBIDDEN)
                return
            result=mcel_email_read_jobs.operation(handler.server.debug_root,payload,owner=owner)
        else:
            result=mcel_email_public_accounts.operation(handler.server.debug_root,payload)
        handler._send_json(result)
    except ValueError:
        handler._send_json({'ok':False,'error':'INVALID_EMAIL_REQUEST'},HTTPStatus.BAD_REQUEST)
    except gofer_service.GoferError as exc:
        # GoferError messages are closed, static codes; never include provider
        # response bodies, credentials, mailbox content or exception traces.
        handler._send_json({'ok':False,'error':str(exc)},HTTPStatus.SERVICE_UNAVAILABLE)
    except (OSError,KeyError,TypeError,RuntimeError):
        handler._send_json({'ok':False,'error':'GOFER_SERVICE_UNAVAILABLE'},HTTPStatus.SERVICE_UNAVAILABLE)
