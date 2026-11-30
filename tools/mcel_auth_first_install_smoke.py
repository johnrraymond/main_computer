"""Production first-install authentication, on disposable state and HTTPS ports.

Runs the real preflight, registered gateway and Windows browser opener (the
OS dispatch is intercepted so no production-host cookie enters the user's
normal browser profile). Playwright uses a disposable pinned-TLS profile.
No live gateway, Windows trust store, production AAA or sessions are touched.
"""
from __future__ import annotations
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import shutil
import tempfile
import threading
import time
from urllib.parse import urlsplit
from unittest.mock import patch
import uuid


def _preflight_process(state, root, pipe):
    from main_computer import auth_bootstrap_service as bootstrap
    try:
        with patch.object(bootstrap, 'ensure_windows_user_trust'):
            code = bootstrap.main(['--root',str(root),'--state-dir',str(state),'preflight'])
        pipe.send(code == 0)
    except BaseException:
        pipe.send(False)
    finally:
        pipe.close()


def _gateway_process(state, pipe):
    from main_computer import auth_bootstrap_service as bootstrap
    from main_computer.auth_bootstrap_service_deployment import registered_server
    from tools.mcel_auth_bootstrap_smoke import FixtureBootstrapServer
    try:
        with patch.object(bootstrap, 'ensure_windows_user_trust'):
            server = registered_server(state, {'dev':None,'debug':None},
                                       port=0, server_class=FixtureBootstrapServer)
        with server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            pipe.send(server.server_port)
            try:
                pipe.recv()
            finally:
                server.shutdown(); thread.join(10)
                if server.first_install_grant:
                    server.first_install_grant.close()
    finally:
        pipe.close()


def _opener_process(state, root, port, pipe, first_only):
    from main_computer.auth_bootstrap_service_deployment import open_browser
    try:
        policy = {'primary':'dev','roots':{'dev':str(root)},
                  'fingerprint':{'fixture.txt':hashlib.sha256(b'fixture').hexdigest()}}
        urls = []
        with patch.object(os, 'startfile', side_effect=urls.append, create=True):
            open_browser(root,state,policy,port=port,first_install_only=first_only)
        # Private in-memory pipe only. No URL or ticket in stdout/report/files.
        pipe.send(urls)
    except BaseException:
        pipe.send(None)
    finally:
        pipe.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args(argv)
    os.environ['MAIN_COMPUTER_HARDENED_CANDIDATE'] = '1'
    os.environ['MAIN_COMPUTER_PRIMARY_OWNER'] = 'dev'
    from main_computer.auth_bootstrap import (COOKIE, HOST, AUTHORITY_NAME,
        FIRST_INSTALL_NAME, FIRST_INSTALL_GRACE as GRACE,
        FIRST_INSTALL_LAUNCH_AGE, FIRST_INSTALL_LAUNCH as LAUNCH,
        FIRST_INSTALL_LANDING as LANDING, FIRST_INSTALL_REDEEM as REDEEM,
        BootstrapAuthority, FirstInstallGrant, proof_file_path, provision)
    from main_computer import auth_bootstrap_service as bootstrap
    from main_computer.auth_bootstrap_service_deployment import (registered_server,
        first_install_url)
    from main_computer.auth_hostnames import HOSTS
    from tools.mcel_auth_bootstrap_smoke import FixtureBootstrapServer, request, signed
    prefix = 'MC_AUTH_FIRST_INSTALL_SMOKE'
    checks = {}
    ctx = multiprocessing.get_context('spawn')

    def check(name, condition):
        checks[name] = 'PASS' if condition else 'FAIL'
        print(f'{prefix} {name} {checks[name]}', flush=True)
        if not condition:
            raise AssertionError(name)

    def prepare(state):
        return provision(state,arm_first_install=True)

    class SmokeServer(FixtureBootstrapServer):
        def handle_error(self, request, client_address):
            import sys
            if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
                return
            super().handle_error(request, client_address)

    @contextmanager
    def running(state, clock=time.monotonic, *, clean=True):
        with patch.object(bootstrap, 'ensure_windows_user_trust'):
            server = registered_server(state, {'dev':None,'debug':None},port=0,
                                      clock=clock,server_class=SmokeServer)
        with server:
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                yield server.server_port,state/'tls-cert-localhost.pem'
            finally:
                server.shutdown();thread.join(10)
                if clean and server.first_install_grant:
                    server.first_install_grant.close()

    def child(target, *args):
        recv, send = ctx.Pipe(duplex=False)
        proc = ctx.Process(target=target,args=(*args,send))
        proc.start();send.close()
        try:
            if not recv.poll(180):
                raise TimeoutError('DISPOSABLE_CHILD_TIMEOUT')
            result = recv.recv()
            proc.join(20)
            if proc.exitcode != 0:
                raise RuntimeError('DISPOSABLE_CHILD_FAILED')
            return result
        finally:
            recv.close()
            if proc.is_alive():
                proc.terminate();proc.join(10)

    def opener(state, root, port, first_only):
        recv,send = ctx.Pipe(duplex=False)
        proc=ctx.Process(target=_opener_process,args=(state,root,port,send,first_only))
        proc.start();send.close()
        try:
            if not recv.poll(180):
                raise TimeoutError('OPENER_TIMEOUT')
            urls=recv.recv();proc.join(20)
            if proc.exitcode != 0 or urls is None:
                raise RuntimeError('OPENER_FAILED')
            return urls
        finally:
            recv.close()
            if proc.is_alive():
                proc.terminate();proc.join(10)

    @contextmanager
    def process_gateway(state, *, crash=False):
        parent, remote=ctx.Pipe()
        proc=ctx.Process(target=_gateway_process,args=(state,remote))
        proc.start();remote.close()
        try:
            if not parent.poll(180):
                raise TimeoutError('GATEWAY_TIMEOUT')
            port=parent.recv()
            yield port,state/'tls-cert-localhost.pem'
        finally:
            if proc.is_alive():
                if crash:
                    proc.terminate()
                else:
                    try: parent.send('stop')
                    except (OSError,EOFError): pass
                proc.join(30)
            parent.close()
            if proc.is_alive():
                proc.terminate();proc.join(10)
            if not crash and proc.exitcode != 0:
                raise RuntimeError('GATEWAY_FAILED')

    def ticket_for(state,port):
        url=first_install_url(state,port=port)
        return urlsplit(url).fragment if url else None
    def redeem(port,cert,ticket,**kw):
        return request(port,cert,'POST',REDEEM,body={'ticket':ticket},**kw)
    def cookie(headers):
        return headers.get('Set-Cookie','').split(';')[0]
    def authenticated(port,cert,value=''):
        status,body,_=request(port,cert,'GET','/api/auth/bootstrap/session',cookie=value)
        return status==200 and body.get('authenticated') is True
    def manual(port,cert,proof):
        status,challenge,_=request(port,cert,'GET','/api/auth/bootstrap/challenge')
        assert status==200
        status,_,headers=request(port,cert,'POST','/api/auth/bootstrap/verify',body={
            'challenge_id':challenge['challenge_id'],'signature':signed(proof,challenge)})
        return status,cookie(headers)

    try:
        with tempfile.TemporaryDirectory(prefix='mc-first-install-live-path-') as temp:
            base=Path(temp); root=base/'checkout'; root.mkdir(); (root/'fixture.txt').write_bytes(b'fixture')
            state=base/'race'
            check('separate-startup-preflight',child(_preflight_process,state,root))
            proof=proof_file_path(state); marker=state/FIRST_INSTALL_NAME
            check('fresh-install-provisions-AAA-and-authority',proof.is_file() and (state/AUTHORITY_NAME).is_file() and json.loads(marker.read_text())['phase']=='pending')
            # Repeated provisioning cannot reset or replace the initial eligibility.
            saved=marker.read_bytes();prepare(state)
            check('repeat-preflight-preserves-original-eligibility',marker.read_bytes()==saved)
            with process_gateway(state) as (port,cert):
                check('real-https-readiness',bootstrap.wait_for_probe(state=state,port=port,wait_seconds=10)[0])
                check('unrelated-first-navigation-denied',request(port,cert,'GET','/graphical')[0]==303)
                check('protected-api-remains-denied',request(port,cert,'GET','/api/unprotected')[0]==401)
                check('readiness-does-not-claim-session',not authenticated(port,cert))
                check('pre-launch-ticket-denied',redeem(port,cert,secrets.token_urlsafe(32))[0]==401)
                status,challenge,_=request(port,cert,'GET',LAUNCH)
                check('launch-nonce-not-a-session',status==200 and not authenticated(port,cert))
                check('unsigned-launch-denied',request(port,cert,'POST',LAUNCH,body={'signature':'0'*64})[0]==401)
                signature=FirstInstallGrant.launch_signature(BootstrapAuthority(state).key,challenge['nonce'])
                check('hostile-launch-origin-denied',request(port,cert,'POST',LAUNCH,body={'signature':signature},origin='https://attacker.invalid')[0]==403)
                debug=f'{HOSTS["debug"]}:{port}'
                check('secondary-launch-denied',request(port,cert,'POST',LAUNCH,body={'signature':signature},host=debug,origin='https://'+debug)[0]==403)
                urls=opener(state,root,port,True)
                check('separate-opener-produces-single-default-browser-dispatch',len(urls)==1 and urlsplit(urls[0]).path==LANDING)
                ticket=urlsplit(urls[0]).fragment
                check('signed-launch-replay-denied',request(port,cert,'POST',LAUNCH,body={'signature':signature})[0]==401)
                check('launch-does-not-issue-cookie',not authenticated(port,cert))
                check('wrong-ticket-denied',redeem(port,cert,secrets.token_urlsafe(32))[0]==401)
                check('hostile-origin-denied',redeem(port,cert,ticket,origin='https://attacker.invalid')[0]==403)
                check('wrong-host-denied',redeem(port,cert,ticket,host='127.0.0.1')[0]==403)
                check('other-registered-lane-denied',redeem(port,cert,ticket,host=debug,origin='https://'+debug)[0]==403)
                check('no-launch-secret-on-disk',all(x not in marker.read_text() for x in (ticket,signature,challenge['nonce'])))
                barrier=threading.Barrier(2)
                def compete(_):
                    barrier.wait(timeout=10)
                    return redeem(port,cert,ticket)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results=list(pool.map(compete,range(2)))
                check('concurrent-redemption-exactly-one-winner',sorted(x[0] for x in results)==[200,401])
                winner=next(x for x in results if x[0]==200)
                session=cookie(winner[2]);attrs=winner[2].get('Set-Cookie','')
                check('ordinary-secure-persistent-cookie',session.startswith(COOKIE+'=') and 'Secure; HttpOnly; SameSite=Strict' in attrs and 'Max-Age=' in attrs and 'Domain=' not in attrs)
                check('session-authorized-by-incumbent',authenticated(port,cert,session))
                check('protected-shell-authorized',request(port,cert,'GET','/graphical',cookie=session)[0]==200)
                check('replay-denied',redeem(port,cert,ticket)[0]==401)
                db=(state/'sessions.json').read_text()
                check('no-bearer-stored-in-session-database',ticket not in db and session.split('=',1)[1] not in db)
                check('first-install-marker-consumed',not marker.exists())
                check('normal-start-does-not-open-another-browser',opener(state,root,port,True)==[])
            with process_gateway(state) as (port,cert):
                check('normal-restart-no-new-grant',request(port,cert,'GET',LAUNCH)[0]==404)
                check('server-restart-session-persists',authenticated(port,cert,session))
                check('server-restart-replay-denied',redeem(port,cert,ticket)[0]==401)
                check('explicit-normal-browser-launch-unchanged',opener(state,root,port,False)==[f'https://{HOST}:{port}/auth/login?next=%2Fgraphical'])
                check('logout-succeeds',request(port,cert,'POST','/api/auth/bootstrap/logout',body={},cookie=session)[0]==200)
                check('logout-no-automatic-reauthentication',not authenticated(port,cert,session) and ticket_for(state,port) is None)
                status,recovered=manual(port,cert,proof)
                check('normal-AAA-login-still-works',status==200 and authenticated(port,cert,recovered))
                proof.unlink()
                check('AAA-deletion-revokes-and-reissues',not authenticated(port,cert,recovered) and proof.is_file())
                check('AAA-deletion-no-new-grant',ticket_for(state,port) is None)
            proof.unlink();prepare(state)
            check('startup-with-deleted-AAA-not-fresh',not marker.exists() and proof.is_file())

            state=base/'expiry';prepare(state);tick=[100.0]
            with running(state,lambda:tick[0]) as (port,cert):
                tick[0]+=GRACE+1 # startup can exceed the browser's 60s window
                ticket=ticket_for(state,port)
                check('slow-start-does-not-consume-browser-grace',bool(ticket))
                tick[0]+=GRACE
                check('grace-expiration-boundary-denied',redeem(port,cert,ticket)[0]==401)
                check('expired-grant-falls-back-to-AAA',manual(port,cert,proof_file_path(state))[0]==200)
            with running(state) as (port,cert):
                check('expired-grant-not-renewed',ticket_for(state,port) is None)
            state=base/'launch-expiry';prepare(state);tick=[100.0]
            with running(state,lambda:tick[0]) as (port,cert):
                tick[0]+=FIRST_INSTALL_LAUNCH_AGE
                check('unactivated-launch-window-expires',ticket_for(state,port) is None and request(port,cert,'GET',LAUNCH)[0]==404)
            state=base/'abandoned';prepare(state)
            with process_gateway(state,crash=True) as (port,cert):
                ticket=ticket_for(state,port)
                check('abandoned-grant-issued-before-crash',bool(ticket))
            with process_gateway(state) as (port,cert):
                check('unclaimed-grant-dies-on-process-restart',ticket_for(state,port) is None and redeem(port,cert,ticket)[0]==401)
            state=base/'prelaunch-crash';prepare(state)
            with process_gateway(state,crash=True) as (port,cert):
                check('prelaunch-eligible-on-first-listener',request(port,cert,'GET',LAUNCH)[0]==200)
            with process_gateway(state) as (port,cert):
                check('prelaunch-crash-cannot-rearm',request(port,cert,'GET',LAUNCH)[0]==404)
            state=base/'generation';prepare(state)
            with running(state) as (port,cert):
                ticket=ticket_for(state,port);proof_file_path(state).unlink()
                check('proof-generation-change-invalidates-pending-grant',redeem(port,cert,ticket)[0]==401 and proof_file_path(state).is_file())
                check('generation-failure-no-replay',redeem(port,cert,ticket)[0]==401)
            state=base/'pre-listener-generation';prepare(state);proof_file_path(state).unlink()
            with running(state) as (port,cert):
                check('proof-deletion-before-listener-invalidates-grant',ticket_for(state,port) is None)
            state=base/'manual-first';prepare(state)
            with running(state) as (port,cert):
                ticket=ticket_for(state,port)
                status,session=manual(port,cert,proof_file_path(state))
                check('manual-login-cancels-pending-grant',status==200 and redeem(port,cert,ticket)[0]==401)
                request(port,cert,'POST','/api/auth/bootstrap/logout',body={},cookie=session)
                check('manual-logout-cannot-rearm',ticket_for(state,port) is None)
            state=base/'revocation';prepare(state)
            with running(state) as (port,cert):
                ticket=ticket_for(state,port)
                BootstrapAuthority(state).sessions.revoke_all()
                check('explicit-revoke-all-invalidates-pending-grant',bool(ticket) and redeem(port,cert,ticket)[0]==401 and ticket_for(state,port) is None)
            state=base/'incomplete';state.mkdir();proof_file_path(state).write_text('{}')
            try: prepare(state)
            except RuntimeError: check('orphan-AAA-fails-closed',not (state/AUTHORITY_NAME).exists())
            else: check('orphan-AAA-fails-closed',False)
            state=base/'existing';provision(state)
            with running(state) as (port,cert):
                check('existing-authority-never-gains-first-install',ticket_for(state,port) is None)

            if args.no_browser:
                checks['real-browser-first-install']='NOT_RUN'
                print(f'{prefix} real-browser-first-install NOT_RUN',flush=True)
            else:
                from cryptography import x509
                from cryptography.hazmat.primitives import serialization
                from playwright.sync_api import sync_playwright
                state=base/'browser';prepare(state)
                with sync_playwright() as pw:
                    exe=os.environ.get('CHROMIUM_EXECUTABLE') or shutil.which('chromium')
                    if not exe and not Path(pw.chromium.executable_path).is_file(): exe=bootstrap._chromium()
                    opts={'executable_path':exe} if exe else {}
                    for restart in (False,True):
                        with running(state) as (port,cert):
                            leaf=x509.load_pem_x509_certificate(cert.read_bytes())
                            spki=leaf.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
                            pin=base64.b64encode(hashlib.sha256(spki).digest()).decode()
                            profile=pw.chromium.launch_persistent_context(str(base/'profile'),headless=True,args=[
                                '--no-proxy-server','--ignore-certificate-errors-spki-list='+pin,
                                f'--host-resolver-rules=MAP {HOST} 127.0.0.1'],**opts)
                            try:
                                origin=f'https://{HOST}:{port}'
                                urls=opener(state,root,port,False)
                                check('browser-launch-url-from-production-opener' if not restart else 'browser-restart-url-normal',len(urls)==1 and urlsplit(urls[0]).path==(LANDING if not restart else '/auth/login'))
                                page=profile.new_page();page.goto(urls[0],wait_until='domcontentloaded',timeout=90000)
                                page.wait_for_url(origin+'/graphical',timeout=90000)
                                check('browser-restart-no-AAA-upload' if restart else 'real-browser-first-install','Main Computer Control Panel' in page.title())
                                mc=[c for c in profile.cookies() if c['name']==COOKIE]
                                check('browser-cookie-security-restart' if restart else 'browser-cookie-security',len(mc)==1 and mc[0]['secure'] and mc[0]['httpOnly'] and mc[0]['sameSite']=='Strict' and mc[0]['expires']>time.time() and COOKIE not in page.evaluate('document.cookie'))
                                if not restart:
                                    check('browser-ticket-removed-from-url','#' not in page.url and urlsplit(urls[0]).fragment not in page.url)
                            finally: profile.close()
    except Exception as exc:
        if 'ERR_BLOCKED_BY_ADMINISTRATOR' in str(exc):
            checks['real-browser-first-install']='BLOCKED'
            print(f'{prefix} real-browser-first-install BLOCKED browser-administrator-policy',flush=True)
        else:
            checks['execution-completed']='FAIL'
            print(f'{prefix} execution-error {type(exc).__name__}',flush=True)
    else:
        checks['execution-completed']='PASS'
    status='FAIL' if 'FAIL' in checks.values() else 'INCOMPLETE' if any(v in ('NOT_RUN','BLOCKED') for v in checks.values()) else 'PASS'
    report={'schema':'mcel.auth-first-install-smoke.v2','status':status,'checks':checks,
        'grace_seconds':GRACE,'local_launch_window_seconds':FIRST_INSTALL_LAUNCH_AGE,
        'production_contacted':False,'production_state_modified':False,
        'scope':'disposable-production-preflight-registered-gateway-and-browser-opener',
        'not_verified':['actual Windows default-browser dispatch (intercepted to protect live profile)',
                        'Windows restart','full installed PowerShell/supervisor startup']}
    path=Path('runtime/reports/mcel_auth_first_install_smoke')/uuid.uuid4().hex/'report.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(f'{prefix} {status} report={path}',flush=True)
    return 0 if status=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
