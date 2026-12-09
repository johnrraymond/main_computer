"""BC02D4 disposable knowledge, native inference transport and browser bindings.
No production mounting, remote credentials, unrestricted network, or model fallback.
"""
from __future__ import annotations
import argparse, base64, json, re, sqlite3, tempfile, time, uuid
from contextlib import closing, contextmanager
from pathlib import Path
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d3 as p, backend_completeness_bc02d2 as e2

ROOT=b.ROOT
NEW={
 'E31':('main_computer/ai/rag/artifacts.py','extract_json_object','Strict JSON extraction from pinned fixture artifact; bounded schema dialect.'),
 'E32':('main_computer/rag_retriever.py','DeterministicRagRetriever','Versioned corpus membership in disposable persistence; lexical materialization only.'),
 'E33':('main_computer/rag_retriever.py','DeterministicRagRetriever.retrieve','Native lexical retrieval over pinned, principal-owned corpus.'),
 'E39':('main_computer/ai/context.py','pack_evidence','Extraction/context provenance with pinned source and actual receipt.'),
 'E49':('main_computer/ai/context.py','pack_evidence','Native evidence budget, redaction and authority labels.'),
 'E43':('main_computer/providers/ollama.py','OllamaProvider.chat','Native streaming transport against operator-provisioned local deterministic protocol fixture; no model-weight claim.'),
 'E57':('main_computer/mcel_backend_browser.py','BackendBrowser.call','Native isolated blank-page Chromium context; no external navigation.'),
 'E61':('main_computer/mcel_backend_browser.py','BackendBrowser._snapshot','Native JPEG captured and retained as pinned artifact.'),
 'E68':('main_computer/mcel_backend_browser.py','BackendBrowser.call','Native context close and stale-handle refusal.'),
 'S11':('main_computer/mcel_backend_browser.py','BackendBrowser.call','Read same retained native browser session.'),
 'S12':('main_computer/mcel_backend_browser.py','BackendBrowser.call','Native viewport resize with stale version refusal.'),
}
BROWSER={'E57','E61','E68','S11','S12'}
# Native BackendBrowser.call waits up to 35s. The HTTP caller must not
# abandon the request first. Native close joins for only 8s.
BROWSER_HTTP_TIMEOUT=60
BROWSER_CLOSE_GRACE=60

def worker_stack(browser):
    import sys, traceback
    worker=browser._thread
    frame=sys._current_frames().get(worker.ident) if worker is not None else None
    return [{'file':Path(x.filename).name,'line':x.lineno,'function':x.name} for x in traceback.extract_stack(frame)[-16:]] if frame is not None else []

def close_browser(browser,grace=BROWSER_CLOSE_GRACE,diagnostics=None):
    start=time.monotonic()
    browser.close()
    worker=browser._thread
    if worker is not None and worker.is_alive():
        if diagnostics is not None:
            diagnostics.append({'action':'shutdown_wait','seconds':round(time.monotonic()-start,3),'status':'WAIT','worker_stack':worker_stack(browser)})
        worker.join(timeout=max(0,grace-(time.monotonic()-start)))
    if worker is not None and worker.is_alive():
        raise RuntimeError('BC02D4 native browser worker did not stop within shutdown grace; cleanup not verified')
    return round(time.monotonic()-start,3)

def client(surface,url,principal='alice'):
    return b.Client(surface,url,principal,timeout=BROWSER_HTTP_TIMEOUT)
INDEX_ID='fixture-index'
SCHEMA={'name':'Text','count':'Int'}
def policy():return b.ref('blank-only','browser-policy','1')|{'authority':'bc02d4-disposable'}
def index_ref(v,principal='alice'):return b.ref(INDEX_ID,'lexical-index',str(v))|{'authority':'bc02d4-disposable:'+principal}
def identity(r):return {k:v for k,v in r.items() if k in {'id','kind','authority','version','sha256','size','media_type'}}
def checked_text(raw):
    try:return raw.decode('utf-8',errors='strict')
    except UnicodeError:raise b.Problem(422,'INVALID_SCHEMA')
def parse_json(raw):
    try:return json.loads(checked_text(raw),object_pairs_hook=b.unique_json,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError,UnicodeError):raise b.Problem(422,'INVALID_SCHEMA')
def equal(a,c):b.check(a==c,409,'CONFLICT')

class Intelligence(p.PersistenceIncumbents):
    def __init__(self,root,registry,*,clock=None,fixture_url=None,model_pin=None):
        super().__init__(root,registry,clock=clock);self.fixture_url=fixture_url;self.model_pin=model_pin;self.browser=None;self.sessions={};self.browser_diagnostics=[];b.check(not (fixture_url and model_pin),403,'FORBIDDEN')
        # Fixture endpoint is supplied by the trusted harness, never by HTTP.
        if fixture_url is not None:b.check(re.fullmatch(r'http://127\.0\.0\.1:[1-9][0-9]{0,4}',fixture_url),403,'FORBIDDEN')
        for st in self.stores.values():
            with closing(st.connect()) as c:c.executescript('CREATE TABLE IF NOT EXISTS knowledge_index(id TEXT PRIMARY KEY,body TEXT NOT NULL); INSERT OR IGNORE INTO knowledge_index VALUES(\'fixture-index\',\'{"version":0,"members":{}}\');')
    def provision(self,principal,kind,body):
        # Trusted owner issues non-forgeable, immutable handles. No endpoint
        # accepts caller-selected file paths, models, URLs or schemas.
        st=self.stores[principal];b.bounded(body)
        # Reuse persistence handle kinds supported by its bounded ID parser.
        with st.transaction() as c:return st.add_handle(c,'changes',{'kind':kind,'body':body})
    def admitted(self,st,c,r,kind):
        x=st.get_handle(c,r,'changes');b.check(x['kind']==kind,403,'FORBIDDEN');return x['body']
    def source(self,st,c,r):
        b.check(isinstance(r,dict) and isinstance(r.get('id'),str) and r['id'].startswith(('artifact-','record-')))
        row=st.object(c,r['id'],r.get('version'));equal(r,st.object_ref(row));return row['content']
    def provenance(self,st,c,sources,receipt=None):
        return st.add_handle(c,'changes',{'kind':'provenance','body':{'sources':sources,'receipt':receipt}})
    def get_index(self,c):return json.loads(c.execute('SELECT body FROM knowledge_index WHERE id=?',(INDEX_ID,)).fetchone()[0])
    def doc(self,st,c,r):
        raw=self.source(st,c,r);v=parse_json(raw)
        b.check(isinstance(v,dict) and set(v)=={'id','document_id','text'} and re.fullmatch(r'[a-z][a-z0-9_-]{0,31}',v.get('document_id','')) is not None and isinstance(v['text'],str) and 0<len(v['text'])<=4096)
        return v['document_id'],v['text']
    def knowledge(self,e,principal,params,req,key):
        eid=e['id'];st=self.stores[principal]
        if eid=='E39':
            with closing(st.connect()) as c:
                raw=st.handle(c,params['evidence_id'],'changes');b.check(raw.get('kind')=='provenance',404,'NOT_FOUND');body=raw['body']
                for r in body['sources']:self.source(st,c,r)
                if body['receipt']:
                    row=c.execute('SELECT body FROM receipts WHERE id=?',(body['receipt']['receipt_id'],)).fetchone();b.check(row is not None,409,'RECONCILIATION_REQUIRED');equal(json.loads(row[0]),body['receipt'])
                return {'provenance':st.handle_ref(params['evidence_id'],'changes',raw)|{'sources':[identity(r) for r in body['sources']]},'chain':[identity(r) for r in body['sources']]+([p.ref(body['receipt']['receipt_id'],'receipt',b.digest(body['receipt']))] if body['receipt'] else [])}
        if eid=='E33':
            from main_computer.rag_retriever import DeterministicRagRetriever,RagRetrieverConfig
            with closing(st.connect()) as c:
                # Explicit read transaction gives a consistent corpus cut.
                c.execute('BEGIN');idx=self.get_index(c);equal(req['index'],index_ref(idx['version'],principal));b.check(idx['version']>0 and 0<len(req['query'])<=128 and req['limit']<=32)
                docs={id:(self.doc(st,c,r)[1],r) for id,r in idx['members'].items()}
            with tempfile.TemporaryDirectory(prefix='bc02d4-lexical-') as td:
                corpus=Path(td)
                for id,(text,r) in docs.items():(corpus/(id+'.txt')).write_text(text,encoding='utf-8')
                result=DeterministicRagRetriever(RagRetrieverConfig(corpus,max_context_chars=131072,max_candidates=32,max_chunks=32,priority_filenames=set())).retrieve([req['query']])
                hits=[]
                for item in result.candidates:
                    id=Path(item.path).stem;text,r=docs[id]
                    # Native ranker also scores filenames and tokens. Exact
                    # query semantics here are case-insensitive literal text.
                    if req['query'].casefold() in text.casefold():hits.append({'id':id,'source':r,'score':item.score,'version':r['version']})
                return {'hits':hits[:req['limit']]}
        sig=b.digest({'params':params,'request':req})
        with st.transaction() as c:
            old=c.execute('SELECT fingerprint,result FROM replay WHERE endpoint=? AND intention=?',(eid,key)).fetchone()
            if old:
                b.check(old[0]==sig,409,'IDEMPOTENCY_CONFLICT');return json.loads(old[1])
            b.check(c.execute('SELECT count(*) FROM replay').fetchone()[0]<256,429,'RESOURCE_LIMIT')
            if eid=='E32':
                equal(params['index_id'],INDEX_ID);idx=self.get_index(c);b.check(req['expected_version']==idx['version'],409,'STALE_VERSION');members=idx['members']
                b.check(len(req['sources'])+len(req['deletions'])<=32)
                touched=set()
                for r in req['deletions']:
                    id,_=self.doc(st,c,r);b.check(id in members and id not in touched,409,'CONFLICT');equal(members[id],r);touched.add(id);del members[id]
                for r in req['sources']:
                    id,_=self.doc(st,c,r);b.check(id not in touched,409,'CONFLICT');touched.add(id)
                    # No stale document may be indexed even if immutable bytes exist.
                    b.check(r['version']=='v'+str(st.head(c,r['id'])),409,'STALE_VERSION')
                    if id in members:b.check(members[id]['id']==r['id'] and int(r['version'][1:])>int(members[id]['version'][1:]),409,'STALE_VERSION')
                    members[id]=r
                b.check(len(members)<=32,429,'RESOURCE_LIMIT');idx['version']+=1;c.execute('UPDATE knowledge_index SET body=? WHERE id=?',(p.canonical(idx),INDEX_ID));out=st.job(c,key,eid,[index_ref(idx['version'],principal)])
            elif eid=='E31':
                from main_computer.ai.rag.artifacts import extract_json_object
                schema=self.admitted(st,c,req['schema'],'schema');equal(schema,SCHEMA);raw=self.source(st,c,req['source']);strict=parse_json(raw)
                b.check(isinstance(strict,dict) and set(strict)==set(schema) and isinstance(strict['name'],str) and type(strict['count']) is int)
                equal(extract_json_object(checked_text(raw)),strict)
                obj=st.put(c,p.uid('record'),0,'record','application/json',p.canonical(strict).encode());out=st.job(c,key,eid,[obj]);receipt=json.loads(c.execute('SELECT body FROM receipts WHERE id=(SELECT receipt_id FROM jobs WHERE id=?)',(out['job']['job_id'],)).fetchone()[0]);prov=self.provenance(st,c,[req['source']],receipt);out['job']['provenance']=prov;c.execute('UPDATE jobs SET body=? WHERE id=?',(p.canonical(out['job']),out['job']['job_id']))
            elif eid=='E49':
                from main_computer.ai.context import pack_evidence
                b.check(len(req['sources'])<=32 and 0<len(req['query'])<=512 and req['budget']<=4096)
                records=[];seen=set()
                for r in req['sources']:
                    try:raw=self.source(st,c,r)
                    except b.Problem as ex:
                        if ex.status==404:continue
                        raise
                    if r['id'] in seen:continue
                    seen.add(r['id']);records.append({'path':r['id'],'source':identity(r),'content':checked_text(raw)})
                records.sort(key=lambda row: req['query'].casefold() not in row['content'].casefold())
                packed=pack_evidence(records,max_total_chars=req['budget']);sources=[next(r for r in req['sources'] if identity(r)==x['source']) for x in packed];prov=self.provenance(st,c,sources);out={'context':st.add_handle(c,'changes',{'kind':'context','body':{'evidence':packed,'provenance':prov}})|{'evidence':packed},'provenance':prov}
            elif eid=='E43':out=self.infer(st,c,req,key)
            else:raise b.Problem(501,'CAPABILITY_NOT_IMPLEMENTED')
            c.execute('INSERT INTO replay VALUES(?,?,?,?)',(eid,key,sig,p.canonical(out)));return out
    def infer(self,st,c,req,key):
        from main_computer.providers.ollama import OllamaProvider
        from main_computer.models import ChatMessage
        b.check(self.fixture_url is not None or self.model_pin is not None,503,'DEPENDENCY_UNAVAILABLE');e2.valid_limits(req['limits'])
        model=self.admitted(st,c,req['model'],'model');equal(model,self.model_pin or {'name':'bc02d4-fixture','transport':'deterministic-loopback'})
        if self.model_pin is not None:equal(local_model_pin(model['name']),model)
        equal(self.admitted(st,c,req['profile'],'profile'),{'think':False});text=checked_text(self.source(st,c,req['input']));b.check(0<len(text)<=1024)
        deltas=[]
        def capture(ev):
            if ev.get('type')=='content_delta':deltas.append(ev['delta'])
        provider=OllamaProvider(model=model['name'],base_url=self.fixture_url or LOCAL_OLLAMA,timeout_s=5 if self.fixture_url else 120,options={'num_predict':32},think=False,stream_callback=capture,stream_heartbeat_interval_s=0)
        try:
            response=provider.chat([ChatMessage(role='user',content=text)])
            if self.model_pin is not None:equal(local_model_pin(model['name']),model)
            b.check(response.model==model['name'] and response.content and ''.join(deltas)==response.content and len(response.content)<=4096,502,'UPSTREAM_FAILURE')
        except Exception:
            now=e2.stamp();jid=p.uid('persistjob');rid=p.uid('receipt');receipt={'receipt_id':rid,'intention_id':key,'effect_key':'E43','authority':p.AUTH,'state':'failed','outputs':[],'error':'UPSTREAM_FAILURE','admissible':False,'mode':'live'}
            j={'job_id':jid,'intention_id':key,'state':'failed','version':1,'created_at':now,'updated_at':now,'progress':0,'outputs':[],'receipt':p.ref(rid,'receipt',b.digest(receipt)),'checkpoint':None,'error':'UPSTREAM_FAILURE','attempt_count':1}
            c.execute('INSERT INTO receipts VALUES(?,?)',(rid,p.canonical(receipt)));c.execute('INSERT INTO jobs VALUES(?,?,?)',(jid,p.canonical(j),rid));return {'job':j}
        body={'model':model,'content':response.content,'stream':deltas,'provider':response.provider,'fixture_transport':self.fixture_url is not None};obj=st.put(c,p.uid('record'),0,'record','application/json',p.canonical(body).encode());return st.job(c,key,'E43',[obj])
    def browser_call(self,action,**kw):
        from main_computer.mcel_backend_browser import BackendBrowser
        if self.browser is None:self.browser=BackendBrowser()
        started=time.monotonic()
        try:
            result=self.browser.call(action,**kw)
        except Exception as exc:
            self.browser_diagnostics.append({'action':action,'seconds':round(time.monotonic()-started,3),'status':'FAIL','error':type(exc).__name__+': '+str(exc)[:360],'worker_stack':worker_stack(self.browser)})
            raise b.Problem(503,'DEPENDENCY_UNAVAILABLE') from exc
        self.browser_diagnostics.append({'action':action,'seconds':round(time.monotonic()-started,3),'status':'PASS'})
        return result
    def snapshot(self,st,c,s,native):
        b.check(native['url']=='about:blank' and native['ok'] and not native.get('navigation_error'),409,'RECONCILIATION_REQUIRED');raw=base64.b64decode(native['image'],validate=True);b.check(raw[:2]==b'\xff\xd8' and len(raw)<=b.MAX_BODY)
        s.update(width=native['width'],height=native['height'],url=native['url'],frame_version=s['version']);s['artifact']=st.put(c,p.uid('artifact'),0,'artifact','image/jpeg',raw)|{'session_id':s['session_id'],'frame_version':s['frame_version']}
    def public_session(self,s):return {k:v for k,v in s.items() if k not in {'native','artifact'}}
    def browser_invoke(self,e,principal,params,req,key):
        eid=e['id'];st=self.stores[principal];sid=params.get('session_id');s=self.sessions.get(sid)
        if eid in {'S11','E61'}:
            b.check(s is not None and s['principal']==principal,404,'NOT_FOUND')
            # Native frame action confirms context still exists; no new handle.
            live=self.browser_call('frame',session=s['native']);b.check((live['url'],live['width'],live['height'])==(s['url'],s['width'],s['height']),409,'RECONCILIATION_REQUIRED')
            return {'session':self.public_session(s)} if eid=='S11' else {'artifact':s['artifact'],'frame_version':s['frame_version']}
        sig=b.digest({'params':params,'request':req})
        with st.transaction() as c:
            old=c.execute('SELECT fingerprint,result FROM replay WHERE endpoint=? AND intention=?',(eid,key)).fetchone()
            if old:
                b.check(old[0]==sig,409,'IDEMPOTENCY_CONFLICT');out=json.loads(old[1])
                if eid!='E68':
                    active=self.sessions.get(out['session']['session_id']);b.check(active is not None and active['principal']==principal,409,'RECONCILIATION_REQUIRED')
                return out
            b.check(c.execute('SELECT count(*) FROM replay').fetchone()[0]<256,429,'RESOURCE_LIMIT')
            if eid=='E57':
                equal(req['policy'],policy());e2.valid_limits(req['limits']);b.check(len(self.sessions)<4,429,'RESOURCE_LIMIT');native=self.browser_call('start',url='about:blank',width=640,height=480);s={'session_id':p.uid('session'),'principal':principal,'native':native['session'],'state':'ready','version':1}
                try:self.snapshot(st,c,s,native)
                except BaseException:self.browser_call('close',session=s['native']);raise
                self.sessions[s['session_id']]=s;out={'session':self.public_session(s)}
            else:
                b.check(s is not None and s['principal']==principal,404,'NOT_FOUND')
                if eid=='S12':
                    b.check(req['expected_version']==s['version'],409,'STALE_VERSION');b.check(320<=req['width']<=1280 and 240<=req['height']<=720)
                    native=self.browser_call('resize',session=s['native'],width=req['width'],height=req['height']);s['version']+=1;self.snapshot(st,c,s,native);out={'session':self.public_session(s)}
                else:
                    closed=self.browser_call('close',session=s['native']);b.check(closed.get('closed') is True,409,'RECONCILIATION_REQUIRED');del self.sessions[sid];out={'receipt':st.receipt(c,key,eid,[p.ref(sid,'closed-browser-session',str(s['version']))])}
            c.execute('INSERT INTO replay VALUES(?,?,?,?)',(eid,key,sig,p.canonical(out)));return out
    def invoke(self,e,principal,params,req,raw,key):
        eid=e['id']
        if eid=='E114':
            self.scope(principal);b.check(req['scope'] in ('backend','all'));return {'capabilities':[{'operation_id':x['endpoint_id'],'contract_version':'1','binding_status':x['status'],'admission_status':'NOT_ADMITTED','owner':x['owner'],'reason':x['next_requirement'],'availability':'unverified' if x['native_binding'] else 'unavailable'} for x in catalog_rows(self.registry)]}
        if eid not in NEW:return super().invoke(e,principal,params,req,raw,key)
        self.scope(principal)
        try:
            if eid in BROWSER:return self.browser_invoke(e,principal,params,req,key)
            return self.knowledge(e,principal,params,req,key)
        except b.Problem:raise
        except (ImportError,ModuleNotFoundError):raise b.Problem(503,'DEPENDENCY_UNAVAILABLE')
        except (OSError,sqlite3.Error,RuntimeError):raise b.Problem(409,'RECONCILIATION_REQUIRED')
        except (TypeError,KeyError,ValueError):raise b.Problem(422,'INVALID_SCHEMA')
    def close(self):
        try:
            if self.browser is not None:
                started=time.monotonic()
                try:
                    elapsed=close_browser(self.browser,diagnostics=self.browser_diagnostics)
                except Exception as exc:
                    self.browser_diagnostics.append({'action':'shutdown','seconds':round(time.monotonic()-started,3),'status':'FAIL','error':str(exc)[:360],'worker_stack':worker_stack(self.browser)})
                    raise
                self.browser_diagnostics.append({'action':'shutdown','seconds':elapsed,'status':'PASS'})
                self.sessions.clear()
        finally:
            super().close()

@contextmanager
def surface(root,registry=None,fixture_url=None,model_pin=None):
    r=registry or b.Registry();a=Intelligence(root,r,fixture_url=fixture_url,model_pin=model_pin)
    failure=None
    try:
        # Stop accepting and drain actual request handlers before closing
        # Chromium or allowing the fixture root to be removed (Windows locks).
        with b.isolated_server('incumbent',r,incumbent=a,drain_requests=True) as (s,url):yield a,s,url
    except BaseException as exc:
        failure=exc
        raise
    finally:
        try:
            a.close()
        except Exception as exc:
            if failure is None:raise
            failure.add_note('BC02D4 teardown also failed: '+str(exc))
        finally:
            if a.browser_diagnostics and (failure is not None or any(x['status']=='FAIL' for x in a.browser_diagnostics)):
                out=ROOT/'runtime/reports/backend-discovery/BC02D4'/uuid.uuid4().hex/'browser-diagnostic.json'
                out.parent.mkdir(parents=True,exist_ok=True)
                out.write_text(json.dumps({'scope':'isolated-disposable','browser_actions':a.browser_diagnostics,'request_failure':type(failure).__name__ if failure else None},indent=2),encoding='utf-8')
                print('BC02D4 BROWSER DIAGNOSTIC',out,flush=True)

def catalog_rows(registry=None):
    rows=p.catalog_rows(registry)
    for row in rows:
        eid=row['endpoint_id']
        if eid in NEW:
            f,s,reason=NEW[eid];row.update(status='BOUND_UNVERIFIED',next_requirement=reason+' Production owner reconciliation outstanding.',native_binding={'file':f,'symbol':s,'source_sha256':p.sha((ROOT/f).read_bytes())})
    return rows

def catalog(qualify=False):
    from tools.backend_completeness_bc02d4_driver import Driver
    rows=catalog_rows();driver=Driver()
    for row in rows:
        eid=row['endpoint_id']
        if qualify and eid in driver.supported:
            try:
                result=driver.run_case(driver.registry.endpoints[eid],driver.registry.cases[eid],'live')
                if result.get('driver_status')=='BLOCKED':row['acceptance_reason']=result.get('reason')
                else:
                    bc.evaluate(driver.registry.endpoints[eid],driver.registry.cases[eid],result,'live');row['evidence_refs']=bc.retained_evidence(result,ROOT);row['status']='BOUND_ACCEPTED_ISOLATED';row['acceptance_status']='LIVE_PASS'
                    if eid=='E43':row['verification_scope']='NATIVE_TRANSPORT_FIXTURE_NOT_MODEL_WEIGHTS'
            except Exception as exc:row['acceptance_status']='FAIL';row['acceptance_reason']=type(exc).__name__+':'+str(exc)[:240]
            print('BC02D4',eid,row['acceptance_status'],row.get('acceptance_reason',''),flush=True)
    summary={'endpoints':len(rows),'bindings_defined':sum(bool(x['native_binding']) for x in rows),'production_bound':0,'statuses':{},'acceptance':{}}
    for field,key in [('status','statuses'),('acceptance_status','acceptance')]:summary[key]={v:sum(r[field]==v for r in rows) for v in sorted({r[field] for r in rows})}
    summary['all_mandatory_accepted']=False;summary['isolated_live_accepted']=summary['acceptance'].get('LIVE_PASS',0)
    out=ROOT/'runtime/reports/backend-discovery/BC02D4'/uuid.uuid4().hex/'catalog.json';out.parent.mkdir(parents=True);out.write_text(json.dumps({'schema':'mc.backend-completeness.bc02d4.v1','summary':summary,'endpoints':rows,'production_admission_authorized':False},indent=2),encoding='utf-8');print('BC02D4 CATALOG',out);print(json.dumps(summary,indent=2));return int(summary['acceptance'].get('FAIL',0)>0)

LOCAL_OLLAMA='http://127.0.0.1:11434'
def local_model_pin(name):
    from urllib.request import Request
    b.check(isinstance(name,str) and 0<len(name)<=200 and not any(ch.isspace() for ch in name),422,'INVALID_SCHEMA')
    try:
        with b.LOCAL_OPENER.open(Request(LOCAL_OLLAMA+'/api/tags'),timeout=5) as response:
            b.check(response.geturl()==LOCAL_OLLAMA+'/api/tags',503,'DEPENDENCY_UNAVAILABLE');raw=response.read(2*1024*1024+1)
        b.check(len(raw)<=2*1024*1024,429,'RESOURCE_LIMIT');tags=json.loads(raw)['models']
    except b.Problem:raise
    except Exception as exc:raise b.Problem(503,'DEPENDENCY_UNAVAILABLE') from exc
    match=[x for x in tags if x.get('name')==name or x.get('model')==name]
    b.check(len(match)==1,404,'NOT_FOUND');digest=match[0].get('digest','');b.check(re.fullmatch(r'(?:sha256:)?[0-9a-f]{64}',digest),503,'DEPENDENCY_UNAVAILABLE')
    return {'name':name,'digest':digest.removeprefix('sha256:'),'transport':'installed-local-ollama'}

def probe_model(name):
    # Explicitly selected local installed model only. No pull, fallback, remote
    # endpoint, user files, credentials or production profile changes.
    from tools.backend_completeness_bc02d3_driver import artifact, data
    from urllib.request import Request
    report={'scope':'installed-local-model','model':name,'production_admission_authorized':False,'status':'BLOCKED'}
    try:
        pin=local_model_pin(name);report['model_pin']=pin
        with tempfile.TemporaryDirectory(prefix='bc02d4-model-') as td:
            with surface(Path(td).resolve(),model_pin=pin) as (a,s,url):
                c=b.Client(s,url);model=a.provision('alice','model',pin);profile=a.provision('alice','profile',{'think':False});inp=artifact(c,b'Reply with the number 42.');req={'model':model,'profile':profile,'input':inp,'limits':b.limits()}
                route=s.registry.endpoints['E43']['path'];headers={'Authorization':'Bearer '+s.token('alice'),'Content-Type':'application/json','Idempotency-Key':'installed-model-probe'}
                with b.LOCAL_OPENER.open(Request(url+route,data=json.dumps(req).encode(),headers=headers,method='POST'),timeout=180) as response:job=json.loads(response.read())['data']['job']
                report['job_state']=job['state'];report['job_id']=job['job_id']
                receipt=data(c.invoke('E16',{},s.registry.endpoints['E16']['path'].format(job_id=job['job_id'])))['receipt'];report['receipt_state']=receipt['state']
                if job['state']=='succeeded':
                    obj=job['outputs'][0];got=data(c.invoke('E87',{'version':obj['version']},s.registry.endpoints['E87']['path'].format(object_id=obj['id'])))['object']['record'];report.update(output_chars=len(got['content']),output_sha256=p.sha(got['content'].encode()),stream_matches=''.join(got['stream'])==got['content'],model_identity_matches=got['model']==pin and local_model_pin(name)==pin,answer_matches_42=got['content'].strip()=='42',fixture_transport=got['fixture_transport']);report['status']='MODEL_TRANSPORT_PASS' if report['stream_matches'] and report['model_identity_matches'] and not got['fixture_transport'] and receipt['state']=='committed' else 'FAIL'
                else:report['status']='FAIL';report['reason']='NATIVE_MODEL_JOB_FAILED'
        report['cleanup_verified']=not Path(td).exists()
    except b.Problem as exc:report['reason']=exc.code
    except Exception as exc:report['status']='FAIL';report['reason']=type(exc).__name__
    out=ROOT/'runtime/reports/backend-discovery/BC02D4'/uuid.uuid4().hex/'model-probe.json';out.parent.mkdir(parents=True);out.write_text(json.dumps(report,indent=2),encoding='utf-8');print('BC02D4 MODEL PROBE',out);print(json.dumps(report,indent=2));return int(report['status']!='MODEL_TRANSPORT_PASS')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['catalog','qualify','probe-model']);parser.add_argument('--admit-disposable',action='store_true');parser.add_argument('--model');args=parser.parse_args()
    if args.command in ('qualify','probe-model') and not args.admit_disposable:parser.error('explicit disposable admission required')
    if args.command=='probe-model':
        if not args.model:parser.error('explicit installed model name required')
        raise SystemExit(probe_model(args.model))
    raise SystemExit(catalog(args.command=='qualify'))
