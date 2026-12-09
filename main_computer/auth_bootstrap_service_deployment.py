"""Normal Windows deployment adapter for the certified HTTPS gateway.

The primary supervisor alone owns the listener. It reuses the tested gateway
and proof monitor, with a route map limited to registered installation roots.
"""
from __future__ import annotations

import argparse
import json
import re
import http.client
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

from main_computer import onlyoffice_deployment as deployment
from main_computer.auth_hostnames import APP_PORTS, HOSTS
from main_computer.gateway_domains import domain
from main_computer import auth_bootstrap_service as bootstrap
from main_computer.auth_bootstrap import (BACKEND_RETRY_CSP, BACKEND_RETRY_SECONDS,
    BootstrapAuthority, BootstrapHandler, BootstrapServer, COOKIE, SESSION_AGE, HOST,
    FIRST_INSTALL_NAME, FIRST_INSTALL_LANDING, FIRST_INSTALL_SCRIPT, FIRST_INSTALL_JS,
    FIRST_INSTALL_LAUNCH, FIRST_INSTALL_REDEEM, FirstInstallGrant)


class RegisteredHandler(BootstrapHandler):
    def _proxy(self, method):
        # Only successful application HTML and the gateway's own authenticated
        # recovery document may be framed. Other errors, login and APIs stay denied.
        from urllib.parse import urlsplit
        path = urlsplit(self.path).path
        self._application_proxy_get = (method == 'GET' and self._host_ok()
            and (path == '/applications' or path.startswith('/applications/')))
        try:
            return super()._proxy(method)
        finally:
            self._application_proxy_get = False

    def _send(self, code, payload=b'', *, kind='application/json; charset=utf-8',
              cookie=None, csp=None, retry_after=None):
        recovery = (code == 503 and retry_after == BACKEND_RETRY_SECONDS
                    and csp == BACKEND_RETRY_CSP)
        self._same_origin_frame = bool(getattr(self, '_application_proxy_get', False)
            and kind.split(';', 1)[0].strip().lower() == 'text/html' and cookie is None
            and ((code == 200 and csp is None) or recovery))
        if self._same_origin_frame:
            csp = (BACKEND_RETRY_CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
                   if recovery else "frame-ancestors 'self'")
        try:
            return super()._send(code, payload, kind=kind, cookie=cookie,
                                 csp=csp, retry_after=retry_after)
        finally:
            self._same_origin_frame = False

    def send_header(self, keyword, value):
        if (getattr(self, '_same_origin_frame', False)
                and keyword.lower() == 'x-frame-options' and value == 'DENY'):
            value = 'SAMEORIGIN'
        return super().send_header(keyword, value)

    def _host_ok(self):
        return (super()._host_ok() and self.headers.get('Host','') in
                {f'{HOSTS[lane]}:{self.server.server_port}' for lane in self.server.isolated_backend_ports})

    def _first_install_primary(self):
        return (self._host_ok() and len(self.headers.get_all('Host', [])) == 1
                and self.headers.get('Host') == f'{HOST}:{self.server.server_port}')

    def do_POST(self):
        from urllib.parse import urlsplit
        path = urlsplit(self.path).path
        if path not in (FIRST_INSTALL_LAUNCH, FIRST_INSTALL_REDEEM):
            return super().do_POST()
        if not self._first_install_primary() or not self._origin_ok():
            return self._json(403, {'ok':False,'error':'FIRST_INSTALL_ORIGIN_DENIED'})
        grant = getattr(self.server, 'first_install_grant', None)
        record = self._read_json()
        field = 'signature' if path == FIRST_INSTALL_LAUNCH else 'ticket'
        if not record or set(record) != {field}:
            return self._json(400, {'ok':False,'error':'FIRST_INSTALL_INVALID_REQUEST'})
        value = (grant.activate(record[field]) if path == FIRST_INSTALL_LAUNCH
                 else grant.redeem(record[field])) if grant else None
        if not value:
            return self._json(401, {'ok':False,'error':'FIRST_INSTALL_UNAVAILABLE'})
        if path == FIRST_INSTALL_LAUNCH:
            return self._json(200, {'ok':True,'ticket':value})
        return self._json(200, {'ok':True,'authenticated':True},
            cookie=f'{COOKIE}={value}; Max-Age={SESSION_AGE}; Path=/; Secure; HttpOnly; SameSite=Strict')

    def do_GET(self):
        # Handoff capabilities must never target a nonregistered lane.
        from urllib.parse import urlsplit, parse_qs
        url=urlsplit(self.path)
        if url.path in (FIRST_INSTALL_LANDING, FIRST_INSTALL_SCRIPT, FIRST_INSTALL_LAUNCH):
            if not self._first_install_primary():
                return self._json(403, {'ok':False,'error':'FIRST_INSTALL_ORIGIN_DENIED'})
            if url.path == FIRST_INSTALL_LAUNCH:
                grant = getattr(self.server, 'first_install_grant', None)
                nonce = grant.launch_challenge() if grant else None
                return self._json(200, {'ok':True,'nonce':nonce}) if nonce else self._json(404, {'ok':False})
            if url.path == FIRST_INSTALL_LANDING:
                return self._send(200, b'<!doctype html><title>Main Computer - Starting</title><script src="/auth/first-install.js" defer></script><p>Establishing session...</p>',
                    kind='text/html; charset=utf-8', csp="default-src 'none'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'")
            return self._send(200, FIRST_INSTALL_JS, kind='application/javascript; charset=utf-8', csp="default-src 'none'")
        if url.path.startswith('/auth/deployment/handoff/'):
            lane=url.path.rsplit('/',1)[-1]
            if (not self._host_ok() or lane not in self.server.isolated_backend_ports
                    or self.headers.get('Host','') != f'{HOSTS[os.environ["MAIN_COMPUTER_PRIMARY_OWNER"]]}:{self.server.server_port}'):
                self._json(403, {'ok':False,'error':'HANDOFF_UNREGISTERED_LANE'})
                return
            if not self._authorized():
                self._redirect_to_login(url.path)
                return
            self._redirect('/auth/handoff/start?target='+HOSTS[lane])
            return
        if url.path=='/auth/handoff/start':
            target=parse_qs(url.query).get('target',[''])[0]
            if target not in {HOSTS[lane] for lane in self.server.isolated_backend_ports}:
                self._json(403, {'ok':False,'error':'HANDOFF_UNREGISTERED_LANE'})
                return
        return super().do_GET()


def registered_server(state, routes, *, port=8875, clock=None, server_class=BootstrapServer):
    """The actual registered gateway constructor; fixtures use disposable ports."""
    _, cert, key = bootstrap.preflight(state=state, arm_first_install=True)
    authority = BootstrapAuthority(state)
    server = server_class(('127.0.0.1',port), authority, cert=cert, key=key,
                          isolated_backend_ports=routes)
    try:
        server.RequestHandlerClass = RegisteredHandler
        claim = authority.sessions.claim_first_install()
        server.first_install_grant = (FirstInstallGrant(authority, claim,
            **({'clock': clock} if clock is not None else {})) if claim else None)
        return server
    except BaseException:
        server.server_close()
        raise


def serve(root, state, policy):
    if deployment.lane_for(policy,root)!=policy['primary']:
        raise RuntimeError('SHARED_AUTH_PRIMARY_ONLY')
    deployment.verify_source(policy,root)
    routes={lane:APP_PORTS[lane] for lane in policy['roots']}
    with registered_server(state, routes, port=domain(policy['primary']).gateway_port) as server:
        authority=server.authority
        pid_file=root/bootstrap.PID_NAME
        pid_file.write_text(json.dumps({'pid':os.getpid(),'root':str(root),'service':'main_computer.auth_bootstrap_service'})+'\n',encoding='utf-8')
        stop=threading.Event()
        monitor=threading.Thread(target=bootstrap.monitor_proof_file,args=(authority,stop),daemon=True)
        monitor.start()
        def terminate(*_): threading.Thread(target=server.shutdown,daemon=True).start()
        previous={}
        for sig in (signal.SIGINT,signal.SIGTERM):
            try: previous[sig]=signal.signal(sig,terminate)
            except (OSError,ValueError): pass
        try:
            print('MC_AUTH_BOOTSTRAP READY registered-lanes='+','.join(routes),flush=True)
            server.serve_forever(poll_interval=.2)
        finally:
            stop.set();monitor.join(timeout=15)
            if server.first_install_grant:
                try:
                    server.first_install_grant.close()
                except (OSError, RuntimeError, ValueError) as exc:
                    # The durable claimed phase is still nonrenewable on restart.
                    print('MC_AUTH_BOOTSTRAP FIRST_INSTALL_CLEANUP_WARNING '+type(exc).__name__, flush=True)
            for sig,prior in previous.items():signal.signal(sig,prior)
            try:
                if json.loads(pid_file.read_text(encoding='utf-8')).get('pid')==os.getpid():pid_file.unlink()
            except (OSError,ValueError):pass


def first_install_url(state, *, port=8875):
    """Trusted local opener; no bearer in MC state, launcher arguments, or logs.

    The HTTPS connection validates the incumbent private certificate and signs
    a listener nonce with the existing ACL-protected authority. The signed
    launch is single-use, not an authentication session. Only the browser's
    subsequent ticket redemption may issue the ordinary cookie.
    """
    if not (state / FIRST_INSTALL_NAME).is_file():
        return None
    origin = f'https://{HOST}:{port}'
    cert = state / 'tls-cert-localhost.pem'
    def exchange(method, body=None):
        conn = bootstrap._LoopbackTLS(port, cert)
        try:
            headers = {'Host':f'{HOST}:{port}', 'Accept':'application/json'}
            if body is not None:
                headers.update({'Content-Type':'application/json','Origin':origin})
            conn.request(method, FIRST_INSTALL_LAUNCH, body=json.dumps(body).encode() if body is not None else None, headers=headers)
            response = conn.getresponse()
            payload = response.read(4097)
            if response.status != 200 or len(payload) > 4096:
                return None
            result = json.loads(payload)
            return result if isinstance(result, dict) and result.get('ok') is True else None
        finally:
            conn.close()
    try:
        challenge = exchange('GET')
        nonce = challenge.get('nonce') if challenge else None
        if not isinstance(nonce, str) or not re.fullmatch('[A-Za-z0-9_-]{43}', nonce):
            return None
        authority = BootstrapAuthority(state)
        result = exchange('POST', {'signature':FirstInstallGrant.launch_signature(authority.key, nonce)})
        ticket = result.get('ticket') if result else None
        if isinstance(ticket, str) and re.fullmatch('[A-Za-z0-9_-]{43}', ticket):
            return origin + FIRST_INSTALL_LANDING + '#' + ticket
    except (OSError, ValueError, RuntimeError, http.client.HTTPException) as exc:
        # Never print exception text: a future HTTP library could include a
        # credential-bearing request or response in an exception.
        print('MC_AUTH_BOOTSTRAP FIRST_INSTALL_LAUNCH_UNAVAILABLE '+type(exc).__name__, flush=True)
    return None


def open_browser(root,state,policy, *, first_install_only=False, port=8875):
    lane=deployment.lane_for(policy,root)
    deployment.verify_source(policy,root)
    if first_install_only and (lane != policy['primary'] or not (state / FIRST_INSTALL_NAME).is_file()):
        return
    bootstrap.recover_deleted_proof_locally(state)
    ready,detail=bootstrap.wait_for_probe(state=state,port=port,wait_seconds=45)
    if not ready: raise RuntimeError('SHARED_HTTPS_NOT_READY_'+detail)
    # Use the Windows default browser and its ordinary persistent profile.
    # .localhost is natively resolved by modern browsers.
    primary=HOSTS[policy['primary']]; host=HOSTS[lane]
    # The allowlisted handoff path redirects to primary login when no session
    # exists, then resumes the one-use handoff after authentication.
    url=(f'https://{primary}:{port}/auth/deployment/handoff/{lane}' if lane!=policy['primary']
         else f'https://{host}:{port}/auth/login?next=%2Fgraphical')
    if lane == policy['primary']:
        automatic = first_install_url(state, port=port)
        if automatic:
            url = automatic
        elif first_install_only:
            return
    os.startfile(url)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('command',choices=('run','open'))
    parser.add_argument('--first-install-only', action='store_true')
    opts=parser.parse_args(argv)
    try:
        root=opts.root.resolve();state=deployment.state_path(root);policy=deployment.read_policy(state)
        if not policy or policy['mode']!='hardened' or os.getenv('MAIN_COMPUTER_HARDENED_CANDIDATE')!='1':
            raise RuntimeError('HARDENED_DEPLOYMENT_REQUIRED')
        if opts.command=='run':serve(root,state,policy)
        else:open_browser(root,state,policy,first_install_only=opts.first_install_only, port=domain(policy['primary']).gateway_port)
        return 0
    except Exception as exc:
        print('MC_AUTH_DEPLOYMENT BLOCKED '+type(exc).__name__,file=sys.stderr,flush=True)
        return 1

if __name__=='__main__':raise SystemExit(main())
