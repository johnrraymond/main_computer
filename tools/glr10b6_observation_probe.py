"""Bounded, content-free observation traces for the GLR10B6 test-owned host.

Installed only by serve_source(), not by production or the managed Debug host.
Wraps the actual request path; never changes a request, timeout, or decision.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit
import uuid

ACTIVE = ContextVar('glr10b6_observation_trace', default=None)
DIRECTORY = 'observation-traces'
SCHEMA = 'glr10b6.observation-trace.v1'
SITE = re.compile(r'glr10-debug-[0-9a-f]{32}\Z')
ROUTES = {
    '/api/revision/website-observation': 'repository-observation',
    '/api/applications/web-studio/projects/open': 'website-open',
    '/api/applications/web-studio/projects/runtime': 'website-runtime',
}
MAX_REQUESTS = 48
MAX_EVENTS = 256
MAX_TRACE_BYTES = 256 * 1024
SAMPLE_INTERVAL = 5.0
STACK_FILES = frozenset((
    'auth_bootstrap.py', 'auth_bootstrap_service_deployment.py', 'hardened_ingress.py',
    'viewport_server.py', 'viewport_http.py', 'viewport_route_dispatch.py',
    'viewport_routes_revision_service.py', 'web_studio_project_routes.py',
    'website_scope.py', 'service.py', 'cutover.py', 'website_mutation_authority.py',
    'website_project_manifest.py', 'web_studio_runtime.py', 'blog_install.py',
    'web_studio_glr_binding.py', 'web_studio_glr_contract.py', 'web_studio_glr_local.py',
    'web_studio_read_probe.py', 'subprocess.py', 'threading.py', 'socket.py',
    'client.py', 'ssl.py', 'contextlib.py', 'pathlib.py', 'ntpath.py',
))


def site_key(site):
    return hashlib.sha256(site.encode('ascii')).hexdigest()[:20]


def request_key(path):
    return hashlib.sha256(path.encode('utf-8')).hexdigest()[:20]


def selection(method, path):
    """Accept only exact disposable-site read routes; never trace live sites."""
    if method != 'GET' or not isinstance(path, str) or len(path) > 512:
        return None
    try:
        u = urlsplit(path)
        if u.scheme or u.netloc or u.fragment or u.path not in ROUTES:
            return None
        q = parse_qs(u.query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
        names = {'site', 'revision'} if ROUTES[u.path] == 'repository-observation' else {'site'}
        if set(q) != names or any(len(v) != 1 for v in q.values()) or not SITE.fullmatch(q['site'][0]):
            return None
        if 'revision' in q and not re.fullmatch('[0-9a-f]{64}', q['revision'][0]):
            return None
        return site_key(q['site'][0]), request_key(path), ROUTES[u.path]
    except (ValueError, UnicodeError):
        return None


def _stack(ident):
    frame = sys._current_frames().get(ident)
    out = []
    while frame is not None and len(out) < 18:
        file = Path(frame.f_code.co_filename).name
        if file in STACK_FILES:
            out.append({'file': file, 'function': frame.f_code.co_name, 'line': frame.f_lineno})
        frame = frame.f_back
    return out


class Recorder:
    def __init__(self, directory, selected, role, source):
        site, key, route = selected
        self.path = directory/(site+'-'+role+'-'+uuid.uuid4().hex+'.jsonl')
        self.clock = time.monotonic()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.stages = []
        self.count = self.size = self.dropped = 0
        self.ident = threading.get_ident()
        self.stream = self.path.open('x', encoding='utf-8', newline='\n')
        self.meta = dict(schema=SCHEMA, role=role, source=source, route=route,
                         request_key=key, pid=os.getpid(), start_monotonic=self.clock)
        self.write('request_enter')
        self.worker = threading.Thread(target=self.watch, daemon=True, name='glr10-observation-watch')
        try:
            self.worker.start()
        except RuntimeError:
            self.stream.close()
            raise

    def write(self, event, **extra):
        # No request data, argv, cookie, paths, locals, or exception strings.
        # Reserve space for a terminal marker even when details hit their cap.
        try:
            with self.lock:
                terminal = event in ('request_complete', 'request_error')
                if event=='still_active' and self.stop.is_set():
                    return
                if self.count >= MAX_EVENTS-(0 if terminal else 1):
                    self.dropped += 1
                    return
                row = dict(event=event, elapsed=round(time.monotonic()-self.clock, 3),
                           stages=list(self.stages), **extra)
                if event=='request_enter': row.update(self.meta)
                if terminal: row['dropped_events']=self.dropped
                line = json.dumps(row, separators=(',', ':'))+'\n'
                size = len(line.encode('utf-8'))
                if self.size+size > MAX_TRACE_BYTES-(0 if terminal else 2048):
                    self.dropped += 1
                    return
                self.stream.write(line)
                self.stream.flush()
                self.count += 1
                self.size += size
        except (OSError, ValueError):
            # A diagnostic filesystem failure may not alter request semantics.
            pass

    @contextmanager
    def stage(self, label):
        self.stages.append(label)
        start = time.monotonic()
        self.write('stage_enter')
        status = 'completed'
        try:
            yield
        except BaseException:
            status = 'error'
            raise
        finally:
            self.write('stage_exit', status=status, duration=round(time.monotonic()-start, 3))
            self.stages.pop()

    def watch(self):
        for _ in range(24):
            if self.stop.wait(SAMPLE_INTERVAL):
                return
            self.write('still_active', stack=_stack(self.ident))

    def close(self, status):
        self.stop.set()
        self.write('request_complete' if status=='completed' else 'request_error', status=status)
        try:
            # Bounded wait; the daemon is not part of the request's decision.
            self.worker.join(.1)
            with self.lock:
                self.stream.close()
        except (OSError, ValueError):
            pass


@contextmanager
def stage(label):
    trace = ACTIVE.get()
    if trace is None:
        yield
    else:
        with trace.stage(label):
            yield


def _stage_wrapper(original, label):
    @wraps(original)
    def wrapped(*args, **kwargs):
        with stage(label):
            return original(*args, **kwargs)
    return wrapped


def _context_wrapper(original, label):
    @contextmanager
    @wraps(original)
    def wrapped(*args, **kwargs):
        # Measure acquiring the actual lock/connection separately from work
        # performed under it. ExitStack preserves the original exit semantics.
        with ExitStack() as stack:
            with stage(label):
                value = stack.enter_context(original(*args, **kwargs))
            yield value
    return wrapped


def _git_wrapper(original):
    @wraps(original)
    def wrapped(self, root, *args, **kwargs):
        # Only the fixed command verb; never reveal pathspecs, refs or argv.
        verb = args[1] if len(args)>1 and args[0]=='--literal-pathspecs' else args[0] if args else ''
        known = {'rev-parse','symbolic-ref','config','status','ls-files','show-ref','check-ignore',
                 'cat-file','rev-list','for-each-ref','ls-tree','diff','log'}
        with stage('git.'+(verb if verb in known else 'other')):
            return original(self, root, *args, **kwargs)
    return wrapped


@contextmanager
def install(directory, gateway_handler, viewport_handler):
    """Install reversible test-host-only instrumentation before serving HTTP."""
    from main_computer import hardened_ingress, viewport_routes_revision_service as routes
    from main_computer.revision_service import website_scope as scope
    from main_computer.revision_service.service import Git, RevisionService
    from main_computer import web_studio_project_routes as web_routes

    directory = Path(directory)
    directory.mkdir(exist_ok=True)
    saved = []
    guard = threading.Lock()
    used = 0

    def replace(obj, name, make):
        original = getattr(obj, name)
        # Restoring an inherited member must remove the temporary override.
        owned = name in vars(obj)
        saved.append((obj, name, original, owned))
        setattr(obj, name, make(original))

    def outer(original, role, method_from_args):
        @wraps(original)
        def wrapped(handler, *args, **kwargs):
            nonlocal used
            method = args[0] if method_from_args and args else 'GET'
            selected = selection(method, handler.path)
            if selected is None:
                return original(handler, *args, **kwargs)
            # Fetch metadata only labels the observed transport, never admits it.
            source = 'browser' if handler.headers.get('Sec-Fetch-Site')=='same-origin' and handler.headers.get('Sec-Fetch-Mode') in ('cors','same-origin') else 'direct-or-unknown'
            try:
                with guard:
                    if used >= MAX_REQUESTS:
                        trace = None
                    else:
                        used += 1
                        trace = Recorder(directory, selected, role, source)
            except (OSError, RuntimeError, ValueError):
                trace = None
            if trace is None:
                return original(handler, *args, **kwargs)
            token = ACTIVE.set(trace)
            status = 'completed'
            try:
                with trace.stage(role+'.request'):
                    return original(handler, *args, **kwargs)
            except BaseException:
                status = 'error'
                raise
            finally:
                ACTIVE.reset(token)
                trace.close(status)
        return wrapped

    def response(original):
        @wraps(original)
        def wrapped(self, code, *args, **kwargs):
            trace = ACTIVE.get()
            if trace is not None and isinstance(code,int) and 100<=code<=599:
                trace.write('response_status', http_status=int(code))
            return original(self, code, *args, **kwargs)
        return wrapped

    try:
        replace(gateway_handler, '_proxy', lambda fn:outer(fn,'gateway',True))
        replace(viewport_handler, 'do_GET', lambda fn:outer(fn,'viewport',False))
        for cls in (gateway_handler, viewport_handler):
            replace(cls, 'send_response', response)
        for obj, name, label in (
            (gateway_handler,'_authorized','gateway.authorize'),
            (hardened_ingress,'admit','viewport.admit'),
            (routes,'handle_if_revision','revision.handler'),
            (routes,'scope_config','revision.scope_config'),
            (routes,'dispatch','revision.dispatch'),
            (scope,'observe','revision.observe'),
            (scope,'_website_context','website.context'),
            (scope,'load_website_project','website.load_project'),
            (scope,'_website_revision','website.revision_hash'),
            (scope,'_covered','revision.coverage'),
            (RevisionService,'resolve_owner','revision.resolve_owner'),
            (RevisionService,'record','revision.registry_record'),
            (Git,'state','git.state'),
            (Git,'changes','git.changes'),
            (Git,'_probe','git.probe'),
            (web_routes,'handle_web_studio_projects','website.http_handler'),
            (viewport_handler,'_send_json','viewport.send_json'),
        ):
            replace(obj,name,lambda fn,label=label:_stage_wrapper(fn,label))
        replace(scope,'authority',lambda fn:_context_wrapper(fn,'website.authority_acquire'))
        replace(RevisionService,'db',lambda fn:_context_wrapper(fn,'revision.registry_acquire'))
        replace(Git,'run',_git_wrapper)
        yield
    finally:
        for obj,name,original,owned in reversed(saved):
            if owned:setattr(obj,name,original)
            else:delattr(obj,name)


def collect(directory, site):
    """Bounded summaries from the exact disposable site's trace files."""
    result = {'available': False, 'directory_available': False, 'traces': []}
    if directory is None or not SITE.fullmatch(site):
        return result
    directory=Path(directory)
    if not directory.is_dir() or directory.is_symlink():
        return result
    result['directory_available']=True
    for path in sorted(directory.glob(site_key(site)+'-*.jsonl'))[:MAX_REQUESTS]:
        try:
            if path.is_symlink() or path.stat().st_size>MAX_TRACE_BYTES:
                continue
            raw=path.read_bytes()
            # A sample collected during an append may end in an incomplete line.
            lines=raw.splitlines() if raw.endswith(b'\n') else raw.split(b'\n')[:-1]
            rows=[json.loads(line) for line in lines[:MAX_EVENTS]]
            if not rows or rows[0].get('schema')!=SCHEMA:continue
            first,last=rows[0],rows[-1]
            sample=next((row for row in reversed(rows) if row.get('event')=='still_active'),None)
            status=next((row.get('http_status') for row in reversed(rows) if row.get('event')=='response_status'),None)
            timings=[dict(stages=row['stages'],duration=row['duration'],status=row['status'])
                     for row in rows if row.get('event')=='stage_exit']
            result['traces'].append(dict(file=path.name,role=first['role'],route=first['route'],
                source=first['source'],request_key=first['request_key'],pid=first['pid'],
                start_monotonic=first['start_monotonic'],elapsed=last['elapsed'],
                status='settled' if last['event'] in ('request_complete','request_error') else 'active',
                last_event=last['event'],last_stages=last['stages'],http_status=status,
                sample=sample,stage_timings=timings,dropped_events=last.get('dropped_events')))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    result['traces'].sort(key=lambda row:row['start_monotonic'])
    result['available']=bool(result['traces'])
    return result
