from pathlib import Path
import json
import pytest
from tools import rc05a_evidence_audit as A


def put(root, rel, data):
    path=root/rel;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data),encoding='utf-8');return path


def fixture(root):
    setup=root/'release_reports/installer-nsis-experimental-v7/MainComputer-0.1.0-Setup.exe'
    setup.parent.mkdir(parents=True);setup.write_bytes(b'corrected setup')
    h=A.sha_file(setup);a='a'*32;b='b'*32;m='c'*64
    original={'documents':'1'*64,'spreadsheets':'2'*64};latest={'documents':'3'*64,'spreadsheets':'4'*64}
    transitions={'backup':(a,a),'restore':(a,a),'upgrade':(a,b),'revert':(b,a),'reupgrade':(a,b),'install':(b,b)}
    names=list(A.STAGES); rows={n:{'name':n,'status':'PASS','result':{}} for n in names}
    rows['create-fixtures']['result']=original
    rows['modify-and-delete']['result']={'spreadsheet_deleted':True}
    rows['restore']['result']={'restored':original}
    rows['edit-after-upgrade']['result']={'document_sha256':latest['documents'],'spreadsheet_sha256':latest['spreadsheets'],'spreadsheet_deleted':False}
    rows['remove-test-fixtures']['result']={'removed_only_campaign_files':True}
    receipts={}
    for i,(name,(before,after)) in enumerate(transitions.items()):
        run=A.FRESH if name=='install' else f'{i+1:032x}'
        rel=Path('runtime/reports/setup-path-verification')/(run+'.json')
        v={'schema':'mc.setup-path-verification.v1','run_id':run,'mode':'debug','operation':A.PATH_OPS.get(name,'install'),
           'status':'PASS','setup_exit_code':0,'setup_sha256':h,'financial_replay':False,'release_approval':False,
           'setup_receipt':'witness','native_exit_code':0,'native_report':'witness','migration_verified':True,
           'startup_exit_code':0,'manifest_sha256':m,'upgrade_state_verified':True,'upgrade_journal':'witness',
           'recovery_journal':'witness','recovery_reports':['preview','apply'],'before_build':before,'after_build':after}
        receipts[name]=put(root,rel,v)
        if name in rows:rows[name]['path_report']='C:/Users/x/main_computer/'+rel.as_posix()
        if name in ('upgrade','revert','reupgrade'):rows[name]['result']={'before_build':before,'build':after,'fixtures':original if name=='upgrade' else latest}
    c=put(root,Path('runtime/reports/setup-functional')/A.CAMPAIGN/'report.json',
        {'schema':'mc.debug-setup-functional.v1','scope':'installed-debug-executable-paths','mode':'debug','run_id':A.CAMPAIGN,
         'status':'PASS','financial_replay':False,'release_approval':False,'recovered_restore_failure':False,
         'recovered_revert_failure':False,'distinct_builds_exercised':True,'stages':[rows[n] for n in names],
         'initial_build':a,'final_build':b,'setup_sha256':h,'backup_owners':sorted(A.OWNERS)})
    return c,receipts,setup


def test_clean_installer_receipts_are_correlated_but_not_certificate(tmp_path):
    fixture(tmp_path);x=A.installer(tmp_path)
    assert x['status']=='SCOPED_RECEIPTS_PASS' and len(x['operation_receipts'])==6 and x['candidate_binding']=='REQUIRED'


def test_replaced_executable_preserves_historical_evidence(tmp_path):
    _,_,setup=fixture(tmp_path);setup.write_bytes(b'new executable')
    assert A.installer(tmp_path)['status']=='HISTORICAL_PACKAGE_CHANGED'


@pytest.mark.parametrize('target,key,value',[
    ('campaign','recovered_restore_failure',True),('campaign','distinct_builds_exercised',False),
    ('restore','setup_exit_code',1),('revert','native_exit_code',1),('upgrade','upgrade_state_verified',False),
    ('install','setup_sha256','d'*64),('install','manifest_sha256','d'*64),('install','after_build','f'*32),
    ('reupgrade','before_build','f'*32),('backup','financial_replay',True),('restore','recovery_reports',[]),
])
def test_wrong_receipt_refused(tmp_path,target,key,value):
    c,receipts,_=fixture(tmp_path);p=c if target=='campaign' else receipts[target]
    row=json.loads(p.read_text());row[key]=value;p.write_text(json.dumps(row))
    with pytest.raises(ValueError):A.installer(tmp_path)


def test_missing_report_not_promoted(tmp_path):
    _,receipts,_=fixture(tmp_path);receipts['install'].unlink()
    assert A.local_receipts(tmp_path,A.CAMPAIGN,A.FRESH)['installer']['status']=='EVIDENCE_NOT_VERIFIED'


def test_domains_separate_isolated_and_live(tmp_path):
    checks={f'{a}-own-auth-and-backend':'PASS' for a in ('dev','safe','debug')}
    checks.update({f'{a}-rejects-{b}':'PASS' for a in ('dev','safe','debug') for b in ('dev','safe','debug') if a!=b})
    checks.update({'disposable-session-cleanup':'PASS','debug-stop-peers-preserved':'PASS','debug-restart-three-sessions-preserved':'PASS'})
    put(tmp_path,'runtime/reports/gateway-domain-acceptance/'+'a'*32+'.json',{'schema':'mc.gateway-domain-acceptance.v1','financial_replay':False,'scope':'isolated-real-tls','status':'PASS','checks':checks})
    x=A.domains(tmp_path);assert x['isolated-real-tls']['status']=='HISTORICAL_SCOPED_PASS' and x['live-read-only']['status']=='EVIDENCE_NOT_LOCATED'


def test_component_status_is_locator_only(tmp_path):
    put(tmp_path,'runtime/reports/mcel_email_cm06_acceptance/'+'a'*24+'/report.json',{'schema':'mcel.email.cm06-acceptance.v1','status':'PASS','coverage_limits':{'network-partition':'NOT_CERTIFIED'}})
    x=A.component_receipts(tmp_path)['gofer-outage'];assert x['status']=='LOCATED_NOT_ADMITTED' and x['reported_status']=='PASS'


def test_deduplicate_changed_source_and_preserve_authority(tmp_path):
    before={'source':{'digest':'a','policy':'p'},'git':{'clean':False}}
    functional={'status':'PASS_FUNCTIONAL_ACCEPTANCE','p0_passed':15,'p0_total':15,'proof_revalidation_plan':{
        'a':{'state':'HISTORICAL_VALID_CURRENT_SCOPE_UNVERIFIED','criteria':['P0-01/a','P0-02/b'],'blocking_paths':['x','y'],'isolated_refresh_command':['python','-m','safe']},
        'b':{'state':'EVIDENCE_MISSING_OR_INVALID','criteria':['P0-01/b'],'blocking_paths':['x']},
        'c':{'state':'HISTORICAL_VALID_CANDIDATE_PROVENANCE_REQUIRED','criteria':['P0-01/c'],'blocking_paths':['x']},
        'd':{'state':'SOURCE_MATCH_DEPLOYMENT_BINDING_REQUIRED','criteria':['P0-01/d']}}}
    x=A.summarize({'source-before':before,'source-after':before,'functional':functional,'applications':{'status':'BLOCKED'}})
    assert x['source_unchanged_during_audit'] and x['changed_or_unclassified_dependency_paths']==['x','y']
    assert len(x['historical_scope_unverified'])==2 and len(x['missing_or_invalid_proofs'])==1 and len(x['provenance_or_binding_required'])==1
    assert x['functional_status']=='PASS_FUNCTIONAL_ACCEPTANCE' and x['application_authority']['status']=='BLOCKED'
    assert 'release_approval' not in x
    assert not A.summarize({'source-before':before})['source_unchanged_during_audit']


def test_unsafe_locator_refused(tmp_path):
    with pytest.raises(ValueError):A.receipt_id('arbitrary.json')
    with pytest.raises(ValueError):A.safe_path(tmp_path,'../outside')


def test_source_scan_cold_cache_budget_preserves_authority(tmp_path, monkeypatch):
    import sys
    import types
    calls = []
    scanner = types.ModuleType('tools.release_harness_source')
    acceptance = types.ModuleType('tools.release_acceptance')
    def scan(root, **kwargs):
        calls.append((root, kwargs))
        return {'digest': 'witness', 'policy': 'existing'}
    scanner.scan = scan
    acceptance.source_identity = lambda root: {'clean': False}
    monkeypatch.setitem(sys.modules, scanner.__name__, scanner)
    monkeypatch.setitem(sys.modules, acceptance.__name__, acceptance)
    for name in ('source-before', 'source-after'):
        result = A.phase(tmp_path, name, A.CAMPAIGN, A.FRESH)
        assert result['source']['digest'] == 'witness'
        assert A.PHASES[name] >= A.SOURCE_SCAN_SECONDS + 30
    assert len(calls) == 2
    for root, kwargs in calls:
        assert root == tmp_path
        assert kwargs['time_limit'] == 300
        assert set(kwargs) == {'progress', 'time_limit'}
