"""Disposable compilation and verification bindings; no promotion/deployment.
Only trusted installed package bytes and fixed test fixtures execute. API inputs
are pinned artifacts or owner-issued grants, never caller-selected code/paths.
"""
from __future__ import annotations
import argparse,json,shutil,sqlite3,tempfile,uuid
from contextlib import contextmanager
from pathlib import Path
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d5 as prior, backend_completeness_bc02d3 as p, backend_completeness_bc02d4 as i
ROOT=b.ROOT
APP='calculator'
FILES=('mcel.app.json','application.js','application.html','requirements.md','tests/test_source_contract.py')
NEW={
'E98':('main_computer/mcel_application_packages.py','build_application_package_catalog','Owner-admitted pinned Calculator package, isolated canonical registry.'),
'E99':('main_computer/mcel_app_compile.py','compile_application','Native paired-source compiler; deterministic IR within pinned workspace, invalid source diagnostic.'),
'E100':('main_computer/mcel_application_ir.py','validate_application_ir','Native IR validation including missing capability binding and forbidden effect.'),
'E104':('main_computer/mcel_acceptance_runner.py','run_pytest_binding','Actual fixed disposable pytest suite, explicit fail/skip accounting.'),
'E108':('main_computer/mcel_acceptance_runner.py','run_pytest_binding','Actual baseline and changed fixture test execution; no skip suppression.'),
'E109':('tools/backend_completeness_bc02d6.py','Verification.perform','Pinned evidence object referencing verified target and observation bytes.'),
'E110':('tools/backend_completeness_bc02d6.py','Verification.perform','Bounded exact scalar oracle, explicit mismatch report.'),
}

def package_spec():
    files={}
    for n in FILES:
        f=ROOT/'mcel_apps'/APP/n
        b.check(f.is_file() and not f.is_symlink(),503,'DEPENDENCY_UNAVAILABLE')
        raw=f.read_bytes();b.check(len(raw)<=b.MAX_BODY,413,'PAYLOAD_TOO_LARGE');files[n]={'sha256':p.sha(raw),'size':len(raw)}
    return {'schema':'mc.bc02d6.package-pin.v1','app_id':APP,'files':files}

def compiler_limits():return b.limits()|{'wall_seconds':45,'memory_bytes':536870912,'disk_bytes':16777216}

@contextmanager
def materialize(root,spec,invalid=False):
    # Stable source location within a disposable authority makes repeat IR
    # bytes comparable. A left-over workspace blocks further execution.
    p.safe_dir(root);b.check(not root.exists(),409,'RECONCILIATION_REQUIRED');b.check(spec==package_spec(),409,'RECONCILIATION_REQUIRED')
    root.mkdir();package=root/'mcel_apps'/APP
    try:
        for n in FILES:
            raw=(ROOT/'mcel_apps'/APP/n).read_bytes();b.check({'sha256':p.sha(raw),'size':len(raw)}==spec['files'][n],409,'RECONCILIATION_REQUIRED')
            dest=package/n;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
        if invalid:(package/'application.js').write_text('module.exports = (',encoding='utf-8')
        yield root
    finally:shutil.rmtree(root)

def native_catalog(root):
    from main_computer.mcel_application_packages import build_application_package_catalog
    return build_application_package_catalog(root)

TEST_SOURCE='''import json\nfrom pathlib import Path\nimport pytest\n\ndef test_value():\n    assert json.loads(Path("target.json").read_text(encoding="utf-8"))["value"] == 42\n\ndef test_secondary():\n    assert json.loads(Path("target.json").read_text(encoding="utf-8"))["value"] == 42 if Path("baseline.marker").exists() else False\n\n@pytest.mark.skip(reason="explicit unexercised fixture capability")\ndef test_not_due():\n    assert False\n'''

def run_suite(root,value,baseline=False):
    from main_computer.mcel_acceptance_runner import Binding,run_pytest_binding
    p.safe_dir(root);b.check(not root.exists(),409,'RECONCILIATION_REQUIRED');root.mkdir()
    try:
        (root/'test_fixture.py').write_text(TEST_SOURCE,encoding='utf-8');(root/'target.json').write_text(p.canonical({'value':value}),encoding='utf-8')
        if baseline:(root/'baseline.marker').write_text('baseline',encoding='ascii')
        binding=Binding('bc02d6-fixture',APP,'bc02d6.fixed-suite','pytest',('test_fixture.py',),'Fixed trusted isolated suite')
        result=run_pytest_binding(binding=binding,repo=root,extra_pytest_args=('--confcutdir='+str(root),'-p','no:cacheprovider'),timeout_seconds=45)
        counts=result['summary'];b.check(result['returnCode'] in (0,1) and result['testCount']==3 and sum(counts.get(k,0) for k in ('passed','failed','skipped'))==3,503,'DEPENDENCY_UNAVAILABLE')
        # Native runner can pass with skips; canonical suite admission cannot.
        return {'counts':counts,'return_code':result['returnCode'],'suite_accepted':counts.get('passed')==3 and result['returnCode']==0,'stdout':result['stdout'],'fixture_sha256':p.sha(TEST_SOURCE.encode()),'target_sha256':p.sha(p.canonical({'value':value}).encode())}
    finally:shutil.rmtree(root)

class Verification(prior.Construction):
    def record_result(self,st,c,body):
        id=p.uid('record');return st.put(c,id,0,'record','application/json',p.canonical({'id':id,**body}).encode())
    def artifact_result(self,st,c,raw):return st.put(c,p.uid('artifact'),0,'artifact','application/json',raw)
    def json_source(self,st,c,r):return i.parse_json(self.source(st,c,r))
    def package(self,st,c,r):
        rec=self.json_source(st,c,r);b.check(rec.get('kind')=='mcel-package' and rec.get('app_id')==APP,422,'INVALID_SCHEMA');spec=self.json_source(st,c,rec['spec']);b.check(spec==package_spec(),409,'RECONCILIATION_REQUIRED');return rec,spec
    def perform(self,eid,principal,req,key,st,c):
        work=self.scope(principal)/'bc02d6-work'
        if eid=='E98':
            spec=self.json_source(st,c,req['spec']);b.check(self.admitted(st,c,req['workspace'],'compile-workspace')=={'app_id':APP,'spec_sha256':req['spec']['sha256']},403,'FORBIDDEN')
            b.check(spec==package_spec(),409,'CONFLICT')
            # One canonical application in each isolated workspace, not another live registry.
            rows=c.execute("SELECT content FROM objects WHERE kind='record'").fetchall();b.check(not any(json.loads(row[0]).get('kind')=='mcel-package' for row in rows),409,'CONFLICT')
            with materialize(work,spec) as root:
                cat=native_catalog(root);b.check(cat.ok and cat.package_count==cat.valid_count==1 and cat.packages[0].app_id==APP,422,'INVALID_SCHEMA');fingerprint=cat.packages[0].fingerprint
            r=self.record_result(st,c,{'kind':'mcel-package','app_id':APP,'spec':req['spec'],'package_fingerprint':fingerprint})
            return {'application':r,'receipt':st.receipt(c,key,eid,[r])}
        if eid=='E99':
            from main_computer.mcel_app_compile import compile_application
            from main_computer.mcel_dsl_compiler import compile_dsl_application
            rec,spec=self.package(st,c,req['application']);cfg=self.admitted(st,c,req['configuration'],'compiler-config');b.check(cfg in ({'variant':'valid'},{'variant':'invalid-syntax'}),403,'FORBIDDEN');invalid=cfg['variant']!='valid'
            from main_computer.mcel_node_runtime import resolve_node_executable
            b.check(resolve_node_executable() is not None,503,'DEPENDENCY_UNAVAILABLE')
            with materialize(work,spec,invalid) as root:
                if invalid:
                    report=compile_dsl_application(root/'mcel_apps'/APP/'application.js',timeout_ms=4000);valid=report.valid;ir=report.normalized_ir;diagnostics=list(report.diagnostics)
                else:
                    cat=native_catalog(root);b.check(cat.ok and cat.package_count==1 and cat.packages[0].fingerprint==rec['package_fingerprint'],409,'RECONCILIATION_REQUIRED')
                    report=compile_application(app_id=APP,repo_root=root,timeout_ms=4000);valid=report.valid;ir=report.report.get('normalizedIr');diagnostics=list(report.diagnostics)
            b.check(not valid or ir is not None,503,'DEPENDENCY_UNAVAILABLE');b.check(valid or diagnostics,503,'DEPENDENCY_UNAVAILABLE')
            outputs=[]
            if valid:outputs.append(self.artifact_result(st,c,p.canonical(ir).encode()))
            rr=self.record_result(st,c,{'kind':'compile-report','accepted':valid,'application':req['application'],'source_pin':rec['spec']['sha256'],'diagnostics':diagnostics,'artifact':outputs[0] if outputs else None})
            return st.job(c,key,eid,[rr,*outputs])
        if eid=='E100':
            from main_computer.mcel_application_ir import validate_application_ir
            b.check(self.admitted(st,c,req['schema'],'validation-schema')=={'kind':'native-mcel-ir'},403,'FORBIDDEN');doc=self.json_source(st,c,req['spec']);r=validate_application_ir(doc);out=self.record_result(st,c,{'kind':'validation-report','accepted':r.valid,'source_sha256':req['spec']['sha256'],'diagnostics':[x.to_dict() for x in r.diagnostics]});return st.job(c,key,eid,[out])
        if eid in {'E104','E108'}:
            b.check(req['limits']==compiler_limits(),422,'INVALID_SCHEMA');b.check(self.admitted(st,c,req['suite'],'verification-suite')=={'kind':'fixed-three-tests'},403,'FORBIDDEN');target=self.json_source(st,c,req['target']);b.check(isinstance(target,dict) and set(target)=={'value'} and type(target['value']) is int and abs(target['value'])<=1000)
            runs={'changed':run_suite(work,target['value'])}
            if eid=='E108':runs={'baseline':run_suite(work,42,True),**runs}
            out=self.record_result(st,c,{'kind':'suite-report','target':req['target'],'runs':runs,'suite_accepted':all(x['suite_accepted'] for x in runs.values())});return st.job(c,key,eid,[out])
        if eid=='E109':
            b.check(req['scope']=='isolated_disposable',403,'FORBIDDEN');b.check(1<=len(req['observations'])<=8);refs=[req['target'],*req['observations']];pins=[]
            for r in refs:
                raw=self.source(st,c,r);pins.append({'id':r['id'],'version':r['version'],'sha256':p.sha(raw),'size':len(raw)})
            out=self.record_result(st,c,{'kind':'verification-evidence','scope':req['scope'],'target':pins[0],'observations':pins[1:]});return {'evidence':out}
        if eid=='E110':
            b.check(self.admitted(st,c,req['oracle'],'comparison-oracle')=={'kind':'exact-integer'},403,'FORBIDDEN');expected=self.json_source(st,c,req['expected']);observed=self.json_source(st,c,req['observed']);b.check(type(expected) is int and type(observed) is int)
            out=self.record_result(st,c,{'kind':'comparison-report','accepted':expected==observed,'expected_sha256':req['expected']['sha256'],'observed_sha256':req['observed']['sha256'],'differences':[] if expected==observed else [{'path':'$','expected':expected,'observed':observed}]});return st.job(c,key,eid,[out])
        raise b.Problem(501,'CAPABILITY_NOT_IMPLEMENTED')
    def invoke(self,e,principal,params,req,raw,key):
        eid=e['id']
        if eid=='E114':
            self.scope(principal);b.check(req['scope'] in ('backend','all'));return {'capabilities':[{'operation_id':x['endpoint_id'],'contract_version':'1','binding_status':x['status'],'admission_status':'NOT_ADMITTED','owner':x['owner'],'reason':x['next_requirement'],'availability':'unverified' if x['native_binding'] else 'unavailable'} for x in catalog_rows(self.registry)]}
        if eid not in NEW:return super().invoke(e,principal,params,req,raw,key)
        self.scope(principal);st=self.stores[principal];sig=b.digest({'params':params,'request':req})
        try:
            with st.transaction() as c:
                old=c.execute('SELECT fingerprint,result FROM replay WHERE endpoint=? AND intention=?',(eid,key)).fetchone()
                if old:b.check(old[0]==sig,409,'IDEMPOTENCY_CONFLICT');return json.loads(old[1])
                b.check(c.execute('SELECT count(*) FROM replay').fetchone()[0]<256,429,'RESOURCE_LIMIT');out=self.perform(eid,principal,req,key,st,c);c.execute('INSERT INTO replay VALUES(?,?,?,?)',(eid,key,sig,p.canonical(out)));return out
        except b.Problem:raise
        except (OSError,sqlite3.Error,RuntimeError):raise b.Problem(503,'DEPENDENCY_UNAVAILABLE')
        except (TypeError,KeyError,ValueError,AttributeError):raise b.Problem(422,'INVALID_SCHEMA')

@contextmanager
def surface(root,registry=None):
    r=registry or b.Registry();a=Verification(root,r)
    try:
        with b.isolated_server('incumbent',r,incumbent=a,drain_requests=True) as (s,url):yield a,s,url
    finally:a.close()

def catalog_rows(registry=None):
    rows=prior.catalog_rows(registry)
    gaps={'E101':'Actual isolated MCEL runtime instantiation and restricted capability grants outstanding.','E102':'Independent runtime execution with actual effect-owner observation outstanding.','E103':'Native runtime semantic observation tied to pinned package outstanding.','E105':'Real chrome apply/unapply and residual state test needed.','E106':'Actual semantic runtime binding and effect observation needed.','E107':'General admitted API verification suite runner needed.','E111':'Native proof and immutable artifact publication authority reconciliation outstanding.','E112':'Target-specific activation, proof and actual health evidence required.','E113':'Verified deployment rollback preserving user state required.','E115':'Explicit disposable Coolify target admission and live provision required.','E116':'Versioned remote config and drift witness required.','E117':'Admitted service lifecycle control and unrelated-service isolation required.','E118':'Actual service health witness required.','E119':'Verified desired-state reconciliation required.','S24':'Actual runtime environment disposal and retained evidence needed.'}
    for row in rows:
        eid=row['endpoint_id']
        if eid in NEW:
            f,s,reason=NEW[eid];row.update(status='BOUND_UNVERIFIED',next_requirement=reason+' Production authority reconciliation outstanding.',native_binding={'file':f,'symbol':s,'source_sha256':p.sha((ROOT/f).read_bytes())})
        elif eid in gaps:row['next_requirement']=gaps[eid]
    return rows

def catalog(qualify=False,only_new=False):
    from tools.backend_completeness_bc02d6_driver import Driver
    rows=catalog_rows();driver=Driver()
    for row in rows:
        eid=row['endpoint_id']
        if qualify and eid in driver.supported and (not only_new or eid in NEW):
            try:
                result=driver.run_case(driver.registry.endpoints[eid],driver.registry.cases[eid],'live')
                if result.get('driver_status')=='BLOCKED':row['acceptance_reason']=result.get('reason')
                else:
                    bc.evaluate(driver.registry.endpoints[eid],driver.registry.cases[eid],result,'live');row['evidence_refs']=bc.retained_evidence(result,ROOT);row['status']='BOUND_ACCEPTED_ISOLATED';row['acceptance_status']='LIVE_PASS'
                    row['verification_scope']=('DISPOSABLE_PINNED_COMPILER_OR_VERIFICATION_FIXTURE' if eid in NEW else 'NATIVE_TRANSPORT_FIXTURE_NOT_MODEL_WEIGHTS' if eid=='E43' else 'DISPOSABLE_CANONICAL_PROJECT_DOCUMENT_ONLY' if eid in prior.GAME else 'DISPOSABLE_UNIT_CUBE_INVARIANT_ONLY' if eid=='E84' else 'ISOLATED_DISPOSABLE')
            except Exception as exc:row['acceptance_status']='FAIL';row['acceptance_reason']=type(exc).__name__+':'+str(exc)[:240]
            print('BC02D6',eid,row['acceptance_status'],row.get('acceptance_reason',''),flush=True)
    summary={'endpoints':len(rows),'bindings_defined':sum(bool(x['native_binding']) for x in rows),'production_bound':0,'statuses':{},'acceptance':{}}
    for field,k in [('status','statuses'),('acceptance_status','acceptance')]:summary[k]={v:sum(r[field]==v for r in rows) for v in sorted({r[field] for r in rows})}
    summary['all_mandatory_accepted']=False;summary['isolated_live_accepted']=summary['acceptance'].get('LIVE_PASS',0)
    out=ROOT/'runtime/reports/backend-discovery/BC02D6'/uuid.uuid4().hex/'catalog.json';out.parent.mkdir(parents=True);out.write_text(json.dumps({'schema':'mc.backend-completeness.bc02d6.v1','summary':summary,'endpoints':rows,'only_new':only_new,'production_admission_authorized':False},indent=2),encoding='utf-8');print('BC02D6 CATALOG',out);print(json.dumps(summary,indent=2));return int(summary['acceptance'].get('FAIL',0)>0 or (qualify and any(r['endpoint_id'] in NEW and r['acceptance_status']!='LIVE_PASS' for r in rows)))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['catalog','qualify']);parser.add_argument('--admit-disposable',action='store_true');parser.add_argument('--only-new',action='store_true');args=parser.parse_args()
    if args.command=='qualify' and not args.admit_disposable:parser.error('explicit disposable admission required')
    raise SystemExit(catalog(args.command=='qualify',args.only_new))
