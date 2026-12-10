"""Website-owned Coolify API harness. Mother credentials, existing HTTP infrastructure.

No Email application import, direct host transport, credential writes, or mutation
retry. The canonical publisher remains responsible for revision/receipt admission.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import ssl
from urllib.parse import urlsplit, urlencode
from urllib.request import build_opener, ProxyHandler, HTTPSHandler

from tools.mother.common import coolify_state as mother
from tools.mother.common.models import OperationIdentity
from tools.mother.common.paths import MotherPaths
from tools.mother.common.private_state import read_private_state
from tools.fdb_control.common.privates import _resolve_token

UUID = re.compile(r'[A-Za-z0-9-]{8,80}\Z')
NETWORKS = ('mainnet', 'testnet', 'test', 'dev')
MAX_RESPONSE = 4 * 1024 * 1024
# Exact methods and paths required by the canonical website publisher; no exec.
MUTATIONS = {
    'POST': re.compile(r'/services(?:/[A-Za-z0-9-]{8,80}/(?:start|restart|stop))?\Z'),
    'PATCH': re.compile(r'/services/[A-Za-z0-9-]{8,80}\Z'),
    'DELETE': re.compile(r'/services/[A-Za-z0-9-]{8,80}\Z'),
}
READS = re.compile(r'/(?:servers|projects|services|applications)(?:/[A-Za-z0-9-]{1,96}){0,5}\Z')


class WebsiteCoolifyError(ValueError):
    def __init__(self, code, evidence=None):
        super().__init__(code)
        self.code = code
        self.evidence = evidence or {}


def require(condition, code):
    if not condition:
        raise WebsiteCoolifyError(code)


def registered_controller(runtime_state_root, network, host, run_id):
    """Read the committed Mother registry; resolve only the selected registration."""
    require(network in NETWORKS and isinstance(host, str) and re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}', host), 'WEBSITE_COOLIFY_CONTROLLER_INVALID')
    paths = MotherPaths(runtime_state_root=runtime_state_root).resolve_private_state_paths()
    try:
        op = OperationIdentity(operation_id='website-coolify-'+run_id, request_id='website-coolify-'+run_id, network=network, operation_kind='MOTHER-OP-DIAGNOSE')
        verified = read_private_state(paths, operation=op)
        controller = mother.resolve_coolify_controller(verified, network, host, require_token=False)
        raw = json.loads(verified.canonical_object_bytes)['networks'][network]['coolify']['controllers'][host]
        token, _ = _resolve_token(raw, 'website-source', base_dir=paths.identity_file.parent)
        require(isinstance(token,str) and len(token)>=10, 'WEBSITE_COOLIFY_TOKEN_UNAVAILABLE')
        hints = {k: raw[k] for k in ('server_uuid','project_uuid','environment_uuid','server_name','project_name','project_name_hint','environment_name') if raw.get(k)}
        return controller.base_url, token, hints, verified.binding.generation, network
    except WebsiteCoolifyError:
        raise
    except Exception:
        raise WebsiteCoolifyError('WEBSITE_COOLIFY_REGISTRY_UNVERIFIED') from None


def response_classification(status, payload):
    """Project error classification, never arbitrary remote response text."""
    message = payload.get('message', '') if isinstance(payload,dict) else ''
    msg = message.lower() if isinstance(message,str) else ''
    if status == 200:
        return 'ok-logs' if isinstance(payload,dict) and isinstance(payload.get('logs'),str) else 'ok'
    if status == 400:
        if 'not running' in msg or 'stopped' in msg or 'exited' in msg: return 'container-not-running'
        if 'already running' in msg: return 'already-running'
        return 'bad-request'
    if status == 404:
        if 'container not found' in msg: return 'container-not-found'
        if 'resource not found' in msg or 'service not found' in msg: return 'resource-not-found'
        return 'not-found'
    return {401:'unauthenticated',403:'forbidden',405:'method-not-supported',422:'validation-error',429:'rate-limited'}.get(status, 'server-error' if status>=500 else 'http-error')


class Coolify:
    """Website operation adapter over Mother's existing observer and HTTP executor."""
    def __init__(self,url,token,server=None,*,registered_controller=False):
        require(registered_controller is True,'WEBSITE_COOLIFY_REGISTERED_AUTHORITY_REQUIRED')
        p=urlsplit(url)
        try: p.port
        except ValueError: raise WebsiteCoolifyError('WEBSITE_COOLIFY_ORIGIN_INVALID') from None
        require(p.scheme in ('http','https') and p.hostname and p.path in ('','/') and not p.username and not p.password and not p.query and not p.fragment and not any(c.isspace() or ord(c)<32 for c in url),'WEBSITE_COOLIFY_ORIGIN_INVALID')
        require(isinstance(token,str) and 10<=len(token)<=4096 and not any(c.isspace() for c in token),'WEBSITE_COOLIFY_TOKEN_INVALID')
        self.url=url.rstrip('/');self.token=token;self.server=server
        self.management_transport='OPERATOR_ACCEPTED_HTTP' if p.scheme=='http' else 'HTTPS'
        self._controller=mother.CoolifyController('website','website',self.url,token,True,'','observe-only')
        self._opener=build_opener(ProxyHandler({}),mother._RejectRedirects(),HTTPSHandler(context=ssl.create_default_context()))
        self.last_evidence=None

    def observe(self,path):
        require(isinstance(path,str) and READS.fullmatch(urlsplit(path).path) and not urlsplit(path).netloc and not urlsplit(path).scheme and not urlsplit(path).fragment and '%' not in urlsplit(path).path,'WEBSITE_COOLIFY_ENDPOINT_REFUSED')
        try:
            r=mother.get_coolify_json(self._controller,'/api/v1'+path,authenticated=True,timeout=35,max_response_bytes=MAX_RESPONSE,opener=self._opener)
        except Exception as exc:
            code=getattr(exc,'code','MOTHER_COOLIFY_REQUEST_FAILED')
            if code not in ('MOTHER_COOLIFY_TLS_FAILED','MOTHER_COOLIFY_TIMEOUT','MOTHER_COOLIFY_REQUEST_FAILED','MOTHER_COOLIFY_RESPONSE_TOO_LARGE'): code='MOTHER_COOLIFY_REQUEST_FAILED'
            self.last_evidence={'method':'GET','classification':code}
            raise WebsiteCoolifyError('WEBSITE_COOLIFY_READ_FAILED',self.last_evidence) from None
        evidence={'method':'GET','http_status':r.status,'classification':response_classification(r.status,r.payload),'response_sha256':r.response_sha256,'byte_length':r.byte_length,'elapsed_ms':r.elapsed_ms}
        self.last_evidence=evidence
        return r.status,r.payload,evidence

    def request(self,method,path,body=None,*,missing=False):
        if method=='GET':
            require(body is None,'WEBSITE_COOLIFY_READ_BODY_REFUSED')
            status,payload,evidence=self.observe(path)
        else:
            p=urlsplit(path)
            require(method in MUTATIONS and MUTATIONS[method].fullmatch(p.path) and not p.scheme and not p.netloc and not p.fragment,'WEBSITE_COOLIFY_MUTATION_REFUSED')
            allowed_query={'POST':{'','latest=false','docker_cleanup=false'},'PATCH':{''},'DELETE':{'delete_volumes=false&delete_configurations=false&delete_connected_networks=false&docker_cleanup=false'}}
            require(p.query in allowed_query[method],'WEBSITE_COOLIFY_MUTATION_QUERY_REFUSED')
            if method=='DELETE':require(p.query!='','WEBSITE_COOLIFY_DELETE_REFUSED')
            # The already-existing Mother executor does one bounded API request.
            # Import lazily, so ordinary reads do not load deployment machinery.
            from tools.mother.common.deployment_validator_admission_executor import _http
            try:
                r=_http(self._controller,method,'/api/v1'+path,body=body,timeout=35,max_response_bytes=MAX_RESPONSE,opener=self._opener)
            except Exception:
                self.last_evidence={'method':method,'classification':'mutation-outcome-uncertain'}
                raise WebsiteCoolifyError('WEBSITE_COOLIFY_MUTATION_UNCERTAIN',self.last_evidence) from None
            status,payload=r['status'],r['payload']
            evidence={'method':method,'http_status':status,'classification':response_classification(status,payload),'response_sha256':r['response_sha256'],'byte_length':r['byte_length'],'elapsed_ms':r['elapsed_ms']}
            self.last_evidence=evidence
        if missing and status==404 and method=='GET':return None
        if not 200<=status<300:raise WebsiteCoolifyError('WEBSITE_COOLIFY_HTTP_'+str(status),evidence)
        return payload

    def services(self):
        return _raw_items(self.request('GET','/services'),'services')


def _raw_items(raw,key):
    if isinstance(raw,dict):raw=raw.get(key,raw.get('data'))
    require(isinstance(raw,list) and all(isinstance(x,dict) for x in raw),'WEBSITE_COOLIFY_INVENTORY_INVALID')
    return raw


def _items(client,raw,key):
    rows=[];seen=set()
    for item in _raw_items(raw,key):
        uid=item.get('uuid');name=item.get('name')
        require(isinstance(uid,str) and UUID.fullmatch(uid) and uid not in seen and isinstance(name,str) and 0<len(name.strip())<=256 and len(name)<=256 and name.isprintable() and client.token not in uid and client.token not in name,'WEBSITE_COOLIFY_INVENTORY_INVALID')
        seen.add(uid);row={'uuid':uid,'name':name}
        if key=='servers':
            for flag in ('is_reachable','is_usable'):
                val=item.get(flag);require(val is None or type(val) is bool,'WEBSITE_COOLIFY_INVENTORY_INVALID');row[flag]=val
        rows.append(row)
    return sorted(rows,key=lambda row:(row['name'].casefold(),row['uuid']))


def inventory(client):
    return {key:_items(client,client.request('GET','/'+key),key) for key in ('servers','projects')}


def select(rows,uid,kind):
    require(isinstance(uid,str) and UUID.fullmatch(uid),'WEBSITE_COOLIFY_PLACEMENT_INVALID')
    matches=[r for r in rows if r['uuid']==uid];require(len(matches)==1,'WEBSITE_COOLIFY_'+kind+'_NOT_FOUND');return matches[0]


def environments(client,project_uuid,projects):
    select(projects,project_uuid,'PROJECT')
    return _items(client,client.request('GET','/projects/'+project_uuid+'/environments'),'environments')


def verify_project(client,row):
    uid=select([row],row['uuid'],'PROJECT')['uuid'];raw=client.request('GET','/projects/'+uid)
    require(isinstance(raw,dict) and raw.get('uuid')==uid and raw.get('name')==row['name'],'WEBSITE_COOLIFY_PROJECT_UNVERIFIED');return row


def verify_server(client,row):
    uid=select([row],row['uuid'],'SERVER')['uuid'];raw=client.request('GET','/servers/'+uid)
    require(isinstance(raw,dict) and raw.get('uuid')==uid and raw.get('name')==row['name'],'WEBSITE_COOLIFY_SERVER_UNVERIFIED')
    for source in (row,raw,raw.get('settings') or {}):
        require(isinstance(source,dict),'WEBSITE_COOLIFY_SERVER_UNVERIFIED')
        for flag in ('is_reachable','is_usable'):
            val=source.get(flag);require(val is None or val is True,'WEBSITE_COOLIFY_SERVER_UNUSABLE')
    return row


def safe_status(value):
    return value.lower() if isinstance(value,str) and re.fullmatch(r'(?:running|exited|stopped|starting|restarting|created|unknown|degraded|unhealthy|healthy|dead|paused|removing)(?::(?:unknown|healthy|unhealthy|starting))?(?::excluded)?',value.lower()) else 'unknown'


def log_summary(logs):
    """Only recognize structural Python traceback evidence; no arbitrary log text."""
    if not isinstance(logs,str):return {}
    exceptions=[];frames=[]
    for line in logs.splitlines()[-200:]:
        line=re.sub(r'^web(?:-[0-9]+)?\s*\|\s?', '', line)
        m=re.match(r'^([A-Za-z][A-Za-z0-9_.]{0,80}(?:Error|Exception)|AssertionError|SystemExit)(?::|$)',line.strip())
        if m:exceptions.append(m.group(1))
        m=re.match(r'^\s*File "(?:<string>|<release-worker>|<cms-bootstrap>|[^"\r\n]*/app\.py)", line (\d+)',line)
        if m:frames.append(int(m.group(1)))
    return {'log_sha256':hashlib.sha256(logs.encode()).hexdigest(),'log_lines':len(logs.splitlines()),'exception_types':exceptions[-12:],'startup_frame_lines':frames[-12:]}


def diagnostics(client,owned_item):
    """Read-only after the canonical publisher verifies ownership. No guessing IDs."""
    rid=owned_item.get('uuid');require(isinstance(rid,str) and UUID.fullmatch(rid),'WEBSITE_COOLIFY_RESOURCE_INVALID')
    apps=owned_item.get('applications');require(isinstance(apps,list) and len(apps)==1 and apps[0].get('name')=='web','WEBSITE_COOLIFY_COMPONENT_UNVERIFIED')
    app=apps[0];aid=app.get('uuid');require(isinstance(aid,str) and UUID.fullmatch(aid),'WEBSITE_COOLIFY_COMPONENT_UNVERIFIED')
    # Same three read-only API channels as Mother's lifecycle probe, including
    # exact query fields. A failure on one endpoint does not imply bad credentials.
    candidates=[('service-application',f'/services/{rid}/applications/{aid}/logs?lines=100&show_timestamps=false'),('application-resource',f'/applications/{aid}/logs?lines=100'),('parent-service',f'/services/{rid}/logs?sub_service_name=web&lines=100&show_timestamps=false')]
    report={'resource_uuid':rid,'application_uuid':aid,'controller_status':safe_status(owned_item.get('status')),'component_status':safe_status(app.get('status')),'log_attempts':[]}
    for channel,path in candidates:
        try:status,payload,evidence=client.observe(path)
        except WebsiteCoolifyError as exc:
            report['log_attempts'].append({'channel':channel,**exc.evidence});break
        row={'channel':channel,**evidence};report['log_attempts'].append(row)
        if status==200 and isinstance(payload,dict) and isinstance(payload.get('logs'),str):
            report['startup_log_evidence']=log_summary(payload['logs']);break
        if status not in (200,400,404,405,422):break
    report['root_cause']='NOT_ESTABLISHED'
    return report


def failure_evidence(exc):
    """A bounded, secret-safe diagnostic for durable publication receipts."""
    if isinstance(exc,WebsiteCoolifyError):return {'code':exc.code,**exc.evidence}
    if isinstance(exc,ssl.SSLCertVerificationError):return {'code':'WEBSITE_TLS_CERTIFICATE_UNVERIFIED'}
    if isinstance(exc,ssl.SSLError):return {'code':'WEBSITE_TLS_FAILED'}
    from urllib.error import HTTPError
    if isinstance(exc,HTTPError):return {'code':'WEBSITE_HTTP_ERROR','http_status':exc.code}
    import http.client
    if isinstance(exc,http.client.HTTPException):return {'code':'WEBSITE_HTTP_PROTOCOL_FAILED'}
    if isinstance(exc,TimeoutError):return {'code':'WEBSITE_TIMEOUT'}
    known={
        'Managed resource not observed':'RESOURCE_NOT_OBSERVED',
        'Saved Compose declaration differs from admitted release':'COMPOSE_DIGEST_MISMATCH',
        'Saved Compose evidence unavailable; review required':'COMPOSE_EVIDENCE_MISSING',
        'HTTPS verification incomplete':'HTTPS_VERIFICATION_INCOMPLETE',
        'Controller registration or placement changed; review required':'CONTROLLER_BINDING_CHANGED',
        'Prior managed Compose changed; no update admitted':'PREVIOUS_COMPOSE_CHANGED',
        'Foreign Coolify resource':'FOREIGN_RESOURCE',
        'Coolify public route changed':'ROUTE_CHANGED',
        'Remote DNS changed since placement admission':'DNS_CHANGED',
        'Previous runtime unavailable':'PREVIOUS_RUNTIME_UNAVAILABLE',
        'Website container exited before verification':'CONTAINER_EXITED',
    }
    return {'code':known.get(str(exc),'WEBSITE_VERIFICATION_FAILED'),'exception_type':type(exc).__name__}


def wait(fn, seconds, reason):
    """Bounded read-only polling used by the website acceptance driver."""
    import time
    deadline=time.monotonic()+seconds
    while True:
        result=fn()
        if result:return result
        require(time.monotonic()<deadline,reason)
        time.sleep(min(3,max(0,deadline-time.monotonic())))
