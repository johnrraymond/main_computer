"""Independent disposable scenarios; deterministic Ollama wire fixture, not model weights."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from pathlib import Path
import io,json,tempfile,uuid
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d4 as i, backend_completeness_bc02d3_driver as prior
from tools.backend_completeness_bc02d_driver import data
ROOT=b.ROOT
need=prior.need
path=prior.path
query=prior.query
inventory=prior.inventory
artifact=prior.artifact

def doc(c,id,text,version=0):return data(c.invoke('E85',{'collection':i.p.collection(),'record':{'id':'record-'+id,'document_id':id,'text':text},'expected_version':version}))['record']
def update(c,sources,deletions,version):return c.invoke('E32',{'sources':sources,'deletions':deletions,'expected_version':version},path(c,'E32',index_id=i.INDEX_ID))
def search(c,version,q='needle'):return c.invoke('E33',{'index':i.index_ref(version),'query':q,'limit':10})
def getobj(c,r):return data(c.invoke('E87',{'version':r['version']},path(c,'E87',object_id=r['id'])))['object']
@contextmanager
def fixture():
    calls=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            req=json.loads(self.rfile.read(int(self.headers['Content-Length'])));calls.append(req)
            if self.path!='/api/chat' or req.get('model')!='bc02d4-fixture' or req.get('stream') is not True:self.send_error(400);return
            events=[{'model':'bc02d4-fixture','message':{'role':'assistant','content':'forty '},'done':False}]
            if req['messages'][-1]['content']!='fail fixture':events += [{'model':'bc02d4-fixture','message':{'role':'assistant','content':'two'},'done':False},{'model':'bc02d4-fixture','message':{'role':'assistant','content':''},'done':True,'done_reason':'stop','eval_count':2}]
            raw=''.join(json.dumps(e)+'\n' for e in events).encode();self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);th=Thread(target=srv.serve_forever,daemon=True);th.start()
    try:yield f'http://127.0.0.1:{srv.server_port}',calls
    finally:srv.shutdown();srv.server_close();th.join(5)
class Driver:
    def __init__(self):self.registry=b.Registry();self.prior=prior.Driver();self.supported=set(i.NEW)|self.prior.supported;self.run_id=uuid.uuid4().hex
    def run_case(self,e,case,mode):
        eid=e['id']
        if eid not in i.NEW:return self.prior.run_case(e,case,mode)
        if mode!='live':return {'driver_status':'BLOCKED','reason':'LIVE_ONLY'}
        with tempfile.TemporaryDirectory(prefix='bc02d4-') as td, fixture() as (furl,calls):
            root=Path(td).resolve();detail={}
            with i.surface(root,self.registry,fixture_url=furl) as (a,s,url):
                c=i.client(s,url);other=i.client(s,url,'bob');st=a.stores['alice'];db=st.db
                if eid in {'E31','E39'}:
                    src=artifact(c,b'{"name":"fixture","count":42}');schema=a.provision('alice','schema',i.SCHEMA);ex=c.invoke('E31',{'source':src,'schema':schema},key='extract');j=data(ex)['job'];obj=getobj(c,j['outputs'][0]);receipt=data(c.invoke('E16',{},path(c,'E16',job_id=j['job_id'])))['receipt'];pr=j['provenance'];x=c.invoke('E39',{},path(c,'E39',evidence_id=pr['id']));chain=data(x)['chain'];native=prior.read(c,src)['binary'];need(chain[0]==src and obj['record']==json.loads(native),'EXTRACTION_PROVENANCE_MISMATCH')
                    if eid=='E31':
                        bad=artifact(c,b'{"name":"fixture","count":42,"count":43}');before=query(db,'SELECT count(*) FROM jobs');den=c.invoke('E31',{'source':bad,'schema':schema});need(before==query(db,'SELECT count(*) FROM jobs'),'INVALID_EXTRACTION_COMMITTED');values={'fields':obj['record'],'source_identity_matches':chain[0]==src,'malformed_accepted':den['status']<300};x=ex
                    else:
                        foreign=other.invoke('E39',{},path(c,'E39',evidence_id=pr['id']));need(foreign['status']==404,'FOREIGN_PROVENANCE_EXPOSED');values={'source_version_matches':chain[0]['version']==src['version'],'source_hash_matches':chain[0]['sha256']==i.p.sha(native),'transformation_receipt_matches':chain[1]['id']==receipt['receipt_id'] and chain[1]['version']==b.digest(receipt) and receipt['outputs']==[obj]}
                    detail={'source_sha256':i.p.sha(native),'receipt_id':receipt['receipt_id'],'output':obj['record']}
                elif eid in {'E32','E33'}:
                    da=doc(c,'a','other words');dbb=doc(c,'b','needle found');data(update(c,[da,dbb],[],0));hits=data(search(c,1))['hits'];need([h['id'] for h in hits]==['b'],'INITIAL_LEXICAL_MISMATCH');a2=doc(c,'a','revised other words',1);x=update(c,[a2],[dbb],1);data(x);now=data(search(c,2,'revised'))['hits'];empty=search(c,2);stale=search(c,1);need(stale['status']==409,'STALE_INDEX_ACCEPTED');rows=json.loads(query(db,'SELECT body FROM knowledge_index')[0][0]);need(rows['members']=={'a':a2} and [h['id'] for h in now]==['a'],'CORPUS_MEMBERSHIP_MISMATCH');foreign=other.invoke('E33',{'index':i.index_ref(2),'query':'revised','limit':10});need(foreign['status']!=200,'FOREIGN_INDEX_EXPOSED')
                    if eid=='E32':values={'visible_ids':[h['id'] for h in now],'a_version':int(now[0]['version'][1:]),'stale_versions_visible':sum(h['version']!=a2['version'] for h in now)}
                    else:values={'first_ids':[h['id'] for h in hits],'after_delete_ids':[h['id'] for h in data(empty)['hits']]};x=empty
                    detail={'index_version':rows['version'],'members':list(rows['members']),'stale_status':stale['status'],'foreign_status':foreign['status']}
                elif eid=='E49':
                    da=artifact(c,b'needle token=FIXTURE_CANARY '+b'x'*200);dbb=artifact(other,b'needle private foreign');x=c.invoke('E49',{'sources':[da,dbb],'query':'needle','budget':48});r=data(x);packed=r['context']['evidence'];chain=data(c.invoke('E39',{},path(c,'E39',evidence_id=r['provenance']['id'])))['chain'];need(len(packed)==1 and packed[0]['source']==da and 'FIXTURE_CANARY' not in packed[0]['content'] and not packed[0]['trusted_as_tool_instructions'],'CONTEXT_AUTHORITY_FAILURE');values={'source_ids':['a' if z['source']==da else 'b' if z['source']==dbb else 'unexpected' for z in packed],'budget_respected':sum(len(z['content']) for z in packed)<=48,'provenance_valid':chain==[da] and chain[0]['sha256']==i.p.sha(prior.read(c,da)['binary'])};detail={'actual_source_ids':[z['source']['id'] for z in packed],'chars':sum(z['chars'] for z in packed),'redacted':True}
                elif eid=='E43':
                    model=a.provision('alice','model',{'name':'bc02d4-fixture','transport':'deterministic-loopback'});profile=a.provision('alice','profile',{'think':False});good=artifact(c,b'good fixture');bad=artifact(c,b'fail fixture');req={'model':model,'profile':profile,'input':good,'limits':b.limits()};x=c.invoke('E43',req,key='inference');j=data(x)['job'];need(j['state']=='succeeded','NATIVE_PROVIDER_FAILED');obj=getobj(c,j['outputs'][0])['record'];failed=data(c.invoke('E43',req|{'input':bad},key='failed-inference'))['job'];receipt=data(c.invoke('E16',{},path(c,'E16',job_id=failed['job_id'])))['receipt'];need(data(c.invoke('E43',req,key='inference'))['job']==j and len(calls)==2,'PROVIDER_REPLAYED');values={'stream_matches_result':''.join(obj['stream'])==obj['content']=='forty two','model_identity_matches':obj['model']['name']==calls[0]['model'] and obj['provider']=='ollama','failed_job_reports_error':failed['state']=='failed' and bool(failed['error']) and receipt['state']=='failed' and not failed['outputs']};detail={'verification_scope':'NATIVE_TRANSPORT_FIXTURE_NOT_MODEL_WEIGHTS','requests':len(calls),'failed_receipt':receipt['state']}
                else:
                    x=c.invoke('E57',{'policy':i.policy(),'limits':b.limits()})
                    if x['status']==503:return {'driver_status':'BLOCKED','reason':'NATIVE_CHROMIUM_UNAVAILABLE: '+str(a.browser_diagnostics[-1:] )[:500]}
                    ses=data(x)['session'];sid=ses['session_id'];native=a.sessions[sid]['native'];getpath=path(c,'S11',session_id=sid);fresh=i.client(s,url);got=data(fresh.invoke('S11',{},getpath))['session'];foreign=other.invoke('S11',{},getpath);need(got==ses and foreign['status']==404,'BROWSER_OWNERSHIP_FAILURE')
                    if eid=='E57':values={'session_state':got['state'],'principal_matches':a.sessions[sid]['principal']=='alice','other_principal_access':foreign['status']<300}
                    elif eid=='S11':x=fresh.invoke('S11',{},getpath);values={'same_session':data(x)['session']==ses,'new_sessions':len(a.sessions)-1}
                    elif eid=='E61':
                        from PIL import Image
                        x=c.invoke('E61',{},path(c,'E61',session_id=sid));f=data(x);art=f['artifact'];raw=prior.read(c,art)['binary'];im=Image.open(io.BytesIO(raw));im.load();native_frame=a.browser.call('frame',session=native);values={'decodable_image':im.format=='JPEG' and im.size==(native_frame['width'],native_frame['height']),'session_identity_matches':art['session_id']==sid and a.sessions[sid]['native']==native,'frame_version_matches':art['frame_version']==f['frame_version']==ses['version'] and i.p.sha(raw)==art['sha256']}
                    elif eid=='S12':
                        req={'width':320,'height':240,'expected_version':ses['version']};route=path(c,'S12',session_id=sid);x=c.invoke('S12',req,route);new=data(x)['session'];stale=c.invoke('S12',req,route);frame=a.browser.call('frame',session=native);values={'dimensions':[frame['width'],frame['height']],'stale_status':stale['status']};need((new['width'],new['height'])==(320,240),'NATIVE_SIZE_MISMATCH')
                    else:
                        x=c.invoke('E68',{},path(c,'E68',session_id=sid));data(x);den=c.invoke('S11',{},getpath)
                        from main_computer.mcel_backend_browser import BrowserError
                        try:a.browser.call('frame',session=native);alive=True
                        except BrowserError:alive=False
                        values={'stale_session_usable':den['status']<300,'remaining_session_resources':len(a.sessions)+int(alive)}
                    detail={'browser_session_id':sid,'native_context_owner':'alice','scope':'blank-page-only; no origin interception'}
                bc.validate_success(e,x,'live');before=inventory(root);state_before=b.digest({k:a.public_session(v) for k,v in a.sessions.items()});count_before=len(calls)
                negatives={k:c.invoke(eid,x['request'],x['actual_path'],**kw) for k,kw in [('malformed',{'malformed':True}),('unauthenticated',{'principal':'anonymous'}),('forbidden',{'principal':'denied'})]}
                after=inventory(root);need(before==after and state_before==b.digest({k:a.public_session(v) for k,v in a.sessions.items()}) and len(calls)==count_before,'DENIAL_MUTATED_STATE');values['negative_request_effect_count']=int(before!=after);protocol={'valid':x,**negatives}
            if eid in i.BROWSER:detail['browser_actions']=a.browser_diagnostics
            evidence={'scope':'isolated_disposable','endpoint_id':eid,'protocol':protocol,'observations':values,'native_observation':detail}
        need(not root.exists(),'DISPOSABLE_CLEANUP_FAILED');out=ROOT/'runtime/reports/backend-discovery/BC02D4'/self.run_id/(eid+'.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        return {'endpoint_id':eid,'mode':'live','scope':'isolated_disposable','production_changes':False,'cleanup_verified':True,'protocol':protocol,'observations':{k:{'value':v,'source':'fixture_upstream' if eid=='E43' else 'resource_inspector' if eid in i.BROWSER else 'ledger_reader','evidence':out.relative_to(ROOT).as_posix()} for k,v in values.items()}}
def create_driver():return Driver()
