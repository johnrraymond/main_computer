"""BC02B isolated HTTP contract surface. No production routes, provider calls or shell execution."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
from threading import RLock, Thread
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
from datetime import datetime, timezone
import uuid

from tools import backend_completeness_bc02c as bc

ROOT = bc.ROOT
STAMP = '2026-01-01T00:00:00Z'
MAX_BODY = 1024 * 1024
MAX_OBJECTS = 512
MAX_FIXTURE_BYTES = 16 * 1024 * 1024
PREFIX = '/api/backend/v1/'
PARAM = re.compile(r'\{([a-z_]+)\}')
OPAQUE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')
ABC = b'abc'
ABC_HASH = hashlib.sha256(ABC).hexdigest()
LOCAL_OPENER = build_opener(ProxyHandler({}))

class Problem(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def check(ok, status=422, code='INVALID_SCHEMA'):
    if not ok:
        raise Problem(status, code)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def ref(id='fixture-ref', kind='fixture', version='v1'):
    return {'id':id, 'kind':kind, 'authority':'bc02b-mock', 'version':version}


def limits():
    return {'cpu':1, 'memory_bytes':1048576, 'disk_bytes':1048576, 'wall_seconds':5, 'network_policy':'fixture-only'}


def job_spec():
    return {'kind':'fixture.increment','operation_id':'O01','inputs':[], 'parameters':{'increment':1},'limits':limits(),'lifetime':'detached'}


ENUMS = {
    'AgentControl': 'suspend resume cancel', 'AnnotationAction':'create update read delete',
    'AttachAction':'attach detach reconnect', 'AuthStateAction':'authenticate restore clear',
    'ConfigAction':'create update read delete', 'ConfigKind':'profile prompt composable',
    'DomAction':'query set', 'EntryAction':'read create write upload move delete',
    'EntryKind':'asset script', 'EvidenceKind':'metric log trace observation',
    'NavigationAction':'navigate back forward reload', 'PackAction':'read activate',
    'ParticipantAction':'join leave', 'ReconcileMode':'inspect apply',
    'ServiceAction':'start stop restart', 'SimulationControl':'start pause resume stop reset',
    'SnapshotAction':'save restore', 'SurfaceAction':'open touch release',
    'TacticalAction':'prepare start decision stop reset', 'TransferDirection':'upload download',
    'VersionAction':'upgrade rollback',
}
# These are fixture dialect enums, not claims of reconciled production schemas.


def sample(typ):
    if typ == 'Int': return 1
    if typ == 'Bool': return True
    if typ == 'Digest': return ABC_HASH
    if typ == 'Time': return STAMP
    if typ in {'Text','Id'}: return 'fixture'
    if typ == 'Ref': return ref()
    if typ == 'Json': return {}
    if typ in ENUMS: return ENUMS[typ].split()[0]
    if typ == 'JobSpec': return job_spec()
    if typ == 'Limits': return limits()
    if typ == 'Recurrence': return {'interval_seconds':1,'timezone':'UTC','missed_tick_policy':'skip'}
    if typ == 'RetryPolicy': return {'max_attempts':2,'backoff_seconds':1,'deadline':STAMP,'failure_classes':['fixture-transient']}
    if typ == 'Placement': return {'kind':'fixture','resource':ref()}
    if typ == 'WorkflowStep': return {'id':'step1','spec':job_spec(),'bindings':{}}
    if typ == 'Edge': return {'source':'step1','target':'step2','condition':'succeeded'}
    if typ == 'CommandSpec': return {'executable':ref(),'args':[],'inputs':[],'environment':ref()}
    if typ == 'InputEvent': return {'kind':'pointer','x':1,'y':1}
    if typ == 'CredentialInput': return {'fixture_handle':'isolated-credential'}
    if typ == 'Event': return {'event_id':'fixture-event','topic':'fixture','sequence':1,'timestamp':STAMP,'payload':ref()}
    if typ == 'Hit': return {'source':ref(),'title':'Synthetic fixture','score':1,'method':'mock','provenance':ref()}
    if typ == 'Model': return {'model_id':'fixture-model','version':'v1','owner':'bc02b-mock','capabilities':['fixture'],'availability':'mock'}
    if typ == 'Capability': return {'operation_id':'fixture','contract_version':'1','binding_status':'STUBBED','admission_status':'NOT_ADMITTED','owner':'fixture','reason':'isolated mock'}
    if typ == 'Health': return {'state':'unknown','timestamp':STAMP,'evidence':[]}
    if typ == 'Decision': return {'decision':'deny','policy_version':'fixture','scope':[],'reason':'mock only','expiry':STAMP}
    if typ == 'Metric': return {'name':'fixture','value':0,'unit':'count','time':STAMP,'source':'mock','scope':'fixture'}
    if typ == 'Usage': return {'quantity':0,'unit':'count','source':'mock','lease_id':'fixture-lease','window':{'from':STAMP,'to':STAMP}}
    if typ == 'Problem': return {'code':'DEPENDENCY_UNAVAILABLE','message':'Synthetic unavailable upstream','request_id':'fixture','operation_id':'fixture','retryable':False}
    if typ == 'StreamRef': return {'stream_id':'fixture-stream','transport':'mock-poll','expiry':STAMP,'cursor':'0'}
    if typ == 'Job': return {'job_id':'fixture-job','intention_id':'fixture-intention','attempt_id':'fixture-attempt','owner':'bc02b-mock','state':'queued','version':1,'created_at':STAMP,'updated_at':STAMP,'progress':0,'outputs':[],'receipt':None,'checkpoint':None,'error':None}
    if typ == 'Session': return {'session_id':'fixture-session','kind':'browser','owner':'bc02b-mock','state':'ready','version':1,'expiry':STAMP,'capabilities':['fixture'],'resource_scope':'fixture','attachment_count':1}
    if typ == 'Schedule': return {'schedule_id':'fixture-schedule','version':1,'enabled':True,'spec':job_spec(),'next_due':STAMP}
    if typ == 'Receipt': return {'receipt_id':'fixture-receipt','intention_id':'fixture-intention','effect_key':'fixture-effect','authority':'bc02b-mock','state':'simulated','committed_at':STAMP,'inputs':[],'outputs':[],'admissible':False,'mode':'mock'}
    raise ValueError('Unmapped fixture type: '+typ)


def fixture_fields(spec):
    kind, fields = bc.parse_fields(spec)
    if kind == 'binary': return {'size':3,'sha256':ABC_HASH}
    return {name:[sample(typ)] if array else sample(typ) for name,(typ,array,optional) in fields.items() if not optional}


def request_fixture(e):
    d = fixture_fields(e['request'])
    if e['id'] == 'S08': d.update(size=3, sha256=ABC_HASH, media_type='application/octet-stream')
    if e['id'] == 'E86': d.update(size=3, sha256=ABC_HASH, media_type='application/octet-stream',upload=ref('fixture-upload','upload'))
    if e['id'] in {'E07','E15'}: d['job_id']='fixture-job'
    if e['id']=='E09': d['checkpoint']=ref('fixture-checkpoint','checkpoint')
    if e['id'] in {'E77','E78','E80','E81','S13','P22'}: d['expected_tick']=0
    if e['id']=='E80': d['action']='save'
    if e['id'] in {'E87','S10'}: d['version']='v1'
    if e['id']=='E121': d['credential']=sample('CredentialInput')
    return d


def path_fixture(e):
    return PARAM.sub(lambda m:'fixture-'+m[1].removesuffix('_id'),e['path'])


def bounded(value, depth=0):
    check(depth <= 16)
    if isinstance(value, dict):
        check(len(value)<=128 and all(isinstance(k,str) and len(k)<=128 for k in value))
        for item in value.values(): bounded(item,depth+1)
    elif isinstance(value,list):
        check(len(value)<=256)
        for item in value: bounded(item,depth+1)
    elif isinstance(value,str): check(len(value)<=16384)
    else: check(bc.same_json(value,value))


def unique_json(pairs):
    result={}
    for k,v in pairs:
        check(k not in result);result[k]=v
    return result


def validate_request(e, d):
    try: bc.validate_fields(e['request'],d)
    except (bc.ContractError,TypeError,ValueError) as exc: raise Problem(422,'INVALID_SCHEMA') from exc
    bounded(d)
    _, fields=bc.parse_fields(e['request'])
    for name,(typ,array,_) in fields.items():
        if name not in d or d[name] is None: continue
        for value in (d[name] if array else [d[name]]):
            if typ in ENUMS: check(isinstance(value,str) and value in ENUMS[typ].split())
            elif typ == 'Id': check(OPAQUE.fullmatch(value) is not None)
            elif typ == 'JobSpec':
                check(isinstance(value,dict) and set(job_spec()) <= value.keys())
                check(value['kind']=='fixture.increment' and value['lifetime'] in {'detached','session-bound'})
            elif typ == 'CredentialInput': check(value==sample(typ),401,'INVALID_CREDENTIAL')
            elif typ not in {'Text','Id','Digest','Time','Int','Bool','Ref','Json'}: check(isinstance(value,dict))
    for name in ('limit','count','width','height','max_parallel','max_depth','precision','budget'):
        if name in d: check(0<d[name]<=10000)
    if 'size' in d: check(0<=d['size']<=MAX_BODY,413,'PAYLOAD_TOO_LARGE')


class Registry:
    def __init__(self, root=ROOT):
        self.ledger,self.endpoints,self.cases=bc.load_contracts(root)
        bc.validate_spec(self.ledger,self.endpoints,self.cases)
        self.routes=[]
        for e in self.endpoints.values():
            pattern=''; last=0
            for m in PARAM.finditer(e['path']):
                pattern+=re.escape(e['path'][last:m.start()])+r'(?P<'+m[1]+r'>[A-Za-z0-9][A-Za-z0-9_.-]{0,127})';last=m.end()
            pattern+=re.escape(e['path'][last:])
            self.routes.append((e,re.compile(pattern+r'\Z')))
        self.routes.sort(key=lambda x:(len(PARAM.findall(x[0]['path'])),-len(x[0]['path'])))

    def resolve(self, method, path):
        for e,rx in self.routes:
            if method==e['method'] and (m:=rx.fullmatch(path)): return e,m.groupdict()
        raise Problem(404,'NOT_FOUND')

    def inventory(self):
        return [{'endpoint_id':e['id'],'method':e['method'],'path':e['path'],'owner':e['owner'], 'live_status':'STUBBED_NOT_MOUNTED','mock_status':coverage(e),'conditional':e['conditional_only'],'internal':e['internal']} for e in self.endpoints.values()]


STATEFUL=set('E01 E02 E03 E08 E09 E10 E11 E12 E13 E16 E23 E50 E51 E52 E57 E58 E59 E63 E64 E67 E68 E76 E77 E78 E79 E80 E85 E86 E87 E114 S01 S02 S03 S04 S08 S09 S10 S11 S12 S13 P08 P09 P10 P11 P30'.split())


def coverage(e):
    if e['id'] in STATEFUL: return 'stateful'
    fields=bc.parse_fields(e['result'])[1]
    if e['method']=='POST' and any(t[0] in {'Job','Session'} and not t[1] for t in fields.values()): return 'lifecycle_only'
    return 'shape_only'


class FixtureStore:
    def __init__(self, seed=True):
        self.serial=0;self.records={};self.replays={};self.effects={};self.receipts={};self.snapshots={}
        if seed:
            # Seed only explicit synthetic resources; no lazy creation on GET.
            self.put('alice','job','fixture-job',sample('Job')|{'owner':'alice','checkpoint':ref('fixture-checkpoint','checkpoint'),'state':'running','checkpointable':True,'attempt_history':[],'spec':job_spec()})
            self.put('alice','session','fixture-session',sample('Session')|{'owner':'alice','tick':0,'value':0,'viewport':[640,480],'url':'fixture:blank','authenticated':False})
            self.put('alice','schedule','fixture-schedule',sample('Schedule'))
            self.put('alice','project','fixture-project',{'project':ref('fixture-project','project'),'document':ref('fixture-document','document'),'name':'Fixture project','version':1,'entries':[]})
            self.put('alice','upload','fixture-upload',{'size':3,'sha256':ABC_HASH,'media_type':'application/octet-stream','bytes':ABC})
            self.put('alice','object','fixture-object',{'ref':ref('fixture-object','artifact')|{'sha256':ABC_HASH,'size':3},'bytes':ABC,'media_type':'application/octet-stream'})

    def id(self,kind):
        self.serial+=1
        return f'mock-{kind}-{self.serial}'

    def put(self,p,kind,id,value):
        check(len(self.records)<MAX_OBJECTS or (p,kind,id) in self.records,429,'RESOURCE_LIMIT')
        self.records[p,kind,id]=deepcopy(value)
        return self.records[p,kind,id]

    def get(self,p,kind,id):
        key=p,kind,id
        check(key in self.records,404,'NOT_FOUND')
        return self.records[key]

    def list(self,p,kind): return [v for (owner,k,_),v in self.records.items() if owner==p and k==kind]

    def receipt(self,p,intention=None):
        r=sample('Receipt')|{'receipt_id':self.id('receipt'),'intention_id':intention or self.id('intention'),'effect_key':self.id('effect')}
        self.receipts[p,r['receipt_id']]=deepcopy(r);return r

    def new_job(self,p,spec=None):
        id=self.id('job'); j=sample('Job')|{'job_id':id,'intention_id':self.id('intention'),'attempt_id':self.id('attempt'),'owner':p,'spec':deepcopy(spec or job_spec()),'checkpointable':True,'attempt_history':[]}
        return self.put(p,'job',id,j)

    def new_session(self,p,kind):
        id=self.id('session');s=sample('Session')|{'session_id':id,'owner':p,'kind':kind,'tick':0,'value':0,'viewport':[640,480],'url':'fixture:blank','authenticated':False}
        return self.put(p,'session',id,s)

    def advance_job(self,p,id,finish=True):
        # Explicit test clock/worker step, never invoked by HTTP or real executor.
        j=self.get(p,'job',id)
        check(j.get('spec',{}).get('kind')=='fixture.increment',501,'CAPABILITY_NOT_IMPLEMENTED')
        if j['state'] not in {'queued','running'}: return
        j['state']='running';j['version']+=1
        key=p,j['intention_id']
        if key not in self.effects:
            self.effects[key]=1;j['receipt']=self.receipt(p,j['intention_id'])
        if finish: j['state']='succeeded';j['progress']=100
        else: j['progress']=50
        j['version']+=1

    def observation(self):
        # Snapshot independent of returned HTTP envelope. Hash bytes, never raw data.
        def clean(v):
            if isinstance(v,bytes): return {'sha256':hashlib.sha256(v).hexdigest(),'size':len(v)}
            if isinstance(v,dict): return {k:clean(x) for k,x in v.items()}
            if isinstance(v,list): return [clean(x) for x in v]
            return v
        return {'records':{':'.join(k):clean(v) for k,v in self.records.items()},'effects':{':'.join(k):v for k,v in self.effects.items()},'receipts':{':'.join(k):v for k,v in self.receipts.items()},'replay_count':len(self.replays),'serial':self.serial,'snapshots':{':'.join(k):v for k,v in self.snapshots.items()}}


def version(obj,d,field='expected_version',actual='version'):
    if field in d and d[field] is not None: check(d[field]==obj[actual],409,'STALE_VERSION')


def render_mock(store,e,p,params,d,raw):
    eid=e['id'];s=store
    if eid=='E01': return {'job':s.new_job(p,d['spec'])}
    if eid in {'E02','E03'}:
        id=s.id('schedule');v=sample('Schedule')|{'schedule_id':id,'spec':d['spec'],'next_due':d.get('due_at',STAMP),'recurrence':d.get('recurrence')}
        return {'schedule':s.put(p,'schedule',id,v)}
    if eid in {'S01','S02'}:
        key,kind=('jobs','job') if eid=='S01' else ('schedules','schedule')
        rows=s.list(p,kind)
        if d.get('state'): rows=[v for v in rows if v.get('state')==d['state']]
        offset=int(d.get('cursor') or '0') if str(d.get('cursor') or '0').isdigit() else -1
        check(offset>=0);limit=d['limit'];return {key:rows[offset:offset+limit],'cursor':str(offset+limit) if offset+limit<len(rows) else None}
    if eid in {'S03','S04'}:
        id=params['schedule_id'];v=s.get(p,'schedule',id);version(v,d)
        if eid=='S04': del s.records[p,'schedule',id];return {'receipt':s.receipt(p)}
        v.update({k:x for k,x in d.items() if k!='expected_version'});v['version']+=1;return {'schedule':v}
    if eid in {'E08','E09','E10','E11','E12','E13','E16','E51','E52'}:
        j=s.get(p,'job',params['job_id']);version(j,d)
        if eid=='E13': return {'job':j}
        if eid=='E52': return {'job':j,'checkpoint':j.get('checkpoint')}
        if eid=='E16': check(j.get('receipt') is not None,409,'INVALID_TRANSITION');return {'receipt':j['receipt']}
        action={'E08':'suspend','E09':'resume','E10':'cancel','E11':'retry','E12':'recover'}.get(eid,d.get('action'))
        transitions={'suspend':({'running','queued'},'suspended'),'resume':({'suspended'},'queued'),'cancel':({'running','queued','suspended'},'canceled'),'retry':({'failed'},'queued'),'recover':({'reconciling'},'queued')}
        check(action in transitions);allowed,target=transitions[action];check(j['state'] in allowed,409,'INVALID_TRANSITION')
        if action=='suspend': check(j.get('checkpointable'),409,'INVALID_TRANSITION');j['checkpoint']=ref(s.id('checkpoint'),'checkpoint')
        if action=='resume': check(d.get('checkpoint')==j.get('checkpoint'),409,'CONFLICT')
        if action=='retry': j['attempt_history'].append({'attempt_id':j['attempt_id'],'state':j['state']});j['attempt_id']=s.id('attempt')
        j['state']=target;j['version']+=1;return {'job':j}
    if eid=='E50': return {'job':s.new_job(p,job_spec()|{'kind':'fixture.agent','parameters':{'goal':d['goal']}})}
    if eid in {'E23','E57','E76'}: return {'session':s.new_session(p,{'E23':'computation','E57':'browser','E76':'simulation'}[eid])}
    if eid in {'E58','E59','E63','E64','E67','E68','E77','E78','E79','E80','S11','S12','S13'}:
        id=params['session_id'];v=s.get(p,'session',id);version(v,d);version(v,d,'expected_tick','tick')
        if eid=='S11': return {'session':v}
        if eid=='E68': del s.records[p,'session',id];return {'receipt':s.receipt(p)}
        if eid=='E58':
            check(d.get('url','fixture:blank').startswith('fixture:'),403,'FORBIDDEN');v['url']=d.get('url',v['url'])
        elif eid=='E59':
            check(d['selector'] in {'fixture','#value'})
            if d['action']=='query': return {'result':v['value'],'session':v}
            v['value']=d.get('value');v['version']+=1;return {'result':v['value'],'session':v}
        elif eid=='E63': v['attachment_count']=0 if d['action']=='detach' else 1
        elif eid=='E64': v['authenticated']=d['action']!='clear'
        elif eid=='E67': v['input_count']=v.get('input_count',0)+1
        elif eid=='S12': v['viewport']=[d['width'],d['height']]
        elif eid=='S13': v['simulation_control']=d['action']
        elif eid=='E77': v['tick']+=d['count'];v['value']+=d['count'];v['version']+=1;return {'snapshot':ref(f'{id}-tick-{v["tick"]}','snapshot',str(v['tick'])),'tick':v['tick']}
        elif eid=='E78': v['input_count']=v.get('input_count',0)+1;v['version']+=1;return {'receipt':s.receipt(p),'tick':v['tick']}
        elif eid=='E79': return {'snapshot':ref(f'{id}-tick-{v["tick"]}','snapshot',str(v['tick'])),'tick':v['tick'],'session':v}
        elif eid=='E80':
            if d['action']=='save': snap=ref(s.id('snapshot'),'snapshot',str(v['tick']));s.snapshots[p,snap['id']]=deepcopy(v)
            else:
                snap=d.get('snapshot') or {};key=p,snap.get('id');check(key in s.snapshots,404,'NOT_FOUND');old=s.snapshots[key];check(old['kind']==v['kind'],409,'CONFLICT');v.update({k:old[k] for k in ('tick','value')})
            v['version']+=1;return {'snapshot':snap,'session':v}
        v['version']+=1;return {'session':v,**({'attachment':ref(id+'-attachment','attachment')} if eid=='E63' and v['attachment_count'] else {}),**({'state':ref(id+'-auth','auth-state')} if eid=='E64' and v['authenticated'] else {})}
    if eid=='P30':
        if d['action']=='open': return {'session':s.new_session(p,'browser')}
        v=s.get(p,'session',d.get('session_id'));v['version']+=1
        if d['action']=='release': v['attachment_count']=0;v['state']='closed'
        else: check(v['state']=='ready',409,'INVALID_TRANSITION')
        return {'session':v}
    if eid=='S08':
        id=s.id('upload');s.put(p,'upload',id,d|{'bytes':None});return {'upload':ref(id,'upload')}
    if eid=='S09':
        id=params['upload_id'];u=s.get(p,'upload',id);check(len(raw)==u['size'] and hashlib.sha256(raw).hexdigest()==u['sha256'],422,'INVALID_SCHEMA');check(sum(len(v.get('bytes') or b'') for (_,k,_),v in s.records.items() if k in {'object','upload'})+len(raw)<=MAX_FIXTURE_BYTES,429,'RESOURCE_LIMIT');u['bytes']=raw;return {'upload':ref(id,'upload')}
    if eid=='E86':
        u=s.get(p,'upload',d['upload']['id']);check(isinstance(u['bytes'],bytes) and (u['size'],u['sha256'])==(d['size'],d['sha256']),422,'INVALID_SCHEMA')
        check(sum(len(v.get('bytes') or b'') for (_,k,_),v in s.records.items() if k in {'object','upload'})+len(u['bytes'])<=MAX_FIXTURE_BYTES,429,'RESOURCE_LIMIT')
        id=s.id('object');r=ref(id,'artifact')|{'sha256':u['sha256'],'size':u['size'],'media_type':d['media_type']};s.put(p,'object',id,{'ref':r,'bytes':u['bytes'],'media_type':d['media_type']});return {'artifact':r,'receipt':s.receipt(p)}
    if eid in {'E87','S10'}:
        v=s.get(p,'object',params['object_id']);check(d['version']==v['ref']['version'],404,'NOT_FOUND')
        return {'object':v['ref']} if eid=='E87' else v['bytes']
    if eid=='E85':
        id=d['collection']['id'];key=p,'record',id;old=s.records.get(key)
        if old: check(d.get('expected_version')==old['version'],409,'STALE_VERSION')
        else: check(d.get('expected_version') in {None,0},409,'STALE_VERSION')
        ver=(old['version'] if old else 0)+1;r=ref(id,'record',f'v{ver}');s.put(p,'record',id,{'record':d['record'],'version':ver,'ref':r});return {'record':r,'receipt':s.receipt(p)}
    if eid=='P08': return {'projects':[x['project'] for x in s.list(p,'project')][:d['limit']],'cursor':None}
    if eid=='P09':
        id=s.id('project');v={'project':ref(id,'project'),'document':ref(id+'-document','document'),'name':d['name'],'version':1,'entries':[]};s.put(p,'project',id,v);return {'project':v['project'],'receipt':s.receipt(p)}
    if eid in {'P10','P11'}:
        v=s.get(p,'project',params['project_id']);version(v,d)
        if eid=='P10': return {k:v[k] for k in ('project','document')}
        v['version']+=1
        for k in ('project','document'): v[k]['version']=f'v{v["version"]}'
        v['changes']=d['changes'];return {'project':v['project'],'receipt':s.receipt(p)}
    if eid=='E114': return {'capabilities':[{'operation_id':x['id'],'contract_version':'1','binding_status':'STUBBED','admission_status':'NOT_ADMITTED','owner':x['owner'],'reason':'No incumbent binding in BC02B'} for x in Registry().endpoints.values()]}
    # Explicit shape-only examples: no engine invocation or effect/receipt ledger mutation.
    # Never counted as full mock scenario acceptance.
    for k,v in params.items():
        kind=k.removesuffix('_id')
        if kind in {'job','session','project','object','upload','schedule'}: s.get(p,kind,v)
        else: check(p in {'alice','internal'} and v=='fixture-'+kind,404,'NOT_FOUND')
    data=fixture_fields(e['result'])
    if coverage(e)=='lifecycle_only':
        for name,(typ,array,optional) in bc.parse_fields(e['result'])[1].items():
            if array: continue
            if typ=='Job':
                j=s.new_job(p,job_spec()|{'kind':'fixture.unimplemented:'+eid,'parameters':{}});j['checkpointable']=False
                data[name]=j
            elif typ=='Session': data[name]=s.new_session(p,'fixture.unimplemented:'+eid)
    return data


class ContractSurface:
    def __init__(self, mode, registry=None, *, incumbent=None):
        if mode not in {'mock','stub','incumbent'} or ((mode=='incumbent') != (incumbent is not None)):
            raise ValueError('Incumbent mode requires an explicit isolated authority binding')
        self.incumbent=incumbent
        self.mode=mode;self.registry=registry or Registry();self.store=FixtureStore(seed=mode=='mock');self.lock=RLock();self.fixture_id=uuid.uuid4().hex
        self.tokens={secrets.token_urlsafe(32):p for p in ('alice','bob','internal','denied')}

    def token(self,p): return next(k for k,v in self.tokens.items() if v==p)

    def principal(self,auth):
        check(isinstance(auth,str) and auth.startswith('Bearer ') and auth[7:] in self.tokens,401,'AUTHENTICATION_REQUIRED')
        return self.tokens[auth[7:]]

    def call(self,method,target,headers,raw):
        e=None;rid=uuid.uuid4().hex
        try:
            url=urlsplit(target);check(not url.scheme and not url.netloc and not url.fragment,400,'INVALID_REQUEST')
            e,params=self.registry.resolve(method,url.path)
            p=self.principal(headers.get('Authorization'))
            check(p!='denied' and (not e['internal'] or p=='internal'),403,'FORBIDDEN')
            check(not headers.get('Origin'),403,'FORBIDDEN')
            check(len(raw)<=MAX_BODY,413,'PAYLOAD_TOO_LARGE')
            kind,fields=bc.parse_fields(e['request'])
            if kind=='binary':
                check(not url.query and headers.get('Content-Type')=='application/octet-stream');d={'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()};check(headers.get('X-Content-SHA256')==d['sha256'])
            elif kind=='query':
                check(not raw);q=parse_qs(url.query,keep_blank_values=True,max_num_fields=128);d={}
                for k,values in q.items():
                    check(k in fields);typ,array,_=fields[k];check(array or len(values)==1)
                    def convert(x):
                        if typ=='Int': return int(x)
                        if typ=='Bool': check(x in ('true','false'));return x=='true'
                        return x
                    d[k]=[convert(x) for x in values] if array else convert(values[0])
            elif kind=='none': check(not raw and not url.query);d={}
            else:
                check(not url.query and headers.get('Content-Type')=='application/json');d=json.loads(raw.decode('utf-8'),object_pairs_hook=unique_json)
            validate_request(e,d)
            if method!='GET':
                key=headers.get('Idempotency-Key');check(isinstance(key,str) and OPAQUE.fullmatch(key),400,'INVALID_REQUEST')
            with self.lock:
                if self.mode=='stub': raise Problem(501,'CAPABILITY_NOT_IMPLEMENTED')
                if self.mode=='incumbent':
                    data=self.incumbent.invoke(e,p,params,d,raw,headers.get('Idempotency-Key'))
                    if isinstance(data,bytes):
                        bc.validate_fields(e['result'],{'size':len(data),'sha256':hashlib.sha256(data).hexdigest()})
                        return 200,data,{'Content-Type':'application/octet-stream','X-Content-SHA256':hashlib.sha256(data).hexdigest(),'X-Request-ID':rid,'X-Operation-ID':e['id'],'X-API-Version':'1','X-Mode':'live'}
                    bc.validate_fields(e['result'],data)
                    return 200,{'request_id':rid,'operation_id':e['id'],'api_version':'1','mode':'live','data':data},{}
                replay_key=(p,e['id'],key) if method!='GET' else None
                signature=digest({'path':url.path,'request':d})
                if replay_key and replay_key in self.store.replays:
                    prior,body=self.store.replays[replay_key];check(prior==signature,409,'IDEMPOTENCY_CONFLICT');data=deepcopy(body)
                else:
                    # Bound memory and rollback rejected fixture mutations atomically.
                    check(len(self.store.replays)<MAX_OBJECTS or not replay_key,429,'RESOURCE_LIMIT')
                    before=deepcopy(self.store) if method!='GET' else None
                    try:
                        data=deepcopy(render_mock(self.store,e,p,params,d,raw))
                        if isinstance(data,bytes): bc.validate_fields(e['result'],{'size':len(data),'sha256':hashlib.sha256(data).hexdigest()})
                        else: bc.validate_fields(e['result'],data)
                        if replay_key: self.store.replays[replay_key]=(signature,deepcopy(data))
                    except Exception:
                        if before is not None: self.store=before
                        raise
            envelope={'request_id':rid,'operation_id':e['id'],'api_version':'1','mode':'mock','fixture_id':self.fixture_id,'mock_coverage':coverage(e),'data':data}
            if isinstance(data,bytes):
                return 200,data,{'Content-Type':'application/octet-stream','X-Content-SHA256':hashlib.sha256(data).hexdigest(),'X-Request-ID':rid,'X-Operation-ID':e['id'],'X-API-Version':'1','X-Mode':'mock','X-Fixture-ID':self.fixture_id,'X-Mock-Coverage':coverage(e)}
            return (202 if isinstance(data.get('job'),dict) and data['job'].get('state') in {'queued','running'} and method!='GET' else 200),envelope,{}
        except Problem as exc: status,code=exc.status,exc.code
        except (ValueError,TypeError,UnicodeError,bc.ContractError,RecursionError): status,code=422,'INVALID_SCHEMA'
        return status,{'code':code,'message':code.replace('_',' ').lower(),'request_id':rid,'operation_id':e['id'] if e else 'unresolved','retryable':False},{}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def handle_api(self):
        self.connection.settimeout(5)
        try:
            check(len(self.headers.get_all('Host',[]))==1 and re.fullmatch(r'(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?',self.headers.get('Host','')),403,'FORBIDDEN')
            check(len(self.headers.get_all('Authorization',[]))<=1 and len(self.headers.get_all('Content-Length',[]))<=1,400,'INVALID_REQUEST')
            length=int(self.headers.get('Content-Length','0'));check(0<=length<=MAX_BODY,413,'PAYLOAD_TOO_LARGE');check(not self.headers.get('Transfer-Encoding'),400,'INVALID_REQUEST')
            raw=self.rfile.read(length);check(len(raw)==length,400,'INVALID_REQUEST')
            status,data,headers=self.server.surface.call(self.command,self.path,self.headers,raw)
        except (Problem,ValueError,TimeoutError) as exc:
            status=exc.status if isinstance(exc,Problem) else 400;code=exc.code if isinstance(exc,Problem) else 'INVALID_REQUEST'
            data={'code':code,'message':'invalid transport','request_id':uuid.uuid4().hex,'operation_id':'unresolved','retryable':False};headers={}
        body=data if isinstance(data,bytes) else json.dumps(data,allow_nan=False).encode()
        self.send_response(status);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
        if 'Content-Type' not in headers: self.send_header('Content-Type','application/json')
        for k,v in headers.items(): self.send_header(k,v)
        # A disconnected caller does not cancel the authoritative operation.
        # The request thread still completes, then the server can drain it.
        try:
            self.end_headers();self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError,TimeoutError):
            pass
    do_GET=do_POST=do_PUT=do_PATCH=do_DELETE=handle_api


@contextmanager
def isolated_server(mode,registry=None,port=0,*,incumbent=None,drain_requests=False):
    surface=ContractSurface(mode,registry,incumbent=incumbent)
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler);server.surface=surface
    # Opt-in for disposable authorities holding external resources/transactions.
    # server_close joins non-daemon request threads after shutdown stops accepts.
    server.daemon_threads=not drain_requests;server.block_on_close=True
    thread=Thread(target=server.serve_forever,kwargs={'poll_interval':0.01},daemon=True);thread.start()
    try: yield surface,f'http://127.0.0.1:{server.server_port}'
    finally: server.shutdown();server.server_close();thread.join(timeout=5)


class Client:
    def __init__(self,surface,url,p='alice',*,timeout=10): self.surface=surface;self.url=url;self.p=p;self.timeout=timeout
    def invoke(self,eid,d=None,path=None,key=None,malformed=False,principal=None,binary=None):
        e=self.surface.registry.endpoints[eid];d=request_fixture(e) if d is None else d;path=path or path_fixture(e)
        kind,_=bc.parse_fields(e['request']);target=path;raw=None;headers={}
        p=self.p if principal is None else principal
        if p!='anonymous': headers['Authorization']='Bearer '+self.surface.token(p)
        if e['method']!='GET': headers['Idempotency-Key']=key or uuid.uuid4().hex
        if kind=='query': target+='?'+urlencode(d,doseq=True)
        elif kind=='binary':
            raw=ABC if binary is None else binary;headers.update({'Content-Type':'application/octet-stream','X-Content-SHA256':hashlib.sha256(raw).hexdigest()});d={'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
        elif kind=='json': raw=json.dumps(d).encode();headers['Content-Type']='application/json'
        if malformed:
            if kind=='binary': headers['X-Content-SHA256']='bad'
            elif kind=='json': raw=b'{'
            else: target+=('&' if '?' in target else '?')+'unexpected=1'
        try: response=LOCAL_OPENER.open(Request(self.url+target,data=raw,headers=headers,method=e['method']),timeout=self.timeout)
        except HTTPError as exc: response=exc
        with response:
            status=response.status;body=response.read();h=response.headers
        exchange={'endpoint_id':eid,'method':e['method'],'actual_path':path,'request':deepcopy(d),'status':status}
        if status>=400: exchange['problem']=json.loads(body)
        elif h.get('Content-Type')=='application/octet-stream':
            check(h['X-Content-SHA256']==hashlib.sha256(body).hexdigest(),422,'INVALID_SCHEMA')
            exchange['response']={'request_id':h['X-Request-ID'],'operation_id':h['X-Operation-ID'],'api_version':h['X-API-Version'],'mode':h['X-Mode'],'fixture_id':h.get('X-Fixture-ID'),'mock_coverage':h.get('X-Mock-Coverage'),'data':{'size':len(body),'sha256':hashlib.sha256(body).hexdigest()}}
            exchange['binary']=body
        else: exchange['response']=json.loads(body)
        return exchange


def prepare(surface,eid):
    """Fixture setup for isolated protocol probes, not simulated completion evidence."""
    if surface.mode!='mock': return
    s=surface.store
    if eid in {'E09','E11','E12','E16'}:
        j=s.get('alice','job','fixture-job')
        if eid=='E16': s.advance_job('alice','fixture-job')
        else: j['state']={'E09':'suspended','E11':'failed','E12':'reconciling'}[eid]


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['catalog','serve']);parser.add_argument('--mode',choices=['mock','stub'],default='mock');parser.add_argument('--port',type=int,default=0);parser.add_argument('--admit-disposable',action='store_true');args=parser.parse_args(argv)
    registry=Registry()
    if args.command=='catalog':
        rows=registry.inventory();report={'schema':'mc.backend-completeness.bc02b.registry.v1','endpoints':rows,'summary':{'contracts':len(rows),'stateful_mock':sum(x['mock_status']=='stateful' for x in rows),'lifecycle_only_mock':sum(x['mock_status']=='lifecycle_only' for x in rows),'shape_only_mock':sum(x['mock_status']=='shape_only' for x in rows),'live_bound':0},'production_admission_authorized':False}
        out=ROOT/'runtime/reports/backend-discovery/BC02B'/uuid.uuid4().hex/'catalog.json';out.parent.mkdir(parents=True);out.write_text(json.dumps(report,indent=2),encoding='utf-8');print('BC02B CATALOG',out);print(json.dumps(report['summary'],indent=2));return 0
    if not args.admit_disposable: parser.error('serve requires --admit-disposable')
    with isolated_server(args.mode,registry,args.port) as (surface,url):
        print('BC02B ISOLATED',args.mode,url,flush=True)
        print('Synthetic development bearer token (expires with this process):',surface.token('alice'),flush=True)
        try:
            from threading import Event
            Event().wait()
        except KeyboardInterrupt: pass
    return 0


if __name__=='__main__': raise SystemExit(main())
