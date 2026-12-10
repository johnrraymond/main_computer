"""API-only disposable Coolify acceptance. No direct host access or SSH credentials.

Canonical saved source, WS09D2 artifact admission and runtime integrity are reused.
The controller owns service creation/update/start/stop. No host binds or terminal API.
"""
from __future__ import annotations

import argparse
import base64
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import http.client
import ipaddress
import json
import re
import secrets
import shutil
import socket
import ssl
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from main_computer import website_project_manifest as w
from main_computer import web_studio_remote_release as remote
from main_computer.website_mutation_authority import authority, atomic_bytes
from main_computer.website_coolify_harness import (
    registered_controller, inventory as discover, environments,
    verify_project, verify_server, Coolify, UUID,
)
from deploy.coolify import remote_site_release as protocol

ROOT = Path(__file__).resolve().parents[1]
REPORTS = Path('runtime/reports/web-studio/WS09D2A')
SITE = re.compile(r'ws09d2-[a-f0-9]{16}\Z')
LABEL = 'io.main-computer.ws09d2a'
DIRECTUS = 'directus/directus:11.5.1'
PYTHON = 'python:3.12-slim'
NGINX = 'nginx:alpine'
WEBSITE_ENVIRONMENT = 'website-harness'
PRIVATE = ('ssh_password.local', '.env', 'builder.json', 'data/content.sqlite',
           'dist/data/content.sqlite', 'assets/credentials.json')
# Same accepted bootstrap identity as website_project_manifest._directus_admin_credentials.
# Directus rejects the reserved .invalid TLD during first-admin creation.
EMAIL = 'admin@example.com'


class Refused(RuntimeError):
    pass


def require(value, reason):
    if not value:
        raise Refused(reason)


def digest(value):
    return hashlib.sha256(str(value).encode('utf-8')).hexdigest()


def rows(value, key):
    if isinstance(value, dict):
        value = value.get(key, value.get('data'))
    require(isinstance(value, list) and all(isinstance(x, dict) for x in value), 'INVALID_CONTROLLER_INVENTORY')
    return value


def wait(fn, seconds, reason):
    deadline = time.monotonic() + seconds
    while True:
        result = fn()
        if result:
            return result
        require(time.monotonic() < deadline, reason)
        time.sleep(min(3, max(0, deadline-time.monotonic())))


class Journal:
    def __init__(self, path, data=None):
        self.path = path
        if data is None:
            self.data = json.loads(path.read_text(encoding='utf-8'))
        else:
            require(not path.exists(), 'RUN_ALREADY_EXISTS')
            self.data = data
            self.set()

    def set(self, **data):
        self.data.update(data)
        atomic_bytes(self.path, (json.dumps(self.data, indent=2, sort_keys=True)+'\n').encode('utf-8'))

    def stage(self, value):
        self.set(stage=value)
        print('WS09D2A', value, flush=True)

    def passed(self, gate):
        self.set(checks={**self.data.get('checks', {}), gate:'PASS'})
        print('WS09D2A', gate, 'PASS', flush=True)


# All evidence belongs to this website run. Never print Compose, CMS
# credentials, arbitrary response bodies or unclassified log lines.
_TRACE = ContextVar('website_trace', default=None)


def safe_state(value):
    if isinstance(value,str) and re.fullmatch(r'(?:running|exited|stopped|starting|restarting|created|unknown|degraded|unhealthy|healthy|dead|paused|removing)(?::(?:unknown|healthy|unhealthy|starting))?(?::excluded)?',value.lower()):
        return value.lower()
    return 'unknown'


def failure(exc):
    if isinstance(exc,ssl.SSLCertVerificationError):
        return {'code':'TLS_CERTIFICATE_UNVERIFIED','verify_code':getattr(exc,'verify_code',None)}
    if isinstance(exc,ssl.SSLError):return {'code':'TLS_HANDSHAKE_FAILED'}
    if isinstance(exc,socket.gaierror):return {'code':'DNS_LOOKUP_FAILED'}
    if isinstance(exc,ConnectionRefusedError):return {'code':'CONNECTION_REFUSED'}
    if isinstance(exc,TimeoutError):return {'code':'REQUEST_TIMEOUT'}
    if isinstance(exc,http.client.HTTPException):return {'code':'HTTP_PROTOCOL_FAILED'}
    if isinstance(exc,Refused) and re.fullmatch(r'[A-Z0-9_]{1,100}',str(exc)):
        return {'code':str(exc)}
    # The website API adapter already classifies errors without exposing bodies.
    code=getattr(exc,'code',None);e=getattr(exc,'evidence',{})
    if isinstance(code,str) and re.fullmatch(r'WEBSITE_COOLIFY_[A-Z0-9_]{1,90}',code):
        result={'code':code}
        if isinstance(e,dict):
            if type(e.get('http_status')) is int:result['http_status']=e['http_status']
            classification=e.get('classification')
            if classification in ('container-not-running','container-not-found','resource-not-found','not-found','bad-request','unauthenticated','forbidden','method-not-supported','validation-error','rate-limited','server-error','http-error','already-running'):result['classification']=classification
            if isinstance(e.get('response_sha256'),str) and re.fullmatch(r'[a-f0-9]{64}',e['response_sha256']):result['response_sha256']=e['response_sha256']
        return result
    return {'code':'CONNECTION_FAILED' if isinstance(exc,OSError) else 'UNCLASSIFIED_FAILURE','exception_type':type(exc).__name__}


class Trace:
    def __init__(self,j):
        self.j=j;self.start=time.monotonic();self.path=j.path.parent/'observations.jsonl'
        self.last_state=None;self.last_problem=None;self.last_heartbeat=self.start
        j.set(observations_file=self.path.name)

    def emit(self,event,**fields):
        row={'at':datetime.now(timezone.utc).isoformat(),'stage':self.j.data.get('stage'),'elapsed_seconds':round(time.monotonic()-self.start,2),'event':event,**fields}
        encoded=json.dumps(row,separators=(',',':'),sort_keys=True)
        with self.path.open('a',encoding='utf-8') as stream:
            stream.write(encoded+'\n');stream.flush()
        update={'last_event':row}
        if event in ('https-failure','runtime-pending','release-verification-failed'):update['last_runtime_problem']=row
        self.j.set(**update)
        now=time.monotonic()
        # Keep the full structured trace on disk, not in the operator console.
        if event=='service-state':
            state=(fields.get('status'),tuple((x['name'],x['status']) for x in fields.get('components',[])))
            if state!=self.last_state or now-self.last_heartbeat>=15:
                print('WEBSITE STATE',state[0],', '.join(n+'='+v for n,v in state[1]),'elapsed',row['elapsed_seconds'],'s',flush=True)
                self.last_heartbeat=now
            self.last_state=state
        elif event in ('https-failure','runtime-pending','api-failure','release-verification-failed'):
            # The HTTPS wrapper and its caller report the same code.
            problem=(fields.get('code'),fields.get('classification'))
            if problem!=self.last_problem:
                print('WEBSITE PROBLEM',fields.get('code'),fields.get('classification') or '',flush=True)
                self.last_problem=problem
        elif event in ('start-request-acknowledged','recovery-observe-only','recovery-failed-activity-admitted','release-verified','reconcile-timeout','startup-not-running'):
            print('WEBSITE',event,json.dumps(fields,separators=(',',':')),flush=True)


def trace(event,**fields):
    active=_TRACE.get()
    if active is not None:active.emit(event,**fields)


def api_call(client,method,path,body=None,**kwargs):
    # Only paths generated by this harness, never URLs, bodies or token values.
    endpoint=path.split('?',1)[0]
    trace('api-request',method=method,endpoint=endpoint)
    start=time.monotonic()
    try:
        result=client.request(method,path,**kwargs) if body is None else client.request(method,path,body,**kwargs)
    except Exception as exc:
        trace('api-failure',method=method,endpoint=endpoint,seconds=round(time.monotonic()-start,2),**failure(exc));raise
    info=getattr(client,'last_evidence',None)
    status=info.get('http_status') if isinstance(info,dict) else None
    trace('api-response',method=method,endpoint=endpoint,seconds=round(time.monotonic()-start,2),http_status=status if type(status) is int else None)
    return result


def service_snapshot(client,j):
    rid=j.data['resource'];item=api_call(client,'GET','/services/'+rid)
    require(item.get('uuid')==rid and item.get('name')==j.data['target']['site'] and item.get('description')=='WS09D2A API disposable '+j.data['target']['site'] and item.get('environment_id')==j.data['placement']['environment_id'],'RESOURCE_OWNERSHIP_UNVERIFIED')
    components=[]
    # Coolify versions can classify Directus as an application or database.
    for kind in ('applications','databases'):
        values=item.get(kind) or []
        if not isinstance(values,list):continue
        for component in values:
            if not isinstance(component,dict):continue
            name=component.get('name');uid=component.get('uuid')
            if name not in ('web','cms') or not isinstance(uid,str) or not UUID.fullmatch(uid):continue
            entry={'name':name,'uuid':uid,'kind':kind,'status':safe_state(component.get('status'))}
            # Not all controller releases expose an exit code.
            code=component.get('exit_code')
            if type(code) is int:entry['exit_code']=code
            components.append(entry)
    require(len({p['name'] for p in components})==len(components),'COMPONENT_IDENTITY_AMBIGUOUS')
    snapshot={'resource':rid,'status':safe_state(item.get('status')),'components':components}
    trace('service-state',**snapshot)
    j.set(last_service_state=snapshot)
    return snapshot


def safe_log_summary(logs):
    if not isinstance(logs,str) or not logs.strip():return {}
    # Explicit known symptoms, not a claim to have identified root cause.
    patterns={
        'CMS_NOT_READY':'cms_not_ready','connection refused':'connection_refused',
        'no space left on device':'disk_full','permission denied':'permission_denied',
        'argument list too long':'argument_list_too_long','exec format error':'exec_format_error',
        'no such host':'dns_failure','temporary failure in name resolution':'dns_failure',
        'database is locked':'sqlite_locked','out of memory':'out_of_memory',
        'invalid email':'invalid_email','ModuleNotFoundError':'module_not_found',
        'FileNotFoundError':'file_not_found','AssertionError':'assertion_error',
        'SyntaxError':'syntax_error','RuntimeError':'runtime_error','HTTPError':'http_error',
        'Traceback (most recent call last)':'python_traceback',
        'WEBSITE_STARTUP_ARTIFACT_READY':'artifact_ready','WEBSITE_STARTUP_CMS_READY':'cms_ready',
        'WEBSITE_STARTUP_HTTP_READY':'http_ready',
    }
    lower=logs.lower()
    return {'log_sha256':hashlib.sha256(logs.encode()).hexdigest(),'log_lines':len(logs.splitlines()),'symptoms':sorted({label for pattern,label in patterns.items() if pattern.lower() in lower})}


def collect_logs(client,j,snapshot,*,live_only=False):
    # Never attempt a host/terminal fallback. Only GETs for the owned service's
    # two known components, at most three routes per component.
    rid=snapshot['resource'];reports=[]
    for part in snapshot['components']:
        if live_only and not part['status'].startswith('running'):continue
        uid=part['uuid'];name=part['name'];kind=part['kind']
        paths=[('service-component',f'/services/{rid}/{kind}/{uid}/logs?lines=100&show_timestamps=false'),('application-resource',f'/{kind}/{uid}/logs?lines=100'),('parent-service',f'/services/{rid}/logs?sub_service_name={name}&lines=100&show_timestamps=false')]
        result={'component':name,'status':part['status'],'attempts':[]}
        for channel,path in (paths[:1] if live_only else paths):
            trace('log-request',component=name,channel=channel)
            try:
                payload=api_call(client,'GET',path)
                logs=payload.get('logs') if isinstance(payload,dict) else None
                evidence=safe_log_summary(logs)
                row={'channel':channel,'code':'LOGS_AVAILABLE' if evidence else 'LOGS_UNAVAILABLE',**evidence}
            except Exception as exc:row={'channel':channel,**failure(exc)}
            result['attempts'].append(row);trace('log-result',component=name,**row)
            if row['code']=='LOGS_AVAILABLE':break
            if row.get('http_status') in (401,403,429) or row.get('http_status',0)>=500 or row['code'] in ('REQUEST_TIMEOUT','CONNECTION_FAILED','TLS_CERTIFICATE_UNVERIFIED','TLS_HANDSHAKE_FAILED'):break
        reports.append(result)
        j.set(component_log_evidence=reports)
    if not reports and not live_only:trace('logs-unavailable',code='NO_COMPONENT_IDENTITIES_RETURNED')
    return reports


def choose(rows, label, explicit=None, name=None):
    """Exact registered placement, or one unambiguous eligible inventory row."""
    candidates = rows
    if explicit is not None:
        candidates = [r for r in candidates if r['uuid'] == explicit]
    if name is not None:
        candidates = [r for r in candidates if r['name'] == name]
    if label == 'server':
        candidates = [r for r in candidates if r.get('is_usable') is not False
                      and r.get('is_reachable') is not False]
    if len(candidates) != 1:
        print('WEBSITE HARNESS PLACEMENT OPTIONS', label,
              json.dumps([{'uuid': r['uuid'], 'name': r['name']} for r in rows]), flush=True)
        raise Refused('WEBSITE_PLACEMENT_'+label.upper()+('_AMBIGUOUS' if candidates else '_NOT_FOUND'))
    return candidates[0]['uuid']


def dedicated_environment(client, project, projects, j, timeout):
    """Create only the reserved website environment, never modify existing ones."""
    require(isinstance(project, str) and UUID.fullmatch(project), 'INVALID_WEBSITE_PROJECT')
    def matches():
        found = [r for r in environments(client, project, projects)
                 if r['name'] == WEBSITE_ENVIRONMENT]
        require(len(found) <= 1, 'WEBSITE_ENVIRONMENT_AMBIGUOUS')
        return found[0] if found else None
    env = matches()
    if env is not None:
        j.set(website_environment={'name': WEBSITE_ENVIRONMENT, 'uuid': env['uuid'], 'disposition': 'reused'})
        print('WEBSITE HARNESS ENVIRONMENT REUSE', env['uuid'], flush=True)
        return env
    # Use the same bounded, authenticated Mother HTTP executor as the website
    # adapter. Only this exact project-scoped POST and fixed name are admitted.
    # Persist intent before sending. Never retry an uncertain mutation.
    j.stage('create-website-environment')
    j.set(website_environment={'name': WEBSITE_ENVIRONMENT, 'project_uuid': project, 'disposition': 'create-intent'})
    from tools.mother.common.deployment_validator_admission_executor import _http
    try:
        result = _http(client._controller, 'POST', '/api/v1/projects/'+project+'/environments',
                       body={'name': WEBSITE_ENVIRONMENT}, timeout=35,
                       max_response_bytes=4*1024*1024, opener=client._opener)
    except Exception:
        raise Refused('WEBSITE_ENVIRONMENT_CREATE_OUTCOME_UNCERTAIN') from None
    status = result['status']
    j.set(website_environment_http={'status': status, 'response_sha256': result['response_sha256']})
    # A competing creator may win the exact-name race. Observe, never re-POST.
    require(200 <= status < 300 or status in (409, 422), 'WEBSITE_ENVIRONMENT_CREATE_HTTP_'+str(status))
    env = wait(matches, min(timeout, 30), 'WEBSITE_ENVIRONMENT_NOT_OBSERVED')
    payload = result.get('payload')
    if 200 <= status < 300 and isinstance(payload, dict) and payload.get('uuid'):
        require(payload['uuid'] == env['uuid'], 'WEBSITE_ENVIRONMENT_CREATE_IDENTITY_MISMATCH')
    j.set(website_environment={'name': WEBSITE_ENVIRONMENT, 'uuid': env['uuid'], 'disposition': 'created' if 200 <= status < 300 else 'observed-after-conflict'})
    print('WEBSITE HARNESS ENVIRONMENT READY', env['uuid'], flush=True)
    return env


def selection(client, hints, args, j=None):
    inv = discover(client)
    selectors = {}
    for kind in ('server','project','environment'):
        uid = getattr(args, kind+'_uuid', None)
        name = getattr(args, kind+'_name', None)
        if not uid and not name:
            uid = hints.get(kind+'_uuid')
            name = hints.get(kind+'_name') or (hints.get('project_name_hint') if kind=='project' else None)
        selectors[kind] = (uid,name)
    sid = choose(inv['servers'], 'server', *selectors['server'])
    pid = choose(inv['projects'], 'project', *selectors['project'])
    server = verify_server(client, next(x for x in inv['servers'] if x['uuid']==sid))
    verify_project(client, next(x for x in inv['projects'] if x['uuid']==pid))
    if getattr(args, 'dedicated_website_environment', False):
        require(j is not None and not (args.environment_uuid or args.environment_name), 'WEBSITE_ENVIRONMENT_OVERRIDE_REFUSED')
        env = dedicated_environment(client, pid, inv['projects'], j, args.timeout)
        eid = env['uuid']
        require(UUID.fullmatch(eid) and env['name'] == WEBSITE_ENVIRONMENT, 'WEBSITE_ENVIRONMENT_IDENTITY_UNVERIFIED')
    else:
        envs = environments(client,pid,inv['projects'])
        eid = choose(envs,'environment',*selectors['environment'])
        env = next(x for x in envs if x['uuid']==eid)
    detail = client.request('GET','/projects/'+pid+'/'+eid)
    require(detail.get('uuid')==eid and detail.get('name')==env['name'] and type(detail.get('id')) is int and detail['id']>0,'ENVIRONMENT_IDENTITY_UNVERIFIED')
    raw = client.request('GET','/servers/'+sid)
    require(raw.get('uuid')==sid and raw.get('name')==server['name'],'SERVER_IDENTITY_UNVERIFIED')
    return {'server_uuid':sid,'project_uuid':pid,'environment_uuid':eid,'environment_name':env['name'],'environment_id':detail['id']}, raw


def ipv4(host):
    result = {x[4][0] for x in socket.getaddrinfo(host,443,socket.AF_INET,socket.SOCK_STREAM)}
    require(len(result)==1,'AMBIGUOUS_IPV4')
    return next(iter(result))


def target_for(client, server, site, domain_suffix=None):
    require(SITE.fullmatch(site),'NOT_DISPOSABLE_SITE')
    host = server.get('ip')
    require(isinstance(host,str) and bool(host),'SERVER_ADDRESS_UNAVAILABLE')
    if host in ('localhost','127.0.0.1','::1','host.docker.internal'):
        host = urlsplit(client.url).hostname
    ip = ipv4(host)
    require(ipaddress.ip_address(ip).is_global and not ipaddress.ip_address(ip).is_multicast,'PUBLIC_SERVER_ADDRESS_REQUIRED')
    suffix = domain_suffix or ip+'.sslip.io'
    require(re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{1,170})[a-z0-9]',suffix) and '..' not in suffix,'INVALID_DISPOSABLE_DNS_SUFFIX')
    fqdn = site+'.'+suffix
    require(all(1<=len(x)<=63 and not x.startswith('-') and not x.endswith('-') for x in fqdn.split('.')),'INVALID_DISPOSABLE_FQDN')
    require(ipv4(fqdn)==ip,'DISPOSABLE_DNS_MISMATCH')
    # The publisher checks every address, not just A records.
    addresses={x[4][0] for x in socket.getaddrinfo(fqdn,443,type=socket.SOCK_STREAM)}
    require(addresses=={ip},'DISPOSABLE_DNS_NOT_EXACT')
    return {'server_ip':ip,'domain':'https://'+fqdn+'/','site':site}


def owned(client,j):
    p=j.data['placement'];site=j.data['target']['site'];rid=j.data.get('resource')
    trace('api-request',method='GET',endpoint='/services')
    started=time.monotonic()
    try:services=client.services()
    except Exception as exc:
        trace('api-failure',method='GET',endpoint='/services',**failure(exc));raise
    trace('api-response',method='GET',endpoint='/services',seconds=round(time.monotonic()-started,2))
    found=[x for x in services if x.get('name')==site]
    require(len(found)<=1,'RESOURCE_NAME_AMBIGUOUS')
    if not found:return None
    observed=found[0].get('uuid');require(isinstance(observed,str) and UUID.fullmatch(observed) and (rid is None or rid==observed),'RESOURCE_UUID_MISMATCH')
    item=api_call(client,'GET','/services/'+observed)
    require(item.get('uuid')==observed and item.get('name')==site and item.get('description')=='WS09D2A API disposable '+site,'RESOURCE_OWNERSHIP_UNVERIFIED')
    require(type(item.get('environment_id')) is int and item['environment_id']==p['environment_id'],'RESOURCE_ENVIRONMENT_MISMATCH')
    for key in ('server_uuid','project_uuid','environment_uuid'):
        require(not item.get(key) or item[key]==p[key],'RESOURCE_PLACEMENT_MISMATCH')
    hosted=rows(api_call(client,'GET','/servers/'+p['server_uuid']+'/resources'),'resources')
    require(sum(x.get('uuid')==observed for x in hosted)==1,'RESOURCE_SERVER_MISMATCH')
    return observed


def _public_request(target,path):
    host=remote._public_https(target['domain']);ip=target['server_ip']
    require({x[4][0] for x in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}=={ip},'DNS_CHANGED')
    class Pinned(http.client.HTTPSConnection):
        def connect(self):
            raw=socket.create_connection((ip,443),timeout=self.timeout)
            try:self.sock=self._context.wrap_socket(raw,server_hostname=host)
            except BaseException:raw.close();raise
    conn=Pinned(host,443,timeout=15,context=ssl.create_default_context())
    try:
        conn.request('GET',path,headers={'Cache-Control':'no-cache','Accept-Encoding':'identity'})
        r=conn.getresponse();body=r.read(1024*1024+1);require(len(body)<=1024*1024,'PUBLIC_RESPONSE_LIMIT');return r.status,body
    finally:conn.close()


def public_request(target,path):
    endpoint=path.split('?',1)[0]
    trace('https-request',endpoint=endpoint)
    started=time.monotonic()
    try:code,body=_public_request(target,path)
    except Exception as exc:
        trace('https-failure',endpoint=endpoint,seconds=round(time.monotonic()-started,2),**failure(exc));raise
    trace('https-response',endpoint=endpoint,http_status=code,byte_length=len(body),seconds=round(time.monotonic()-started,2))
    return code,body


def check_public(target):
    code,body=public_request(target,'/api/site/blog/posts');require(code==200,'PUBLIC_BLOG_UNAVAILABLE')
    require({x['slug'] for x in json.loads(body)['posts']}=={'ws09d2a-published'},'PUBLIC_DRAFT_LEAK_OR_POST_MISSING')
    code,body=public_request(target,'/api/site/blog/posts/ws09d2a-published');require(code==200 and json.loads(body)['post']['body']=='WS09D2A published','PUBLIC_POST_IDENTITY_MISMATCH')
    require(public_request(target,'/api/site/blog/posts/ws09d2a-draft')[0]==404,'PUBLIC_DRAFT_LEAK')
    for path in (*PRIVATE,'site.json',protocol.MARKER):require(public_request(target,'/'+path)[0]==404,'PRIVATE_PUBLIC_RESOURCE')


CMS_WITNESS = r'''
import json,uuid,urllib.request,urllib.error
base='http://cms:8055'
# Both caller and execution are inside the independently admitted web container.
def call(path, method='GET', body=None, token=None, content_type='application/json'):
    headers={'Accept':'*/*'}
    if token:headers['Authorization']='Bearer '+token
    if isinstance(body,dict):body=json.dumps(body).encode()
    if body is not None:headers['Content-Type']=content_type
    req=urllib.request.Request(base+path,data=body,method=method,headers=headers)
    with urllib.request.urlopen(req,timeout=12) as r:
        raw=r.read(2*1024*1024+1);assert len(raw)<=2*1024*1024;return raw

def data(path,**kw):return json.loads(call(path,**kw))['data']
if mode=='create':
    bootstrap=ensure_directus_blog_runtime(base,admin_email=email,admin_password=password,timeout_s=12)
    if bootstrap.get('ok') is not True:
        # Report a bounded phase only, never the response body or credentials.
        failed=next((step.get('step') for step in bootstrap.get('steps',[]) if not step.get('ok')),None)
        allowed={'schema.collection','schema.fields','permissions.public_policy','permissions.list','permissions.posts_read','permissions.relist','permissions.files_read','verify.anonymous_posts'}
        raise RuntimeError('CMS_BOOTSTRAP_FAILED:'+ (failed if failed in allowed else 'LOGIN_OR_BOOTSTRAP'))
try:
    token=data('/auth/login',method='POST',body={'email':email,'password':password})['access_token']
except urllib.error.HTTPError as exc:
    raise RuntimeError('CMS_ADMIN_LOGIN_HTTP_'+str(exc.code)) from None
blob=b'WS09D2A disposable upload witness\n'
if mode=='create':
    assert data('/items/posts?fields=id&limit=-1',token=token)==[]
    assert data('/files?fields=id&limit=-1',token=token)==[]
    ids={}
    for state in ('published','draft'):
        ids[state]=data('/items/posts',method='POST',token=token,body={'slug':'ws09d2a-'+state,'status':state,'title':'WS09D2A '+state,'body':'WS09D2A '+state,'published_on':'2026-01-01'})['id']
    boundary='ws09d2a-'+uuid.uuid4().hex
    body=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="witness.txt"\r\nContent-Type: text/plain\r\n\r\n'.encode()+blob+f'\r\n--{boundary}--\r\n'.encode())
    ids['file']=data('/files',method='POST',token=token,body=body,content_type='multipart/form-data; boundary='+boundary)['id']
if mode=='verify':
    posts=data('/items/posts?fields=id,status,slug&limit=-1',token=token)
    assert len(posts)==2 and {p['slug'] for p in posts}=={'ws09d2a-published','ws09d2a-draft'}
    ids={p['status']:p['id'] for p in posts}
    files=data('/files?fields=id,filename_download&limit=-1',token=token)
    assert len(files)==1 and files[0]['filename_download']=='witness.txt'
    ids['file']=files[0]['id']
for state in ('published','draft'):
    row=data('/items/posts/'+str(ids[state]),token=token);assert row['status']==state and row['body']=='WS09D2A '+state
assert call('/assets/'+ids['file'],token=token)==blob
public=data('/items/posts?fields=id,status,slug&limit=-1')
assert {str(p['id']) for p in public}=={str(ids['published'])} and all(p['status']=='published' for p in public)
proof=hashlib.sha256(json.dumps({'ids':ids,'blob':hashlib.sha256(blob).hexdigest()},sort_keys=True).encode()).hexdigest()
if mode=='verify':assert proof==expected_proof
'''


# All code and content travel in a bounded Compose command, not through a host
# shell. Startup validates the existing release protocol before serving anything.
# Only a digest of CMS IDs and bytes is exposed; no token, draft body or admin API.
STARTUP = r'''
import base64, hashlib, importlib.util, json, os, pathlib, sys, tempfile, time, uuid, urllib.request
bundle=json.loads(base64.b64decode(''.join(sys.argv[1:])))
site=bundle['site']; receipt=bundle['receipt']; digest=bundle['digest']
worker={"__name__":"ws_release"}; exec(compile(base64.b64decode(bundle['worker']),'<release-worker>','exec'),worker)
assert worker['ID'].fullmatch(site) and worker['TOKEN'].fullmatch(receipt) and worker['TOKEN'].fullmatch(bundle['owner'])
root=pathlib.Path(tempfile.mkdtemp(prefix='ws09d2a-')); target=root/site
files=worker['unpack'](base64.b64decode(bundle['archive']),digest)
assert worker['install'](target,site,bundle['owner'],receipt,digest,files)['state']=='complete'
assert worker['observe'](target,site,bundle['owner'],receipt,digest)['state']=='complete'
assert all(not (target/n).exists() for n in bundle['private'])
os.environ['CONTENT_ROOT']=str(root)
# Readiness retries are read-only. No automatic retry of a failed CMS mutation.
deadline=time.monotonic()+150
while True:
    try:
        with urllib.request.urlopen('http://cms:8055/server/ping',timeout=4) as r:
            if r.read().strip()==b'pong':break
    except OSError:pass
    if time.monotonic()>=deadline:raise RuntimeError('CMS_NOT_READY')
    time.sleep(2)
ctx={'__name__':'ws_cms_witness','email':bundle['email'],'password':os.environ.pop('WS_CMS_PASSWORD'),
     'mode':bundle['mode'],'expected_proof':bundle['expected_proof'],'hashlib':hashlib}
exec(compile(base64.b64decode(bundle['cms_source']),'<cms-bootstrap>','exec'),ctx)
proof=ctx['proof']; assert len(proof)==64
# Drop the CMS credential before launching the public runtime; no management
# or writable CMS endpoint is exposed by the website.
ctx.clear()
spec=importlib.util.spec_from_file_location('ws_site_runtime',target/worker['RUNTIME'])
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
original=app.status_payload; instance=uuid.uuid4().hex
def status():
    result=original()
    if result.get('ok'):
        result['disposable_witness']={'cms_digest':proof,'instance':instance,'artifact_count':len(files)}
    return result
app.status_payload=status
app.main()
'''
MAX_INLINE = 96 * 1024  # bounded total command bytes; no single giant argv or environment variable


def fixture(root, target):
    require(not root.exists(),'FIXTURE_ALREADY_EXISTS'); root.mkdir(parents=True)
    dst=root/w.SITE_RUNTIME_SOURCE; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(ROOT/w.SITE_RUNTIME_SOURCE,dst)
    site=target['site']
    project=w.create_website_project(root,site,site,manifest={'features':{'blog':{'enabled':True,'selected':True,'cms':'directus','content_runtime':'directus','content':{'provider':'directus','collection':'posts'}}},'backend':{'cms':{'publish':{'url':'http://cms:8055'}}}})
    for name in PRIVATE:
        if name=='builder.json':continue
        p=project.path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'WS09D2A PRIVATE WITNESS')
    return project.path


def artifact(root,site,owner):
    with authority(root):
        project=w.load_website_project(root,site)
        revision=w.read_website_project_files(root,site)['revision']
        files,ev=remote.capture(root,project)
    require(all(name not in files for name in PRIVATE),'PRIVATE_ARTIFACT_ADMITTED')
    receipt=uuid.uuid4().hex
    return files,ev|{'receipt_id':receipt,'revision':revision,'owner':owner}


def compose(target,password,secret,files,release,expected_proof=None):
    site=target['site']; require(SITE.fullmatch(site),'NOT_DISPOSABLE_SITE')
    require(expected_proof is None or protocol.HEX.fullmatch(expected_proof),'INVALID_STORAGE_WITNESS')
    require(protocol.digest(protocol.validated_hashes(protocol.hashes(files)))==release['artifact_digest'],'ARTIFACT_DIGEST_MISMATCH')
    require(all(name not in files for name in PRIVATE),'PRIVATE_ARTIFACT_ADMITTED')
    b64=lambda data:base64.b64encode(data).decode('ascii')
    worker=(ROOT/'deploy/coolify/remote_site_release.py').read_bytes()
    source=(ROOT/'main_computer/directus_blog_bootstrap.py').read_bytes()+b'\n'+CMS_WITNESS.encode()
    # Compress the trusted worker and CMS source together with the already
    # compressed release. No secret appears in the serialized bundle.
    import zlib
    bundle={'site':site,'owner':release['owner'],'receipt':release['receipt_id'],'digest':release['artifact_digest'],
            'archive':b64(protocol.zip_bytes(files)),'worker':b64(worker),'cms_source':b64(source),
            'email':EMAIL,'mode':'create' if expected_proof is None else 'verify','expected_proof':expected_proof,'private':list(PRIVATE)}
    packed=b64(zlib.compress(json.dumps(bundle,separators=(',',':')).encode(),9))
    # Decode the outer compression without shell expansion; separate bounded args.
    start=STARTUP.replace("bundle=json.loads(base64.b64decode(''.join(sys.argv[1:])))","import zlib\nbundle=json.loads(zlib.decompress(base64.b64decode(''.join(sys.argv[1:]))))",1)
    command=['python','-B','-c',start,*[packed[i:i+8192] for i in range(0,len(packed),8192)]]
    require(sum(len(x.encode())+1 for x in command)<=MAX_INLINE,'INLINE_ARTIFACT_BUDGET_EXCEEDED')
    labels={LABEL:site}
    return {'services':{
        'web':{'image':PYTHON,'command':command,'environment':{'SITE_ID':site,'MC_SITE_ID':site,'SITE_LANE':'production','MC_RUNTIME_LANE':'production','BLOG_ENABLED':'true','BLOG_PROVIDER':'directus','DIRECTUS_URL':'http://cms:8055','WS_CMS_PASSWORD':password},'expose':['8080'],'labels':labels,'restart':'no','mem_limit':'384m','cpus':0.5,'cap_drop':['ALL'],'security_opt':['no-new-privileges:true']},
        'cms':{'image':DIRECTUS,'environment':{'SECRET':secret,'ADMIN_EMAIL':EMAIL,'ADMIN_PASSWORD':password,'DB_CLIENT':'sqlite3','DB_FILENAME':'/directus/database/data.db','WEBSOCKETS_ENABLED':'false'},'volumes':['database:/directus/database','uploads:/directus/uploads'],'labels':labels,'restart':'unless-stopped','mem_limit':'768m','cpus':1.0}},
        'volumes':{'database':{'labels':labels},'uploads':{'labels':labels}}}


def compose_payload(spec):
    return {'docker_compose_raw':base64.b64encode(json.dumps(spec,separators=(',',':')).encode()).decode(), 'instant_deploy':False,'connect_to_docker_network':False,'force_domain_override':False,'redact_all_env_values_in_logs':True}


def create_payload(place,target,spec,port=8080):
    require(port in (80,8080),'INVALID_WEBSITE_PORT')
    return {k:place[k] for k in ('project_uuid','environment_uuid','environment_name','server_uuid')} | compose_payload(spec) | {
        'name':target['site'],'description':'WS09D2A API disposable '+target['site'], 'urls':[{'name':'web','url':target['domain'].rstrip('/')+':'+str(port)}]}


def inspect_runtime(target,release,previous=None):
    # A stale previous release during rollout is not evidence of new success.
    try:
        code,body=public_request(target,'/api/site/status?ws_release='+release['receipt_id'])
    except (OSError,http.client.HTTPException) as exc:
        trace('runtime-pending',**failure(exc));return None
    if code in (404,502,503,504):
        trace('runtime-pending',code='HTTP_'+str(code));return None
    require(code==200,'UNEXPECTED_RUNTIME_STATUS')
    try: row=json.loads(body)
    except ValueError:
        trace('runtime-pending',code='STATUS_NOT_JSON');return None # proxy error page during route provisioning
    marker=row.get('remote_release')
    require(row.get('site_id')==target['site'],'PUBLIC_RUNTIME_FOREIGN_SITE')
    if previous and marker=={'receipt':previous['receipt_id'],'digest':previous['artifact_digest']}:
        trace('runtime-pending',code='PREVIOUS_RELEASE_STILL_SERVING');return None
    require(row.get('ok') is True and row.get('site_lane') in ('production','remote-prod','remote_prod','publish','remote') and marker=={'receipt':release['receipt_id'],'digest':release['artifact_digest']} and row.get('runtime_sha256')==release['runtime_sha256'],'PUBLIC_RELEASE_IDENTITY_MISMATCH')
    evidence=row.get('disposable_witness',{}); require(protocol.HEX.fullmatch(evidence.get('cms_digest','')) and protocol.TOKEN.fullmatch(evidence.get('instance','')) and evidence.get('artifact_count')==release['artifact_count'],'CMS_WITNESS_MISSING')
    code,body=public_request(target,'/?ws_release='+release['receipt_id'])
    require(code==200 and hashlib.sha256(body).hexdigest()==release['index_sha256'],'PUBLIC_HOMEPAGE_MISMATCH')
    check_public(target)
    return evidence


def observe_release(client,j,release,timeout,*,previous=None,expected_proof=None,prior_instance=None,verifier=None):
    require(owned(client,j)==j.data['resource'],'RESOURCE_IDENTITY_CHANGED')
    started=time.monotonic();deadline=started+timeout;attempt=0;snapshot=None;last_log_sample=None
    stopped_since=None;seen_active=False
    while True:
        attempt+=1
        trace('reconcile-poll',attempt=attempt,remaining_seconds=round(max(0,deadline-time.monotonic()),2),timeout_seconds=timeout)
        snapshot=service_snapshot(client,j)
        # A newly queued start can initially report exited. Allow a startup
        # grace interval; once it has started, a sustained exit is decisive.
        if release.get('profile')=='static' and timeout>0:
            now=time.monotonic();state=snapshot['status'].split(':',1)[0]
            parts=snapshot['components']
            if state in ('starting','running','restarting') or any(p['status'].split(':',1)[0] in ('starting','running','restarting') for p in parts):seen_active=True
            if state in ('exited','stopped','dead') and parts and all(p['status'].split(':',1)[0] in ('exited','stopped','dead') for p in parts):
                if stopped_since is None:stopped_since=now
                if now-stopped_since >= (9 if seen_active else 30):
                    trace('startup-not-running',attempt=attempt,code='STATIC_STARTUP_NOT_RUNNING',resource=j.data['resource'])
                    collect_logs(client,j,snapshot)
                    raise Refused('STATIC_STARTUP_NOT_RUNNING')
                if now<deadline:
                    time.sleep(min(3,max(0,deadline-now)));continue
            else:stopped_since=None
        try:
            evidence=(verifier or inspect_runtime)(j.data['target'],release,previous)
            if evidence:
                if verifier is not None and not (len(snapshot['components'])==1 and snapshot['components'][0]['name']=='web' and snapshot['components'][0]['status'].startswith('running')):
                    trace('runtime-pending',code='CONTROLLER_WEB_NOT_RUNNING');evidence=None
            if evidence:
                if expected_proof is not None:require(evidence['cms_digest']==expected_proof,'CMS_STORAGE_CHANGED')
                if prior_instance is None or evidence['instance']!=prior_instance:
                    require(owned(client,j)==j.data['resource'],'RESOURCE_IDENTITY_CHANGED')
                    trace('release-verified',attempt=attempt);return evidence
                trace('runtime-pending',code='PREVIOUS_RUNTIME_INSTANCE')
        except Exception as exc:
            trace('release-verification-failed',**failure(exc));raise
        if time.monotonic()>=deadline:
            trace('reconcile-timeout',attempt=attempt,timeout_seconds=timeout)
            collect_logs(client,j,snapshot)
            raise Refused('HTTPS_RELEASE_VERIFICATION_TIMEOUT')
        # Observe a running component before its logs disappear on exit.
        if any(part['status'].startswith('running') for part in snapshot['components']) and (last_log_sample is None or time.monotonic()-last_log_sample>=30):
            collect_logs(client,j,snapshot,live_only=True);last_log_sample=time.monotonic()
        trace('reconcile-wait',seconds=round(min(3,max(0,deadline-time.monotonic())),2))
        time.sleep(min(3,max(0,deadline-time.monotonic())))


def controller_stopped(client,j):
    rid=owned(client,j);require(rid==j.data.get('resource'),'RESOURCE_IDENTITY_CHANGED')
    item=client.request('GET','/services/'+rid)
    state=item.get('status')
    if not isinstance(state,str):
        matching=[x for x in client.services() if x.get('uuid')==rid];require(len(matching)==1,'RESOURCE_STATUS_MISSING');state=matching[0].get('status')
    if not isinstance(state,str):return False
    return state.lower().split(':',1)[0] in ('exited','stopped')


def stop_owned(client,j,timeout,slot):
    rid=owned(client,j);require(rid and rid==j.data.get('resource'),'NO_OWNED_RESOURCE')
    if j.data.get(slot+'_intent'):
        require(controller_stopped(client,j),'STOP_OUTCOME_UNCERTAIN_OBSERVE_ONLY')
    elif not j.data.get(slot+'_observed'):
        j.set(**{slot+'_intent':True});client.request('POST','/services/'+rid+'/stop?docker_cleanup=false')
    wait(lambda:controller_stopped(client,j),timeout,'STOP_NOT_VERIFIED_BY_CONTROLLER')
    j.set(**{slot+'_observed':True})


def first_release(client,j,timeout):
    target=j.data['target'];site=target['site'];root=j.path.parent/'fixture'
    require(not any(x.get('name')==site for x in client.services()),'PREEXISTING_RESOURCE')
    fixture(root,target); owner=uuid.uuid4().hex;password=secrets.token_hex(32);secret=secrets.token_hex(32)
    j.stage('admit-first-release');files,first=artifact(root,site,owner);spec=compose(target,password,secret,files,first)
    j.set(initial_release=first,create_intent=True);j.stage('coolify-api-create')
    result=api_call(client,'POST','/services',create_payload(j.data['placement'],target,spec));rid=result.get('uuid')
    require(isinstance(rid,str) and UUID.fullmatch(rid),'CREATE_OUTCOME_UNCERTAIN');j.set(resource=rid)
    require(wait(lambda:owned(client,j),timeout,'RESOURCE_NOT_OBSERVED')==rid,'RESOURCE_UUID_MISMATCH');j.passed('controller-resource-identity')
    j.stage('coolify-api-start');j.set(start_intent=True);api_call(client,'POST','/services/'+rid+'/start')
    trace('start-request-acknowledged',resource=rid,meaning='request-accepted-not-runtime-verified')
    j.stage('reconcile-first-release');one=observe_release(client,j,first,timeout);j.set(initial_evidence=one);j.passed('actual-first-release-cms-and-confidentiality')
    return root,site,owner,password,secret,spec,first,one,rid


def push_website(client,j,timeout):
    # Exactly the already accepted initial deployment. No update or stop here.
    first_release(client,j,timeout)
    j.set(status='PASS',stage='first-release-running',stopped=False,error=None)
    print('WEBSITE HARNESS LIVE',j.data['target']['domain'],'RUN',j.data['run_id'],flush=True)


def static_spec(target):
    site=target['site'];require(SITE.fullmatch(site),'NOT_DISPOSABLE_SITE')
    html='<!doctype html><html><head><title>Website harness</title></head><body><h1>Website harness</h1><p>'+site+'</p></body></html>\n'
    # A small, deterministic in-container command. No host shell, volume, CMS,
    # environment credentials, or long inline release. Use nginx's native port.
    import shlex
    command=['/bin/sh','-c',"printf '%s' "+shlex.quote(html)+" > /usr/share/nginx/html/index.html && exec nginx -g 'daemon off;'"]
    spec={'services':{'web':{'image':NGINX,'command':command,'expose':['80'],'labels':{LABEL:site}}}}
    return spec,{'index_sha256':hashlib.sha256(html.encode()).hexdigest(),'profile':'static'}


def simple_runtime_spec(root,target):
    require(not root.exists(),'FIXTURE_ALREADY_EXISTS');root.mkdir(parents=True)
    dst=root/w.SITE_RUNTIME_SOURCE;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/w.SITE_RUNTIME_SOURCE,dst)
    site=target['site'];w.create_website_project(root,site,site,manifest={'features':{'blog':{'enabled':False,'selected':False}}})
    files,release=artifact(root,site,uuid.uuid4().hex)
    require(release['blog_enabled'] is False,'RUNTIME_GATE_CMS_REFUSED')
    require(protocol.digest(protocol.validated_hashes(protocol.hashes(files)))==release['artifact_digest'],'ARTIFACT_DIGEST_MISMATCH')
    import zlib
    b64=lambda data:base64.b64encode(data).decode('ascii')
    bundle={'site':site,'owner':release['owner'],'receipt':release['receipt_id'],'digest':release['artifact_digest'],
            'archive':b64(protocol.zip_bytes(files)),'worker':b64((ROOT/'deploy/coolify/remote_site_release.py').read_bytes()),'private':list(PRIVATE)}
    packed=b64(zlib.compress(json.dumps(bundle,separators=(',',':')).encode(),9))
    start=STARTUP.split('# Readiness retries',1)[0].replace("bundle=json.loads(base64.b64decode(''.join(sys.argv[1:])))","import zlib\nbundle=json.loads(zlib.decompress(base64.b64decode(''.join(sys.argv[1:]))))",1)
    start+="""print('WEBSITE_STARTUP_ARTIFACT_READY',flush=True)
spec=importlib.util.spec_from_file_location('ws_site_runtime',target/worker['RUNTIME'])
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
print('WEBSITE_STARTUP_HTTP_READY',flush=True)
app.main()
"""
    command=['python','-B','-c',start,*[packed[i:i+8192] for i in range(0,len(packed),8192)]]
    require(sum(len(x.encode())+1 for x in command)<=MAX_INLINE,'INLINE_ARTIFACT_BUDGET_EXCEEDED')
    return {'services':{'web':{'image':PYTHON,'command':command,'environment':{'SITE_ID':site,'MC_SITE_ID':site,'SITE_LANE':'production','MC_RUNTIME_LANE':'production','BLOG_ENABLED':'false'},'expose':['8080'],'labels':{LABEL:site},'restart':'no','mem_limit':'384m','cpus':0.5,'cap_drop':['ALL'],'security_opt':['no-new-privileges:true']}}},release|{'profile':'runtime'}


def inspect_simple(target,release,previous=None):
    try:
        if release['profile']=='runtime':
            code,body=public_request(target,'/api/site/status?ws_release='+release['receipt_id'])
            if code in (404,502,503,504):trace('runtime-pending',code='HTTP_'+str(code));return None
            require(code==200,'UNEXPECTED_RUNTIME_STATUS')
            try:row=json.loads(body)
            except ValueError:trace('runtime-pending',code='STATUS_NOT_JSON');return None
            require(row.get('ok') is True and row.get('site_id')==target['site'] and row.get('site_lane') in ('production','remote-prod','remote_prod','publish','remote') and row.get('remote_release')=={'receipt':release['receipt_id'],'digest':release['artifact_digest']} and row.get('runtime_sha256')==release['runtime_sha256'],'PUBLIC_RELEASE_IDENTITY_MISMATCH')
        code,body=public_request(target,'/')
    except (OSError,http.client.HTTPException) as exc:
        trace('runtime-pending',**failure(exc));return None
    if code in (404,502,503,504):trace('runtime-pending',code='HTTP_'+str(code));return None
    require(code==200 and hashlib.sha256(body).hexdigest()==release['index_sha256'],'PUBLIC_HOMEPAGE_MISMATCH')
    if release['profile']=='runtime':
        for path in (*PRIVATE,'site.json',protocol.MARKER):require(public_request(target,'/'+path)[0]==404,'PRIVATE_PUBLIC_RESOURCE')
    return {'profile':release['profile'],'index_sha256':release['index_sha256'],'https_verified':True}


def simple_release(client,j,timeout,profile):
    target=j.data['target'];site=target['site']
    require(j.data['placement']['environment_name']==WEBSITE_ENVIRONMENT,'DEDICATED_WEBSITE_ENVIRONMENT_REQUIRED')
    require(not any(x.get('name')==site for x in client.services()),'PREEXISTING_RESOURCE')
    j.stage('admit-'+profile+'-release')
    spec,release=static_spec(target) if profile=='static' else simple_runtime_spec(j.path.parent/'fixture',target)
    j.set(profile=profile,initial_release=release,create_intent=True);j.stage('coolify-api-create')
    result=api_call(client,'POST','/services',create_payload(j.data['placement'],target,spec,80 if profile=='static' else 8080));rid=result.get('uuid')
    require(isinstance(rid,str) and UUID.fullmatch(rid),'CREATE_OUTCOME_UNCERTAIN');j.set(resource=rid)
    require(wait(lambda:owned(client,j),timeout,'RESOURCE_NOT_OBSERVED')==rid,'RESOURCE_UUID_MISMATCH');j.passed('controller-resource-identity')
    j.stage('coolify-api-start');j.set(start_intent=True);api_call(client,'POST','/services/'+rid+'/start')
    trace('start-request-acknowledged',resource=rid,meaning='request-accepted-not-runtime-verified')
    j.stage('reconcile-'+profile+'-release');evidence=observe_release(client,j,release,timeout,verifier=inspect_simple)
    j.set(initial_evidence=evidence,status='PASS',stage=profile+'-running',stopped=False,error=None);j.passed(profile+'-https-runtime')
    print('WEBSITE HARNESS LIVE',target['domain'],'RUN',j.data['run_id'],'GATE',profile,flush=True)


def recover_static(client,j,timeout,*,failed_activity_id=None):
    """Explicit operator recovery after correcting host capacity; never create.

    Only the failed first static gate is eligible. Persist intent before the
    one admitted start per operator-attested failed Coolify activity.
    Never replay an uncertain or previously consumed attempt.
    """
    d=j.data;target=d['target'];rid=d.get('resource')
    require(d.get('profile')=='static' and d['placement'].get('environment_name')==WEBSITE_ENVIRONMENT and d.get('create_intent') is True and d.get('start_intent') is True and not any(d.get(k) for k in ('deleted','delete_intent','cleanup_stop_intent','update_intent','second_release')),'STATIC_RECOVERY_NOT_ADMITTED')
    # A killed/interrupted polling process may never persist FAIL or gate results.
    # Explicit retry-start confirmation is still required by the CLI; an
    # interrupted run must already have admitted creation, start and ownership.
    reconciling=d.get('stage')=='reconcile-static-release'
    failed=reconciling and d.get('status')=='FAIL' and d.get('error') in ('HTTPS_RELEASE_VERIFICATION_TIMEOUT','STATIC_STARTUP_NOT_RUNNING','KeyboardInterrupt')
    interrupted=reconciling and d.get('status')=='INCOMPLETE' and d.get('error') in (None,'KeyboardInterrupt') and d.get('checks',{}).get('controller-resource-identity')=='PASS'
    require(failed or interrupted or d.get('recovery_start_intent') is True or (d.get('status')=='PASS' and d.get('stage')=='static-running'),'STATIC_RECOVERY_NOT_ADMITTED')
    require(set(d.get('gates',{}))<= {'static'} and not d.get('parent_run_id'),'STATIC_RECOVERY_FOREIGN_GATE')
    require(isinstance(rid,str) and UUID.fullmatch(rid) and owned(client,j)==rid,'RESOURCE_IDENTITY_CHANGED')
    spec,release=static_spec(target)
    require(d.get('initial_release')==release,'STATIC_RELEASE_IDENTITY_CHANGED')
    item=api_call(client,'GET','/services/'+rid)
    require(item.get('uuid')==rid and item.get('name')==target['site'] and item.get('description')=='WS09D2A API disposable '+target['site'] and item.get('environment_id')==d['placement']['environment_id'],'RESOURCE_OWNERSHIP_UNVERIFIED')
    raw=item.get('docker_compose_raw')
    require(isinstance(raw,(str,dict)),'STATIC_COMPOSE_UNAVAILABLE')
    if isinstance(raw,str):
        require(len(raw)<=65536,'STATIC_COMPOSE_UNAVAILABLE')
        try:raw=base64.b64decode(raw,validate=True).decode('utf-8')
        except (ValueError,UnicodeError):pass
        try:observed=json.loads(raw)
        except ValueError:
            import yaml
            try:observed=yaml.safe_load(raw)
            except yaml.YAMLError:raise Refused('STATIC_COMPOSE_UNAVAILABLE') from None
    else:observed=raw
    require(observed==spec,'STATIC_COMPOSE_CHANGED')
    snapshot=service_snapshot(client,j)
    require(len(snapshot['components'])==1 and snapshot['components'][0]['name']=='web','STATIC_COMPONENT_IDENTITY_CHANGED')
    stopped={'exited','stopped','dead'}
    is_stopped=snapshot['status'].split(':',1)[0] in stopped
    if failed_activity_id is not None:
        require(type(failed_activity_id) is int and failed_activity_id>0,'INVALID_FAILED_ACTIVITY_ID')
        require(is_stopped and d.get('status')!='PASS' and d.get('recovery_start_intent') is True and d.get('recovery_start_acknowledged') is True,'FAILED_ACTIVITY_RETRY_NOT_ADMITTED')
        require(failed_activity_id>int(d.get('recovery_failed_activity_id') or 0),'FAILED_ACTIVITY_ALREADY_CONSUMED')
    if is_stopped and d.get('status')!='PASS':
        require(snapshot['components'][0]['status'].split(':',1)[0] in stopped,'STATIC_COMPONENT_NOT_STOPPED')
        require(not d.get('recovery_start_intent') or failed_activity_id is not None,'RECOVERY_STOPPED_REQUIRES_NEW_FAILED_ACTIVITY_ID')
        require(owned(client,j)==rid,'RESOURCE_IDENTITY_CHANGED')
        if failed_activity_id is not None:
            # Older Coolify cannot expose activity via its REST API. This is
            # explicitly operator-attested evidence, not an API verification.
            j.set(recovery_failed_activity_id=failed_activity_id,recovery_failed_activity_source='operator-attested-coolify-startup-error')
            trace('recovery-failed-activity-admitted',resource=rid,activity_id=failed_activity_id)
        j.set(recovery_start_intent=True,recovery_start_acknowledged=False,recovery_reason='operator-confirmed-host-capacity-recovery')
        j.stage('recover-static-start')
        api_call(client,'POST','/services/'+rid+'/start')
        j.set(recovery_start_acknowledged=True)
        trace('start-request-acknowledged',resource=rid,meaning='request-accepted-not-runtime-verified')
    else:
        require(not is_stopped,'STATIC_PASS_BUT_STOPPED')
        trace('recovery-observe-only',resource=rid)
    j.stage('reconcile-static-release')
    evidence=observe_release(client,j,release,timeout,verifier=inspect_simple)
    j.set(initial_evidence=evidence,status='PASS',stage='static-running',stopped=False,error=None,last_operator_error=None,gates={'static':{'status':'PASS','run_id':d['run_id'],'resource':rid,'domain':target['domain']}})
    j.passed('static-https-runtime')
    print('WEBSITE HARNESS LIVE',target['domain'],'RUN',d['run_id'],'GATE static',flush=True)


def staged_push(client,j,timeout,server,domain_suffix,*,static_only=False,lifecycle=False):
    # Separate owned disposable resources and journals make each failure boundary
    # independently observable. No mutation after the first failed gate.
    j.set(campaign='website-deployment-ladder',gates={})
    try:simple_release(client,j,timeout,'static')
    except (Exception,KeyboardInterrupt) as exc:
        j.set(gates={'static':{'status':'FAIL','run_id':j.data['run_id'],'resource':j.data.get('resource'),'domain':j.data['target']['domain'],'error':failure(exc)['code']}});raise
    j.set(gates={'static':{'status':'PASS','run_id':j.data['run_id'],'resource':j.data['resource'],'domain':j.data['target']['domain']}})
    if static_only:return
    j.set(status='INCOMPLETE')
    for profile in ('runtime','cms'):
        next_gate(client,j,timeout,server,domain_suffix,profile,lifecycle=lifecycle)
    finish_ladder(j)


def next_gate(client,j,timeout,server,domain_suffix,profile,*,lifecycle=False):
    require(profile not in j.data['gates'],'GATE_ALREADY_ADMITTED')
    tag=uuid.uuid4().hex[:16];target=target_for(client,server,'ws09d2-'+tag,domain_suffix)
    child=Journal(ROOT/REPORTS/tag/'report.json',{'schema':j.data['schema'],'run_id':tag,'controller':j.data['controller'],'network':j.data['network'],'generation':j.data['generation'],'origin_digest':j.data['origin_digest'],'management_transport':j.data['management_transport'],'status':'INCOMPLETE','stage':'admission','checks':{},'transport':'COOLIFY_API_ONLY','placement':j.data['placement'],'target':target,'profile':profile,'parent_run_id':j.data['run_id']})
    j.stage('gate-'+profile);j.set(gates={**j.data['gates'],profile:{'status':'INCOMPLETE','run_id':tag,'domain':target['domain']}})
    print('WEBSITE HARNESS GATE',profile,'RUN',tag,'URL',target['domain'],flush=True)
    token=_TRACE.set(Trace(child))
    try:
        if profile=='runtime':simple_release(client,child,timeout,profile)
        elif lifecycle:campaign(client,child,timeout)
        else:push_website(client,child,timeout)
        require(child.data.get('status')=='PASS','GATE_NOT_VERIFIED')
    except (Exception,KeyboardInterrupt) as exc:
        reason=failure(exc)['code'];child.set(status='FAIL',error=reason);raise
    finally:
        _TRACE.reset(token)
        j.set(gates={**j.data['gates'],profile:{'status':child.data['status'],'run_id':tag,'resource':child.data.get('resource'),'domain':target['domain'],'error':child.data.get('error')}})
        print('WEBSITE HARNESS GATE REPORT',child.path,flush=True)


def finish_ladder(j):
    j.set(status='PASS',stage='gates-complete',error=None,last_operator_error=None)
    print('WEBSITE HARNESS ALL GATES PASS',flush=True)


def resume_ladder(client,j,timeout):
    """Recheck already deployed static and runtime gates; admit only CMS.

    This is not a restart. A recorded CMS admission is never replayed.
    """
    d=j.data;gates=d.get('gates',{});p=d['placement'];target=d['target']
    require(d.get('campaign')=='website-deployment-ladder' and d.get('profile')=='static' and d.get('stage')=='gate-runtime' and d.get('status') in ('FAIL','INCOMPLETE') and set(gates)=={'static','runtime'} and not d.get('parent_run_id'),'LADDER_RESUME_NOT_ADMITTED')
    require(p.get('environment_name')==WEBSITE_ENVIRONMENT and gates['static']=={'status':'PASS','run_id':d['run_id'],'resource':d['resource'],'domain':target['domain']},'STATIC_GATE_NOT_ACCEPTED')
    tag=gates['runtime'].get('run_id');require(isinstance(tag,str) and re.fullmatch(r'[a-f0-9]{16}',tag) and tag!=d['run_id'],'RUNTIME_GATE_IDENTITY_CHANGED')
    child=Journal(ROOT/REPORTS/tag/'report.json');r=child.data
    keys=('schema','controller','network','generation','origin_digest','management_transport','transport','placement')
    require(all(r.get(k)==d.get(k) for k in keys) and r.get('run_id')==tag and r.get('parent_run_id')==d['run_id'] and r.get('profile')=='runtime' and r['target']['site']=='ws09d2-'+tag and r['target']['server_ip']==target['server_ip'] and r.get('resource')==gates['runtime'].get('resource') and r['target']['domain']==gates['runtime'].get('domain'),'RUNTIME_GATE_IDENTITY_CHANGED')
    require(r.get('status') in ('FAIL','PASS') and r.get('stage') in ('reconcile-runtime-release','runtime-running') and (r.get('status')=='PASS' or r.get('error')=='HTTPS_RELEASE_VERIFICATION_TIMEOUT'),'RUNTIME_GATE_NOT_ADMITTED')
    for witness,profile in ((j,'static'),(child,'runtime')):
        wd=witness.data
        require(wd.get('create_intent') is True and wd.get('start_intent') is True and wd.get('checks',{}).get('controller-resource-identity')=='PASS' and wd.get('initial_release',{}).get('profile')==profile and not any(wd.get(k) for k in ('deleted','delete_intent','cleanup_stop_intent','update_intent','second_release')),'GATE_WITNESS_NOT_ADMITTED')
        require(owned(client,witness)==wd.get('resource'),'RESOURCE_IDENTITY_CHANGED')
    # Resolve the exact saved environment and server before permitting a new resource.
    env=api_call(client,'GET','/projects/'+p['project_uuid']+'/'+p['environment_uuid'])
    require(env.get('uuid')==p['environment_uuid'] and env.get('name')==WEBSITE_ENVIRONMENT and env.get('id')==p['environment_id'],'ENVIRONMENT_IDENTITY_UNVERIFIED')
    server=api_call(client,'GET','/servers/'+p['server_uuid'])
    require(server.get('uuid')==p['server_uuid'],'SERVER_IDENTITY_UNVERIFIED')
    host=urlsplit(target['domain']).hostname or '';prefix=target['site']+'.'
    require(host.startswith(prefix),'DISPOSABLE_DNS_MISMATCH');suffix=host[len(prefix):]
    require(target_for(client,server,target['site'],suffix)==target and target_for(client,server,r['target']['site'],suffix)==r['target'],'GATE_TARGET_CHANGED')
    # Both verifications use the original strict TLS, release and privacy checks.
    evidence=observe_release(client,j,d['initial_release'],timeout,verifier=inspect_simple)
    j.set(initial_evidence=evidence);j.passed('static-https-runtime')
    token=_TRACE.set(Trace(child))
    try:
        evidence=observe_release(client,child,r['initial_release'],timeout,verifier=inspect_simple)
        child.set(initial_evidence=evidence,status='PASS',stage='runtime-running',stopped=False,error=None,last_operator_error=None);child.passed('runtime-https-runtime')
    finally:_TRACE.reset(token)
    j.set(gates={**gates,'runtime':{'status':'PASS','run_id':tag,'resource':r['resource'],'domain':r['target']['domain'],'error':None}},status='INCOMPLETE',error=None)
    next_gate(client,j,timeout,server,suffix,'cms')
    finish_ladder(j)


def campaign(client,j,timeout):
    root,site,owner,password,secret,spec,first,one,rid=first_release(client,j,timeout)
    target=j.data['target']
    source=w.read_website_project_files(root,site);html=source['html'];require('</body>' in html,'FIXTURE_HTML_UNEXPECTED')
    w.save_website_project_files(root,site,html=html.replace('</body>','<p>WS09D2A release two</p></body>',1),expected_revision=source['revision'])
    files,second=artifact(root,site,owner);require(second['artifact_digest']!=first['artifact_digest'],'RELEASE_NOT_DISTINCT')
    updated=compose(target,password,secret,files,second,one['cms_digest'])
    require(updated['volumes']==spec['volumes'] and updated['services']['cms']==spec['services']['cms'],'CMS_STORAGE_CONFIGURATION_CHANGED')
    j.stage('coolify-api-update');require(owned(client,j)==rid,'RESOURCE_IDENTITY_CHANGED');j.set(second_release=second,update_intent=True)
    client.request('PATCH','/services/'+rid,compose_payload(updated)|{'urls':[{'name':'web','url':target['domain'].rstrip('/')+':8080'}]})
    j.stage('coolify-api-redeploy');j.set(redeploy_intent=True,redeploy_action='restart');client.request('POST','/services/'+rid+'/restart?latest=false')
    finish_campaign(client,j,timeout)


def finish_campaign(client,j,timeout,two=None):
    rid=j.data['resource'];first=j.data['initial_release'];second=j.data['second_release'];one=j.data['initial_evidence']
    j.stage('reconcile-second-release')
    if two is None:
        two=observe_release(client,j,second,timeout,previous=first,expected_proof=one['cms_digest'],prior_instance=one['instance'])
    j.set(second_evidence=two);j.passed('api-redeployment-preserved-cms-storage')
    j.stage('coolify-api-stop');stop_owned(client,j,timeout,'restart_stop')
    j.stage('coolify-api-restart');j.set(restart_intent=True);client.request('POST','/services/'+rid+'/start')
    three=observe_release(client,j,second,timeout,expected_proof=one['cms_digest'],prior_instance=two['instance']);j.set(restart_evidence=three);j.passed('restart-preserved-cms-storage-and-runtime')
    j.stage('stop-disposable');stop_owned(client,j,timeout,'cleanup_stop');j.passed('controller-confirmed-disposable-stop')
    j.set(status='PASS',stage='complete',stopped=True,error=None)


def resume_redeploy(client,j,timeout):
    # Only the known legacy start-on-running refusal is eligible. Never replay
    # an uncertain PATCH or a restart whose outcome is unknown.
    d=j.data
    require(d.get('status')=='FAIL' and d.get('stage')=='coolify-api-redeploy' and d.get('error')=='EMAIL_RFC_COOLIFY_HTTP_400' and d.get('update_intent') is True and d.get('redeploy_intent') is True and not d.get('redeploy_action') and not any(d.get(k) for k in ('recovery_intent','restart_stop_intent','restart_intent','cleanup_stop_intent','delete_intent')),'RESUME_NOT_ADMITTED')
    require(d.get('checks',{}).get('actual-first-release-cms-and-confidentiality')=='PASS','INITIAL_WITNESS_NOT_ACCEPTED')
    rid=d['resource'];require(owned(client,j)==rid,'RESOURCE_IDENTITY_CHANGED')
    first=d['initial_release'];second=d['second_release'];one=d['initial_evidence'];target=d['target']
    require(first['owner']==second['owner'] and first['receipt_id']!=second['receipt_id'] and first['artifact_digest']!=second['artifact_digest'] and protocol.HEX.fullmatch(one['cms_digest']) and protocol.TOKEN.fullmatch(one['instance']),'INVALID_RESUME_WITNESS')
    two=inspect_runtime(target,second,first)
    if two:
        require(two['cms_digest']==one['cms_digest'] and two['instance']!=one['instance'],'RESUME_STORAGE_OR_INSTANCE_CHANGED')
        # Recheck identity after independent observation before any new action.
        require(owned(client,j)==rid,'RESOURCE_IDENTITY_CHANGED')
        j.set(recovery_intent=True,recovery_action='observe-existing-second-release')
    else:
        old=inspect_runtime(target,first)
        require(old and old['cms_digest']==one['cms_digest'] and old['instance']==one['instance'],'ORIGINAL_RUNTIME_NOT_VERIFIED_RESUME_REFUSED')
        require(owned(client,j)==rid,'RESOURCE_IDENTITY_CHANGED')
        j.set(recovery_intent=True,recovery_action='restart-saved-second-release')
        j.stage('coolify-api-recover-redeploy');client.request('POST','/services/'+rid+'/restart?latest=false')
    finish_campaign(client,j,timeout,two)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('action',choices=('discover','push','run','static','ladder','ladder-lifecycle','status','cleanup','resume','retry-start','resume-ladder'))
    parser.add_argument('--failed-activity-id',type=int,help='Operator-attested failed startup activity for this exact existing service');parser.add_argument('--host',default='coolify-b');parser.add_argument('--network',choices=('mainnet','testnet','test','dev'))
    parser.add_argument('--runtime-state-root',type=Path,default=Path('runtime/state'))
    for kind in ('server','project','environment'):
        parser.add_argument('--'+kind+'-uuid');parser.add_argument('--'+kind+'-name')
    parser.add_argument('--dedicated-website-environment',action='store_true');parser.add_argument('--domain-suffix');parser.add_argument('--run-id');parser.add_argument('--admit-disposable',action='store_true');parser.add_argument('--delete-service',action='store_true');parser.add_argument('--timeout',type=int,default=300)
    args=parser.parse_args(argv)
    require(30<=args.timeout<=900,'INVALID_TIMEOUT')
    require(args.failed_activity_id is None or (args.action=='retry-start' and args.failed_activity_id>0),'INVALID_FAILED_ACTIVITY_ID')
    require(args.action not in ('push','run','static','ladder','ladder-lifecycle','cleanup','resume','retry-start','resume-ladder') or args.admit_disposable,'EXPLICIT_DISPOSABLE_ADMISSION_REQUIRED')
    require(not args.delete_service or args.action=='cleanup','DELETE_ONLY_EXPLICIT_CLEANUP')
    require(not args.dedicated_website_environment or (args.action in ('push','run','static','ladder','ladder-lifecycle') and not args.environment_uuid and not args.environment_name),'WEBSITE_ENVIRONMENT_OVERRIDE_REFUSED')
    require(args.action not in ('static','ladder','ladder-lifecycle') or args.dedicated_website_environment,'DEDICATED_WEBSITE_ENVIRONMENT_REQUIRED')
    existing=args.action in ('status','cleanup','resume','retry-start','resume-ladder');require(existing==bool(args.run_id),'EXACT_RUN_ID_REQUIRED_FOR_EXISTING_RUN')
    tag=args.run_id or uuid.uuid4().hex[:16];require(re.fullmatch(r'[a-f0-9]{16}',tag),'INVALID_RUN_ID')
    require(existing or args.network is not None,'EXACT_NETWORK_REQUIRED')
    print('WEBSITE HARNESS RUN',tag,flush=True)
    path=ROOT/REPORTS/tag/'report.json'
    j=Journal(path) if existing else Journal(path,{'schema':'ws09d2a.api.v2','run_id':tag,'controller':args.host,'status':'INCOMPLETE','stage':'controller','checks':{},'transport':'COOLIFY_API_ONLY'})
    trace_token=_TRACE.set(Trace(j))
    try:
        require(j.data['schema']=='ws09d2a.api.v2' and j.data['run_id']==tag,'LEGACY_OR_FOREIGN_RUN_REPORT')
        url,token,hints,generation,network=registered_controller(ROOT/args.runtime_state_root,j.data.get('network') if existing else args.network,j.data['controller'],tag)
        client=Coolify(url,token,registered_controller=True)
        if existing:
            require(j.data['origin_digest']==digest(client.url) and j.data['network']==network and j.data['generation']==str(generation),'CONTROLLER_BINDING_CHANGED')
            target=j.data['target'];require(target['site']=='ws09d2-'+tag and SITE.fullmatch(target['site']),'JOURNAL_SCOPE_MISMATCH')
            observed=owned(client,j)
            if args.action=='status':
                evidence={'resource':observed,'stage':j.data['stage']}
                if observed:
                    require(observed==j.data.get('resource'),'RESOURCE_IDENTITY_CHANGED')
                    snapshot=service_snapshot(client,j);evidence['service']=snapshot
                    evidence['controller_stopped']=snapshot['status'].split(':',1)[0] in ('exited','stopped','dead')
                    release=j.data.get('second_release') or j.data.get('initial_release')
                    if release:
                        try:
                            verifier=inspect_simple if release.get('profile') in ('static','runtime') else inspect_runtime
                            runtime=verifier(target,release,j.data.get('initial_release') if j.data.get('second_release') else None)
                            evidence['runtime']=runtime or 'UNVERIFIED'
                        except Exception as exc:evidence['runtime_error']=failure(exc)
                    if not isinstance(evidence.get('runtime'),dict):evidence['logs']=collect_logs(client,j,snapshot)
                j.set(last_observation=evidence);print('WS09D2A OBSERVATION',json.dumps(evidence),flush=True);return 0
            if args.action=='retry-start':
                require(observed and observed==j.data.get('resource'),'NO_OWNED_RESOURCE')
                recover_static(client,j,args.timeout,failed_activity_id=args.failed_activity_id);return 0
            if args.action=='resume-ladder':
                require(observed and observed==j.data.get('resource'),'NO_OWNED_RESOURCE')
                resume_ladder(client,j,args.timeout);return 0
            if args.action=='resume':
                resume_redeploy(client,j,args.timeout);return 0
            require(j.data.get('create_intent') and observed and (j.data.get('resource') in (None,observed)),'NO_OWNED_RESOURCE');j.set(resource=observed)
            stop_owned(client,j,args.timeout,'cleanup_stop')
            if args.delete_service:
                require(not j.data.get('delete_intent'),'DELETE_OUTCOME_UNCERTAIN_OBSERVE_ONLY');require(owned(client,j)==observed,'RESOURCE_CHANGED_BEFORE_DELETE');j.set(delete_intent=True)
                client.request('DELETE','/services/'+observed+'?delete_volumes=false&delete_configurations=false&delete_connected_networks=false&docker_cleanup=false')
                wait(lambda:client.request('GET','/services/'+observed,missing=True) is None and not any(x.get('uuid')==observed or x.get('name')==target['site'] for x in client.services()) and not any(x.get('uuid')==observed for x in rows(client.request('GET','/servers/'+j.data['placement']['server_uuid']+'/resources'),'resources')),args.timeout,'DELETE_NOT_OBSERVED');j.set(deleted=True)
            print('WS09D2A CLEANUP PASS; volume deletion not requested');return 0
        j.set(network=network,generation=str(generation),origin_digest=digest(client.url),management_transport=client.management_transport)
        j.stage('inventory');inv=discover(client);j.set(inventory=inv)
        if args.action=='discover':
            inv['environments_by_project']={p['uuid']:environments(client,p['uuid'],inv['projects']) for p in inv['projects']};j.set(inventory=inv);print(json.dumps(inv,indent=2));j.set(status='PASS',stage='inventory-complete');return 0
        place,server=selection(client,hints,args,j);target=target_for(client,server,'ws09d2-'+tag,args.domain_suffix);j.set(placement=place,target=target);print('WS09D2A API SITE',target['site'],'URL',target['domain'],flush=True)
        if args.action in ('static','ladder','ladder-lifecycle'):staged_push(client,j,args.timeout,server,args.domain_suffix,static_only=args.action=='static',lifecycle=args.action=='ladder-lifecycle')
        elif args.action=='push':push_website(client,j,args.timeout)
        else:campaign(client,j,args.timeout)
        return 0
    except KeyboardInterrupt:
        j.set(last_operator_error='KeyboardInterrupt')
        print('WEBSITE INTERRUPTED',j.data.get('stage'),flush=True);return 130
    except Exception as exc:
        # Only coded errors, never API response bodies, tokens or Compose secrets.
        reason=str(exc) if re.fullmatch(r'[A-Z0-9_]+',str(exc)) else type(exc).__name__
        if args.action in ('push','run','static','ladder','ladder-lifecycle','discover'):j.set(status='FAIL',error=reason)
        else:j.set(last_operator_error=reason)
        print('WS09D2A FAIL',j.data.get('stage'),reason,flush=True);return 1
    finally:
        _TRACE.reset(trace_token)
        print('WS09D2A REPORT',path,flush=True)
        print('WEBSITE HARNESS OBSERVATIONS',path.parent/'observations.jsonl',flush=True)


if __name__=='__main__':
    raise SystemExit(main())
