"""BC01: read-only Coolify finalist census and disposable event-journal smoke/bake-in."""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PROBE = Path(__file__).with_name('backend_completeness_probe.py')
CATALOG = Path(__file__).with_name('fixtures') / 'backend_completeness_v1.json'
CANDIDATES = {'nats': 'nats:2.11.7-alpine', 'valkey': 'valkey/valkey:8-alpine', 'redis': 'redis:7.4-alpine'}
PROBE_IMAGE = 'python:3.12-slim'
CHECKS = ('cold_ready','append','independent_read','unauthorized_read','restart_ready','restart_replay','cleanup')

class Blocked(Exception): pass
class Failed(Exception): pass


# Do not persist exception messages, paths, environment values, or raw output.
_PROBE_EXCEPTION_TYPES = frozenset({
    'AssertionError', 'AttributeError', 'ImportError', 'ModuleNotFoundError',
    'TypeError', 'ValueError', 'KeyError', 'IndexError', 'NameError',
    'RuntimeError', 'TimeoutError', 'ConnectionError', 'ConnectionRefusedError',
    'PermissionError', 'FileNotFoundError', 'OSError', 'SystemExit',
    'OperationalError', 'ProgrammingError', 'IntegrityError', 'DatabaseError',
    'ValidationError', 'GraphInterrupt', 'InvalidUpdateError',
    'GraphRecursionError', 'RayTaskError', 'RayActorError', 'ActorDiedError',
    'GetTimeoutError', 'RaySystemError', 'WorkerCrashedError', 'OutOfMemoryError',
    'ActorUnavailableError', 'ObjectLostError', 'RpcError', '_InactiveRpcError',
    'HTTPError', 'URLError', 'JSONDecodeError', 'ObjectNotFound', 'PrefectHTTPStatusError',
    'ConnectError', 'ConnectTimeout', 'ReadTimeout', 'CalledProcessError', 'WebSocketBadStatusException',
})
_PROBE_SIGNALS = {
    'THREAD_RESOURCE_LIMIT': r'pthread_create|failed to create thread|can.t start new thread|resource temporarily unavailable',
    'MEMORY_LIMIT': r'out of memory|cannot allocate memory|memory limit exceeded',
    'ACTOR_NAME_CONFLICT': r'actor.*(?:name.*already|already.*name|already exists)',
    'ACTOR_UNAVAILABLE': r'actor.*(?:not found|does not exist|died|unavailable)',
    'DEPENDENCY_IMPORT': r'no module named|cannot import name',
    'SQLITE_OPEN_FAILURE': r'unable to open database file',
    'SQLITE_SCHEMA_MISMATCH': r'no such (?:table|column)|has no column named',
    'SQLITE_LOCKED': r'database is locked',
    'SQLITE_READONLY': r'readonly database|read-only database',
    'PERMISSION_DENIED': r'permission denied',
    'CONNECTION_REFUSED': r'connection refused',
    'RPC_UNAVAILABLE': r'statuscode.unavailable|failed to connect to all addresses',
    'DEADLINE_EXCEEDED': r'deadline exceeded|timed out|timeout exceeded',
    'RAY_SERIALIZATION': r'could not serialize|cannot pickle|failed to pickle|serialization failed',
    'EXECUTABLE_NOT_FOUND': r'executable file not found|command not found|exec:.*no such file or directory',
    'SHARED_LIBRARY_MISSING': r'cannot open shared object file|error while loading shared libraries',
    'DEPENDENCY_RESOLUTION': r'resolutionimpossible|no matching distribution found|could not find a version that satisfies|unable to locate package|unmet dependencies',
    'READ_ONLY_FILESYSTEM': r'read-only file system',
    'NO_SPACE': r'no space left on device',
    'DNS_FAILURE': r'temporary failure in name resolution|name or service not known',
    'CHECKPOINT_VERSION': r'checkpoint.*(?:version|incompatible)|unexpected keyword argument',
}
_PROBE_ASSERTIONS = frozenset({
    'KAFKA_RECORD_COUNT', 'KAFKA_AUTH_NOT_PROVEN', 'KAFKA_UNEXPECTED_RECORD',
    'SYNCTHING_CONVERGENCE_TIMEOUT', 'KOPIA_WRONG_PASSWORD_ACCEPTED',
    'GYOTO_SAMPLE_COUNT', 'GYOTO_NONFINITE_RADIUS', 'GYOTO_TIME_RANGE', 'GYOTO_RADIAL_DIRECTION',
    'GYOTO_TIME_INVARIANT', 'GYOTO_THETA_INVARIANT', 'GYOTO_PHI_INVARIANT',
    'GZ_POSE_MISSING', 'GZ_POSE_INVALID', 'GZ_PHYSICS_INVARIANT',
    'SEARXNG_RESULT_MISMATCH', 'SEARXNG_UPSTREAM_NOT_CALLED', 'SEARXNG_EMPTY_RESULTS',
    'SEARXNG_SOURCE_NOT_READY', 'SEARXNG_ENGINE_MISSING', 'SEARXNG_FAILURE_UPSTREAM_NOT_CALLED',
    'SEARXNG_FAILURE_NOT_REPORTED', 'SEARXNG_EXTERNAL_RESULT', 'BLENDER_EXPORT_MISSING',
    'BLENDER_OPERATOR_FAILED', 'BLENDER_GEOMETRY_MISMATCH', 'BLENDER_RENDER_MISSING', 'KEYCLOAK_TOKEN_MISSING',
    'WM_LOGIN_TOKEN', 'WM_JOB_TIMEOUT', 'WM_WORKER_NOT_RUNNING', 'PREFECT_RUN_TIMEOUT',
    'GARAGE_NODE_ID', 'GARAGE_KEY_OUTPUT', 'BLENDER_INVALID_ACCEPTED', 'GATEWAY_IDLE_TIMEOUT',
    'HA_EVENT_MISSING', 'STEEL_RELEASED_SESSION_REACHABLE',
    'RAY_REMOTE_RESULT', 'RAY_NAMED_ACTOR_RESULT', 'RAY_INDEPENDENT_ACTOR_RESULT',
    'LG_INTERRUPT_MISSING', 'LG_PENDING_GATE_MISMATCH', 'LG_PREMATURE_EFFECT',
    'COMP04_GRAPH_ERROR', 'COMP04_VECTOR_ERROR', 'COMP04_RDF_CARDINALITY',
    'COMP04_GRAPH_DIVERGENCE', 'COMP04_VECTOR_ORDER', 'COMP04_VECTOR_SCORE',
    'COMP04_DISTRACTOR', 'COMP04_IDENTITY', 'COMP04_STALE_ACCEPTED',
    'COMP05_GATEWAY_RESPONSE', 'COMP05_UNAUTHORIZED_EVENT',
    'COMP06_METRIC_MISMATCH', 'COMP06_MQTT_HANDSHAKE_MISSING',
    'COMP06_PROMETHEUS_SERIES_MISSING', 'COMP06_METRIC_SERIES_MISMATCH',
    'COMP06_MEASUREMENT_NOT_RECEIVED', 'COMP06_COUNT_MISMATCH',
    'COMP06_DUPLICATE_MISMATCH', 'COMP06_SUM_MISMATCH', 'COMP06_LAST_MISMATCH', 'COMP07_BYTES_MISMATCH', 'COMP07_SOURCE_NOT_DESTROYED',
})

def probe_failure_details(stdout, stderr, returncode):
    """Classify client-side failure output using fixed codes only."""
    output = (stdout or '') + '\n' + (stderr or '')
    types = []
    for line in output.splitlines():
        match = re.match(r'^\s*(?:[A-Za-z_][A-Za-z_0-9]*\.)*([A-Za-z_][A-Za-z_0-9]*)(?:\s*\(|:|$)', line)
        if match and match[1] in _PROBE_EXCEPTION_TYPES and match[1] not in types:
            types.append(match[1])
    lines = sorted({int(x) for x in re.findall(r'File "<string>", line ([0-9]{1,6})(?:,|\s|$)', output)})
    labels = [x for x in sorted(_PROBE_ASSERTIONS) if re.search(r'(?m)^\s*AssertionError: '+re.escape(x)+r'\s*$', output)]
    signals = [name for name,pattern in _PROBE_SIGNALS.items() if re.search(pattern,output,re.I)]
    details = {'exit_code':returncode, 'exception_types':types, 'fixture_line_numbers':lines,
               'assertion_codes':labels, 'signals':signals, 'output_present':bool(output.strip())}
    # The fixture HTTP helpers use assert status in expected,(status,expected).
    # Parse only bounded numeric statuses, never arbitrary exception content.
    match = re.search(r'(?m)^\s*AssertionError: \(([1-5][0-9]{2}), \(((?:[1-5][0-9]{2},?)(?: [1-5][0-9]{2},?){0,9})\)\)\s*$', output)
    if match:
        details['http_status'] = int(match[1])
        details['expected_http_statuses'] = [int(x) for x in re.findall(r'[1-5][0-9]{2}', match[2])]
    return details


def docker(args, *, timeout=30, stdin=None, include_stderr=False, failure_details=None):
    try:
        p = subprocess.run(['docker', *args], input=stdin, capture_output=True, text=True, encoding='utf-8', errors='backslashreplace', timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        if failure_details is not None:
            failure_details.update({"process_error":type(e).__name__})
        raise Blocked(type(e).__name__) from None
    if p.returncode:
        if failure_details is not None:
            failure_details.update(probe_failure_details(p.stdout,p.stderr,p.returncode))
        # Only accept fixed diagnostic codes from our disposable probe.
        if args[0]=='run' and '-i' in args and 'python' in args and '-c' in args:
            match=re.fullmatch(r'BC01_PROBE_FAIL (AUTH_REJECTED|TIMEOUT|CONNECTION_REFUSED|DNS_ERROR|TRUNCATED_PROTOCOL|ASSERTION_FAILED|PROTOCOL_ERROR|INVALID_JSON|OTHER_ERROR|HTTP_STATUS_[1-5][0-9][0-9])',p.stdout.strip())
            if match: raise Failed('PROBE_'+match[1])
        raise Failed('docker '+args[0]+' exit '+str(p.returncode))
    return (p.stdout + ("\n" + p.stderr if include_stderr else "")).strip()


def image_id(tag, pull):
    if pull:
        docker(['pull',tag],timeout=600)
    try:
        return docker(['image','inspect','--format','{{.Id}}',tag])
    except Failed:
        raise Blocked('IMAGE_NOT_LOCAL (use --pull to authorize download)') from None


def rows(value, keys):
    if isinstance(value, dict):
        for key in keys:
            if key in value: return rows(value[key],keys)
    if not isinstance(value,list) or any(not isinstance(x,dict) for x in value):
        raise ValueError('Unexpected list response')
    return value


def safe_error(exc):
    """Only emit allowlisted diagnostics, never remote bodies or credentials."""
    is_seh = type(exc).__name__ == "SEHDeploymentError"
    msg = str(exc)
    match = re.fullmatch(r'Coolify returned HTTP ([1-5][0-9]{2}) for GET /api/v1/[A-Za-z0-9_/-]+', msg)
    if is_seh and match:
        return {'error_type': type(exc).__name__, 'http_status': int(match[1])}
    # RFCError codes are fixed by the existing registered-controller client.
    if type(exc).__name__ == 'RFCError' and re.fullmatch(r'EMAIL_RFC_COOLIFY_[A-Z0-9_]{1,100}', msg):
        result = {'error_type': type(exc).__name__, 'reason': msg}
        match = re.fullmatch(r'EMAIL_RFC_COOLIFY_HTTP_([1-5][0-9]{2})', msg)
        if match: result['http_status'] = int(match[1])
        return result
    if is_seh:
        if msg.startswith('Coolify request failed for GET /api/v1/'):
            return {'error_type': type(exc).__name__, 'reason':'TRANSPORT_UNAVAILABLE'}
        if msg == 'Coolify API redirect refused; token will not be forwarded':
            return {'error_type': type(exc).__name__, 'reason':'REDIRECT_REFUSED'}
    return {'error_type': type(exc).__name__}


def inventory(client, label):
    """Never retain raw API payloads; import all visible resources, not just familiar names."""
    result = {'target':label,'status':'INCOMPLETE','finalists':[],'lists':{},'scope':'resources visible to supplied token; no promotion or deployment'}
    def fetch(path, key):
        try:
            found = rows(client.request('GET',path),(key,'data','items','resources'))
            result['lists'][path] = {'status':'PASS','count':len(found)}
            return found
        except Exception as e:
            result['lists'][path]={'status':'BLOCKED',**safe_error(e)}
            return []
    seen = set()
    def add(row,kind,parent=None):
        uid=row.get('uuid')
        if not isinstance(uid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',uid):
            return False
        if uid in seen: return True
        # Names are administrator-defined metadata; omit URLs, env, compose, logs and secrets.
        name=str(row.get('name') or uid)[:160]
        token=getattr(client,'token',None)
        if isinstance(token,str) and token and (token in name or token in uid): return False
        seen.add(uid)
        result['finalists'].append({'uuid':uid,'name':name,'kind':kind,'parent':parent,'admission':'INCUMBENT_FINALIST','certification':'NOT_RUN'})
        return True
    unresolved=0
    for endpoint,kind in [('applications','application'),('databases','database'),('services','service')]:
        for row in fetch('/api/v1/'+endpoint,endpoint):
            if not add(row,kind): unresolved+=1; continue
            if kind=='service':
                uid=row['uuid']
                for sub,subkind in [('applications','service_application'),('databases','service_database')]:
                    for item in fetch(f'/api/v1/services/{uid}/{sub}',sub):
                        # Some Coolify versions expose numeric child ids, not UUIDs.
                        if not add(item,subkind,uid):
                            ident=item.get('id')
                            if isinstance(ident,int) and ident>=0:
                                row2=dict(item,uuid=f'{uid}-{sub}-{ident}')
                                add(row2,subkind,uid)
                            else: unresolved+=1
    for row in fetch('/api/v1/resources','resources'):
        if not add(row,'resource'): unresolved+=1
    result['unresolved_rows']=unresolved
    if not unresolved and result['lists'] and all(x['status']=='PASS' for x in result['lists'].values()): result['status']='PASS'
    return result


def coolify_inventory(label):
    from main_computer.slh.coolify import CoolifyHTTP
    key='MC_BC01_'+label.upper().replace('-','_')
    origin=os.environ.get(key+'_URL',''); token=os.environ.get(key+'_TOKEN','')
    if label=='local' and not (origin or token):
        from tools.coolify_hub_service import local_coolify_url, local_coolify_token_file, read_token_file
        origin=local_coolify_url()
        token=os.environ.get('MAIN_COMPUTER_COOLIFY_LOCAL_TOKEN') or read_token_file(local_coolify_token_file())
    return inventory(CoolifyHTTP(origin,token),label)


NETWORKS = ('mainnet','testnet','test','dev')


def registered_targets(root, run_id, network=None):
    """Read Mother's verified registry, not Docker or copied credentials."""
    from tools.mother.common.models import OperationIdentity
    from tools.mother.common.paths import MotherPaths
    from tools.mother.common.private_state import read_private_state
    paths = MotherPaths(runtime_state_root=root).resolve_private_state_paths()
    op = OperationIdentity(operation_id='bc01-'+run_id, request_id='bc01-'+run_id,
                           network=network or 'mainnet', operation_kind='MOTHER-OP-DIAGNOSE')
    verified = read_private_state(paths, operation=op)
    networks = json.loads(verified.canonical_object_bytes.decode('utf-8'))['networks']
    if not isinstance(networks,dict): raise ValueError('Invalid registry')
    found=[]
    for scope in (network,) if network else NETWORKS:
        controllers=networks.get(scope,{}).get('coolify',{}).get('controllers',{})
        if not isinstance(controllers,dict): raise ValueError('Invalid controllers')
        for host, row in sorted(controllers.items()):
            if not re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}',host) or not isinstance(row,dict):
                raise ValueError('Invalid controller')
            if row.get('enabled',True) is True: found.append((scope,host))
    return found


def registered_inventory(root, network, host, run_id):
    # Same verified credential and transport path as the working Email CM01/CM02 harness.
    from main_computer.mcel_email_coolify import registered_controller
    from main_computer.mcel_email_rfc import Coolify
    url, token, _, generation, scope = registered_controller(root,network,host,run_id)
    transport=Coolify(url,token,registered_controller=True)
    class ReadOnly:
        def request(self,method,path):
            if method!='GET' or not path.startswith('/api/v1/'): raise ValueError('Read-only inventory')
            return transport.request('GET',path[len('/api/v1'):])
    client=ReadOnly(); client.token=token
    result=inventory(client,scope+'/'+host)
    result.update(network=scope,controller=host,controller_generation=generation,
                  management_transport=transport.management_transport)
    return result


def smoke(candidate, pull, publish):
    checks={x:{'status':'NOT_RUN'} for x in CHECKS}
    result={'candidate':candidate,'family':'durable-event-journal','checks':checks,'status':'INCOMPLETE','promotion_authorized':False,'scope':'disposable single-node local Docker network; not Coolify or multi-node certification'}
    prefix='mc-bc01-'+secrets.token_hex(8)
    net=prefix+'-net'; engine=prefix+'-engine'; client=prefix+'-probe'; volume=prefix+'-data'
    password=secrets.token_hex(24); nonce=secrets.token_hex(16)
    created=[]; active=None
    def mark(name,status,**extra):
        checks[name]={'status':status,**extra}; publish(result)
    def probe(action):
        output=docker(['run','--rm','-i','--name',client,'--label','mc.bc01='+prefix,'--network',net,'--pull','never','--memory','128m','--cpus','0.5','--pids-limit','64','--security-opt','no-new-privileges',probe_id,'python','-c',PROBE.read_text(encoding='utf-8'),candidate,engine,action,nonce],timeout=25,stdin=password+'\n')
        if output!='BC01_PROBE_PASS': raise Failed('Unexpected probe result')
    def ready():
        deadline=time.monotonic()+60
        while True:
            try: probe('ready'); return
            except Failed as exc:
                if time.monotonic()>=deadline: raise Failed('Readiness deadline exceeded; last failure: '+str(exc)) from None
                time.sleep(2)
    try:
        engine_id=image_id(CANDIDATES[candidate],pull); probe_id=image_id(PROBE_IMAGE,pull)
        result['images']={'engine_tag':CANDIDATES[candidate],'engine_id':engine_id,'probe_id':probe_id}
        active='cold_ready'
        docker(['network','create','--internal','--label','mc.bc01='+prefix,net]); created.append(('network',net))
        docker(['volume','create','--label','mc.bc01='+prefix,volume]); created.append(('volume',volume))
        cmd=['-js','-sd','/data','--user','bc','--pass',password] if candidate=='nats' else ['--appendonly','yes','--appendfsync','always','--requirepass',password]
        # No published ports, production mounts, host network, or Docker socket.
        active='cold_ready'
        docker(['run','-d','--name',engine,'--network',net,'--pull','never','--label','mc.bc01='+prefix,'--memory','512m','--cpus','1','--pids-limit','128','--security-opt','no-new-privileges','-v',volume+':/data',engine_id,*cmd]); created.append(('container',engine))
        for name,fn in [('cold_ready',ready),('append',lambda:probe('append')),('independent_read',lambda:probe('read')),('unauthorized_read',lambda:probe('deny'))]:
            active=name; start=time.monotonic(); fn(); mark(name,'PASS',elapsed_s=round(time.monotonic()-start,3))
        active='restart_ready'; docker(['restart','--time','10',engine],timeout=30); ready(); mark(active,'PASS')
        active='restart_replay'; probe('read'); mark(active,'PASS')
    except Blocked as e:
        result['blocker']=str(e)
        if active: mark(active,'BLOCKED',reason=str(e))
    except Failed as e:
        result['blocker']=str(e)
        if active: mark(active,'FAIL',reason=str(e))
    except Exception as e:
        result['blocker']=type(e).__name__
        if active: mark(active,'BLOCKED',reason=type(e).__name__)
    finally:
        # Clean only resources in this run's random namespace; also handle ambiguous create/timeout.
        if created or active:
            problems=[]
            # Only resources with the unique run label are eligible for deletion.
            for typ in ('container','volume','network'):
                listing = ['ps','-aq'] if typ=='container' else [typ,'ls','-q']
                listing += ['--filter','label=mc.bc01='+prefix]
                try:
                    ids=docker(listing).splitlines()
                    for ident in ids:
                        try: docker(['rm','-f',ident] if typ=='container' else [typ,'rm',ident])
                        except (Blocked,Failed): pass
                    remaining=docker(listing).splitlines()
                    if remaining: problems.append({'kind':typ,'remaining':remaining})
                except (Blocked,Failed): problems.append({'kind':typ,'verification':'BLOCKED'})
            mark('cleanup','FAIL' if problems else 'PASS',remaining=problems)
        statuses=[x['status'] for x in checks.values()]
        result['status']='PASS' if all(x=='PASS' for x in statuses) else ('FAIL' if 'FAIL' in statuses else 'BLOCKED')
        result['score']={'passed':statuses.count('PASS'),'total':len(CHECKS),'lower':round(100*statuses.count('PASS')/len(CHECKS),2),'upper':round(100*(len(CHECKS)-statuses.count('FAIL'))/len(CHECKS),2)}
        publish(result)
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ('qualify','extended','coverage','candidates','qualification-bakein'):
        from tools.backend_completeness_bc01c import main as bc01c_main
        return bc01c_main(argv)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=('inventory','smoke','bakein','list'))
    p.add_argument('--target',action='append',help='Explicit local or environment-configured target (legacy mode). Default: verified registered controllers.')
    p.add_argument('--host',action='append',help='Registered coolify-* controller; default all enabled registered controllers')
    p.add_argument('--network',choices=NETWORKS)
    p.add_argument('--runtime-state-root',type=Path,default=ROOT/'runtime'/'state')
    p.add_argument('--candidate',choices=CANDIDATES,action='append')
    p.add_argument('--pull',action='store_true',help='Authorize downloading candidate and probe images; otherwise cached only')
    args=p.parse_args(argv)
    if any(not re.fullmatch('[A-Za-z][A-Za-z0-9-]{0,31}',x) for x in args.target or []): p.error('Invalid target label')
    if args.target and (args.host or args.network): p.error('Choose explicit targets or registered controllers, not both')
    if any(not re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}',x) for x in args.host or []): p.error('Invalid registered controller name')
    catalog=json.loads(CATALOG.read_text(encoding='utf-8'))
    if args.mode=='list': print(json.dumps(catalog,indent=2)); return 0
    run_id=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(5)
    dest=ROOT/'runtime'/'reports'/'backend-discovery'/'BC01'/run_id/'report.json'; dest.parent.mkdir(parents=True,exist_ok=False)
    report={'schema':'mc.backend-completeness.bc01.v1','run_id':run_id,'mode':args.mode,'catalog_version':catalog['version'],'status':'INCOMPLETE','incumbents':[],'candidates':{},'production_changes':False,'promotion_authorized':False,'weakness_closure_authorized':False}
    def save():
        tmp=dest.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2),encoding='utf-8'); tmp.replace(dest)
    save(); print('BC01 REPORT',dest,flush=True)
    if args.mode=='inventory':
        targets=[]
        if args.target:
            targets=[(None,label) for label in args.target]
        else:
            try:
                targets=registered_targets(args.runtime_state_root,run_id,args.network)
                if args.host:
                    missing=set(args.host)-{host for _,host in targets}
                    if missing: report['incumbents'].append({'target':'registry','status':'BLOCKED','reason':'REQUESTED_CONTROLLER_NOT_FOUND_OR_DISABLED','finalists':[]})
                    targets=[(scope,host) for scope,host in targets if host in args.host]
                if not targets: report['incumbents'].append({'target':'registry','status':'BLOCKED','reason':'NO_ENABLED_REGISTERED_CONTROLLERS','finalists':[]})
            except Exception as e:
                report['incumbents'].append({'target':'registry','status':'BLOCKED',**safe_error(e),'finalists':[]})
        for scope,label in targets:
            target=f'{scope}/{label}' if scope else label
            try:
                entry=registered_inventory(args.runtime_state_root,scope,label,run_id) if scope else coolify_inventory(label)
            except Exception as e:
                entry={'target':target,'status':'BLOCKED',**safe_error(e),'finalists':[]}
            report['incumbents'].append(entry); save(); print('BC01 INVENTORY',target,entry['status'],len(entry['finalists']),flush=True)
        outcomes=[x['status'] for x in report['incumbents']]
    else:
        # bakein repeats the same local qualification; does not claim deployed integration.
        for candidate in dict.fromkeys(args.candidate or CANDIDATES):
            def publish(result):
                report['candidates'][candidate]=result; save()
            print('BC01 START',candidate,flush=True)
            result=smoke(candidate,args.pull,publish)
            print('BC01',candidate,result['status'],result['score'],flush=True)
        outcomes=[x['status'] for x in report['candidates'].values()]
    report['status']='PASS' if outcomes and all(x=='PASS' for x in outcomes) else ('FAIL' if 'FAIL' in outcomes else 'BLOCKED')
    save(); print('BC01',report['status'],dest,flush=True); return 0 if report['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
