"""Independent disposable HTTP acceptance for BC02D6."""
from copy import deepcopy
import hashlib,json,tempfile,uuid
from pathlib import Path
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d6 as d, backend_completeness_bc02d5_driver as prior
from tools.backend_completeness_bc02d3_driver import artifact,change,data,inventory,path,query,read,verify_job
ROOT=b.ROOT
need=prior.need

def art(c,x):return artifact(c,json.dumps(x,sort_keys=True,allow_nan=False).encode())
def sha(raw):return hashlib.sha256(raw).hexdigest()
def provision_app(a,c):
    spec=art(c,d.package_spec());workspace=a.provision('alice','compile-workspace',{'app_id':d.APP,'spec_sha256':spec['sha256']});req={'spec':spec,'workspace':workspace}
    return c.invoke('E98',req,key='author'),req

def compile_req(a,app,variant='valid'):
    return {'application':app,'configuration':a.provision('alice','compiler-config',{'variant':variant})}
def inspect_record(c,ref,db):
    r=data(c.invoke('E87',{'version':ref['version']},path(c,'E87',object_id=ref['id'])))['object'];rows=query(db,'SELECT content,sha256 FROM objects WHERE id=? AND version=?',(ref['id'],int(ref['version'][1:])))
    need(r==ref and len(rows)==1 and sha(rows[0][0])==rows[0][1]==ref['sha256'] and json.loads(rows[0][0])==ref['record'],'RECORD_WITNESS_MISMATCH');return json.loads(rows[0][0])
def record_out(c,x,db):
    verify_job(c,x);return inspect_record(c,data(x)['job']['outputs'][0],db)
def compiled_bytes(c,x,db):
    rr=record_out(c,x,db);need(rr['accepted'] is True,'COMPILER_REJECTED_VALID_FIXTURE');r=rr['artifact'];raw=read(c,r)['binary'];need(sha(raw)==r['sha256'] and r==data(x)['job']['outputs'][1],'COMPILED_ARTIFACT_PIN_MISMATCH');return rr,raw

def scenario(eid,a,s,url):
    c=b.Client(s,url,timeout=120);fresh=b.Client(s,url,timeout=120);bob=b.Client(s,url,'bob',timeout=120);db=a.stores['alice'].db
    if eid in {'E98','E99','E100'}:
        authored,req=provision_app(a,c)
        if authored['status']==503:return None,'NATIVE_PACKAGE_DEPENDENCY_UNAVAILABLE'
        application=data(authored)['application'];rec=inspect_record(fresh,application,db);need(bob.invoke('E87',{'version':application['version']},path(bob,'E87',object_id=application['id']))['status']==404,'CROSS_PRINCIPAL_PACKAGE')
        if eid=='E98':
            again=c.invoke(eid,req,key='author');need(data(again)==data(authored),'AUTHOR_REPLAY_MISMATCH');duplicate=c.invoke(eid,req,key='another');need(duplicate['status']==409,'DUPLICATE_APPLICATION_ACCEPTED');spec_bytes=read(c,rec['spec'])['binary'];spec=json.loads(spec_bytes)
            from main_computer.mcel_application_packages import build_application_package_catalog
            with tempfile.TemporaryDirectory(prefix='bc02d6-witness-') as witness:
                dest=Path(witness)/'mcel_apps'/d.APP
                for name,info in spec['files'].items():
                    raw=(ROOT/'mcel_apps'/d.APP/name).read_bytes();need(sha(raw)==info['sha256'] and len(raw)==info['size'],'SOURCE_WITNESS_MISMATCH');f=dest/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(raw)
                cat=build_application_package_catalog(Path(witness));need(cat.ok and cat.valid_count==1 and cat.packages[0].fingerprint==rec['package_fingerprint'],'NATIVE_REGISTRY_MISMATCH');count=cat.package_count;alternate=sum(r.app_id!=d.APP for r in cat.packages)
            return authored,{'application_count':count,'spec_digest_matches':sha(spec_bytes)==req['spec']['sha256']==rec['spec']['sha256'],'alternate_authorities':alternate},{'package_fingerprint':rec['package_fingerprint'],'duplicate_status':duplicate['status']}
        req=compile_req(a,application);first=c.invoke('E99',req,key='compile-first')
        if first['status']==503:return None,'NATIVE_COMPILER_DEPENDENCY_UNAVAILABLE'
        rr,raw=compiled_bytes(fresh,first,db);ir=json.loads(raw);need(ir['application']['appId']==d.APP,'WRONG_COMPILED_APPLICATION')
        if eid=='E99':
            second=fresh.invoke(eid,req,key='compile-second');rr2,raw2=compiled_bytes(c,second,db);bad=c.invoke(eid,compile_req(a,application,'invalid-syntax'),key='compile-invalid');failure=record_out(c,bad,db);need(len(data(bad)['job']['outputs'])==1 and failure['artifact'] is None and len(failure['diagnostics'])>0,'INVALID_BUILD_ARTIFACT_EMITTED');replay=c.invoke(eid,req,key='compile-first');need(data(replay)==data(first),'COMPILE_REPLAY_MISMATCH');return first,{'valid_compilations':sum(r['accepted'] for r in [rr,rr2]),'artifact_digest_equal':sha(raw)==sha(raw2) and raw==raw2,'invalid_compilation_accepted':failure['accepted']},{'compiled_sha256':sha(raw),'invalid_diagnostics':failure['diagnostics']}
        schema=a.provision('alice','validation-schema',{'kind':'native-mcel-ir'});x=c.invoke(eid,{'spec':rr['artifact'],'schema':schema});good=record_out(c,x,db);missing=deepcopy(ir);intent=next(z for z in missing['intents'] if z.get('effectRefs') and z.get('operationKind')=='capability');refs=[q['ref'] for q in intent['effectRefs']];intent['effectRefs']=[];forbidden=deepcopy(ir);effect=next(z for z in forbidden['effects'] if z.get('id') in refs);effect['risk']='forbidden';m=record_out(c,c.invoke(eid,{'spec':art(c,missing),'schema':schema}),db);f=record_out(c,c.invoke(eid,{'spec':art(c,forbidden),'schema':schema}),db);need(m['diagnostics'] and f['diagnostics'],'NATIVE_DIAGNOSTICS_MISSING');return x,{'valid_accepted':good['accepted'],'missing_binding_accepted':m['accepted'],'forbidden_effect_accepted':f['accepted']},{'missing_binding_diagnostics':m['diagnostics'],'forbidden_effect_diagnostics':f['diagnostics']}
    if eid in {'E104','E108'}:
        target=art(c,{'value':42});suite=a.provision('alice','verification-suite',{'kind':'fixed-three-tests'});x=c.invoke(eid,{'target':target,'suite':suite,'limits':d.compiler_limits()});r=record_out(fresh,x,db);runs=r['runs'];changed=runs['changed'];need(changed['return_code']==1 and changed['target_sha256']==sha(b'{"value":42}') and 'test_secondary' in changed['stdout'],'NATIVE_TEST_FAILURE_NOT_OBSERVED');counts=changed['counts']
        if eid=='E104':values={'passed':counts.get('passed',0),'failed':counts.get('failed',0),'skipped':counts.get('skipped',0),'suite_accepted':r['suite_accepted']}
        else:
            baseline=runs['baseline'];need(baseline['return_code']==0 and baseline['counts'].get('passed')==2 and baseline['counts'].get('skipped')==1,'BASELINE_WITNESS_MISMATCH');values={'baseline_executed':baseline['return_code']==0 and baseline['counts'].get('passed')==2,'changed_executed':changed['return_code']==1 and counts.get('failed')==1,'skip_reported':counts.get('skipped')==1,'failure_reported':counts.get('failed')==1};need(not r['suite_accepted'],'SKIPS_SUPPRESSED')
        return x,values,runs
    if eid=='E109':
        target=art(c,{'value':42});obs=artifact(c,b'actual observation bytes');v2=data(change(c,target,b'{"value":43}'))['version'];x=c.invoke(eid,{'target':target,'observations':[obs],'scope':'isolated_disposable'});ref=data(x)['evidence'];r=inspect_record(fresh,ref,db);before=read(fresh,target)['binary'];after=read(fresh,v2)['binary'];witness=read(fresh,obs)['binary'];need(before!=after and r['target']['id']==target['id'] and r['target']['sha256']==sha(before) and r['observations'][0]['id']==obs['id'],'EVIDENCE_TARGET_MISMATCH');return x,{'target_version_matches':r['target']['version']==target['version']!=v2['version'],'artifact_digest_matches':r['observations'][0]['sha256']==sha(witness)==obs['sha256'],'scope_recorded':r['scope']=='isolated_disposable'},r
    expected=art(c,42);good=art(c,42);bad=art(c,43);oracle=a.provision('alice','comparison-oracle',{'kind':'exact-integer'});x=c.invoke(eid,{'expected':expected,'observed':good,'oracle':oracle});yes=record_out(fresh,x,db);no=record_out(c,c.invoke(eid,{'expected':expected,'observed':bad,'oracle':oracle}),db);need(yes['expected_sha256']==sha(read(c,expected)['binary']) and no['observed_sha256']==sha(read(c,bad)['binary']),'ORACLE_INPUT_WITNESS_MISMATCH');return x,{'matching_accepted':yes['accepted'],'violation_accepted':no['accepted'],'specific_difference_recorded':no['differences']==[{'path':'$','expected':42,'observed':43}]},{'matching':yes,'mismatch':no}

class Driver:
    def __init__(self):self.registry=b.Registry();self.prior=prior.Driver();self.supported=set(d.NEW)|self.prior.supported;self.run_id=uuid.uuid4().hex
    def run_case(self,e,case,mode):
        eid=e['id']
        if eid not in d.NEW:return self.prior.run_case(e,case,mode)
        if mode!='live':return {'driver_status':'BLOCKED','reason':'LIVE_ONLY'}
        with tempfile.TemporaryDirectory(prefix='bc02d6-') as td:
            root=Path(td).resolve()
            with d.surface(root,self.registry) as (a,s,url):
                result=scenario(eid,a,s,url)
                if result[0] is None:return {'driver_status':'BLOCKED','reason':result[1]}
                x,values,detail=result;c=b.Client(s,url,timeout=120);bc.validate_success(e,x,'live');before=inventory(root);negatives={k:c.invoke(eid,x['request'],x['actual_path'],**kw) for k,kw in [('malformed',{'malformed':True}),('unauthenticated',{'principal':'anonymous'}),('forbidden',{'principal':'denied'})]};after=inventory(root);need(before==after,'DENIAL_MUTATED_STATE');values['negative_request_effect_count']=int(before!=after);protocol={'valid':x,**negatives}
            evidence={'scope':'isolated_disposable','endpoint_id':eid,'protocol':protocol,'observations':values,'native_observation':detail}
        need(not root.exists(),'DISPOSABLE_CLEANUP_FAILED');out=ROOT/'runtime/reports/backend-discovery/BC02D6'/self.run_id/(eid+'.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2),encoding='utf-8');return {'endpoint_id':eid,'mode':'live','scope':'isolated_disposable','production_changes':False,'cleanup_verified':True,'protocol':protocol,'observations':{k:{'value':v,'source':'artifact_reader','evidence':out.relative_to(ROOT).as_posix()} for k,v in values.items()}}

def create_driver():return Driver()
