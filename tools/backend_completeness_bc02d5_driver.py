"""BC02D5 independent disposable HTTP scenario driver."""
from pathlib import Path
import io,json,tempfile,uuid,zipfile
from copy import deepcopy
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d5 as d, backend_completeness_bc02d4_driver as prior
from tools.backend_completeness_bc02d3_driver import artifact,data,inventory,path,query,read,verify_job
ROOT=b.ROOT
need=prior.need

def cube():
    return {'units':'m','vertices':[[0,0,0],[1,0,0],[1,1,0],[0,1,0],[0,0,1],[1,0,1],[1,1,1],[0,1,1]],'triangles':[[0,2,1],[0,3,2],[4,5,6],[4,6,7],[0,1,5],[0,5,4],[1,2,6],[1,6,5],[2,3,7],[2,7,6],[3,0,4],[3,4,7]]}
def art(c,obj):return artifact(c,json.dumps(obj,allow_nan=False).encode())
def create(c,n='BC02D5 fixture',key='create'):return c.invoke('P09',{'name':n},key=key)
def edit(c,r,n='Updated fixture',key='edit',version=1):return c.invoke('P11',{'changes':art(c,{'name':n}),'expected_version':version},path(c,'P11',project_id=r['id']),key=key)
def project_file(a,r):return a.scope('alice')/'game_projects'/r['id']/'project.json'
def project_count(a):return len(list((a.scope('alice')/'game_projects').glob('*/project.json')))
def export(c,r,version='v1'):return c.invoke('P14',{'version':version},path(c,'P14',project_id=r['id']))
def read_export(c,x):
    job=data(x)['job'];verify_job(c,x);r=job['outputs'][0];raw=read(c,r)['binary'];return r,raw

def inspect_bundle(raw):
    # Independent reader; deliberately does not use implementation parser.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist();m=json.loads(z.read('manifest.json'));doc=z.read('project.json')
    return m,doc,names

class Driver:
    def __init__(self):self.registry=b.Registry();self.prior=prior.Driver();self.supported=set(d.NEW)|self.prior.supported;self.run_id=uuid.uuid4().hex
    def run_case(self,e,case,mode):
        eid=e['id']
        if eid not in d.NEW:return self.prior.run_case(e,case,mode)
        if mode!='live':return {'driver_status':'BLOCKED','reason':'LIVE_ONLY'}
        with tempfile.TemporaryDirectory(prefix='bc02d5-') as td:
            root=Path(td).resolve();detail={}
            with d.surface(root,self.registry) as (a,s,url):
                c=b.Client(s,url);bob=b.Client(s,url,'bob');db=a.stores['alice'].db
                if eid=='E84':
                    good=cube();bad=deepcopy(good);bad['vertices'][6]=[1,1,2];inv=art(c,{'kind':'closed-unit-cube'});req={'object':art(c,good),'invariants':inv,'tolerance':{'absolute':1e-8}};x=c.invoke(eid,req,key='verify-good');bad_result=c.invoke(eid,req|{'object':art(c,bad)},key='verify-bad');verify_job(c,x);verify_job(c,bad_result)
                    def result(ex):
                        ref=data(ex)['job']['outputs'][0];r=data(c.invoke('E87',{'version':ref['version']},path(c,'E87',object_id=ref['id'])))['object']['record'];return r
                    yes,no=result(x),result(bad_result);need(yes['object_sha256']==req['object']['sha256'] and yes['object_sha256']!=no['object_sha256'],'PINNED_MESH_MISMATCH');values={'valid_accepted':yes['accepted'],'invalid_accepted':no['accepted']};detail={'valid':yes,'invalid':no}
                else:
                    created=create(c)
                    if created['status']==503:return {'driver_status':'BLOCKED','reason':'NATIVE_GAME_EDITOR_IMPORT_UNAVAILABLE'}
                    first=data(created);r=first['project'];f=project_file(a,r);original=f.read_bytes();doc=json.loads(original);need(doc['id']==r['id'] and d.p.sha(original)==r['sha256'],'PROJECT_PIN_MISMATCH');fresh=b.Client(s,url);getpath=path(c,'P10',project_id=r['id']);view=data(fresh.invoke('P10',{},getpath));need(view['project']==r and bob.invoke('P10',{},getpath)['status']==404,'PROJECT_SCOPE_FAILURE');dr=view['document'];need(read(fresh,dr)['binary']==original and data(fresh.invoke('E87',{'version':dr['version']},path(c,'E87',object_id=dr['id'])))['object']==dr and read(bob,dr)['status']==404,'PINNED_DOCUMENT_RETRIEVAL_FAILURE')
                    if eid=='P09':
                        x=created;again=data(create(fresh));native=a.native_game('alice')._game_starter_project(r['id'],r['name']);values={'project_count':project_count(a),'default_schema_valid':doc==native and doc['activeSceneId'] in [v['id'] for v in doc['scenes']] and all(isinstance(v['objects'],list) for v in doc['scenes']),'receipt_identity_stable':again['receipt']==first['receipt']};need(again==first and query(db,'SELECT count(*) FROM game_versions')==[(1,)],'CREATE_DUPLICATED')
                    elif eid=='P11':
                        x=edit(c,r);changed=data(x)['project'];stale=edit(fresh,r,'Stale name',key='stale');now=json.loads(f.read_bytes());versions=query(db,'SELECT version FROM game_versions WHERE id=? ORDER BY version',(r['id'],));values={'revision_increment':int(changed['version'][1:])-int(r['version'][1:]),'stale_status':stale['status'],'edit_count':len(versions)-1};need(now==doc|{'name':'Updated fixture'} and data(fresh.invoke('P10',{},getpath))['project']==changed,'NATIVE_EDIT_MISMATCH')
                    elif eid=='P12':
                        changed=data(edit(c,r))['project'];before=f.read_bytes();x=c.invoke(eid,{'name':'Pinned copy','version':'v1'},path(c,eid,project_id=r['id']));copy=data(x)['project'];copy_doc=json.loads(project_file(a,copy).read_bytes());values={'source_version':r['version'],'copy_content_matches':copy_doc==doc|{'id':copy['id'],'name':'Pinned copy'},'source_mutations':int(f.read_bytes()!=before)};need(changed['sha256']==d.p.sha(before) and copy['id']!=r['id'],'DUPLICATE_IDENTITY_MISMATCH')
                    elif eid=='P14':
                        changed=data(edit(c,r))['project'];x=export(c,r);ar,raw=read_export(c,x);m,content,names=inspect_bundle(raw);values={'manifest_valid':set(names)=={'manifest.json','project.json'} and m['schema']==d.SCHEMA and m['files']=={'project.json':{'sha256':d.p.sha(content),'size':len(content)}},'digest_matches':d.p.sha(raw)==ar['sha256'],'project_version_matches':m['project_version']==r['version'] and content==original and d.p.sha(f.read_bytes())==changed['sha256']};detail={'archive_sha256':ar['sha256'],'manifest':m}
                    else:
                        ar,raw=read_export(c,export(c,r));x=c.invoke(eid,{'artifact':ar,'name':'Imported fixture'},key='import');verify_job(c,x);imported=data(x)['job']['outputs'][0];need(json.loads(project_file(a,imported).read_bytes())==doc|{'id':imported['id'],'name':'Imported fixture'},'IMPORT_CONTENT_MISMATCH');buf=io.BytesIO()
                        with zipfile.ZipFile(io.BytesIO(raw)) as source,zipfile.ZipFile(buf,'w') as dest:
                            for n in source.namelist():dest.writestr(n,source.read(n))
                            dest.writestr('../outside-canary.txt',b'forbidden')
                        evil=artifact(c,buf.getvalue());before=inventory(root);n=project_count(a);den=c.invoke(eid,{'artifact':evil,'name':'Invalid import'},key='traversal');after=inventory(root);values={'valid_imports':n-1,'traversal_imports':project_count(a)-n,'outside_writes':sum(k not in before for k in after)};need(den['status']==422 and before==after,'TRAVERSAL_NOT_REFUSED')
                    detail.update(project_id=r['id'],original_sha256=d.p.sha(original),scope='canonical document only; no game runtime execution')
                bc.validate_success(e,x,'live');before=inventory(root)
                negatives={k:c.invoke(eid,x['request'],x['actual_path'],**kw) for k,kw in [('malformed',{'malformed':True}),('unauthenticated',{'principal':'anonymous'}),('forbidden',{'principal':'denied'})]}
                after=inventory(root);need(before==after,'DENIAL_MUTATED_STATE');values['negative_request_effect_count']=int(before!=after);protocol={'valid':x,**negatives}
            evidence={'scope':'isolated_disposable','endpoint_id':eid,'protocol':protocol,'observations':values,'native_observation':detail}
        need(not root.exists(),'DISPOSABLE_CLEANUP_FAILED');out=ROOT/'runtime/reports/backend-discovery/BC02D5'/self.run_id/(eid+'.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        return {'endpoint_id':eid,'mode':'live','scope':'isolated_disposable','production_changes':False,'cleanup_verified':True,'protocol':protocol,'observations':{k:{'value':v,'source':'artifact_reader' if eid in d.GAME else 'ledger_reader','evidence':out.relative_to(ROOT).as_posix()} for k,v in values.items()}}
def create_driver():return Driver()
