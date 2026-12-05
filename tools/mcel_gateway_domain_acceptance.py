"""RC03 real TLS domain acceptance. Isolated by default; --live is read-only
apart from disposable authentication sessions that are always revoked.
No financial operations, no production restarts, no deployment changes.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from main_computer.auth_hostnames import HOSTS
from main_computer.gateway_domains import DOMAINS, domain
from tools.mcel_functional_auth import proof_signature
from tools.mcel_onlyoffice_cutover import request

ROOT = Path(__file__).resolve().parents[1]
AUTH = '/api/auth/bootstrap/'


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def child(mode, state, receipt):
    work=state.resolve().parent
    require(work.parent == Path(tempfile.gettempdir()).resolve() and work.name.startswith('mc-rc03-')
            and state.resolve() == work/mode and receipt.resolve() == work/(mode+'-ready.json'),
            'DISPOSABLE_CHILD_ROOT_REQUIRED')
    # Import after the parent explicitly sets the process domain environment.
    from http.server import ThreadingHTTPServer
    from main_computer.auth_bootstrap import proof_file_path
    from main_computer import auth_bootstrap_service as bootstrap
    # Temporary certificates are trusted only by the pinned test client, never
    # installed into the real Windows account trust store.
    bootstrap.ensure_windows_user_trust = lambda cert, thumb: None
    from main_computer.auth_bootstrap_service_deployment import registered_server
    from main_computer.hardened_ingress import AssertionVerifier
    from tools.mcel_onlyoffice_cutover import ProbeHandler, running
    with running(ThreadingHTTPServer(('127.0.0.1', 0), ProbeHandler)) as backend:
        with registered_server(state, {mode:backend.server_port}, port=0) as gateway:
            backend.lane = mode
            backend.mc_gateway_verifier = AssertionVerifier(gateway.authority)
            with running(gateway):
                receipt.write_text(json.dumps({'gateway':gateway.server_port, 'backend':backend.server_port,
                                               'cert':str(state/'tls-cert-localhost.pem'),
                                               'proof':str(proof_file_path(state))}), encoding='utf-8')
                # Parent closes stdin to stop just this domain. No global process sweep.
                sys.stdin.read()
            if gateway.first_install_grant:
                gateway.first_install_grant.close()


class Endpoint:
    def __init__(self, mode, row):
        self.mode = mode
        self.host = HOSTS[mode]
        self.port = row['gateway']
        self.backend = row['backend']
        self.cert = Path(row['cert'])
        self.proof = Path(row['proof'])

    def req(self, path, *, method='GET', body=None, cookie=None, host=None):
        return request(self.host, self.port, self.cert, path, method=method,
                       body=body, cookie=cookie, presented_host=host)

    def login(self, proof=None, *, expect=True):
        status, _, raw = self.req(AUTH+'challenge')
        require(status == 200, 'CHALLENGE_NOT_AVAILABLE_'+self.mode)
        status, headers, raw = self.req(AUTH+'verify', method='POST',
            body=proof_signature(proof or self.proof, json.loads(raw)))
        if not expect:
            require(status in (401,403) and 'Set-Cookie' not in headers, 'FOREIGN_PROOF_ACCEPTED_'+self.mode)
            return None
        require(status == 200 and json.loads(raw).get('authenticated') is True, 'LOGIN_FAILED_'+self.mode)
        return headers['Set-Cookie'].split(';',1)[0]

    def authenticated(self, cookie):
        status, _, raw = self.req(AUTH+'session',cookie=cookie)
        require(status==200, 'SESSION_REQUEST_FAILED_'+self.mode)
        return json.loads(raw).get('authenticated') is True

    def revoke(self,cookie):
        status,_,_ = self.req(AUTH+'logout',method='POST',body={},cookie=cookie)
        require(status==200 and not self.authenticated(cookie),'REVOCATION_FAILED_'+self.mode)

    def direct_denied(self, path):
        conn=http.client.HTTPConnection('127.0.0.1',self.backend,timeout=10)
        try:
            conn.request('GET',path)
            return conn.getresponse().status in (401,403)
        finally:
            conn.close()


def isolated(report):
    def start(mode, work):
        state=work/mode; state.mkdir(exist_ok=True)
        marker=work/(mode+'-ready.json')
        if marker.exists(): marker.unlink()
        env={**os.environ,'MAIN_COMPUTER_HARDENED_CANDIDATE':'1',
             'MAIN_COMPUTER_PRIMARY_OWNER':mode,'MAIN_COMPUTER_INSTALLATION_MODE':mode}
        log=(work/(mode+'-'+uuid.uuid4().hex+'.log')).open('w',encoding='utf-8')
        proc=subprocess.Popen([sys.executable,'-u','-m','tools.mcel_gateway_domain_acceptance','--child',mode,
                               '--state',str(state),'--receipt',str(marker)],cwd=ROOT,env=env,
                              stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT,text=True)
        def stop():
            if proc.poll() is None:
                proc.stdin.close()
                try: proc.wait(timeout=45)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            log.close()
        try:
            deadline=time.monotonic()+180
            while True:
                require(proc.poll() is None,'ISOLATED_GATEWAY_EXITED_'+mode)
                if marker.is_file():
                    try: return Endpoint(mode,json.loads(marker.read_text())),stop
                    except (ValueError,OSError): pass
                require(time.monotonic()<deadline,'ISOLATED_GATEWAY_START_TIMEOUT_'+mode)
                time.sleep(.1)
        except BaseException:
            stop(); raise
    with tempfile.TemporaryDirectory(prefix='mc-rc03-') as temp, ExitStack() as stack:
        work=Path(temp)
        endpoints={}; stops={}
        # Debug and Safe start before any primary gateway exists.
        for mode in ('debug','safe','dev'):
            endpoint,stop=start(mode,work)
            endpoints[mode]=endpoint;stops[mode]=stop;stack.callback(stop)
        cookies={}
        try:
            for mode,endpoint in endpoints.items():
                cookies[mode]=endpoint.login()
                require(endpoint.authenticated(cookies[mode]),'OWN_SESSION_REFUSED_'+mode)
            matrix(endpoints,cookies,report,isolated=True)
            stops['debug']()
            for mode in ('dev','safe'):
                require(endpoints[mode].authenticated(cookies[mode]),'PEER_SESSION_LOST_'+mode)
            report['checks']['debug-stop-peers-preserved']='PASS'
            endpoint,stop=start('debug',work);stack.callback(stop);endpoints['debug']=endpoint
            require(endpoint.authenticated(cookies['debug']),'DEBUG_RESTART_SESSION_LOST')
            for mode in ('dev','safe'):
                require(endpoints[mode].authenticated(cookies[mode]),'PEER_SESSION_LOST_'+mode)
            report['checks']['debug-restart-three-sessions-preserved']='PASS'
        finally:
            cleanup(endpoints,cookies,report)


def cleanup(endpoints,cookies,report):
    errors=[]
    for mode,cookie in cookies.items():
        try: endpoints[mode].revoke(cookie)
        except Exception: errors.append(mode)
    require(not errors,'SESSION_CLEANUP_FAILED_'+','.join(errors))
    report['checks']['disposable-session-cleanup']='PASS'


def matrix(endpoints,cookies,report,*,isolated=False):
    path='/api/rc03-probe' if isolated else '/api/applications/slh/identities'
    for mode,endpoint in endpoints.items():
        require(endpoint.req(path)[0] in (401,403),'ANONYMOUS_GATEWAY_ACCEPTED_'+mode)
        status,_,raw=endpoint.req(path,cookie=cookies[mode])
        require(status==200,'AUTHENTICATED_BACKEND_UNAVAILABLE_'+mode)
        if isolated: require(json.loads(raw).get('lane')==mode,'WRONG_BACKEND_'+mode)
        require(endpoint.direct_denied(path),'DIRECT_BACKEND_ACCEPTED_'+mode)
        report['checks'][mode+'-own-auth-and-backend']='PASS'
        for other,foreign in endpoints.items():
            if other==mode: continue
            require(not endpoint.authenticated(cookies[other]),'FOREIGN_COOKIE_ACCEPTED_'+mode)
            endpoint.login(foreign.proof,expect=False)
            require(endpoint.req(AUTH+'session',host=foreign.host)[0]==403,'FOREIGN_HOST_ACCEPTED_'+mode)
            require(endpoint.req('/auth/handoff/start?target='+foreign.host,cookie=cookies[mode])[0]==403,
                    'CROSS_DOMAIN_HANDOFF_ACCEPTED_'+mode)
            report['checks'][mode+'-rejects-'+other]='PASS'


def live(report):
    from main_computer import onlyoffice_deployment as d
    from main_computer.auth_bootstrap import proof_file_path
    from tools.mcel_onlyoffice_deployment import process_listeners,process_inventory,supervised_listener
    base=d.state_path(); endpoints={}; cookies={}
    listeners=process_listeners(); processes=process_inventory()
    for name,spec in DOMAINS.items():
        state=spec.state(base); policy=d.read_policy(state)
        require(policy and policy.get('gateway_domain')==name,'LIVE_DOMAIN_POLICY_REQUIRED_'+name)
        mode=policy['primary'];root=Path(policy['roots'][mode]);d.verify_source(policy,root)
        require(set(policy['roots'])=={mode},'LIVE_DOMAIN_ROUTE_SET_INVALID_'+name)
        raw=json.loads((root/'runtime/service_supervisor/state.json').read_text(encoding='utf-8-sig'))
        child=raw.get('children',{}).get('auth',{})
        owner=listeners.get(spec.gateway_port)
        # Exact process inventory is recorded separately. Verify its argv and
        # root rather than accept a port alone as identity.
        proc=processes.get(owner,{})
        argv=proc.get('argv',[])
        require('main_computer.auth_bootstrap_service_deployment' in argv and 'run' in argv and
                '--root' in argv and Path(argv[argv.index('--root')+1]).resolve()==root.resolve(),
                'LIVE_GATEWAY_PROCESS_OWNERSHIP_UNVERIFIED_'+name)
        require(raw.get('auth_supervised') is True and supervised_listener(child,raw['service']['pid'],owner,processes,
                'main_computer.auth_bootstrap_service_deployment',root), 'LIVE_SUPERVISED_GATEWAY_REQUIRED_'+name)
        endpoints[mode]=Endpoint(mode,{'gateway':spec.gateway_port,'backend':spec.app_port,
                         'cert':str(state/'tls-cert-localhost.pem'),'proof':str(proof_file_path(state))})
        report['checks'][name+'-process-and-policy']='PASS'
    try:
        for mode,endpoint in endpoints.items(): cookies[mode]=endpoint.login()
        matrix(endpoints,cookies,report)
    finally:
        cleanup(endpoints,cookies,report)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--live',action='store_true')
    p.add_argument('--child',choices=('dev','debug','safe'))
    p.add_argument('--state',type=Path);p.add_argument('--receipt',type=Path)
    a=p.parse_args(argv)
    if a.child:
        if not a.state or not a.receipt: p.error('child needs disposable state and receipt')
        child(a.child,a.state,a.receipt);return 0
    path=ROOT/'runtime/reports/gateway-domain-acceptance'/(uuid.uuid4().hex+'.json')
    result={'schema':'mc.gateway-domain-acceptance.v1','scope':'live-read-only' if a.live else 'isolated-real-tls',
            'checks':{},'status':'FAIL','financial_replay':False}
    print('RC03 report='+str(path),flush=True)
    try:
        (live if a.live else isolated)(result);result['status']='PASS'
    except Exception as exc:
        result['reason']=str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
    finally:
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2)+'\n')
    print('RC03 '+result['status']+' checks='+str(len(result['checks']))+' '+result.get('reason',''),flush=True)
    return 0 if result['status']=='PASS' else 1


if __name__=='__main__': raise SystemExit(main())
