"""Source-checkout Debug lane. Verified installed Debug may be stopped; never primary.

Reuse a verified source-backed Debug host or start a test-owned real Viewport
and hardened gateway from this checkout. Only a disposable site is edited.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time
import shutil
import stat
import traceback
import subprocess
from urllib.parse import urlencode, urlsplit
import uuid

HOST = 'debug.main-computer.localhost'
ORIGIN = 'https://' + HOST + ':28875'
BASE = '/api/applications/web-studio/projects'
EDITOR = '/api/applications/editor/'
REV = '/api/revision/'
# Use the existing content-free hosted Save observer's disposable path contract.
SAVE_PROBE = 'runtime/reports/mcel-hosted-signal-glr10-debug/reference.js'
SAVE_BEFORE = 'export const glr10DebugProbe = 1;\n'
SAVE_AFTER = 'export const glr10DebugProbe = 2;\n'
SOURCE_FILES = (
    'tools/glr10b6_debug.py',
    'tools/glr10b6_observation_probe.py',
    'main_computer/website_mutation_authority.py',
    'main_computer/viewport_http.py',
    'main_computer/viewport_server.py',
    'main_computer/auth_bootstrap.py',
    'main_computer/auth_bootstrap_service_deployment.py',
    'main_computer/hardened_ingress.py',
    'main_computer/gateway_domains.py',
    'main_computer/viewport_routes_revision_service.py',
    'main_computer/revision_service/service.py',
    'main_computer/revision_service/website_scope.py',
    'main_computer/revision_service/cutover.py',
    'main_computer/viewport_routes_editor.py',
    'main_computer/editor_repository.py',
    'main_computer/mcel_editor_save_stall_probe.py',
    'main_computer/mcel_project_edit_transaction.py',
    'new_patch.py',
    'main_computer/web_studio_project_routes.py',
    'main_computer/web_studio_runtime.py',
    'main_computer/web_studio_glr_binding.py',
    'main_computer/web_studio_glr_contract.py',
    'main_computer/web_studio_glr_local.py',
    'main_computer/web_studio_read_probe.py',
    'main_computer/website_project_manifest.py',
    'main_computer/mcel_web_studio_application.py',
    'main_computer/mcel_applications_shell_host.py',
    'main_computer/mcel_chat_console_host.py',
    'main_computer/mcel_dsl_compiler.py',
    'main_computer/mcel_dsl_runtime.js',
    'main_computer/viewport_route_dispatch.py',
    'main_computer/web/applications/scripts/mcel-applications-shell.js',
    'tools/fixtures/mcel_semantic_applications_shell/application.js',
    'mcel_apps/chat-console/application.js',
    'main_computer/web/applications/scripts/mcel-web-studio-ports.js',
    'main_computer/web/applications/scripts/mcel-web-studio-bootstrap.js',
    'mcel_apps/web-studio/application.js',
)


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def direct(path):
    require(path.resolve() == path and not any(p.is_symlink() or
            bool(getattr(p.lstat(), 'st_file_attributes', 0) & 0x400)
            for p in (path, *path.parents) if p.exists()), 'INDIRECT_DEBUG_PATH')
    return path


GATEWAY_PORT = 28875
APP_PORT = 28865
RUN_ROOT = Path('runtime/state/glr10b6-source-debug')
READY = 'ready.json'


def source_root(candidate):
    root = direct(Path(candidate).resolve())
    from main_computer.gateway_domains import installed_mode
    require(Path.cwd().resolve() == root and (root/'pyproject.toml').is_file()
            and (root/'.git').is_dir() and installed_mode(root) is None
            and (root.parent/'mcgl.py').is_file() and (root/'runtime/websites/great-library/.git').is_dir(),
            'LOCAL_SOURCE_CHECKOUT_REQUIRED')
    require(Path(os.fsdecode(git(root,'rev-parse','--show-toplevel').strip())).resolve() == root,
            'LOCAL_GIT_ROOT_MISMATCH')
    return root


def source_fingerprint(root):
    return {name: hashlib.sha256(direct(root/name).read_bytes()).hexdigest() for name in SOURCE_FILES}


def listeners():
    from tools.mcel_onlyoffice_deployment import process_listeners
    return process_listeners([GATEWAY_PORT,APP_PORT])


def listener_pair(owners):
    if not owners:
        return None
    require(set(owners)=={GATEWAY_PORT,APP_PORT}, 'DEBUG_PORTS_PARTIALLY_OCCUPIED_NO_TAKEOVER')
    return owners[GATEWAY_PORT], owners[APP_PORT]


def launch_env(root, run):
    # Do not inherit a primary installation's control ports, Docker/runtime
    # configuration, auth domain, or supervisor state. Keep only the operator's
    # two existing explicit website admission settings, not other write grants.
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(('MAIN_COMPUTER_', 'MC_AUTH_', 'GIT_')) and k.upper() != 'PYTHONPATH'}
    env.update(LOCALAPPDATA=str(run/'profile'), PYTHONDONTWRITEBYTECODE='1',
               MAIN_COMPUTER_WORKSPACE=str(root), MAIN_COMPUTER_INSTALL_MODE='debug',
               MAIN_COMPUTER_INSTALLATION_MODE='debug', MAIN_COMPUTER_PRIMARY_OWNER='debug',
               MAIN_COMPUTER_GUIDANCE_LEVEL='debug', MAIN_COMPUTER_MODE_LABEL='Debug',
               MAIN_COMPUTER_HARDENED_CANDIDATE='1', MAIN_COMPUTER_CONTROL_PORT=str(APP_PORT),
               MAIN_COMPUTER_HEARTBEAT_PORT=str(APP_PORT+1), MAIN_COMPUTER_MAIN_LOG_PORT=str(APP_PORT+2),
               MAIN_COMPUTER_CONTROL_ROOT=str(run/'control'), MAIN_COMPUTER_EXECUTOR_ENABLED='0',
               MAIN_COMPUTER_RAG_DOCKER_ENABLED='0', MAIN_COMPUTER_ONLYOFFICE_ENABLED='0')
    # Preserve only an existing explicit grant for this exact website. Do not
    # implicitly authorize the other user checkout or any neighboring repository.
    site=root/'runtime/websites/great-library'
    configured=os.environ.get('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS','').split(os.pathsep)
    env['MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS']=str(site) if any(Path(p).is_absolute() and Path(p)==site for p in configured if p) else ''
    grants=json.loads(os.environ.get('MAIN_COMPUTER_REVISION_WEBSITE_ORIGINS','{}'))
    require(isinstance(grants,dict),'INVALID_WEBSITE_ORIGIN_CONFIGURATION')
    env['MAIN_COMPUTER_REVISION_WEBSITE_ORIGINS']=json.dumps({k:v for k,v in grants.items() if Path(k).is_absolute() and Path(k)==site})
    return env


def auth_state(run):
    return direct(run/'profile/MainComputer/AuthBootstrap-debug')


def serve_source(root, run):
    """Run real application HTTP handlers and the normal authenticated gateway.

    This test profile starts neither the full supervisor nor unrelated services.
    The parent owns stdin and stops only this child when the test finishes.
    """
    from main_computer.gateway_domains import domain
    from main_computer.auth_bootstrap import (BootstrapAuthority, BootstrapServer,
        generate_tls_certificate, provision, state_directory)
    from main_computer.auth_bootstrap_service_deployment import RegisteredHandler
    from main_computer.config import MainComputerConfig
    from main_computer.viewport_server import ViewportServer, ViewportHandler
    from tools.mcel_onlyoffice_cutover import running
    from tools import glr10b6_observation_probe as observation_probe
    root=source_root(root); run=direct(run)
    require(run.parent == direct(root/RUN_ROOT) and re.fullmatch(r'run-[0-9a-f]{32}',run.name)
            and run.is_dir(), 'INVALID_SOURCE_DEBUG_RUN')
    require(os.environ.get('MAIN_COMPUTER_INSTALL_MODE')=='debug'
            and os.environ.get('MAIN_COMPUTER_INSTALLATION_MODE')=='debug'
            and os.environ.get('MAIN_COMPUTER_PRIMARY_OWNER')=='debug'
            and os.environ.get('MAIN_COMPUTER_HARDENED_CANDIDATE')=='1'
            and state_directory().resolve()==auth_state(run), 'SOURCE_DEBUG_ENVIRONMENT_MISMATCH')
    spec=domain('debug')
    require((spec.gateway_port,spec.app_port)==(GATEWAY_PORT,APP_PORT),'DEBUG_PORT_POLICY_CHANGED')
    require(not listeners(),'DEBUG_PORTS_OCCUPIED_NO_TAKEOVER')
    state=auth_state(run); provision(state); cert,key,_=generate_tls_certificate(state)
    (run/'control').mkdir(exist_ok=True)
    config=MainComputerConfig(workspace=root,executor_enabled=False,rag_docker_enabled=False,
        executor_root=run/'executor',onlyoffice_enabled=False,onlyoffice_jwt_enabled=True,
        onlyoffice_jwt_secret=secrets.token_hex(32))
    # Never request SO_REUSEADDR for the fixed Debug ports.
    class ExclusiveBind:
        allow_reuse_address=False
        def server_bind(self):
            import socket
            if os.name=='nt': self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            super().server_bind()
    class LocalViewport(ExclusiveBind,ViewportServer): pass
    class LocalGateway(ExclusiveBind,BootstrapServer): pass
    with observation_probe.install(run/observation_probe.DIRECTORY, RegisteredHandler, ViewportHandler), \
            running(LocalViewport(('127.0.0.1',APP_PORT),config,verbose=False)) as app:
        with running(LocalGateway(('127.0.0.1',GATEWAY_PORT),BootstrapAuthority(state),
                cert=cert,key=key,isolated_backend_ports={'debug':APP_PORT})) as gateway:
            gateway.RequestHandlerClass=RegisteredHandler
            record={'schema':'glr10b6.source-debug.v1','root':str(root),'mode':'debug','pid':os.getpid(),
                    'fingerprint':source_fingerprint(root)}
            marker=run/READY; temporary=marker.with_suffix('.tmp')
            temporary.write_text(json.dumps(record),encoding='utf-8');temporary.replace(marker)
            print('GLR10B6 SOURCE DEBUG READY',flush=True)
            try: sys.stdin.read()
            finally: marker.unlink(missing_ok=True)


def existing_source_state(root, pair):
    """Resolve an existing source-backed instance without changing it."""
    runs=direct(root/RUN_ROOT)
    for marker in runs.glob('run-*/'+READY):
        try:
            direct(marker); value=json.loads(marker.read_text(encoding='utf-8'))
            if (value.get('schema')=='glr10b6.source-debug.v1' and value.get('mode')=='debug'
                    and value.get('pid')==pair[0]==pair[1] and Path(value['root']).resolve()==root):
                require(value['fingerprint']==source_fingerprint(root),'SOURCE_DEBUG_STALE_RESTART_REQUIRED')
                return auth_state(marker.parent), 'existing-test-source-debug'
        except (OSError, ValueError, KeyError):
            continue
    # A normally managed source-backed Debug host may also be reused, but only
    # if its already-existing dedicated policy names this exact checkout.
    from main_computer.gateway_domains import base_state, domain
    from main_computer.onlyoffice_deployment import read_policy, verify_source
    state=direct(domain('debug').state(base_state()).resolve())
    policy=read_policy(state)
    require(policy and policy.get('mode')=='hardened' and policy.get('gateway_domain')=='debug'
            and policy.get('primary')=='debug' and set(policy.get('roots',{}))=={'debug'}
            and Path(policy['roots']['debug']).resolve()==root,
            'DEBUG_PORTS_OWNED_BY_OTHER_OR_UNPROVEN_INSTANCE_NO_TAKEOVER')
    verify_source(policy,root)
    from tools.mcel_onlyoffice_deployment import process_inventory, supervised_listener
    raw=json.loads(direct(root/'runtime/service_supervisor/state.json').read_text(encoding='utf-8-sig'))
    require(raw.get('auth_supervised') is True and supervised_listener(raw.get('children',{}).get('auth',{}),
            raw['service']['pid'],pair[0],process_inventory(),
            'main_computer.auth_bootstrap_service_deployment',root),'EXISTING_SOURCE_DEBUG_GATEWAY_UNVERIFIED')
    return state,'existing-managed-source-debug'


def stop_installed_debug(root, pair, result, check):
    """Use the existing managed-install shutdown; never stop by port or PID alone."""
    from main_computer.gateway_domains import base_state, domain, installed_mode
    from main_computer.onlyoffice_deployment import read_policy
    from main_computer.bootstrap.upgrade import stop_selected_installation
    state=direct(domain('debug').state(base_state()).resolve())
    policy=read_policy(state)
    require(policy and policy.get('mode')=='hardened' and policy.get('gateway_domain')=='debug'
            and policy.get('primary')=='debug' and set(policy.get('roots',{}))=={'debug'},
            'DEBUG_PORTS_OWNED_BY_OTHER_OR_UNPROVEN_INSTANCE_NO_TAKEOVER')
    location=Path(policy['roots']['debug'])
    require(location.is_absolute(),'DEBUG_INSTALLATION_ROOT_UNVERIFIED')
    installed=direct(location.resolve())
    require(installed!=root and installed not in root.parents and root not in installed.parents
            and installed_mode(installed)=='debug','DEBUG_INSTALLATION_ROOT_UNVERIFIED')
    require(listener_pair(listeners())==pair,'DEBUG_LISTENERS_CHANGED_BEFORE_SHUTDOWN')
    result['installed_debug_shutdown']={'root':str(installed),'status':'REQUESTED'}
    print('GLR10B6 D STOP VERIFIED MANAGED DEBUG',installed,flush=True)
    try:
        # Existing helper verifies all lane listeners and their process owners,
        # calls the installed stop_v2.bat --no-docker, and verifies quiescence.
        stop_selected_installation(installed,'debug')
        require(not listeners(),'DEBUG_PORTS_STILL_OCCUPIED_AFTER_SHUTDOWN')
    except Exception:
        result['installed_debug_shutdown']['status']='NOT_VERIFIED'
        raise
    result['installed_debug_shutdown']['status']='PASS'
    check('installed-debug-stopped')


@contextmanager
def source_host(root, result, check):
    pair=listener_pair(listeners())
    if pair is not None:
        try:
            state,kind=existing_source_state(root,pair)
        except RuntimeError as exc:
            # Only the foreign-policy refusal is eligible for managed shutdown.
            # Stale or unverified source hosts are never stopped here.
            if str(exc)!='DEBUG_PORTS_OWNED_BY_OTHER_OR_UNPROVEN_INSTANCE_NO_TAKEOVER':
                raise
            stop_installed_debug(root,pair,result,check)
        else:
            result['launch']=kind; result['backend_pid']=pair[1]; result['gateway_pid']=pair[0]
            if kind=='existing-test-source-debug':
                from tools.glr10b6_observation_probe import DIRECTORY
                result['observation_trace_directory']=str(direct(state.parents[2]/DIRECTORY))
            check('existing-source-debug-selected')
            yield state,pair
            return
    runs=direct(root/RUN_ROOT); runs.mkdir(parents=True,exist_ok=True)
    run=direct(runs/('run-'+uuid.uuid4().hex));run.mkdir()
    log=run/'host.log'; result['launch']='test-owned-source-debug';result['host_log']=str(log)
    from tools.glr10b6_observation_probe import DIRECTORY
    result['observation_trace_directory']=str(run/DIRECTORY)
    check('debug-ports-free')
    print('GLR10B6 D START SOURCE DEBUG',root,flush=True)
    child=None
    try:
        with log.open('w',encoding='utf-8') as stream:
            child=subprocess.Popen([sys.executable,'-u','-m','tools.glr10b6_debug','--serve-source',str(run)],
                  cwd=root,env=launch_env(root,run),stdin=subprocess.PIPE,stdout=stream,stderr=subprocess.STDOUT)
        deadline=time.monotonic()+180; heartbeat=0
        while not (run/READY).is_file():
            require(child.poll() is None,'SOURCE_DEBUG_START_FAILED_SEE_HOST_LOG')
            require(time.monotonic()<deadline,'SOURCE_DEBUG_START_TIMEOUT_SEE_HOST_LOG')
            if time.monotonic()>=heartbeat:
                print('GLR10B6 D waiting for source Debug startup',flush=True);heartbeat=time.monotonic()+15
            time.sleep(.5)
        marker=json.loads((run/READY).read_text(encoding='utf-8'))
        pair=listener_pair(listeners())
        require(pair is not None and marker.get('pid')==pair[0]==pair[1]
                and marker.get('schema')=='glr10b6.source-debug.v1' and marker.get('mode')=='debug'
                and Path(marker.get('root','')).resolve()==root
                and marker.get('fingerprint')==source_fingerprint(root),'SOURCE_DEBUG_START_IDENTITY_MISMATCH')
        result['backend_pid']=pair[1];result['gateway_pid']=pair[0];check('source-debug-started')
        yield auth_state(run),pair
    finally:
        if child is not None:
            if child.stdin is not None: child.stdin.close()
            try: child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                # Do not kill a port owner or an arbitrary process tree.
                result['checks']['test-owned-debug-stopped']='FAIL'
                raise RuntimeError('SOURCE_DEBUG_STOP_TIMEOUT_SEE_HOST_LOG')
            if child.returncode==0 and not (run/READY).exists():
                check('test-owned-debug-stopped')
            elif result.get('status')=='PASS':
                raise RuntimeError('SOURCE_DEBUG_STOP_UNVERIFIED')
            elif child.returncode!=0:
                result['host_exit_code']=child.returncode
        # Preserve startup evidence; delete only the test-owned private profile
        # after the process has actually exited. No shared auth state is touched.
        if child is None or child.poll() is not None:
            profile=direct(run/'profile')
            if profile.exists(): remove_owned_tree(profile)


def identity(ep, cookie, root, pid):
    status, _, raw = ep.req(REV+'runtime-identity', cookie=cookie)
    require(status == 200, 'DEBUG_REVISION_RUNTIME_UNAVAILABLE')
    v = json.loads(raw)
    require(v.get('ok') is True and v.get('schema') == 'revctrl.development-runtime.v1' and
            all(isinstance(v.get(k), str) and Path(v[k]).is_absolute() and Path(v[k]).resolve() == root
                for k in ('source_root', 'runtime_root'))
            and type(v.get('pid')) is int and v['pid'] == pid, 'WRONG_DEBUG_RUNTIME_IDENTITY')


def git(root, *args):
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    return subprocess.run(['git','-C',str(root),*args], env=env, check=True,
                          capture_output=True, timeout=30).stdout


def remove_owned_tree(path):
    """Remove an exclusively created fixture/profile, including read-only files.

    Never change permissions on another tree, a redirected path, or a hardlink.
    Other access failures remain failures; do not suppress them or retry broadly.
    """
    path = direct(path)
    def onerror(func, name, info):
        exc = info[1]
        target = direct(Path(name))
        if (not isinstance(exc, PermissionError) or path not in target.parents
                or func not in (os.unlink, os.remove) or not target.is_file()):
            raise exc
        mode = target.stat()
        if mode.st_nlink != 1 or mode.st_mode & stat.S_IWRITE:
            raise exc
        target.chmod(mode.st_mode | stat.S_IWRITE)
        func(str(target))
    shutil.rmtree(path, onerror=onerror)


def failure_details(exc):
    """Retain traceback locations and OS error codes without exception payloads.

    Cleanup exceptions can mask the original failure; keep the exception chain.
    Never record request bodies, credentials, raw exception strings, or locals.
    """
    details = []
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        item = {'type': type(exc).__name__, 'frames': [
            {'file': Path(f.filename).name, 'line': f.lineno, 'function': f.name}
            for f in traceback.extract_tb(exc.__traceback__)]}
        for key in ('errno', 'winerror'):
            value = getattr(exc, key, None)
            if isinstance(value, int): item[key] = value
        reason = str(exc)
        if re.fullmatch('[A-Z0-9_]+', reason): item['code'] = reason
        details.append(item)
        exc = exc.__cause__ or exc.__context__
    return details


def cleanup_fixture(root, checkout):
    parent = direct(root/'runtime/websites')
    direct(checkout)
    require(checkout.parent == parent and re.fullmatch(r'glr10-debug-[0-9a-f]{32}', checkout.name),
            'DEBUG_FIXTURE_CLEANUP_SCOPE_REFUSED')
    remove_owned_tree(checkout)


@contextmanager
def fixture(root, save_evidence=None, observation_evidence=None, trace_directory=None):
    from main_computer.website_project_manifest import ensure_website_project_artifacts
    parent = direct(root/'runtime/websites')
    require(parent.is_dir(), 'DEBUG_WEBSITE_ROOT_REQUIRED')
    site = 'glr10-debug-' + uuid.uuid4().hex
    checkout = parent/site
    if (root/'.git').is_dir():
        require(git(root,'check-ignore','--no-index','--',checkout.relative_to(root).as_posix()+'/').strip(),
                'SOURCE_DEBUG_FIXTURE_NOT_PARENT_EXCLUDED')
    checkout.mkdir()  # exclusive ownership; no reuse of any user directory
    try:
        ensure_website_project_artifacts(checkout, site_id=site, name='GLR10 Debug fixture', kind='static-site')
        target = checkout/SAVE_PROBE
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(SAVE_BEFORE.encode('utf-8'))
        git(checkout, 'init', '--template=', '--initial-branch=main')
        for name, value in [('user.name','GLR10 Fixture'),('user.email','fixture@example.invalid'),('core.autocrlf','false')]:
            git(checkout,'config','--local',name,value)
        (checkout/'.git/info').mkdir(exist_ok=True)
        (checkout/'.git/info/exclude').write_bytes(b'/site.json\n')
        git(checkout,'add','--','.')
        git(checkout,'commit','-m','Disposable Debug fixture')
        require(not git(checkout,'status','--porcelain'), 'DEBUG_FIXTURE_NOT_CLEAN')
        yield site, checkout
    finally:
        # A gateway failure does not establish whether the backend is still
        # saving. Never delete its target out from under a possibly live write.
        if observation_evidence is not None:
            from tools.glr10b6_observation_probe import collect
            try:
                observation_evidence.update(collect(trace_directory, site))
            except (OSError, ValueError, TypeError):
                observation_evidence.update(available=False,traces=[],collection_failed=True)
            summary=[{k:trace[k] for k in ('role','source','route','status','elapsed','http_status','last_stages')}
                     | {'sample_stage': (trace.get('sample') or {}).get('stages')}
                     for trace in observation_evidence['traces']]
            print('GLR10B6 D observation trace summary:',json.dumps(summary),flush=True)
        deferred=next((e for e in (save_evidence,observation_evidence)
                       if e is not None and e.get('outcome_uncertain')),None)
        if deferred is not None:
            deferred['deferred_fixture'] = checkout.relative_to(root).as_posix()
        else:
            cleanup_fixture(root,checkout)


def query(path, **args):
    return path+'?'+urlencode(args)


def browser_allowed(url, method, site):
    parsed = urlsplit(url)
    if method != 'GET' or parsed.scheme != 'https' or parsed.netloc != urlsplit(ORIGIN).netloc or parsed.fragment:
        return False
    path = parsed.path
    if path == BASE:
        return not parsed.query
    if path in (BASE+'/open',BASE+'/runtime'):
        return parsed.query == urlencode({'site':site})
    if path == REV+'website-observation':
        from urllib.parse import parse_qs
        q = parse_qs(parsed.query, keep_blank_values=True)
        return set(q) == {'site','revision'} and q['site'] == [site] and len(q['revision']) == 1 and bool(re.fullmatch('[a-f0-9]{64}',q['revision'][0]))
    if path.startswith('/api/'):
        return path == '/api/auth/bootstrap/session' and not parsed.query
    return (path == '/applications/web-studio' and parsed.query in (
                urlencode({'site':site}), urlencode({'site':site,'mcel-shell-child':'1'}))
            or path.startswith(('/applications/scripts/','/applications/styles/','/applications/vendor/','/assets/','/static/'))
            or path == '/favicon.ico')


def browser_args(cert=None):
    # Use the same explicit Chromium-only loopback mapping as the gateway labs.
    # Preserve the real hostname, TLS checks, cookie origin and route boundary.
    args=['--no-proxy-server', '--host-resolver-rules=MAP '+HOST+' 127.0.0.1']
    if cert is not None:
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        import base64
        leaf=x509.load_pem_x509_certificate(Path(cert).read_bytes())
        spki=leaf.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
        args.append('--ignore-certificate-errors-spki-list='+base64.b64encode(hashlib.sha256(spki).digest()).decode('ascii'))
    return args


def gateway_timings(headers):
    # Retain only the four numeric durations emitted by our gateway, never
    # arbitrary Server-Timing descriptions or other response headers.
    raw = next((v for k,v in headers.items() if k.lower()=='server-timing'), '')
    return {m.group(1): float(m.group(2)) for part in raw.split(',')
            if (m:=re.fullmatch(r'\s*(auth|upstream|body|gateway);dur=(\d{1,10}(?:\.\d{1,3})?)\s*',part))}


def navigate_web_studio(page, url, evidence):
    """Separate response headers, document readiness, and semantic mount.

    Only record bounded, content-free timing and network metadata. Do not
    collect URLs, response bodies, console text, cookies, or screenshots.
    """
    started=time.monotonic()
    elapsed=lambda: round(time.monotonic()-started,3)
    def document(request):
        return request.is_navigation_request() and request.url == url
    def requested(request):
        if document(request): evidence['document_requested_seconds']=elapsed()
    def responded(response):
        if document(response.request):
            evidence['document_status']=response.status
            evidence['document_headers_seconds']=elapsed()
            evidence['server_timing_ms']=gateway_timings(getattr(response,'headers',{}))
    def failed(request):
        if document(request):
            failure=request.failure or ''
            evidence['document_network_error']=failure if re.fullmatch(r'net::ERR_[A-Z0-9_]+',failure) else 'OTHER'
    page.on('request',requested)
    page.on('response',responded)
    page.on('requestfailed',failed)
    evidence['phase']='document_response'
    # Preserve the original combined 30-second navigation budget.
    response=page.goto(url,wait_until='commit',timeout=30000)
    require(response is not None and response.status == 200,'DEBUG_WEB_STUDIO_PAGE_UNAVAILABLE')
    evidence['document_status']=response.status
    evidence['commit_seconds']=elapsed()
    evidence['phase']='dom_content_loaded'
    remaining=30000-int((time.monotonic()-started)*1000)
    require(remaining>0,'DEBUG_WEB_STUDIO_NAVIGATION_DEADLINE')
    page.wait_for_load_state('domcontentloaded',timeout=remaining)
    evidence['dom_content_loaded_seconds']=elapsed()
    evidence['phase']='semantic_mount'


def native_web_studio_frame(page, site, evidence):
    """Follow the actual shell-mounted native document; never inject a page."""
    evidence['phase']='shell_mount'
    shell=page.locator('body[data-mcel-shell-ready="true"][data-mcel-shell-active-app="web-studio"]')
    shell.wait_for(state='attached',timeout=30000)
    evidence['phase']='native_child_mount'
    child_url=ORIGIN+query('/applications/web-studio',site=site,**{'mcel-shell-child':'1'})
    page.frame_locator('#mcel-shell-frame').locator('#mcel-workbench').wait_for(state='attached',timeout=30000)
    evidence['phase']='semantic_mount'
    # The shell owns the child. Observe its current, fully restored document
    # from the stable parent before resolving the element's actual Frame.
    page.wait_for_function("""async ([url,site]) => {
      const child=document.querySelector('#mcel-shell-frame')?.contentWindow;
      if(!child || child.location.href!==url)return false;
      const w=child.__mcelWorkbench,root=child.document.getElementById('mcel-workbench');
      return (await child.__mcelAppMountReady)===true &&
        w?.appId==='web-studio' && !!root && !root.inert &&
        w.app.readState('state:source')?.site===site &&
        typeof w.app.receipts==='function';
    }""",arg=[child_url,site],timeout=30000)
    element=page.locator('#mcel-shell-frame').element_handle()
    frame=element.content_frame() if element is not None else None
    require(frame is not None and frame.url==child_url,'DEBUG_WEB_STUDIO_NATIVE_FRAME_IDENTITY_MISMATCH')
    return frame


# A live read includes server-side Git inspection. Its settlement deadline is
# separate from the 15-second assertion budget for the rendered metric.
REPOSITORY_SETTLE_MS = 65000
REPOSITORY_RENDER_MS = 15000


def observation_request(url, method, site, revision):
    return (method == 'GET' and url == ORIGIN+query(REV+'website-observation',site=site,revision=revision))


def observation_summary(value, expected):
    """Compare only the expected disposable observation, without raw data."""
    if not isinstance(value,dict): return {'valid_object':False}
    return {'valid_object':True,'ok':value.get('ok') is True,
            'site_matches':value.get('site_id')==expected['site_id'],
            'revision_matches':value.get('revision')==expected['revision'],
            'owner_matches':value.get('ownership')==expected['ownership'],
            'repository_matches':value.get('repository')==expected['repository'],
            'counts_match':value.get('counts')==expected['counts'],
            'registration_matches':value.get('registration')==expected['registration']}


_READOUT_SNAPSHOT = """([baseline, expected]) => {
  const child=document.querySelector('#mcel-shell-frame')?.contentWindow;
  if(!child || child.location.href!==expected.child_url)
      return {app_available:false,frame_identity_matches:false};
  const workbench=child.__mcelWorkbench, app=workbench?.app;
  if(workbench?.appId!=='web-studio'||typeof app?.readState!=='function'||typeof app?.receipts!=='function')
      return {app_available:false,frame_identity_matches:true};
  const root=child.document.getElementById('mcel-workbench');
  const all=app.receipts();
  if(!Array.isArray(all))return {app_available:false,frame_identity_matches:true};
  const latest=all.length?all[all.length-1].sequence:0;
  const source=app.readState('state:source');
  const report=app.readState('state:repository-report');
  const receipts=baseline===null?[]:all.filter(r=>r.sequence>baseline&&r.intentId==='intent:inspect-repository');
  const r=receipts[receipts.length-1];
  const reasons=['Open a website before inspecting its repository','Repository observation superseded; refresh the selected website','Invalid repository observation','Invalid repository change counts','Website request failed','Failed to fetch'];
  const owner=child.document.querySelector('[data-mcel-region="interface-region:web-studio.revisions"] [data-mcel-metric="owner"]');
  return {app_available:true,frame_identity_matches:true,root_ready:!!root&&!root.inert,latest_sequence:latest,source_site_matches:source?.site===expected.site,
      source_revision_matches:source?.revision===expected.revision,receipt_count:receipts.length,
      receipt_disposition:r?.disposition||null,receipt_reason:r?.reason?(reasons.includes(r.reason)?r.reason:'OTHER'):null,
      report_available:!!report,report_site_matches:report?.site===expected.site,
      report_revision_matches:report?.revision===expected.revision,
      report_owner_matches:report?.owner==='Independent website repository',
      report_repository_matches:report?.repository===expected.repository,
      report_total_matches:report?.total===expected.total,
      owner_metric_present:!!owner,owner_metric_matches:!!owner&&owner.textContent.includes('Independent website repository')};
}"""


def verify_repository_readout(page, frame, site, expected, evidence):
    from playwright.sync_api import expect
    detail=evidence['repository_refresh']={'requests':0,'responses':0}
    start=time.monotonic()
    elapsed=lambda: round(time.monotonic()-start,3)
    revision=expected['revision']
    comparison={'site':site,'revision':revision,'repository':expected['repository'],
                'total':str(expected['counts']['total']),
                'child_url':ORIGIN+query('/applications/web-studio',site=site,**{'mcel-shell-child':'1'})}
    detail['phase']='baseline'
    baseline=None
    # The exact request and response remain real browser traffic. No route is
    # fulfilled or repeated by the observer; the read-only allowlist is unchanged.
    responses=[]
    def matches(request): return observation_request(request.url,request.method,site,revision)
    def requested(request):
        if matches(request):
            detail['requests']+=1
            detail.setdefault('request_seconds',elapsed())
    def responded(response):
        if matches(response.request):
            detail['responses']+=1
            detail['http_status']=response.status
            detail['headers_seconds']=elapsed()
            detail['server_timing_ms']=gateway_timings(response.headers)
            responses.append(response)
    def failed(request):
        if matches(request):
            failure=request.failure or ''
            detail['network_error']=failure if re.fullmatch(r'net::ERR_[A-Z0-9_]+',failure) else 'OTHER'
    def snapshot(): return page.evaluate(_READOUT_SNAPSHOT,[baseline,comparison])
    page.on('request',requested);page.on('response',responded);page.on('requestfailed',failed)
    try:
        before=detail['before']=snapshot()
        require(all(before.get(k) for k in ('frame_identity_matches','app_available','root_ready')),
                'DEBUG_WEB_STUDIO_READOUT_CONTEXT_UNAVAILABLE')
        baseline=before.get('latest_sequence')
        require(type(baseline) is int and baseline>=0,'DEBUG_WEB_STUDIO_RECEIPT_BASELINE_INVALID')
        require(before['source_site_matches'] and before['source_revision_matches'],
                'DEBUG_WEB_STUDIO_SOURCE_REVISION_MISMATCH')
        frame.get_by_role('tab',name='Revision Control',exact=True).click()
        region=frame.locator('[data-mcel-region="interface-region:web-studio.revisions"]')
        detail['phase']='refresh_dispatch'
        region.get_by_role('button',name='Refresh repository state').click()
        detail['phase']='refresh_settlement'
        page.wait_for_function('args => ('+_READOUT_SNAPSHOT+')(args).receipt_count>0',
                               arg=[baseline,comparison],timeout=REPOSITORY_SETTLE_MS)
        detail['settled_seconds']=elapsed()
        settled=detail['settled']=snapshot()
        if len(responses)==1:
            try:
                value=responses[0].json()
                detail['response_comparison']=observation_summary(value,expected)
                if isinstance(value,dict):
                    known={'GIT_READ_TIMEOUT','GIT_REFUSED','GIT_UNAVAILABLE','OBSERVATION_TOO_LARGE','STALE_OBSERVATION','INVALID_WEBSITE_SCOPE','WEBSITE_REPOSITORY_MISMATCH','MC_BACKEND_UNAVAILABLE','BACKEND_RESPONSE_TOO_LARGE'}
                    for key in ('code','error'):
                        if isinstance(value.get(key),str) and value[key] in known:
                            detail['backend_error']=value[key]
            except Exception as exc: detail['response_parse_failure']=type(exc).__name__
        require(settled.get('receipt_count')==1 and settled.get('receipt_disposition')=='completed',
                'DEBUG_WEB_STUDIO_REPOSITORY_REFRESH_NOT_COMPLETED')
        require(detail['requests']==1 and detail['responses']==1 and detail.get('http_status')==200,
                'DEBUG_WEB_STUDIO_REPOSITORY_HTTP_WITNESS_MISSING')
        require('response_comparison' in detail,'DEBUG_WEB_STUDIO_REPOSITORY_RESPONSE_UNAVAILABLE')
        require(all(detail['response_comparison'].values()),'DEBUG_WEB_STUDIO_REPOSITORY_RESPONSE_MISMATCH')
        require(all(settled.get(k) for k in ('frame_identity_matches','app_available','root_ready','source_site_matches','source_revision_matches','report_available','report_site_matches','report_revision_matches','report_owner_matches','report_repository_matches','report_total_matches')),
                'DEBUG_WEB_STUDIO_REPOSITORY_STATE_MISMATCH')
        detail['phase']='rendered_metrics'
        expect(region.locator('[data-mcel-metric="owner"]')).to_contain_text('Independent website repository',timeout=REPOSITORY_RENDER_MS)
        details=region.locator('[data-mcel-measurement-detail="exact-fields"]')
        if not details.evaluate('(el) => el.open'): details.locator('summary').click()
        expect(details).to_contain_text(expected['repository'])
        expect(region.locator('[data-mcel-metric="total"]')).to_contain_text(str(expected['counts']['total']))
        detail['phase']='complete'
    except Exception as exc:
        detail['failure_kind']=browser_failure_kind(exc)
        raise
    finally:
        try: detail['final']=snapshot()
        except Exception as exc: detail['snapshot_failure']=browser_failure_kind(exc)
        detail['elapsed_seconds']=elapsed()
        for event,handler in [('request',requested),('response',responded),('requestfailed',failed)]:
            page.remove_listener(event,handler)



def browser_failure_kind(exc):
    """Preserve actionable Playwright error categories, not raw URLs or payloads."""
    message=str(exc).lower()
    for fragment,kind in (
        ('execution context was destroyed','execution_context_destroyed'),
        ('cannot find context','execution_context_missing'),
        ('frame was detached','frame_detached'),
        ('frame has been detached','frame_detached'),
        ('target page, context or browser has been closed','target_closed'),
        ('cannot read properties of','javascript_property_error'),
        ('is not a function','javascript_not_callable'),
        ('referenceerror:','javascript_reference_error'),
        ('syntaxerror:','javascript_syntax_error'),
        ('typeerror:','javascript_type_error'),
        ('blocked a frame with origin','cross_origin_frame'),
    ):
        if fragment in message:return kind
    if type(exc).__name__=='TimeoutError':return 'timeout'
    return type(exc).__name__


def browser_readout(cookie, site, expected, check, cert=None, evidence=None):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import browser_launch_options
    if evidence is None: evidence={}
    evidence['phase']='browser_launch'
    started=time.monotonic()
    with sync_playwright() as pw:
        browser=None
        args=browser_args(cert)
        for label,opts in browser_launch_options():
            try:
                browser=pw.chromium.launch(headless=True,args=args,**opts)
                # The option label may include an operator's executable path.
                evidence['browser_launched']=True
                break
            except Exception:
                continue
        require(browser is not None,'SOURCE_DEBUG_BROWSER_UNAVAILABLE')
        try:
            context = browser.new_context(viewport={'width':1400,'height':900}, service_workers='block')
            name, value = cookie.split('=',1)
            require(name == '__Host-MC-Session','DEBUG_SESSION_COOKIE_INVALID')
            context.add_cookies([{'name':name,'value':value,'url':ORIGIN+'/', 'secure':True,'httpOnly':True,'sameSite':'Strict'}])
            page = context.new_page()
            def restricted_route(route):
                if browser_allowed(route.request.url,route.request.method,site):
                    route.continue_()
                else:
                    evidence['blocked_requests']=evidence.get('blocked_requests',0)+1
                    route.abort()
            context.route('**/*',restricted_route)
            child_url=ORIGIN+query('/applications/web-studio',site=site,**{'mcel-shell-child':'1'})
            child_evidence=evidence['native_child']={}
            def child_response(response):
                if response.request.is_navigation_request() and response.url == child_url:
                    child_evidence['status']=response.status
                    child_evidence['server_timing_ms']=gateway_timings(response.headers)
                    child_evidence['headers_seconds']=round(time.monotonic()-started,3)
            page.on('response',child_response)
            navigate_web_studio(page,ORIGIN+query('/applications/web-studio',site=site),evidence)
            frame=native_web_studio_frame(page,site,evidence)
            evidence['phase']='repository_readout'
            verify_repository_readout(page,frame,site,expected,evidence)
            evidence['phase']='complete'
            check('debug-web-studio-semantic-readout')
            context.close()
        except Exception as exc:
            evidence['failure_kind']=browser_failure_kind(exc)
            raise
        finally:
            evidence['elapsed_seconds']=round(time.monotonic()-started,3)
            browser.close()


def gateway_page_probe(ep,cookie,site,evidence):
    """After a missing browser response, distinguish a gateway page failure.

    A fresh authenticated read is diagnostic only: never substitutes for the
    original browser navigation or repeats the Save.
    """
    started=time.monotonic()
    probe=evidence['gateway_page_probe']={}
    try:
        status,headers,raw=ep.req(query('/applications/web-studio',site=site),cookie=cookie)
        probe['http_status']=status
        probe['html_response']=headers.get('Content-Type','').lower().startswith('text/html')
        probe['response_bytes']=len(raw)
        probe['server_timing_ms']=gateway_timings(headers)
        probe['canonical_shell']=b'id="mcel-shell-frame"' in raw and b'data-mcel-shell-canonical-promoted="true"' in raw
        if status==502:
            try: value=json.loads(raw)
            except (TypeError,ValueError): value={}
            if isinstance(value,dict) and value.get('error') in ('MC_BACKEND_UNAVAILABLE','BACKEND_RESPONSE_TOO_LARGE'):
                probe['gateway_error']=value['error']
    except Exception as exc:
        probe['failure_type']=type(exc).__name__
    finally:
        probe['elapsed_seconds']=round(time.monotonic()-started,3)


def save_traces(root, pid):
    # The existing diagnostics already redact request contents and credentials.
    from tools.mcel_hosted_save_stall_diagnostic import _traces
    return [item for item in _traces(root) if item.get('serverPid') == pid]


def observed_save(ep, cookie, root, pid, checkout, body, evidence):
    """One real Save, with response timing and the existing backend stage trace."""
    try:
        prior = {item['id'] for item in save_traces(root,pid)}
    except (OSError, ValueError, KeyError, TypeError):
        prior = None
    evidence['trace_baseline_available'] = prior is not None
    started = time.monotonic()
    evidence['outcome_uncertain'] = True
    try:
        status, _, raw = ep.req(EDITOR+'project/file/save', method='POST', body=body, cookie=cookie)
        evidence['http_status'] = status
        evidence['outcome_uncertain'] = status >= 500
        try:
            value = json.loads(raw)
        except (ValueError, TypeError):
            value = None
        # Never copy arbitrary response text (which can contain local paths,
        # submitted source, or exceptions). Keep only known gateway codes.
        if isinstance(value,dict) and value.get('error') in ('MC_BACKEND_UNAVAILABLE','BACKEND_RESPONSE_TOO_LARGE'):
            evidence['gateway_error'] = value['error']
        if isinstance(value,dict) and value.get('failed_stage') == 'dry_run':
            evidence['backend_failed_stage'] = 'dry_run'
            details = value.get('details')
            dry = details.get('dry_run') if isinstance(details,dict) else None
            if isinstance(dry,dict) and type(dry.get('timed_out')) is bool:
                evidence['validator_timed_out'] = dry['timed_out']
        require(status == 200, 'DEBUG_API_FAILED_SAVE_'+str(status))
        require(isinstance(value,dict) and value.get('ok') is True,'DEBUG_API_NOT_OK')
        return value
    finally:
        evidence['elapsed_seconds'] = round(time.monotonic()-started,3)
        try:
            current = (checkout/SAVE_PROBE).read_bytes()
            evidence['file_state_at_response'] = ('unchanged' if current == SAVE_BEFORE.encode('utf-8') else
                'edited' if current == SAVE_AFTER.encode('utf-8') else 'unexpected')
        except OSError:
            evidence['file_state_at_response'] = 'unavailable'
        if prior is not None:
            try:
                evidence['backend_traces'] = [item for item in save_traces(root,pid) if item['id'] not in prior]
            except (OSError, ValueError, KeyError, TypeError):
                evidence['trace_collection_failed'] = True
        print('GLR10B6 D save evidence:',json.dumps(evidence),flush=True)


def exercise(ep, cookie, root, pid, check, cert=None, save_evidence=None, browser_evidence=None,
             observation_evidence=None, trace_directory=None):
    def api(path, body=None):
        status, _, raw = ep.req(path, method='POST' if body is not None else 'GET', body=body, cookie=cookie)
        require(status == 200, 'DEBUG_API_FAILED_'+path.split('?')[0].rsplit('/',1)[-1].upper()+'_'+str(status))
        v = json.loads(raw)
        require(v.get('ok') is True,'DEBUG_API_NOT_OK')
        return v
    if save_evidence is None: save_evidence = {}
    with fixture(root, save_evidence, observation_evidence, trace_directory) as (site, checkout):
        check('debug-disposable-website-created')
        repo = checkout.relative_to(root).as_posix()
        head = git(checkout,'rev-parse','HEAD')
        index = (checkout/'.git/index').read_bytes()
        manifest = (checkout/'site.json').read_bytes()
        initial = api(query(BASE+'/open',site=site))
        if browser_evidence is None: browser_evidence={}
        def observe(label):
            started=time.monotonic()
            try: return api(query(REV+'website-observation',site=site,revision=initial['revision']))
            except Exception as exc:
                # A gateway 502 or interrupted response may leave the local
                # read active. Preserve the fixture until its host stops.
                if observation_evidence is not None:
                    observation_evidence['outcome_uncertain']=True
                raise
            finally: browser_evidence.setdefault('direct_observation_seconds',{})[label]=round(time.monotonic()-started,3)
        before = observe('before_save')
        require(before['ownership']=='independent' and Path(before['repository']).resolve()==checkout and
                before['path_prefix']=='' and before['registration']=='unregistered' and before['counts']['total']==0,
                'DEBUG_BASELINE_OWNERSHIP_MISMATCH')
        check('debug-revision-owner-and-clean-baseline')
        v = api(EDITOR+'repository/resolve',{'repo':repo})
        require(Path(v['repository']['directory']).resolve()==checkout and Path(v['git_owner']['repository']).resolve()==checkout,
                'DEBUG_EDITOR_OWNER_MISMATCH')
        check('debug-code-editor-repository-resolution')
        old = SAVE_BEFORE.encode('utf-8'); new = SAVE_AFTER
        v = api(EDITOR+'read',{'repo_scope':repo,'files':[SAVE_PROBE]})
        require(len(v['files'])==1 and v['files'][0]['path']==SAVE_PROBE and v['files'][0]['content']==old.decode(),
                'DEBUG_EDITOR_READ_MISMATCH')
        check('debug-code-editor-read')
        identity(ep,cookie,root,pid)
        require((checkout/SAVE_PROBE).read_bytes()==old,'DEBUG_FIXTURE_CHANGED_BEFORE_SAVE')
        v = observed_save(ep,cookie,root,pid,checkout,{'repo_scope':repo,'path':SAVE_PROBE,'project_root':'.',
                    'expected_before_sha256':hashlib.sha256(old).hexdigest(),'replacement_text':new,
                    'explicit_save':True,'stale_source_checked':True,'write_policy':'explicit-save'},
                    save_evidence)
        require(v.get('savedPath')==SAVE_PROBE and (checkout/SAVE_PROBE).read_bytes()==new.encode(), 'DEBUG_EDITOR_SAVE_MISMATCH')
        check('debug-code-editor-real-save')
        after = observe('after_save')
        require(after['repository']==before['repository'] and after['counts']==
                dict(total=1,staged=0,unstaged=1,untracked=0,conflicted=0,cross_scope=0), 'DEBUG_REVISION_EDIT_NOT_OBSERVED')
        check('debug-revision-service-observes-edit')
        if browser_evidence is None: browser_evidence={}
        try:
            browser_readout(cookie,site,after,check,cert=cert,evidence=browser_evidence)
        except Exception:
            refresh=browser_evidence.get('repository_refresh',{})
            if observation_evidence is not None and refresh.get('requests',0)>0:
                observation_evidence['outcome_uncertain']=(refresh.get('responses',0)!=refresh['requests']
                                                            or refresh.get('http_status') in (None,502))
            if browser_evidence.get('phase')=='document_response' and 'document_status' not in browser_evidence:
                print('GLR10B6 D browser document unavailable; probing authenticated gateway page',flush=True)
                gateway_page_probe(ep,cookie,site,browser_evidence)
            raise
        finally:
            print('GLR10B6 D browser evidence:',json.dumps(browser_evidence),flush=True)
        status, _, raw = ep.req(query(REV+'website-scope',site=site,revision=initial['revision']),cookie=cookie)
        require(status>=400 and json.loads(raw).get('code')=='WEBSITE_REPOSITORY_UNREGISTERED','UNREGISTERED_DEBUG_HANDOFF_NOT_REFUSED')
        check('debug-unregistered-commit-authority-not-granted')
        require(git(checkout,'rev-parse','HEAD')==head and (checkout/'.git/index').read_bytes()==index and
                (checkout/'site.json').read_bytes()==manifest,'DEBUG_FIXTURE_INDEX_HEAD_OR_MANIFEST_CHANGED')
        check('debug-fixture-revision-and-manifest-preserved')
    require(not checkout.exists(),'DEBUG_FIXTURE_CLEANUP_FAILED')
    check('debug-disposable-website-removed')


def observe_great_library(ep,cookie,root,check):
    """Read actual nested checkout and its enrolled project; never edit it."""
    site='great-library';checkout=direct(root/'runtime/websites'/site)
    require(checkout.is_dir() and (checkout/'.git').is_dir(),'UNIFIED_GREAT_LIBRARY_CHECKOUT_REQUIRED')
    def snapshot():
        return (git(checkout,'rev-parse','HEAD'),(checkout/'.git/index').read_bytes(),
                (checkout/'site.json').read_bytes(),git(checkout,'status','--porcelain=v1','-z'))
    before=snapshot()
    def get(path):
        status,_,raw=ep.req(path,cookie=cookie)
        require(status==200,'GREAT_LIBRARY_READ_OR_ENROLLMENT_UNAVAILABLE')
        v=json.loads(raw);require(v.get('ok') is True,'GREAT_LIBRARY_READ_NOT_OK');return v
    try:
        opened=get(query(BASE+'/open',site=site));rev=opened['revision']
        observed=get(query(REV+'website-observation',site=site,revision=rev))
        require(observed['ownership']=='independent' and Path(observed['repository']).resolve()==checkout
                and observed['path_prefix']=='' and observed['head_oid']==before[0].decode().strip(),
                'GREAT_LIBRARY_LIVE_OWNER_MISMATCH')
        check('actual-great-library-repository-observed')
        scoped=get(query(REV+'website-scope',site=site,revision=rev))
        require(observed['registration']=='registered' and Path(scoped['project']['path']).resolve()==checkout
                and scoped['project']['write_scope_admitted'] is True and not scoped['project']['locked'],
                'GREAT_LIBRARY_RUNNING_HOST_ENROLLMENT_NOT_ADMITTED')
        check('actual-great-library-revision-handoff-admitted')
        return {'repository':str(checkout),'head_oid':observed['head_oid'],'branch':observed['branch'],
                'registration':observed['registration'],'project_id':scoped['project_id']}
    finally:
        require(snapshot()==before,'ACTUAL_GREAT_LIBRARY_SOURCE_STATE_CHANGED')
        check('actual-great-library-head-index-manifest-status-preserved')


def run(candidate):
    """Only the explicit D lane starts or reuses a source-backed Debug host."""
    result={'status':'INCOMPLETE','scope':'unified-source-debug-functional', 'gateway':ORIGIN,
            'checks':{},'live_github_publication':'NOT_RUN','actual_great_library_enrollment':'NOT_RUN',
            'full_revision_control_ui_handoff':'NOT_RUN','primary_gateway_used':False,
            'installed_debug_used':False,'full_supervisor_started':False,
            'started_profile':'real-viewport-and-hardened-gateway-only'}
    def check(name):
        result['checks'][name]='PASS'; print('GLR10B6 D',name,'PASS',flush=True)
    try:
        require(os.name=='nt','WINDOWS_SOURCE_DEBUG_REQUIRED')
        root=source_root(candidate);result['source_root']=str(root);check('local-source-checkout-verified')
        fingerprint=source_fingerprint(root);result['source_fingerprint']=fingerprint
        with source_host(root,result,check) as (state,pair):
            from main_computer.auth_bootstrap import proof_file_path, _sid
            from main_computer.auth_windows_acl import already_private
            proof=direct(proof_file_path(state));cert=direct(state/'tls-cert-localhost.pem')
            require(proof.is_file() and cert.is_file() and already_private(proof,_sid(),directory=False),
                    'SOURCE_DEBUG_AUTH_FILES_NOT_PRIVATE_OR_MISSING')
            from tools.mcel_gateway_domain_acceptance import Endpoint
            ep=Endpoint('debug',{'gateway':GATEWAY_PORT,'backend':APP_PORT,'cert':str(cert),'proof':str(proof)})
            cookie=None
            try:
                cookie=ep.login(); require(ep.authenticated(cookie),'DEBUG_AUTHENTICATION_FAILED')
                pid=pair[1];identity(ep,cookie,root,pid); check('authenticated-local-source-debug-identity')
                require(listener_pair(listeners())==pair,'DEBUG_PROCESS_CHANGED')
                result['status']='FAIL'
                result['great_library']=observe_great_library(ep,cookie,root,check)
                result['actual_great_library_enrollment']='PASS_READ_ONLY'
                # Pin only the locally provisioned test certificate; an existing
                # managed host uses the normal trusted browser path.
                pin=cert if result['launch']!='existing-managed-source-debug' else None
                result['save_evidence']={}
                result['browser_evidence']={}
                result['observation_evidence']={'outcome_uncertain':False}
                exercise(ep,cookie,root,pid,check,cert=pin,save_evidence=result['save_evidence'],
                         browser_evidence=result['browser_evidence'],observation_evidence=result['observation_evidence'],
                         trace_directory=result.get('observation_trace_directory'))
                identity(ep,cookie,root,pid);check('debug-runtime-identity-after-test')
                require(listener_pair(listeners())==pair and source_fingerprint(root)==fingerprint,'DEBUG_PROCESS_OR_SOURCE_CHANGED')
                result['status']='PASS'
            finally:
                if cookie is not None:
                    ep.revoke(cookie);check('debug-disposable-session-revoked')
    except Exception as exc:
        reason=str(exc)
        result['reason']=reason if re.fullmatch('[A-Z0-9_]+',reason) else type(exc).__name__
        result['failure_details']=failure_details(exc)
        print('GLR10B6 D failure details:',json.dumps(result['failure_details']),flush=True)
        if result['status']=='PASS': result['status']='FAIL'
    evidence = next((e for e in (result.get('save_evidence',{}),result.get('observation_evidence',{}))
                     if e.get('deferred_fixture')),{})
    if evidence.get('deferred_fixture'):
        if result['checks'].get('test-owned-debug-stopped') == 'PASS':
            try:
                cleanup_fixture(root,root/evidence['deferred_fixture'])
                evidence['fixture_cleanup']='PASS_AFTER_HOST_STOP'
                check('debug-disposable-website-removed-after-host-stop')
            except Exception as exc:
                evidence['fixture_cleanup']='FAIL'
                evidence['cleanup_failure_details']=failure_details(exc)
                result['status']='FAIL'
        else:
            evidence['fixture_cleanup']='RETAINED_UNTIL_HOST_SETTLES'
            print('GLR10B6 D uncertain request: disposable fixture retained',evidence['deferred_fixture'],flush=True)
    return result


if __name__=='__main__':
    # Internal child entrypoint. All public use is through acceptance stage D.
    if len(sys.argv)!=3 or sys.argv[1]!='--serve-source':
        raise SystemExit('Use python -m tools.glr10b6_acceptance --stage D')
    serve_source(Path.cwd().resolve(),Path(sys.argv[2]).resolve())
