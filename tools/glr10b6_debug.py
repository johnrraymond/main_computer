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
SOURCE_FILES = (
    'tools/glr10b6_debug.py',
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
    'main_computer/web_studio_project_routes.py',
    'main_computer/website_project_manifest.py',
    'main_computer/mcel_web_studio_application.py',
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
    from main_computer.viewport_server import ViewportServer
    from tools.mcel_onlyoffice_cutover import running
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
    with running(LocalViewport(('127.0.0.1',APP_PORT),config,verbose=False)) as app:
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
            check('existing-source-debug-selected')
            yield state,pair
            return
    runs=direct(root/RUN_ROOT); runs.mkdir(parents=True,exist_ok=True)
    run=direct(runs/('run-'+uuid.uuid4().hex));run.mkdir()
    log=run/'host.log'; result['launch']='test-owned-source-debug';result['host_log']=str(log)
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


@contextmanager
def fixture(root):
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
        (checkout/'probe.txt').write_bytes(b'GLR10 debug baseline\n')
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
        direct(checkout)
        # Only the exclusively created disposable directory is removed.
        require(checkout.parent == parent and re.fullmatch(r'glr10-debug-[0-9a-f]{32}', checkout.name),
                'DEBUG_FIXTURE_CLEANUP_SCOPE_REFUSED')
        remove_owned_tree(checkout)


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
    return (path == '/applications/web-studio' and parsed.query == urlencode({'site':site})
            or path.startswith(('/applications/scripts/','/applications/styles/','/applications/vendor/','/assets/','/static/'))
            or path == '/favicon.ico')


def browser_readout(cookie, site, expected, check, cert=None):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser, browser_launch_options
    with sync_playwright() as pw:
        if cert is None:
            browser, _ = launch_semantic_browser(pw)
        else:
            # The test-owned leaf is pinned, as in the existing TLS labs;
            # never disable general certificate verification or alter OS trust.
            from cryptography import x509
            from cryptography.hazmat.primitives import serialization
            import base64
            leaf=x509.load_pem_x509_certificate(Path(cert).read_bytes())
            spki=leaf.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
            pin=base64.b64encode(hashlib.sha256(spki).digest()).decode('ascii')
            browser=None
            for _,opts in browser_launch_options():
                try:
                    browser=pw.chromium.launch(headless=True,args=['--no-proxy-server','--ignore-certificate-errors-spki-list='+pin],**opts)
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
            context.route('**/*',lambda route: route.continue_() if browser_allowed(route.request.url,route.request.method,site) else route.abort())
            response = page.goto(ORIGIN+query('/applications/web-studio',site=site),wait_until='domcontentloaded',timeout=30000)
            require(response is not None and response.status == 200,'DEBUG_WEB_STUDIO_PAGE_UNAVAILABLE')
            page.wait_for_function('async () => (await window.__mcelAppMountReady) === true && window.__mcelWorkbench?.app.readState("state:source")?.site === '+json.dumps(site),timeout=30000)
            page.get_by_role('tab',name='Revision Control',exact=True).click()
            region = page.locator('[data-mcel-region="interface-region:web-studio.revisions"]')
            region.get_by_role('button',name='Refresh repository state').click()
            expect(region.locator('[data-mcel-metric="owner"]')).to_contain_text('Independent website repository',timeout=15000)
            details=region.locator('[data-mcel-measurement-detail="exact-fields"]')
            if not details.evaluate('(el) => el.open'): details.locator('summary').click()
            expect(details).to_contain_text(expected['repository'])
            expect(region.locator('[data-mcel-metric="total"]')).to_contain_text(str(expected['counts']['total']))
            check('debug-web-studio-semantic-readout')
            context.close()
        finally:
            browser.close()


def exercise(ep, cookie, root, pid, check, cert=None):
    def api(path, body=None):
        status, _, raw = ep.req(path, method='POST' if body is not None else 'GET', body=body, cookie=cookie)
        require(status == 200, 'DEBUG_API_FAILED_'+path.split('?')[0].rsplit('/',1)[-1].upper()+'_'+str(status))
        v = json.loads(raw)
        require(v.get('ok') is True,'DEBUG_API_NOT_OK')
        return v
    with fixture(root) as (site, checkout):
        check('debug-disposable-website-created')
        repo = checkout.relative_to(root).as_posix()
        head = git(checkout,'rev-parse','HEAD')
        index = (checkout/'.git/index').read_bytes()
        manifest = (checkout/'site.json').read_bytes()
        initial = api(query(BASE+'/open',site=site))
        def observe(): return api(query(REV+'website-observation',site=site,revision=initial['revision']))
        before = observe()
        require(before['ownership']=='independent' and Path(before['repository']).resolve()==checkout and
                before['path_prefix']=='' and before['registration']=='unregistered' and before['counts']['total']==0,
                'DEBUG_BASELINE_OWNERSHIP_MISMATCH')
        check('debug-revision-owner-and-clean-baseline')
        v = api(EDITOR+'repository/resolve',{'repo':repo})
        require(Path(v['repository']['directory']).resolve()==checkout and Path(v['git_owner']['repository']).resolve()==checkout,
                'DEBUG_EDITOR_OWNER_MISMATCH')
        check('debug-code-editor-repository-resolution')
        old = b'GLR10 debug baseline\n'; new = 'GLR10 debug edited\n'
        v = api(EDITOR+'read',{'repo_scope':repo,'files':['probe.txt']})
        require(len(v['files'])==1 and v['files'][0]['path']=='probe.txt' and v['files'][0]['content']==old.decode(),
                'DEBUG_EDITOR_READ_MISMATCH')
        check('debug-code-editor-read')
        identity(ep,cookie,root,pid)
        require((checkout/'probe.txt').read_bytes()==old,'DEBUG_FIXTURE_CHANGED_BEFORE_SAVE')
        v = api(EDITOR+'project/file/save',{'repo_scope':repo,'path':'probe.txt','project_root':'.',
                    'expected_before_sha256':hashlib.sha256(old).hexdigest(),'replacement_text':new,
                    'explicit_save':True,'stale_source_checked':True,'write_policy':'explicit-save'})
        require(v.get('savedPath')=='probe.txt' and (checkout/'probe.txt').read_bytes()==new.encode(), 'DEBUG_EDITOR_SAVE_MISMATCH')
        check('debug-code-editor-real-save')
        after = observe()
        require(after['repository']==before['repository'] and after['counts']==
                dict(total=1,staged=0,unstaged=1,untracked=0,conflicted=0,cross_scope=0), 'DEBUG_REVISION_EDIT_NOT_OBSERVED')
        check('debug-revision-service-observes-edit')
        browser_readout(cookie,site,after,check,cert=cert)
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
                exercise(ep,cookie,root,pid,check,cert=pin)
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
    return result


if __name__=='__main__':
    # Internal child entrypoint. All public use is through acceptance stage D.
    if len(sys.argv)!=3 or sys.argv[1]!='--serve-source':
        raise SystemExit('Use python -m tools.glr10b6_acceptance --stage D')
    serve_source(Path.cwd().resolve(),Path(sys.argv[2]).resolve())
