from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import subprocess
import zipfile

import pytest

from tools import release_acceptance as r


SOURCE={'commit':'a'*40,'clean':True,'changed_entries':0}


def put(root,path,row):
    p=root/path; p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(row),encoding='utf-8')
    return {'path':Path(path).as_posix(),'sha256':r.sha(p)}


@pytest.fixture
def case(tmp_path,monkeypatch):
    policy=tmp_path/r.POLICY; policy.parent.mkdir(parents=True); policy.write_text('policy',encoding='utf-8')
    project=tmp_path/'pyproject.toml'; project.write_text('[project]\nversion="0.1.0"\n',encoding='utf-8')
    package=tmp_path/'release_reports'/'package.zip'; package.parent.mkdir()
    with zipfile.ZipFile(package,'w') as z:
        z.write(policy,r.POLICY.as_posix()); z.write(project,'pyproject.toml')
    # Reducer tests isolate deployment validation. Actual scope validators are
    # tested separately in test_release_certification_checks.py.
    from tools import release_certification_checks as checks
    monkeypatch.setattr(checks,'deployment_observation',lambda name,report:r.digest(name))
    evidence=put(tmp_path,'runtime/reports/proof.json',{'status':'PASS'})
    review={'schema':r.REVIEW_SCHEMA,'candidate':{'version':r.VERSION,'commit':SOURCE['commit'],'package':{'path':package.relative_to(tmp_path).as_posix(),'sha256':r.sha(package)},'deployments':{k:{'identity':r.digest(k),'evidence':evidence} for k in r.DEPLOYMENTS}},'subgates':{}}
    return tmp_path,review,evidence


def run(case,**kw):
    root,review,_=case
    return r.evaluate(root,review,source=kw.pop('source',SOURCE),observations=kw.pop('observations',({},[])),**kw)


def record(case,ident,**kw):
    root,review,evidence=case
    gate,name=ident.split('/')
    _,scope,criterion,*_=next(s for s in r.SPECS[gate] if s[0]==name)
    t=datetime.now(timezone.utc)-timedelta(seconds=1)
    row={'candidate_fingerprint':r.candidate(root,SOURCE,review)['fingerprint'],'scope':scope,'criterion_sha256':r.digest(criterion),'status':'PASS','reviewer':'review fixture','evidence':[evidence],'started_at':(t-timedelta(seconds=1)).isoformat(),'ended_at':t.isoformat(),'command':'existing test command','environment':'isolated fixture','network':'mainnet+testnet' if 'mainnet' in scope and 'testnet' in scope else 'mainnet' if 'mainnet' in scope else 'testnet' if 'testnet' in scope else 'isolated','authorized_effects':'none','observed_effects':'none','exit_code':0,'assertions_verified':True,'candidate_binding_verified':True,'cleanup':'PASS','unresolved_critical_defects':[],'p1_exceptions':[]}
    row.update(kw); review['subgates'][ident]=row
    return row


def get(out,ident):
    gate,name=ident.split('/'); return out['gates'][gate]['subgates'][name]


def test_all_fifteen_gates_and_no_auto_go(case):
    out=run(case,observations=({'R03A':{'path':'history','sha256':'b'*64}},[]))
    assert out['p0_total']==15 and out['p0_passed']==0 and out['status']=='NO_GO'
    assert set(k for k in out['gates'] if k.startswith('P0-'))=={f'P0-{i:02}' for i in range(1,16)}
    assert get(out,'P0-03/testnet-paid')['reason']=='HISTORICAL_ONLY_CANDIDATE_BINDING_REQUIRED'
    assert get(out,'P0-03/testnet-settlement')['status']=='NOT_RUN'


def test_scoped_pass_does_not_pass_parent(case):
    record(case,'P0-01/quorum')
    out=run(case,observations=({'fa01-quorum':case[2]},[]))
    assert get(out,'P0-01/quorum')['status']=='PASS'
    assert out['gates']['P0-01']['status']=='BLOCKED' and out['status']=='NO_GO'


@pytest.mark.parametrize('change,reason',[
    ({'candidate_fingerprint':'f'*64},'STALE_CANDIDATE_EVIDENCE'),
    ({'scope':'wrong'},'WRONG_SCOPE_OR_CRITERION'),
    ({'criterion_sha256':'f'*64},'WRONG_SCOPE_OR_CRITERION'),
    ({'cleanup':'FAIL'},'POSTCONDITIONS_NOT_VERIFIED'),
    ({'assertions_verified':False},'POSTCONDITIONS_NOT_VERIFIED'),
    ({'candidate_binding_verified':False},'POSTCONDITIONS_NOT_VERIFIED'),
    ({'exit_code':1},'POSTCONDITIONS_NOT_VERIFIED'),
    ({'evidence':[]},'EVIDENCE_REQUIRED'),
])
def test_refuse_invalid_review(case,change,reason):
    ident='P0-01/quorum'; record(case,ident,**change)
    out=run(case)
    assert get(out,ident)['reason']==reason and out['status']=='NO_GO'


def test_required_scoped_proof_cannot_be_replaced_by_review(case):
    ident='P0-09/dual-employment'; record(case,ident)
    assert get(run(case),ident)['reason']=='REQUIRED_SCOPED_PROOF_MISSING'
    root,_,_=case
    other=put(root,'runtime/reports/dual.json',{'status':'PASS'})
    assert get(run(case,observations=({'dual':other},[])),ident)['reason']=='REQUIRED_SCOPED_PROOF_NOT_LINKED'
    record(case,ident,evidence=[other])
    assert get(run(case,observations=({'dual':other},[])),ident)['status']=='PASS'


def test_candidate_dirty_or_changed_package(case):
    assert run(case,source={**SOURCE,'clean':False})['candidate']['reason']=='CLEAN_GIT_CANDIDATE_REQUIRED'
    (case[0]/case[1]['candidate']['package']['path']).write_bytes(b'changed')
    assert run(case)['candidate']['reason']=='EVIDENCE_HASH_MISMATCH'


def test_evidence_edit_invalidates_pass(case):
    ident='P0-01/quorum'; record(case,ident)
    new=put(case[0], 'runtime/reports/changed.json', {'status':'PASS'})
    record(case,ident,evidence=[new]); assert get(run(case,observations=({'fa01-quorum':new},[])),ident)['status']=='PASS'
    (case[0]/new['path']).write_bytes(b'changed')
    assert get(run(case),ident)['reason']=='EVIDENCE_HASH_MISMATCH'


def test_wrong_network_cannot_pass(case):
    ident='P0-03/testnet-settlement'; record(case,ident,network='mainnet')
    assert get(run(case),ident)['reason']=='WRONG_EVIDENCE_NETWORK'


def test_failure_preserved(case):
    ident='P0-01/quorum'; record(case,ident,status='FAIL',exit_code=1,cleanup='FAIL')
    assert run(case)['gates']['P0-01']['status']=='FAIL'


def test_rejected_historical_report_blocks(case):
    out=run(case,observations=({},[{'key':'dual','reason':'SCOPED_REPORT_NOT_VERIFIED'}]))
    assert get(out,'P0-09/dual-employment')['reason']=='SCOPED_REPORT_NOT_VERIFIED'


def test_critical_review_requires_no_critical_defects(case):
    ident='CRITICAL/defect-review'; record(case,ident,unresolved_critical_defects=['unresolved'])
    assert get(run(case),ident)['reason']=='UNRESOLVED_CRITICAL_DEFECTS'
    record(case,ident,p1_exceptions=[{'area':'app'}])
    assert get(run(case),ident)['reason']=='P1_EXCEPTION_DISPOSITION_REQUIRED'



@pytest.fixture
def critical_case(case, monkeypatch):
    root, review, evidence = case
    from types import SimpleNamespace
    from main_computer import mcel_application_packages
    monkeypatch.setattr(mcel_application_packages, "build_application_package_catalog",
                        lambda root: SimpleNamespace(ok=True, invalid_count=0, errors=[], packages=[]))
    # Real registry parser and source finding, with synthetic already-admitted
    # gate rows. These tests are reducer tests, never product evidence.
    path = root/'pretty_docs'/'mcel-review-findings.md'
    path.write_text('''```mcel-finding
id: calculator.finding.fixture
app: calculator
status: open
aspect: layout
severity: low
problem: Fixture layout gap
desired_behavior: Improved layout
```
''', encoding='utf-8')
    package = root/review['candidate']['package']['path']
    with zipfile.ZipFile(package, 'a') as archive:
        archive.write(path, path.relative_to(root).as_posix())
    review['candidate']['package']['sha256'] = r.sha(package)
    gates = {}
    for ident in sorted(g+'/'+n for g, specs in r.SPECS.items() if g != 'CRITICAL' for n, *_ in specs):
        gate, name = ident.split('/')
        gates.setdefault(gate, {'subgates': {}})['subgates'][name] = {
            'status': 'PASS', 'evidence': [evidence], 'review_record_sha256': 'a'*64}
    context = r.critical_review_context(root, gates)
    assert context['registry_valid'] and set(context['findings']) == {'calculator.finding.fixture'}
    row = record(case, 'CRITICAL/defect-review',
                 critical_context_sha256=context['context_sha256'], additional_findings={},
                 p1_reviews={k: {'status': 'verified', 'owner': 'fixture reviewer',
                                 'reason': 'Reviewed actual advertised scope against fixture results',
                                 'p0_unaffected': True, 'gate_ids': list(v)}
                             for k, v in r.P1_REVIEW_GATES.items()},
                 finding_dispositions={'calculator.finding.fixture': {
                     'disposition': 'noncritical', 'owner': 'fixture reviewer',
                     'reason': 'Layout improvement is not an advertised functional defect',
                     'p0_unaffected': True, 'gate_ids': ['APPLICATIONS/authority-and-truth'],
                     'finding_sha256': context['findings']['calculator.finding.fixture']['finding_sha256']}})
    return case, gates, context, row, path


def validate_critical_fixture(data, *, context=None):
    case, gates, original, row, _ = data
    root, review, _ = case
    # Candidate validity has independent tests; keep its original binding
    # fixed when testing changes to the review context itself.
    return r.reviewed(root, {'status': 'PASS', 'fingerprint': row['candidate_fingerprint']}, row,
                      row['scope'], r.SPECS['CRITICAL'][0][2],
                      subgate='CRITICAL/defect-review', found={},
                      critical_context=context if context is not None else original)


def test_critical_review_positive_with_actual_admitted_gate_context(critical_case):
    result = validate_critical_fixture(critical_case)
    assert result['status'] == 'PASS'
    assert result['reviewed_findings'] == ['calculator.finding.fixture']
    assert set(result['reviewed_p1_areas']) == set(r.P1_REVIEW_GATES)
    assert result['known_defects_reviewed'] is True


@pytest.mark.parametrize('change,reason', [
    ('missing-finding', 'CRITICAL_FINDING_COVERAGE_REQUIRED'),
    ('unknown-finding', 'CRITICAL_FINDING_COVERAGE_REQUIRED'),
    ('wrong-finding-hash', 'CRITICAL_FINDING_DISPOSITION_UNVERIFIED'),
    ('wrong-finding-gate', 'CRITICAL_FINDING_DISPOSITION_UNVERIFIED'),
    ('missing-p1', 'P1_REVIEW_COVERAGE_REQUIRED'),
    ('wrong-p1-gates', 'P1_REVIEW_NOT_VERIFIED'),
    ('unsafe-p1', 'P1_REVIEW_NOT_VERIFIED'),
    ('restriction', 'P1_RESTRICTION_NOT_VERIFIED'),
    ('unrelated-evidence', 'CRITICAL_ADMITTED_EVIDENCE_REQUIRED'),
    ('missing-additional-review', 'ADDITIONAL_FINDING_REVIEW_REQUIRED'),
    ('additional-critical', 'ADDITIONAL_FINDING_DISPOSITION_UNVERIFIED'),
])
def test_critical_review_refuses_incomplete_or_unverified_dispositions(critical_case, change, reason):
    case, _, _, row, _ = critical_case
    findings = row['finding_dispositions']
    finding = findings['calculator.finding.fixture']
    if change == 'missing-finding': findings.clear()
    elif change == 'unknown-finding': findings['unknown'] = dict(finding)
    elif change == 'wrong-finding-hash': finding['finding_sha256'] = 'f'*64
    elif change == 'wrong-finding-gate': finding['gate_ids'] = ['P0-05/gateway']
    elif change == 'missing-p1': row['p1_reviews'].pop('wallet')
    elif change == 'wrong-p1-gates': row['p1_reviews']['wallet']['gate_ids'] = ['P0-05/gateway']
    elif change == 'unsafe-p1': row['p1_reviews']['wallet']['p0_unaffected'] = False
    elif change == 'restriction': row['p1_exceptions'] = [{'area': 'wallet', 'owner': 'fixture',
        'reason': 'unverified', 'restriction': 'disable', 'disposition': 'disabled', 'p0_unaffected': True}]
    elif change == 'unrelated-evidence': row['evidence'] = [put(case[0], 'runtime/reports/unrelated.json', {'status': 'PASS'})]
    elif change == 'missing-additional-review': row.pop('additional_findings')
    elif change == 'additional-critical': row['additional_findings'] = {'operator-observed': {
        'severity': 'critical', 'problem': 'Unresolved accounting issue', 'owner': 'fixture',
        'reason': 'Not fixed', 'disposition': 'noncritical', 'p0_unaffected': True,
        'gate_ids': ['P0-03/testnet-paid']}}
    with pytest.raises(ValueError, match=reason): validate_critical_fixture(critical_case)


def test_critical_review_invalidated_by_changed_gate_evidence(critical_case):
    case, gates, _, row, _ = critical_case
    gates['P0-05']['subgates']['gateway']['review_record_sha256'] = 'b'*64
    context = r.critical_review_context(case[0], gates)
    with pytest.raises(ValueError, match='CRITICAL_REVIEW_CONTEXT_CHANGED'):
        validate_critical_fixture(critical_case, context=context)
    gates['P0-05']['subgates']['gateway']['status'] = 'FAIL'
    context = r.critical_review_context(case[0], gates)
    row['critical_context_sha256'] = context['context_sha256']
    with pytest.raises(ValueError, match='CRITICAL_DEPENDENT_GATES_NOT_PASSED'):
        validate_critical_fixture(critical_case, context=context)


def test_critical_registry_finding_cannot_be_hidden_by_empty_defect_list(critical_case):
    case, gates, _, row, path = critical_case
    path.write_text(path.read_text().replace('severity: low', 'severity: critical'), encoding='utf-8')
    context = r.critical_review_context(case[0], gates)
    with pytest.raises(ValueError, match='CRITICAL_REVIEW_CONTEXT_CHANGED'):
        validate_critical_fixture(critical_case, context=context)
    row['critical_context_sha256'] = context['context_sha256']
    with pytest.raises(ValueError, match='UNRESOLVED_REGISTRY_CRITICAL_DEFECTS'):
        validate_critical_fixture(critical_case, context=context)


def test_critical_template_prefills_findings_without_disposition(critical_case):
    case, _, _, _, _ = critical_case
    out = run(case)
    row = r.template(out)['subgates']['CRITICAL/defect-review']
    assert row['status'] == 'NOT_RUN' and row['unresolved_critical_defects'] is None
    assert row['critical_context_sha256'] == out['critical_review_context']['context_sha256']
    assert row['finding_dispositions']['calculator.finding.fixture']['disposition'] == 'NOT_RUN'
    assert all(v['status'] == 'NOT_RUN' for v in row['p1_reviews'].values())

def test_approval_exact_decision_and_no_package_bypass(case,monkeypatch):
    # Narrow fixture inventory tests the decision reducer, not production coverage.
    monkeypatch.setattr(r,'SPECS',{'P0-01':[r.SPECS['P0-01'][-1]],'PACKAGE':[r.SPECS['PACKAGE'][1]],'CRITICAL':r.SPECS['CRITICAL']})
    record(case,'P0-01/quorum'); record(case,'CRITICAL/defect-review')
    out=run(case); assert out['status']=='NO_GO'
    assert run(case,approve=out['decision_fingerprint'],reviewer='operator')['status']=='NO_GO'
    record(case,'PACKAGE/clean-install')
    out=run(case); assert out['status']=='NO_GO'
    assert run(case,approve='0'*64,reviewer='operator')['status']=='NO_GO'
    assert run(case,approve=out['decision_fingerprint'],reviewer='operator')['status']=='NO_GO'
    assert get(out,'PACKAGE/clean-install')['reason']=='REQUIRED_SCOPED_PROOF_MISSING'
    record(case,'PACKAGE/clean-install',observed_effects='changed observations')
    assert run(case,approve=out['decision_fingerprint'],reviewer='operator')['status']=='NO_GO'


def test_template_does_not_claim_pass(case):
    out=run(case); template=r.template(out)
    assert all(v['status']=='NOT_RUN' for v in template['subgates'].values())
    assert len(template['subgates'])==sum(len(v) for v in r.SPECS.values())


def test_no_self_reference_or_private_evidence(case):
    root,_,_=case
    for path in ('runtime/state/private.json',str(r.BASE/'report.json')):
        ref=put(root,path,{'ok':True})
        with pytest.raises(ValueError): r.reference(root,ref)


def test_historical_network_scope_rejects_wrong_chain(tmp_path):
    row={'phase':'hub-network-client-smoke-v2','scope':'canonical-public-network-read-only','network':'testnet','ok':True,'canonical_live_ok':True,'chain':{'chain_id':42424240},'checks':{k:True for k in ('canonical_endpoints','hub','chain','contract_registry','contracts','manifest')}}
    path='runtime/hub/hub_network_client_smoke_testnet.json'
    put(tmp_path,path,row)
    found,bad=r.historical(tmp_path)
    assert 'chain-testnet' not in found and any(x.get('key')=='chain-testnet' for x in bad)
    row['chain']['chain_id']=42424241; put(tmp_path,path,row)
    assert 'chain-testnet' in r.historical(tmp_path)[0]


def test_discover_worker_economic_cycle_without_running_work(tmp_path,monkeypatch):
    from test_worker_consolidated_acceptance import all_reports, no_mutation
    from tools import worker_consolidated_acceptance as r06
    all_reports(tmp_path)
    monkeypatch.setattr(r06,'run_lane',no_mutation)
    found,_=r.historical(tmp_path)
    assert {'R03A','R03B','R03C','R04','R05'} <= found.keys()
    assert all(found[k]['disposition']=='HISTORICAL_SCOPED_ONLY' for k in ('R03A','R03B','R03C','R04','R05'))


def test_browser_review_requires_fresh_matching_evidence(case):
    from test_worker_consolidated_acceptance import browser
    from test_mcel_worker_live_functional_acceptance import campaign_fixture
    from tools import mcel_worker_live_functional_acceptance as live
    root,_,_=case
    detail=browser(root)
    summary=detail.parent/'report.json'
    body=campaign_fixture()
    body['verifiedAt']=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat()
    put(root,detail.relative_to(root),body)
    def refs():
        return [{'path':p.relative_to(root).as_posix(),'sha256':r.sha(p)} for p in (summary,detail)]
    def observe():
        return ({k:refs()[0] for k in ('browser-work-cycle','fa05-wallet-msk','fa05-offer-registration')},[])
    ident='P0-15/work-cycle'
    record(case,ident,evidence=refs())
    assert get(run(case,observations=observe()),ident)['reason']=='BROWSER_EVIDENCE_STALE_OR_INVALID'
    body=r.obj(detail); body['verifiedAt']=datetime.now(timezone.utc).isoformat(); put(root,detail.relative_to(root),body)
    body=r.obj(summary); body['source_fingerprint']='0'*64; put(root,summary.relative_to(root),body)
    record(case,ident,evidence=refs())
    assert get(run(case,observations=observe()),ident)['reason']=='BROWSER_EVIDENCE_STALE_OR_INVALID'
    body['source_fingerprint']=live.fingerprint(); put(root,summary.relative_to(root),body)
    record(case,ident,evidence=refs())
    assert get(run(case,observations=observe()),ident)['status']=='PASS'
    body=r.obj(detail); body['proofs']['revokedMskRefused']=False; put(root,detail.relative_to(root),body)
    record(case,ident,evidence=refs())
    assert get(run(case,observations=observe()),ident)['reason']=='FA05_CAMPAIGN_POSTCONDITIONS_UNVERIFIED'


def test_review_template_prefills_real_history_but_never_certifies(case):
    root,review,ref=case
    result=run(case,observations=({'dual':ref},[]))
    template=r.template(result,review)
    assert template['candidate']==review['candidate']
    row=template['subgates']['P0-09/dual-employment']
    assert row['evidence']==[ref] and row['status']=='NOT_RUN' and not row['assertions_verified']


def test_bad_review_inventory_is_not_ignored(case):
    case[1]['subgates']['P0-99/fabricated']={'status':'PASS'}
    assert run(case)['review_error']=='UNKNOWN_OR_INVALID_SUBGATE_REVIEW'


def test_functional_inventory_reuses_complete_scoped_proofs_without_candidate(case,monkeypatch):
    def forbidden(*a,**kw):
        raise AssertionError('certification called during functional acceptance')
    monkeypatch.setattr(r,'candidate',forbidden)
    monkeypatch.setattr(r,'source_identity',forbidden)
    found={k:{'path':'runtime/reports/example.json','sha256':'a'*64} for k in ('R03A','R03B','R03C','R04','R05','dual','passthrough','resident','restart','approval','chain-mainnet','chain-testnet')}
    out=r.evaluate_functional(case[0],observations=(found,[]))
    assert out['p0_total']==15 and out['subgates_total']==40
    assert 'PACKAGE' not in out['gates'] and 'CRITICAL' not in out['gates']
    assert 'candidate' not in out and 'approval' not in out
    for ident in ('P0-02/routing','P0-03/mainnet-canary','P0-09/dual-employment','P0-12/ownership','P0-13/resident','P0-14/resident-earning'):
        assert get(out,ident)['status']=='PASS',ident
    for ident in ('P0-01/public-mainnet','P0-02/all-hubs','P0-03/testnet-paid','P0-03/testnet-settlement','P0-11/positive','P0-12/pinky-policy','P0-14/resident-requester'):
        assert get(out,ident)['status']=='NOT_RUN',ident
    assert get(out,'P0-03/testnet-paid')['reason']=='PARTIAL_FUNCTIONAL_EVIDENCE'
    assert out['gates']['P0-09']['status']=='PASS'
    assert out['status']=='INCOMPLETE_FUNCTIONAL_ACCEPTANCE'
    assert out['next_action']['gate']=='P0-01'
    assert len(out['remaining_gaps'])==out['subgates_total']-out['subgates_passed']


def test_functional_inventory_requires_complete_composite_proof(case):
    out=r.evaluate_functional(case[0],observations=({'R03C':{}},[]))
    assert get(out,'P0-12/ownership')['status']=='NOT_RUN'
    assert get(out,'P0-12/ownership')['missing_proof_keys']==['R05']
    assert get(out,'P0-03/mainnet-canary')['status']=='NOT_RUN'


def test_functional_stale_browser_is_not_current_pass(case):
    out=r.evaluate_functional(case[0],observations=({'R03B':{'matches_current_browser_fingerprint':False}},[{'key':'browser-work-cycle','reason':'BROWSER_EVIDENCE_STALE_OR_INVALID'}]))
    row=get(out,'P0-15/work-cycle')
    assert row['status']=='BLOCKED' and row['reason']=='SCOPED_REPORT_NOT_VERIFIED'
    assert row['evidence_keys']==['R03B']
    assert 'candidate' not in out


def test_functional_gateway_requires_authentication_and_identity(case):
    out=r.evaluate_functional(case[0],observations=({'worker-identity':{}},[]))
    assert get(out,'P0-05/gateway')['status']=='NOT_RUN'
    out=r.evaluate_functional(case[0],observations=({'worker-identity':{},'secure-gateway':{}},[]))
    assert get(out,'P0-05/gateway')['status']=='PASS'


def test_default_cli_is_functional_and_keeps_certification_report(case,monkeypatch,capsys):
    root,_,_=case
    monkeypatch.setattr(r,'ROOT',root)
    monkeypatch.setattr(r,'historical',lambda root,**kw: ({},[]))
    def forbidden(*a,**kw): raise AssertionError('certification invoked')
    monkeypatch.setattr(r,'evaluate',forbidden)
    prior=put(root,r.BASE/'report.json',{'status':'NO_GO'})
    assert r.main(['--version',r.VERSION])==1
    assert r.sha(root/prior['path'])==prior['sha256']
    assert r.obj(root/r.BASE/'functional.json')['scope']=='functional-acceptance-only'
    output = capsys.readouterr().out
    assert 'FUNCTIONAL_ACCEPTANCE' in output
    assert output.splitlines()[-1] == str((root/r.BASE/'functional.json').resolve())
    with pytest.raises(SystemExit): r.main(['--version',r.VERSION,'--write-review-template'])


def test_secure_gateway_discovery_rejects_incomplete_cleanup(tmp_path):
    keys=('trusted-https','anonymous-denied','challenge','authenticate','secure-cookie','authenticated-session','protected-worker-shell','protected-api','disposable-session-revoked')
    row={'schema':'mcel.secure-functional-smoke.v1','status':'PASS','stage':'complete','checks':dict.fromkeys(keys,True)}
    path='runtime/reports/mcel-secure-functional-smoke/report.json'
    put(tmp_path,path,row)
    assert 'secure-gateway' in r.historical(tmp_path,include_release=False)[0]
    row['checks']['disposable-session-revoked']=False
    put(tmp_path,path,row)
    found,rejected=r.historical(tmp_path,include_release=False)
    assert 'secure-gateway' not in found and any(x['key']=='secure-gateway' for x in rejected)


def test_decision_reducer_exact_approval_on_minimal_verified_inventory(case,monkeypatch):
    monkeypatch.setattr(r,'SPECS',{'P0-01':[r.SPECS['P0-01'][-1]]})
    record(case,'P0-01/quorum')
    obs=({'fa01-quorum':case[2]},[])
    out=run(case,observations=obs)
    assert out['gates']['P0-01']['status']=='PASS' and out['status']=='NO_GO'
    assert run(case,observations=obs,approve='0'*64,reviewer='operator')['status']=='NO_GO'
    assert run(case,observations=obs,approve=out['decision_fingerprint'],reviewer='operator')['status']=='GO'
    record(case,'P0-01/quorum',observed_effects='new observation')
    assert run(case,observations=obs,approve=out['decision_fingerprint'],reviewer='operator')['status']=='NO_GO'


def test_certificate_requires_every_functional_proof_key():
    ids={g+'/'+n for g,rows in r.SPECS.items() if g.startswith('P0-') for n,*_ in rows}
    assert ids==set(r.FUNCTIONAL_PROOFS) and len(ids)==40
    assert all(set(r.FUNCTIONAL_PROOFS[k])<=set(r.REQUIRED_PROOFS[k]) for k in ids)


@pytest.mark.parametrize('ident',sorted(r.FUNCTIONAL_PROOFS))
def test_all_forty_certificate_criteria_reject_generic_review(case,ident):
    record(case,ident)
    assert get(run(case),ident)['reason']=='REQUIRED_SCOPED_PROOF_MISSING'


@pytest.mark.parametrize('ident',['PACKAGE/clean-install','PACKAGE/upgrade-rollback','CRITICAL/defect-review'])
def test_generic_certificate_reviews_fail_closed(case,ident):
    record(case,ident)
    assert get(run(case),ident)['reason']==('CRITICAL_REVIEW_CONTEXT_CHANGED' if ident.startswith('CRITICAL/') else 'REQUIRED_SCOPED_PROOF_MISSING')


def test_certification_requires_linked_detail_not_just_summary(case):
    summary=case[2]
    detail=put(case[0],'runtime/reports/detail.json',{'status':'PASS'})
    obs=({'fa01-quorum':{**summary,'detail_path':detail['path'],'detail_sha256':detail['sha256']}},[])
    record(case,'P0-01/quorum')
    assert get(run(case,observations=obs),'P0-01/quorum')['reason']=='REQUIRED_SCOPED_DETAIL_NOT_LINKED'
    record(case,'P0-01/quorum',evidence=[summary,detail])
    assert get(run(case,observations=obs),'P0-01/quorum')['status']=='PASS'


def test_historical_hash_only_does_not_certify_current_candidate(case):
    ident='P0-12/reserve-sweep'
    record(case,ident)
    prior={**case[2],'matches_current_source':False,'source_provenance':'ORIGINAL_RUN_HASH_ONLY'}
    assert get(run(case,observations=({'fa09-reserve-sweep':prior},[])),ident)['reason']=='CANDIDATE_PROVENANCE_UNVERIFIED'
    out=r.evaluate_functional(case[0],observations=({'fa09-reserve-sweep':prior},[]))
    assert get(out,ident)['status']=='PASS'


def test_certify_progress_preserves_report_and_decision(case, monkeypatch, capsys):
    # Freeze the observation clock so the entire report can be compared.
    monkeypatch.setattr(r, 'now', lambda: '2026-12-11T00:00:00+00:00')
    from tools import release_application_gate as app_gate
    def audit(root, *, progress=None):
        if progress:
            progress('test application audit')
        return {'status': 'BLOCKED', 'reason': 'APPLICATION_ACCEPTANCE_INCOMPLETE', 'blockers': []}
    monkeypatch.setattr(app_gate, 'audit', audit)
    expected = run(case)
    assert not capsys.readouterr().out
    actual = run(case, progress=True)
    assert actual == expected
    output = capsys.readouterr().out
    for marker in ('SOURCE IDENTITY BEGIN', 'CANDIDATE IDENTITY BEGIN',
                   'HISTORICAL EVIDENCE BEGIN', 'APPLICATION AUTHORITIES PHASE test application audit',
                   'SUBGATE REVIEW PHASE subgate P0-01/public-mainnet BEGIN',
                   'SUBGATE REVIEW PHASE subgate P0-01/public-mainnet NOT_RUN',
                   'PROOF REVALIDATION PLAN END'):
        assert marker in output


def test_certify_cli_emits_progress_before_report_write(case, monkeypatch, capsys):
    root, review, _ = case
    monkeypatch.setattr(r, 'ROOT', root)
    put(root, r.BASE/'review.json', review)
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    def historical(root, **kwargs):
        assert kwargs['progress'] is not None
        kwargs['progress']('test receipt discovery')
        assert 'HISTORICAL EVIDENCE BEGIN' in capsys.readouterr().out
        return {}, []
    monkeypatch.setattr(r, 'historical', historical)
    assert r.main(['--version', r.VERSION, '--certify', '--report-only']) == 1
    output = capsys.readouterr().out
    assert 'WRITE REPORT BEGIN' in output and 'WRITE REPORT END' in output
    assert r.obj(root/r.BASE/'report.json')['status'] == 'NO_GO'
    assert output.splitlines()[-1] == str((root/r.BASE/'report.json').resolve())


def test_progress_heartbeat_and_interruption(monkeypatch):
    import threading
    import builtins
    heartbeat = threading.Event()
    messages = []
    def capture(*args, **kwargs):
        assert kwargs.get('flush') is True
        message = ' '.join(map(str, args))
        messages.append(message)
        if 'RUNNING' in message:
            heartbeat.set()
    monkeypatch.setattr(r, 'PROGRESS_INTERVAL_SECONDS', 0.01)
    monkeypatch.setattr(builtins, 'print', capture)
    with pytest.raises(RuntimeError, match='fixture failure'):
        with r.progress_phase('TEST', True) as update:
            update('slow operation')
            assert heartbeat.wait(timeout=2)
            raise RuntimeError('fixture failure')
    assert any('RUNNING phase=slow operation' in m for m in messages)
    assert 'INTERRUPTED' in messages[-1]
    assert not any('TEST END' in m for m in messages)


def test_selective_refresh_reuses_admitted_and_runs_only_missing_producers(tmp_path, monkeypatch, capsys):
    from tools.release_proof_provenance import SAFE_REFRESH
    import sys
    required = {k for keys in r.REQUIRED_PROOFS.values() for k in keys}
    missing = {'fa10b-native-worker', 'fa07-pinky-policy', 'fa07-testnet-readiness', 'R03A'}
    initial = {k: {'path': k, 'sha256': 'a'*64} for k in required - missing}
    rejected = [{'key': 'fa10b-native-worker', 'command': ['python', 'untrusted.py']}]
    executed = []
    def execute(argv, *, cwd, check, timeout, log_dir):
        assert cwd == tmp_path and check is False and timeout == r.REFRESH_TIMEOUT_SECONDS
        executed.append(argv)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    refreshed = {**initial, 'fa10b-native-worker': {'path': 'new-worker'}, 'fa07-pinky-policy': {'path': 'new-pinky'}}
    discoveries = []
    def discover(root, **kwargs):
        discoveries.append(root)
        return refreshed, []
    monkeypatch.setattr(r, 'historical', discover)
    found, bad, rows = r.refresh_missing_proofs(tmp_path, initial, rejected, progress=True)
    assert executed == [[sys.executable, '-u', *SAFE_REFRESH[k][1:]] for k in sorted(missing & SAFE_REFRESH.keys())]
    assert discoveries == [tmp_path]
    assert found == refreshed and bad == []
    assert rows['fa10b-native-worker']['status'] == rows['fa07-pinky-policy']['status'] == 'ADMITTED'
    assert rows['fa11-native-requester']['status'] == 'REUSED'
    assert rows['fa07-testnet-readiness']['status'] == 'AUTHORIZATION_REQUIRED'
    assert rows['R03A']['status'] == 'AUTHORIZATION_REQUIRED'
    assert 'SELECTIVE REVALIDATION PHASE proof fa10b-native-worker ADMITTED' in capsys.readouterr().out


def test_selective_refresh_no_work_does_not_rediscover(tmp_path, monkeypatch):
    required = {k for keys in r.REQUIRED_PROOFS.values() for k in keys}
    found = {k: {} for k in required}
    def unexpected(*a, **kw):
        pytest.fail('No producer or additional discovery is needed')
    monkeypatch.setattr(r, 'run_observed', unexpected)
    monkeypatch.setattr(r, 'historical', unexpected)
    actual, rejected, rows = r.refresh_missing_proofs(tmp_path, found, [])
    assert actual == found and rejected == []
    assert set(rows) == required and all(v['status'] == 'REUSED' for v in rows.values())


def test_selective_refresh_shared_command_runs_once_and_requires_receipt(tmp_path, monkeypatch):
    from tools import release_proof_provenance as provenance
    command = ['python', '-m', 'tools.fixture']
    monkeypatch.setattr(provenance, 'SAFE_REFRESH', {'first': command, 'second': command})
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': ('first',), 'G/b': ('first', 'second')})
    called = []
    def execute(argv, **kwargs):
        called.append(argv)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(r, 'historical', lambda root: ({'first': {'path': 'verified'}}, []))
    found, rejected, rows = r.refresh_missing_proofs(tmp_path, {}, [])
    assert len(called) == 1 and set(found) == {'first'}
    assert rows['first']['status'] == 'ADMITTED'
    assert rows['second']['status'] == 'RECEIPT_NOT_ADMITTED'
    assert rejected == [{'key': 'second', 'reason': 'RECEIPT_NOT_ADMITTED'}]


@pytest.mark.parametrize('launch_error', [False, True])
def test_selective_refresh_failure_is_not_admitted_and_other_commands_continue(tmp_path, monkeypatch, launch_error):
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': ('fa10b-native-worker', 'fa11-native-requester')})
    called = []
    def execute(argv, **kwargs):
        called.append(argv)
        if len(called) == 1:
            if launch_error:
                raise OSError('fixture launch failure')
            return subprocess.CompletedProcess(argv, 2)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(r, 'historical', lambda root: ({'fa10b-native-worker': {}, 'fa11-native-requester': {}}, []))
    found, rejected, rows = r.refresh_missing_proofs(tmp_path, {}, [])
    assert len(called) == 2 and set(found) == {'fa11-native-requester'}
    assert rows['fa10b-native-worker']['status'] == 'EXECUTION_FAILED'
    assert rows['fa11-native-requester']['status'] == 'ADMITTED'
    assert rejected == [{'key': 'fa10b-native-worker', 'reason': 'EXECUTION_FAILED'}]


@pytest.mark.parametrize('authorized', [False, True])
def test_selective_readiness_requires_explicit_signing_authorization(tmp_path, monkeypatch, authorized):
    from tools.release_proof_provenance import TESTNET_READINESS_REFRESH
    import sys
    key = 'fa07-testnet-readiness'
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': (key,)})
    called = []
    def execute(argv, **kwargs):
        called.append(argv)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(r, 'historical', lambda root: ({key: {'path': 'verified'}}, []))
    found, _, rows = r.refresh_missing_proofs(tmp_path, {}, [], authorize_testnet_org_signing=authorized)
    assert called == ([[sys.executable, '-u', *TESTNET_READINESS_REFRESH[1:]]] if authorized else [])
    assert rows[key]['status'] == ('ADMITTED' if authorized else 'AUTHORIZATION_REQUIRED')
    assert (key in found) == authorized


@pytest.mark.parametrize('extra,refresh,signing', [
    ([], True, False), (['--authorize-testnet-org-signing'], True, True),
    (['--report-only'], False, False), (['--write-review-template'], False, False),
    (['--approve-release', 'a'*64, '--reviewer', 'operator'], False, False),
])
def test_certify_cli_automatic_refresh_modes(case, monkeypatch, extra, refresh, signing):
    root, review, _ = case
    monkeypatch.setattr(r, 'ROOT', root)
    put(root, r.BASE/'review.json', review)
    from tools import release_application_gate
    monkeypatch.setattr(release_application_gate, 'audit', lambda root, **kw: {'status': 'BLOCKED', 'reason': 'fixture', 'blockers': []})
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({}, []))
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    calls = []
    def revalidate(root, found, rejected, **kw):
        calls.append(kw)
        return found, rejected, {'fa10b-native-worker': {'status': 'EXECUTION_FAILED'}}
    monkeypatch.setattr(r, 'refresh_missing_proofs', revalidate)
    assert r.main(['--version', r.VERSION, '--certify', *extra]) == 1
    assert len(calls) == int(refresh)
    if refresh:
        assert calls[0]['authorize_testnet_org_signing'] is signing
    report = r.obj(root/r.BASE/'report.json')
    assert ('proof_revalidation_execution' in report) is refresh
    assert report['status'] == 'NO_GO' and report['approval']['status'] == 'NOT_RUN'


def test_certify_read_only_rejects_signing_flag():
    with pytest.raises(SystemExit):
        r.main(['--version', r.VERSION, '--certify', '--report-only', '--authorize-testnet-org-signing'])


def test_selective_refresh_interrupt_propagates_without_retry(tmp_path, monkeypatch):
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': ('fa10b-native-worker', 'fa11-native-requester')})
    called = []
    def execute(argv, **kwargs):
        called.append(argv)
        raise KeyboardInterrupt
    monkeypatch.setattr(r, 'run_observed', execute)
    with pytest.raises(KeyboardInterrupt):
        r.refresh_missing_proofs(tmp_path, {}, [])
    assert len(called) == 1


def test_certify_rediscovery_removes_proof_gap_not_candidate_binding(case, monkeypatch):
    root, review, _ = case
    from tools import release_application_gate, release_proof_provenance
    worker = 'fa10b-native-worker'
    monkeypatch.setattr(release_proof_provenance, 'SAFE_REFRESH', {worker: release_proof_provenance.SAFE_REFRESH[worker]})
    monkeypatch.setattr(release_application_gate, 'audit', lambda root, **kw: {'status': 'BLOCKED', 'reason': 'fixture', 'blockers': []})
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    prior = {'R03A': {'path': 'old-managed', 'sha256': 'a'*64}}
    replacement = {**prior, worker: {'path': 'new-worker', 'sha256': 'b'*64}}
    initial = [(prior, [{'key': worker, 'reason': 'SCOPED_REPORT_NOT_VERIFIED'}]), (replacement, [])]
    monkeypatch.setattr(r, 'historical', lambda root: initial.pop(0))
    called = []
    def execute(argv, **kwargs):
        called.append(argv)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    out = r.evaluate(root, review, revalidate=True)
    assert len(called) == 1 and not initial
    assert out['proof_revalidation_execution'][worker]['status'] == 'ADMITTED'
    for subgate in ('wallet-msk', 'offer-registration', 'work-cycle'):
        row = get(out, 'P0-10/'+subgate)
        assert row['missing_proof_keys'] == []
        assert row['status'] == 'BLOCKED' and row['reason'] == 'HISTORICAL_ONLY_CANDIDATE_BINDING_REQUIRED'
    assert out['status'] == 'NO_GO'
    assert out['historical_evidence'] == replacement
    assert out['rejected_historical_reports'] == []

@pytest.mark.parametrize('stale', [
    {'matches_current_source': False}, {'fresh': False}, {'current_scope_verified': False},
])
def test_refresh_present_but_stale(tmp_path, monkeypatch, stale):
    key = 'source-preflight'
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': (key,)})
    calls = []
    def execute(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(r, 'historical', lambda root: ({key: {'matches_current_source': True}}, []))
    found, rejected, rows = r.refresh_missing_proofs(tmp_path, {key: stale}, [])
    assert len(calls) == 1 and '--write-report' in calls[0]
    assert rows[key]['status'] == 'ADMITTED' and not rejected
    assert found[key]['matches_current_source'] is True


def test_scoped_equivalence_reused_without_execution(tmp_path, monkeypatch):
    key = 'fa10b-native-worker'
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': (key,)})
    monkeypatch.setattr(r, 'run_observed', lambda *a, **kw: pytest.fail('unnecessary execution'))
    item = {'matches_current_source': False, 'source_provenance': 'SCOPED_SOURCE_EQUIVALENT',
            'source_scope_comparison': {'equivalent': True}}
    found, _, rows = r.refresh_missing_proofs(tmp_path, {key: item}, [])
    assert found[key] == item and rows[key]['status'] == 'REUSED'


def test_crash_alternative_resolved_before_execution(tmp_path, monkeypatch):
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': ('crash', 'fa02-durability')})
    monkeypatch.setattr(r, 'run_observed', lambda *a, **kw: pytest.fail('unnecessary recovery'))
    existing = {'fa02-owner-death': {'path': 'recovery'}, 'fa02-durability': {'path': 'recovery'}}
    found, _, rows = r.refresh_missing_proofs(tmp_path, existing, [])
    assert found['crash'] == existing['fa02-owner-death']
    assert all(row['status'] == 'REUSED' for row in rows.values())


def test_crash_and_durability_share_existing_isolated_producer(tmp_path, monkeypatch):
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': ('crash', 'fa02-durability')})
    calls = []
    def execute(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(r, 'historical', lambda root: ({'fa02-owner-death': {'path': 'new'}, 'fa02-durability': {'path': 'new'}}, []))
    found, _, rows = r.refresh_missing_proofs(tmp_path, {}, [])
    assert len(calls) == 1 and calls[0][-2:] == ['--suite', 'recovery']
    assert rows['crash']['status'] == rows['fa02-durability']['status'] == 'ADMITTED'
    assert found['crash'] == found['fa02-owner-death']


def test_timed_out_producer_not_admitted_and_independent_proof_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': ('fa10b-native-worker', 'source-preflight')})
    calls = []
    def execute(argv, **kwargs):
        calls.append(argv)
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(argv, kwargs['timeout'])
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(r, 'historical', lambda root: ({'fa10b-native-worker': {}, 'source-preflight': {}}, []))
    found, rejected, rows = r.refresh_missing_proofs(tmp_path, {}, [])
    assert len(calls) == 2 and 'fa10b-native-worker' not in found
    assert rows['fa10b-native-worker']['reason'] == 'PRODUCER_TIMEOUT_NO_RETRY'
    assert rows['source-preflight']['status'] == 'ADMITTED'


def test_stale_receipt_after_success_is_not_admitted(tmp_path, monkeypatch):
    key = 'source-preflight'
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': (key,)})
    monkeypatch.setattr(r, 'run_observed', lambda argv, **kw: subprocess.CompletedProcess(argv, 0))
    monkeypatch.setattr(r, 'historical', lambda root: ({key: {'matches_current_source': False}}, []))
    found, rejected, rows = r.refresh_missing_proofs(tmp_path, {}, [])
    assert key not in found and rows[key]['status'] == 'RECEIPT_NOT_ADMITTED'
    assert rejected == [{'key': key, 'reason': 'RECEIPT_NOT_ADMITTED'}]


def test_stale_consequential_receipt_never_replayed(tmp_path, monkeypatch):
    key = 'browser-work-cycle'
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': (key,)})
    monkeypatch.setattr(r, 'run_observed', lambda *a, **kw: pytest.fail('unauthorized replay'))
    found, _, rows = r.refresh_missing_proofs(tmp_path, {key: {'fresh': False}}, [])
    assert rows[key]['status'] == 'AUTHORIZATION_REQUIRED' and rows[key]['historical_only']
    assert found[key]['fresh'] is False


def test_certification_source_snapshot_tracks_bytes_not_dirty_count(tmp_path, monkeypatch):
    monkeypatch.setattr(r, 'source_identity', lambda root: {**SOURCE, 'clean': False, 'changed_entries': 1})
    path = tmp_path/'main_computer/revision_service/native_preparation.py'
    path.parent.mkdir(parents=True)
    path.write_text('x = 1\n')
    before = r.certification_source_snapshot(tmp_path)
    # Normal evidence outputs do not affect either source authority.
    put(tmp_path, 'runtime/reports/example.json', {'status': 'PASS'})
    put(tmp_path, 'release_reports/example.json', {'status': 'PASS'})
    after = r.certification_source_snapshot(tmp_path)
    assert r.certification_source_stability(before, after, after['identity'])['status'] == 'STABLE'
    path.write_text('x = 2\n')  # same size and same dirty-entry count
    after = r.certification_source_snapshot(tmp_path)
    stability = r.certification_source_stability(before, after, after['identity'])
    assert stability['status'] == 'CHANGED'
    assert stability['changed_paths'] == [path.relative_to(tmp_path).as_posix()]
    assert 'harness_files' not in stability['before'] and 'mcel_files' not in stability['after']


def test_certification_source_snapshot_detects_tools_and_mcel_site_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    files = ['tools/release_acceptance.py', 'runtime/websites/site/index.html']
    for name in files:
        path = tmp_path/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('old')
    before = r.certification_source_snapshot(tmp_path)
    for name in files:
        (tmp_path/name).write_text('new')
    after = r.certification_source_snapshot(tmp_path)
    stability = r.certification_source_stability(before, after, SOURCE)
    assert stability['changed_paths'] == sorted(files)


def test_source_instability_distinguishes_invalidated_pass_and_execution_failure(case, monkeypatch, capsys):
    from tools import release_application_gate, release_proof_provenance
    root, review, _ = case
    name = 'main_computer/revision_service/native_preparation.py'
    path = root/name
    path.parent.mkdir(parents=True)
    path.write_text('old')
    worker, requester, preflight = 'fa10b-native-worker', 'fa11-native-requester', 'source-preflight'
    other = 'fa07-pinky-policy'
    monkeypatch.setattr(r, 'source_identity', lambda root: {**SOURCE, 'clean': False})
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({}, []))
    def refresh(root, found, rejected, **kw):
        path.write_text('new')
        return {}, [{'key': k, 'reason': 'SCOPED_REPORT_NOT_VERIFIED'} for k in (worker, requester, other, preflight)], {
            worker: {'status': 'RECEIPT_NOT_ADMITTED', 'exit_code': 0},
            requester: {'status': 'RECEIPT_NOT_ADMITTED', 'exit_code': 0},
            other: {'status': 'RECEIPT_NOT_ADMITTED', 'exit_code': 0},
            preflight: {'status': 'EXECUTION_FAILED', 'exit_code': 1},
        }
    monkeypatch.setattr(r, 'refresh_missing_proofs', refresh)
    monkeypatch.setattr(release_proof_provenance, 'historic_core', lambda root, rejected: {
        worker: {'source_scope_comparison': {'blocking_paths': [name]}},
        other: {'source_scope_comparison': {'blocking_paths': ['unrelated.py']}},
        preflight: {'source_scope_comparison': {'blocking_paths': [name]}},
    })
    monkeypatch.setattr(release_application_gate, 'audit', lambda root, **kw: {'status': 'BLOCKED', 'reason': 'fixture', 'blockers': []})
    out = r.evaluate(root, review, revalidate=True, progress=True)
    assert out['status'] == 'NO_GO'
    assert out['candidate']['reason'] == out['next_action']['reason'] == 'SOURCE_CHANGED_DURING_CERTIFICATION'
    assert out['source_stability']['changed_paths'] == [name]
    assert out['source_stability']['source_invalidated_proofs'] == [worker]
    rows = out['proof_revalidation_execution']
    assert rows[worker]['status'] == 'SOURCE_INVALIDATED' and rows[worker]['exit_code'] == 0
    assert rows[requester]['status'] == rows[other]['status'] == 'RECEIPT_NOT_ADMITTED'
    assert rows[preflight]['status'] == 'EXECUTION_FAILED' and rows[preflight]['exit_code'] == 1
    assert len(out['rejected_historical_reports']) == 4
    assert 'SOURCE_INVALIDATED' in capsys.readouterr().out


def test_certification_detects_drift_after_refresh_before_final_decision(case, monkeypatch):
    from tools import release_application_gate
    root, review, _ = case
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({}, []))
    monkeypatch.setattr(r, 'refresh_missing_proofs', lambda root, found, rejected, **kw: (found, rejected, {}))
    def audit(root, **kw):
        (root/'pyproject.toml').write_text('[project]\nversion="0.1.0"\n# changed during application audit\n')
        return {'status': 'PASS', 'blockers': []}
    monkeypatch.setattr(release_application_gate, 'audit', audit)
    out = r.evaluate(root, review, revalidate=True)
    assert out['source_stability']['status'] == 'CHANGED'
    assert out['source_stability']['changed_paths'] == ['pyproject.toml']
    assert out['candidate']['prior_status'] == 'PASS'
    assert get(out, 'APPLICATIONS/authority-and-truth')['status'] == 'BLOCKED'
    assert out['gates']['APPLICATIONS']['status'] == 'BLOCKED'
    assert out['status'] == 'NO_GO'


def test_certification_source_capture_failure_is_not_stability(case, monkeypatch):
    from tools import release_application_gate, release_harness_source
    root, review, _ = case
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({}, []))
    monkeypatch.setattr(r, 'refresh_missing_proofs', lambda root, found, rejected, **kw: (found, rejected, {}))
    monkeypatch.setattr(release_application_gate, 'audit', lambda root, **kw: {'status': 'BLOCKED', 'reason': 'fixture', 'blockers': []})
    def fail(root, **kwargs):
        raise OSError('file changed during scan')
    monkeypatch.setattr(release_harness_source, 'scan', fail)
    out = r.evaluate(root, review, revalidate=True)
    assert out['source_stability']['status'] == 'UNVERIFIED'
    assert out['status'] == 'NO_GO' and out['next_action']['reason'] == 'SOURCE_STABILITY_UNVERIFIED'


def test_live_approval_rejects_source_drift_even_with_prior_exact_decision(case, monkeypatch):
    root, review, _ = case
    monkeypatch.setattr(r, 'SPECS', {'P0-01': [r.SPECS['P0-01'][-1]]})
    record(case, 'P0-01/quorum')
    obs = ({'fa01-quorum': case[2]}, [])
    expected = run(case, observations=obs)
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    monkeypatch.setattr(r, 'historical', lambda root, **kw: obs)
    stable = r.evaluate(root, review, approve=expected['decision_fingerprint'], reviewer='operator')
    assert stable['status'] == 'GO' and stable['source_stability']['status'] == 'STABLE'
    from tools import release_proof_provenance
    original = release_proof_provenance.historic_core
    def drift(root, rejected):
        result = original(root, rejected)
        (root/'pyproject.toml').write_text('[project]\nversion="0.1.0"\n# drift\n')
        return result
    monkeypatch.setattr(release_proof_provenance, 'historic_core', drift)
    out = r.evaluate(root, review, approve=expected['decision_fingerprint'], reviewer='operator')
    assert out['status'] == 'NO_GO' and out['approval']['status'] == 'NOT_RUN'
    assert out['candidate']['reason'] == 'SOURCE_CHANGED_DURING_CERTIFICATION'
    assert out['gates']['P0-01']['status'] == 'BLOCKED'


def test_stability_guard_never_builds_full_package_manifest(tmp_path, monkeypatch):
    from tools import release_diagnosis
    monkeypatch.setattr(r, 'source_identity', lambda root: {**SOURCE, 'clean': False})
    monkeypatch.setattr(release_diagnosis, 'build_source_manifest',
                        lambda root: pytest.fail('full package scan in stability guard'))
    (tmp_path/'pyproject.toml').write_text('source')
    huge = tmp_path/'nanojev'/'large.bin'
    huge.parent.mkdir()
    with huge.open('wb') as stream:
        stream.truncate(1024*1024*1024)
    messages = []
    before = r.certification_source_snapshot(tmp_path, progress=messages.append)
    after = r.certification_source_snapshot(tmp_path, progress=messages.append)
    assert r.certification_source_stability(before, after, after['identity'])['status'] == 'STABLE'
    assert set(before['harness_files']) == {'pyproject.toml'}
    assert any('MCEL source files=' in msg for msg in messages)
    assert any('Release-harness source files=' in msg for msg in messages)


def test_final_exact_candidate_recheck_detects_package_only_drift(case, monkeypatch):
    from tools import release_proof_provenance
    root, review, _ = case
    monkeypatch.setattr(r, 'SPECS', {'P0-01': [r.SPECS['P0-01'][-1]]})
    record(case, 'P0-01/quorum')
    obs = ({'fa01-quorum': case[2]}, [])
    expected = run(case, observations=obs)
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    monkeypatch.setattr(r, 'historical', lambda root, **kw: obs)
    original = release_proof_provenance.historic_core
    def drift(root, rejected):
        result = original(root, rejected)
        (root/'package-only.dat').write_bytes(b'new package input')
        return result
    monkeypatch.setattr(release_proof_provenance, 'historic_core', drift)
    out = r.evaluate(root, review, approve=expected['decision_fingerprint'], reviewer='operator')
    assert out['status'] == 'NO_GO' and out['approval']['status'] == 'NOT_RUN'
    assert out['source_stability']['changed_paths'] == []
    assert out['source_stability']['final_candidate_recheck']['status'] == 'BLOCKED'
    assert out['candidate']['reason'] == 'CANDIDATE_REVALIDATION_FAILED'


@pytest.mark.parametrize('mode,expected', [
    ('fresh', 'SOURCE_INVALIDATED'),
    ('stale', 'EXECUTION_FAILED'),
    ('failed-tests', 'EXECUTION_FAILED'),
    ('bad-provenance', 'EXECUTION_FAILED'),
])
def test_isolated_producer_source_drift_requires_fresh_valid_passing_tests(tmp_path, monkeypatch, mode, expected):
    from tools import fa06_fa08_acceptance as fa
    import os
    lane, key = 'maintenance', 'fa07-org-maintenance'
    changed = 'main_computer/example.py'
    before = {changed: 'a'*64}
    signer = 'tests.test_slh_organization_signer'
    cases = [{'module': signer, 'name': name, 'outcome': 'passed'}
             for name in sorted(fa.WITNESSES[lane])]
    cases.append({'module': 'tests.test_slh_financial_readiness', 'name': 'readiness', 'outcome': 'passed'})
    skips = fa.POSIX_ONLY if os.name == 'nt' else {fa.WINDOWS_ONLY}
    cases.extend({'module': signer, 'name': name, 'outcome': 'skipped' if name in skips else 'passed'}
                 for name in sorted(fa.POSIX_ONLY | {fa.WINDOWS_ONLY}))
    receipt = {'schema': fa.SCHEMA, 'lane': lane, 'scope': 'isolated-no-public-spending',
               'platform': os.name, 'status': 'BLOCKED', 'receipt_blocker': 'SOURCE_CHANGED_DURING_RUN',
               'source_manifest': before, 'source_fingerprint': fa.manifest_fingerprint(before),
               'source_fingerprint_after': fa.manifest_fingerprint({changed:'b'*64}),
               'changed_paths_during_run': [changed],
               'tests': {'targets': list(fa.SUITES[lane]), 'returncode': 0, 'cases': cases}}
    assert fa.cases_valid(receipt['tests'], lane, os.name)
    path = fa.BASE / (lane + '.json')
    if mode == 'stale':
        put(tmp_path, path, receipt)
    if mode == 'failed-tests':
        receipt['tests']['returncode'] = 1
    if mode == 'bad-provenance':
        receipt['source_fingerprint'] = 'f'*64
    def execute(argv, **kwargs):
        if mode != 'stale':
            put(tmp_path, path, receipt)
        return subprocess.CompletedProcess(argv, 2)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'G/a': (key,)})
    monkeypatch.setattr(r, 'historical', lambda root: ({key: {'path': 'not-admissible'}}, []))
    found, rejected, rows = r.refresh_missing_proofs(tmp_path, {}, [])
    assert key not in found
    assert rows[key]['status'] == expected and rows[key]['exit_code'] == 2
    assert rejected == [{'key': key, 'reason': expected}]
    if mode == 'fresh':
        assert rows[key]['execution_tests_passed'] is True
        assert rows[key]['invalidating_paths'] == [changed]
        stability = {'status': 'STABLE', 'reason': 'SOURCE_SNAPSHOTS_MATCH', 'changed_paths': []}
        affected = r.mark_source_invalidated_proofs({'proof_revalidation_execution': rows}, stability, lambda m: None)
        assert affected == {key}
        assert stability['status'] == 'CHANGED' and stability['changed_paths'] == [changed]
    else:
        assert 'execution_tests_passed' not in rows[key]


@pytest.mark.parametrize('mode,expected', [('certify', True), ('report-only', False), ('approval', False)])
def test_application_refresh_precedes_truth_and_is_certification_only(case, monkeypatch, mode, expected):
    from tools import release_application_gate as app_gate
    root, review, _ = case
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({}, []))
    monkeypatch.setattr(r, 'refresh_missing_proofs', lambda root, found, rejected, **kw: (found, rejected, {}))
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    events = []
    def refresh(root, **kw):
        events.append('refresh')
        return {'status': 'PASS', 'exit_code': 0}
    def audit(root, **kw):
        events.append('audit')
        return {'status': 'BLOCKED', 'reason': 'fixture', 'blockers': []}
    monkeypatch.setattr(app_gate, 'refresh_acceptance', refresh)
    monkeypatch.setattr(app_gate, 'audit', audit)
    out = r.evaluate(root, review, revalidate=expected, **({'approve': 'a'*64, 'reviewer': 'operator'} if mode == 'approval' else {}))
    assert events == (['refresh', 'audit'] if expected else ['audit'])
    assert ('application_acceptance_refresh' in out) is expected
    assert out['status'] == 'NO_GO'


@pytest.mark.parametrize('status', ['INCOMPLETE', 'BLOCKED', 'SOURCE_INVALIDATED'])
def test_failed_application_refresh_cannot_be_hidden_by_old_passing_truth(case, monkeypatch, status):
    from tools import release_application_gate as app_gate
    root, review, _ = case
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({}, []))
    monkeypatch.setattr(r, 'refresh_missing_proofs', lambda root, found, rejected, **kw: (found, rejected, {}))
    monkeypatch.setattr(r, 'source_identity', lambda root: SOURCE)
    monkeypatch.setattr(app_gate, 'refresh_acceptance', lambda root, **kw: {'status': status})
    monkeypatch.setattr(app_gate, 'audit', lambda root, **kw: {'status': 'PASS', 'blockers': []})
    out = r.evaluate(root, review, revalidate=True)
    app = get(out, 'APPLICATIONS/authority-and-truth')
    assert app['status'] == 'BLOCKED'
    assert {'code': 'APPLICATION_ACCEPTANCE_REFRESH_' + status} in app['blockers']
    assert out['status'] == 'NO_GO'


@pytest.mark.parametrize('freshness,expected', [('fresh', 'PASS'), ('stale', 'BLOCKED'), ('unknown', 'BLOCKED')])
def test_release_application_audit_uses_canonical_report_and_enforces_freshness(tmp_path, monkeypatch, freshness, expected):
    from tools import release_application_gate as app_gate, mcel_requirements_registry
    from main_computer import mcel_application_authority, mcel_truth_audit
    monkeypatch.setattr(mcel_application_authority, 'audit', lambda *a, **kw: {})
    monkeypatch.setattr(mcel_requirements_registry, 'build_registry', lambda *a: {})
    monkeypatch.setattr(mcel_requirements_registry, 'build_lab_payload', lambda *a: {})
    monkeypatch.setattr(app_gate, 'assess', lambda *a: {'status': 'PASS', 'blockers': []})
    def truth(args, **kw):
        assert args.release_gate and not args.latest_runtime_evidence and args.no_write
        assert not args.latest_acceptance_evidence
        return {'evidenceInputs': {'acceptance': {'freshness': {'status': freshness}},
                                   'runtime': {'sha256': 'must-not-bind-flog'}}}
    monkeypatch.setattr(mcel_truth_audit, 'run_audit', truth)
    result = app_gate.audit(tmp_path)
    assert result['status'] == expected
    assert set(result['evidence_inputs']) == {'acceptance'}
    assert ({'code': 'CANONICAL_ACCEPTANCE_NOT_FRESH'} in result['blockers']) is (expected == 'BLOCKED')


@pytest.mark.parametrize('code,status', [(0, 'PASS'), (1, 'INCOMPLETE'), (2, 'BLOCKED'), (3, 'SOURCE_INVALIDATED')])
def test_application_refresh_calls_only_existing_runner(tmp_path, monkeypatch, code, status):
    from tools import release_application_gate as app_gate
    from main_computer import mcel_acceptance_runner as runner
    put(tmp_path, 'main_computer/mcel_acceptance_runner.py', {})
    path = runner.DEFAULT_OUTPUT_DIR / 'mcel-acceptance-report.json'
    put(tmp_path, path, {'summary': {'pytestExecutionCount': 4}})
    def main(args, *, diagnostic_path):
        assert args == ['--repo-root', str(tmp_path), '--refresh', '--check']
        if code != 2:
            put(tmp_path, diagnostic_path.relative_to(tmp_path), {'schema': runner.DIAGNOSTIC_SCHEMA, 'certificationEvidence': False, 'results': [{'stdout': 'traceback'}]})
        return code
    monkeypatch.setattr(runner, 'main', main)
    result = app_gate.refresh_acceptance(tmp_path)
    assert result['status'] == status and result['exit_code'] == code
    assert ('summary' in result) is (code in (0, 1))
    if code != 2:
        assert result['diagnostic']['results'][0]['stdout'] == 'traceback'
        assert (tmp_path / result['diagnostic_path']).is_file()
    else:
        assert result['diagnostic_unavailable'] is True


@pytest.mark.parametrize('ident',['PACKAGE/clean-install','PACKAGE/upgrade-rollback'])
def test_installation_fixtures_cannot_certify_installed_candidate(case,ident):
    root,_,summary=case
    detail=put(root,'runtime/reports/fixture-detail.json',{'status':'PASS'})
    proof={**summary,'detail_path':detail['path'],'detail_sha256':detail['sha256'],
           'matches_current_source':True,'scope':'disposable-windows-installation-fixtures'}
    obs=({'install-release-fixtures':proof},[])
    record(case,ident,evidence=[summary,detail])
    assert get(run(case,observations=obs),ident)['reason']=='EXACT_INSTALLED_CANDIDATE_EVIDENCE_REQUIRED'
    proof['matches_current_source']=False
    assert get(run(case,observations=obs),ident)['reason']=='CANDIDATE_PROVENANCE_UNVERIFIED'


# F3F2: explicit operator policy. No fabricated acceptance receipts.
def _dispensation_fixture():
    from tools.release_application_gate import NON_MCEL_DISPENSATIONS_010
    apps = [{'appId': app, 'declaredMount': 'overview' if app == 'desktop' else 'legacy',
             'routeEvidence': {'legacyOrOverviewObserved': True},
             'surface': {'registryState': 'legacy', 'conformanceRequired': False}
             if app in {'ai-control', 'astrometric', 'conductor', 'webgl'} else None,
             'acceptanceBindings': []} for app in sorted(NON_MCEL_DISPENSATIONS_010)]
    apps.append({'appId': 'worker', 'declaredMount': 'semantic',
                 'routeEvidence': {'active': True}, 'acceptanceBindings': ['worker.binding']})
    rows = [
        {'appId': a['appId'], 'enforcement': {'blocking': False},
         'claims': {'acceptanceProven': a['appId'] == 'worker'}}
        for a in apps if a['appId'] in {'ai-control', 'astrometric', 'conductor', 'webgl', 'worker'}]
    authority = {'status': 'PASS', 'applications': apps, 'canonicalCount': len(apps)}
    truth = {'apps': rows, 'summary': {'status': 'pass', 'blockingAppCount': 0},
             'configuration': {**dict.fromkeys(('releaseGate', 'check', 'requireAcceptance',
                 'requireRepositoryMatch'), True), 'releaseRuntimePolicy': 'flog-excluded',
                 'requireFreshRuntime': False}}
    requirements = {'valid': True, 'strict_schema_ready': True,
                    'app_contracts': {'worker': {'contract_complete': True}}}
    return authority, truth, requirements


def test_release_010_seven_non_mcel_dispensations_preserve_inventory():
    from tools.release_application_gate import assess
    authority, truth, requirements = _dispensation_fixture()
    result = assess(authority, truth, requirements)
    assert result['status'] == 'PASS'
    assert result['canonical_applications'] == sorted(a['appId'] for a in authority['applications'])
    assert {d['appId'] for d in result['non_mcel_dispensations']} == {
        'ai-control', 'astrometric', 'conductor', 'webgl', 'browser', 'desktop', 'game-editor'}
    for row in result['non_mcel_dispensations']:
        assert row['releaseVersion'] == '0.1.0'
        assert row['status'] == 'MCEL_MIGRATION_PENDING'
        assert row['functional_acceptance_proven_by_dispensation'] is False
        assert row['authority_and_general_release_requirements_retained'] is True
    assert result['retired_applications'] == []


@pytest.mark.parametrize('change', ['semantic', 'rollback', 'conformance', 'binding', 'package-binding', 'unresolved-route'])
def test_release_dispensation_expires_or_refuses_changed_authority(change):
    from tools.release_application_gate import assess
    authority, truth, requirements = _dispensation_fixture()
    app = next(a for a in authority['applications'] if a['appId'] == 'conductor')
    if change == 'semantic':
        app.update(declaredMount='semantic', routeEvidence={'active': True, 'target': 'conductor'})
    elif change == 'rollback':
        app['routeEvidence'].update(target='conductor', active=False)
    elif change == 'conformance':
        app['surface']['conformanceRequired'] = True
    elif change == 'binding':
        app['acceptanceBindings'] = ['conductor.binding']
    elif change == 'package-binding':
        app['package'] = {'acceptanceBindings': ['conductor.binding']}
    else:
        app['routeEvidence']['legacyOrOverviewObserved'] = False
    result = assess(authority, truth, requirements)
    assert result['status'] == 'BLOCKED'
    assert 'conductor' not in {d['appId'] for d in result['non_mcel_dispensations']}
    assert {'code': 'APPLICATION_ACCEPTANCE_NOT_PROVEN', 'appId': 'conductor'} in result['blockers']


@pytest.mark.parametrize('defect,code', [
    ('authority', 'APPLICATION_AUTHORITY_FAILED'),
    ('truth', 'MCEL_TRUTH_GATE_FAILED'),
    ('dispensated-truth', 'APPLICATION_TRUTH_BLOCKED'),
    ('registry', 'REQUIREMENTS_REGISTRY_NOT_STRICT_READY'),
    ('worker', 'APPLICATION_ACCEPTANCE_NOT_PROVEN'),
    ('unknown-app', 'CANONICAL_APPLICATION_MISSING_TRUTH'),
    ('space-captain', 'CANONICAL_APPLICATION_MISSING_TRUTH'),
])
def test_release_dispensation_does_not_waive_other_failures(defect, code):
    from tools.release_application_gate import assess
    authority, truth, requirements = _dispensation_fixture()
    if defect == 'authority':
        authority.update(status='FAIL', findingCounts={'error': 1})
    elif defect == 'truth':
        truth['auditLevelReasons'] = [{'code': 'audit-evidence-repository-mismatch'}]
    elif defect == 'dispensated-truth':
        next(a for a in truth['apps'] if a['appId'] == 'conductor')['enforcement']['blocking'] = True
        truth['summary'].update(status='fail', blockingAppCount=1)
    elif defect == 'registry':
        requirements['strict_schema_ready'] = False
    elif defect == 'worker':
        next(a for a in truth['apps'] if a['appId'] == 'worker')['claims']['acceptanceProven'] = False
    else:
        authority['applications'].append({'appId': defect, 'declaredMount': 'legacy',
                                          'routeEvidence': {'legacyOrOverviewObserved': True}})
        authority['canonicalCount'] += 1
    result = assess(authority, truth, requirements)
    assert result['status'] == 'BLOCKED'
    assert code in {b['code'] for b in result['blockers']}
    assert len(result['non_mcel_dispensations']) == 7


def test_non_mcel_dispensations_do_not_carry_to_another_release():
    from tools.release_application_gate import assess
    result = assess(*_dispensation_fixture(), release_version='0.2.0')
    assert result['status'] == 'BLOCKED'
    assert result['non_mcel_dispensations'] == []


@pytest.mark.parametrize('clean', [False, True])
def test_rehearsal_executes_safe_refresh_without_candidate_and_preserves_release_files(case, monkeypatch, capsys, clean):
    from tools import release_application_gate as apps, release_proof_provenance as proofs
    root, review, evidence = case
    monkeypatch.setattr(r, 'ROOT', root)
    monkeypatch.setattr(r, 'source_identity', lambda root: {**SOURCE, 'clean': clean, 'changed_entries': int(not clean)})
    # A valid candidate/review must not turn a rehearsal into certification.
    put(root, r.BASE/'review.json', review)
    put(root, r.BASE/'report.json', {'status': 'previous-certification'})
    put(root, r.BASE/'review.template.json', {'status': 'previous-template'})
    original = {name: (root/r.BASE/name).read_bytes() for name in ('report.json', 'review.json', 'review.template.json')}
    worker = 'fa10b-native-worker'
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'P0-10/wallet-msk': (worker,)})
    discoveries = iter([({}, []), ({worker: evidence}, [])])
    monkeypatch.setattr(r, 'historical', lambda root, **kw: next(discoveries))
    calls = []
    def execute(argv, **kw):
        calls.append(argv[2:]); return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(apps, 'refresh_acceptance', lambda root, **kw: {'status': 'PASS'})
    monkeypatch.setattr(apps, 'audit', lambda root, **kw: {'status': 'PASS', 'blockers': []})
    def forbidden(*a, **kw):
        pytest.fail('Rehearsal must not validate a release candidate or review')
    monkeypatch.setattr(r, 'candidate', forbidden)
    monkeypatch.setattr(r, 'reviewed', forbidden)
    assert r.main(['--version', r.VERSION, '--certify', '--dry-run']) == 0
    out = r.obj(root/r.BASE/'rehearsal.json')
    assert calls == [proofs.SAFE_REFRESH[worker][1:]]
    assert out['schema'] == r.REHEARSAL_SCHEMA and out['mode'] == 'dry-run'
    assert out['status'] == 'REHEARSAL_COMPLETE' and out['decision_fingerprint'] is None
    assert out['approval']['status'] == 'NOT_RUN' and out['candidate']['reason'] == 'REHEARSAL_ONLY_NO_CANDIDATE'
    assert out['source']['clean'] is clean and out['source_stability']['status'] == 'STABLE'
    assert out['proof_revalidation_execution'][worker]['status'] == 'ADMITTED'
    assert out['rehearsal']['application_status'] == 'PASS'
    assert out['rehearsal']['scoped_evidence_available'] == 1
    assert out['rehearsal']['release_approval_permitted'] is False
    assert get(out, 'APPLICATIONS/authority-and-truth')['status'] == 'BLOCKED'
    assert get(out, 'P0-10/wallet-msk')['status'] == 'BLOCKED'
    assert all((root/r.BASE/name).read_bytes() == data for name, data in original.items())
    output = capsys.readouterr().out
    assert 'RELEASE_REHEARSAL REHEARSAL_COMPLETE' in output
    assert output.splitlines()[-1] == str((root/r.BASE/'rehearsal.json').resolve())


@pytest.mark.parametrize('extra', [
    ['--report-only'], ['--write-review-template'], ['--review', 'some.json'],
    ['--approve-release', 'a'*64, '--reviewer', 'operator'], ['--reviewer', 'operator'],
    ['--authorize-testnet-org-signing'],
])
def test_rehearsal_refuses_candidate_and_mutation_options(extra, monkeypatch):
    monkeypatch.setattr(r, 'evaluate', lambda *a, **kw: pytest.fail('Must reject before execution'))
    with pytest.raises(SystemExit) as exc:
        r.main(['--version', r.VERSION, '--certify', '--dry-run', *extra])
    assert exc.value.code == 2


def test_rehearsal_requires_certify():
    with pytest.raises(SystemExit) as exc:
        r.main(['--version', r.VERSION, '--dry-run'])
    assert exc.value.code == 2


@pytest.mark.parametrize('options', [{}, {'revalidate': True, 'approve': 'a'*64},
                                    {'revalidate': True, 'reviewer': 'operator'},
                                    {'revalidate': True, 'authorize_testnet_org_signing': True}])
def test_rehearsal_evaluator_refuses_invalid_modes(tmp_path, options):
    with pytest.raises(ValueError, match='REHEARSAL_REQUIRES_SAFE_EXECUTION'):
        r.evaluate(tmp_path, {}, dry_run=True, **options)


def test_rehearsal_distinguishes_failed_refresh_and_manual_proofs(case, monkeypatch):
    from tools import release_application_gate as apps
    root, review, evidence = case
    worker, requester, signing, paid = 'fa10b-native-worker', 'fa11-native-requester', 'fa07-testnet-readiness', 'R03A'
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'P0-10/wallet-msk': (worker, requester, signing, paid)})
    monkeypatch.setattr(r, 'source_identity', lambda root: {**SOURCE, 'clean': False})
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({requester: evidence}, []))
    calls = []
    def execute(argv, **kw):
        calls.append(argv); return subprocess.CompletedProcess(argv, 2)
    monkeypatch.setattr(r, 'run_observed', execute)
    monkeypatch.setattr(apps, 'refresh_acceptance', lambda root, **kw: {'status': 'INCOMPLETE'})
    monkeypatch.setattr(apps, 'audit', lambda root, **kw: {'status': 'PASS', 'blockers': []})
    out = r.evaluate(root, review, revalidate=True, dry_run=True)
    assert len(calls) == 1
    summary = out['rehearsal']
    assert out['status'] == 'REHEARSAL_INCOMPLETE'
    assert summary['pending_proof_keys'] == sorted([worker, signing, paid])
    assert summary['unsuccessful_refresh_keys'] == [worker]
    assert summary['manual_proof_keys'] == sorted([signing, paid])
    assert summary['scoped_evidence_available'] == 1
    assert summary['proof_breakdown']['available'] == 1
    assert summary['proof_breakdown']['pending'] == 3
    assert sum(g['count'] for g in summary['proof_breakdown']['categories']) == 3
    assert summary['application_status'] == 'BLOCKED'
    assert {'code': 'APPLICATION_ACCEPTANCE_REFRESH_INCOMPLETE'} in summary['application_blockers']
    assert out['next_action']['reason'] == 'REHEARSAL_PROOF_REFRESH_INCOMPLETE'
    assert out['decision_fingerprint'] is None


@pytest.mark.parametrize('unavailable', [False, True])
def test_rehearsal_reports_unstable_or_unavailable_source_and_continues(case, monkeypatch, capsys, unavailable):
    from tools import release_application_gate as apps
    root, review, _ = case
    monkeypatch.setattr(r, 'source_identity', lambda root: {**SOURCE, 'clean': False})
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({}, []))
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {})
    if unavailable:
        monkeypatch.setattr(r, 'certification_source_snapshot', lambda *a, **kw: {'identity': SOURCE, 'error_class': 'OSError'})
    executed = []
    def refresh(root, found, rejected, **kw):
        executed.append('proofs')
        (root/'pyproject.toml').write_text('changed', encoding='utf-8')
        return found, rejected, {}
    monkeypatch.setattr(r, 'refresh_missing_proofs', refresh)
    monkeypatch.setattr(apps, 'refresh_acceptance', lambda root, **kw: executed.append('apps') or {'status': 'PASS'})
    monkeypatch.setattr(apps, 'audit', lambda root, **kw: {'status': 'PASS', 'blockers': []})
    monkeypatch.setattr(r, 'ROOT', root)
    assert r.main(['--version', r.VERSION, '--certify', '--dry-run']) == 1
    out = r.obj(root/r.BASE/'rehearsal.json')
    assert capsys.readouterr().out.splitlines()[-1] == str((root/r.BASE/'rehearsal.json').resolve())
    assert executed == ['proofs', 'apps']
    assert out['rehearsal']['execution_completed'] is True
    assert out['source_stability']['status'] == ('UNVERIFIED' if unavailable else 'CHANGED')
    assert out['status'] == 'REHEARSAL_INCOMPLETE' and out['decision_fingerprint'] is None
    assert out['rehearsal']['application_status'] == 'SOURCE_UNVERIFIED'
    assert out['next_action']['reason'] == out['source_stability']['reason']


def test_rehearsal_retains_nonpassing_application_contract_despite_source_drift(case, monkeypatch, capsys):
    from tools import release_application_gate as apps
    root, review, _ = case
    monkeypatch.setattr(r, 'source_identity', lambda root: {**SOURCE, 'clean': False})
    monkeypatch.setattr(r, 'historical', lambda root, **kw: ({}, []))
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {})
    def refresh(root, found, rejected, **kw):
        (root/'pyproject.toml').write_text('changed', encoding='utf-8')
        return found, rejected, {}
    monkeypatch.setattr(r, 'refresh_missing_proofs', refresh)
    failed = {'appId': 'file-explorer', 'contractId': 'file-explorer.acceptance.read-only-browse-preview',
              'enforceable': True, 'status': 'fail', 'reason': 'bound tests failed',
              'stdout': 'FAILED test_demo.py::test_preview - AssertionError', 'stderr': 'diagnostic',
              'command': ['python', '-m', 'pytest', 'test_demo.py'], 'returnCode': 1}
    diagnostic = {'summary': {'passedContractCount': 1, 'enforceableContractCount': 2},
                  'results': [{'appId': 'file-explorer', 'contracts': [failed]}]}
    monkeypatch.setattr(apps, 'refresh_acceptance', lambda root, **kw: {'status': 'SOURCE_INVALIDATED', 'diagnostic': diagnostic})
    monkeypatch.setattr(apps, 'audit', lambda root, **kw: {'status': 'PASS', 'blockers': []})
    monkeypatch.setattr(r, 'ROOT', root)
    assert r.main(['--version', r.VERSION, '--certify', '--dry-run']) == 1
    out = r.obj(root/r.BASE/'rehearsal.json')
    assert out['application_acceptance_refresh']['diagnostic'] == diagnostic
    assert out['rehearsal']['application_nonpassing_contracts'][0]['contractId'] == failed['contractId']
    assert out['rehearsal']['application_functional_summary'] == diagnostic['summary']
    assert out['rehearsal']['application_status'] == 'SOURCE_UNVERIFIED'
    console = capsys.readouterr().out
    assert 'RELEASE_REHEARSAL APPLICATION_CONTRACT file-explorer.acceptance.read-only-browse-preview fail' in console
    assert console.splitlines()[-1] == str((root/r.BASE/'rehearsal.json').resolve())
    assert out['decision_fingerprint'] is None


def test_rehearsal_proof_breakdown_distinguishes_tests_and_admission():
    historical = 'HISTORICAL_VALID_CURRENT_SCOPE_UNVERIFIED'
    missing = 'EVIDENCE_MISSING_OR_INVALID'
    keys = ['fa06-requester-isolated', 'install-release-fixtures', 'source-preflight',
            'browser-work-cycle', 'failed-test', 'failed-producer', 'unknown-source',
            'successful-rejected', 'missing-manual', 'unknown-receipt']
    plan = {k: {'state': historical if k == 'browser-work-cycle' else missing,
                'criteria': ['P0-11/enforcement']} for k in keys}
    plan['browser-work-cycle'].update(authorization_required='paid browser work', financial_replay_authorized=False)
    plan['already-available'] = {'state': 'HISTORICAL_VALID_CANDIDATE_PROVENANCE_REQUIRED'}
    def receipt(*outcomes):
        return [{'path': 'receipt.json', 'observed': {'tests': {'returncode': 0,
                    'cases': [{'outcome': o} for o in outcomes]}}}]
    preflight = {'steps': [{'name': 'release-critical-tests', 'stdout': '411 passed, 1 skipped, 2 warnings in 108.67s (0:01:48)\n'}]}
    execution = {
        keys[0]: {'status': 'SOURCE_INVALIDATED', 'exit_code': 0, 'invalidating_paths': ['tests/changed.py'],
                  'producer_receipts': receipt('passed', 'passed', 'skipped')},
        keys[1]: {'status': 'SOURCE_INVALIDATED', 'exit_code': 1, 'execution_tests_passed': True,
                  'producer_receipts': [{'observed': {'passed': 243, 'failures': [], 'skipped': [], 'total': 243}}]},
        keys[2]: {'status': 'RECEIPT_NOT_ADMITTED', 'execution_tests_passed': True,
                  'source_baseline_error': 'SOURCE_SCAN_TIME_LIMIT', 'source_final_error': 'SOURCE_BYTE_LIMIT',
                  'producer_receipts': [{'observed': {'preflight_diagnostic': preflight}}, {'observed': preflight}]},
        keys[3]: {'status': 'AUTHORIZATION_REQUIRED'},
        keys[4]: {'status': 'SOURCE_INVALIDATED', 'execution_tests_passed': True, 'producer_receipts': receipt('passed', 'failure', 'error')},
        keys[5]: {'status': 'EXECUTION_FAILED', 'exit_code': 2},
        keys[6]: {'status': 'SOURCE_INVALIDATED', 'exit_code': 0},
        keys[7]: {'status': 'RECEIPT_NOT_ADMITTED', 'exit_code': 0, 'producer_receipts': receipt('passed')},
        keys[8]: {'status': 'NO_AUTOMATIC_PRODUCER'},
        keys[9]: {'status': 'RECEIPT_NOT_ADMITTED', 'exit_code': 0, 'producer_receipts': [{'observed': None}]},
    }
    b = r.rehearsal_proof_breakdown(plan, execution, keys)
    groups = {g['category']: g for g in b['categories']}
    assert (b['total'], b['available'], b['pending']) == (11, 1, 10)
    assert sum(g['count'] for g in groups.values()) == 10
    assert sorted(p['proof_key'] for g in groups.values() for p in g['proofs']) == sorted(keys)
    assert groups['source_invalidated_functional_pass']['count'] == 2
    assert groups['source_invalidated_functional_pass']['proofs'][0]['test_counts'] == {'passed': 2, 'failed': 0, 'errors': 0, 'skipped': 1}
    assert groups['source_preflight_inventory']['proofs'][0]['test_counts']['passed'] == 411
    assert groups['source_preflight_inventory']['proofs'][0]['test_counts']['skipped'] == 1
    assert groups['historical_evidence_qualification']['proofs'][0]['financial_replay_authorized'] is False
    assert groups['observed_test_failure']['proofs'][0]['test_counts']['failed'] == 1
    assert groups['observed_test_failure']['proofs'][0]['test_counts']['errors'] == 1
    assert groups['producer_execution_failed']['proofs'][0]['functional_result'] == 'UNVERIFIED'
    assert groups['source_invalidated_unverified']['proofs'][0]['test_counts'] is None
    assert groups['functional_pass_evidence_blocked']['count'] == 1
    assert groups['manual_evidence_required']['count'] == 1
    assert groups['other_evidence_gap']['count'] == 1


def test_rehearsal_breakdown_empty_and_conflicting_observations():
    assert r.rehearsal_proof_breakdown({}, {}, [])['available_percent'] is None
    row = {'producer_receipts': [{'observed': {'tests': {'cases': [{'outcome': 'passed'}]}}},
                                 {'observed': {'tests': {'cases': [{'outcome': 'failure'}]}}}]}
    assert r._observed_proof_tests('x', row) is None


@pytest.mark.parametrize('key', ['fa10b-native-worker','fa11-native-requester','fa07-pinky-policy','source-preflight','install-release-fixtures'])
def test_proof_validation_reports_exact_existing_validator_result(key):
    scope = {'equivalent':False, 'changed_paths':['a.py','b.py'], 'blocking_paths':['a.py'],
             'scope_exemptions':{'b.py':'REVIEWED_LEAF'}, 'reason':'RELEVANT_OR_UNCLASSIFIED_SOURCE_CHANGED'}
    item = {'path':'runtime/reports/report.json', 'sha256':'a'*64,
            'source_provenance':'ORIGINAL_MANIFEST_VERIFIED', 'matches_current_source':False,
            'source_scope_comparison':scope}
    result = r.proof_receipt_validation(key, {key:item}, [])
    assert result['status'] == 'SCOPE_BLOCKED'
    assert result['validator_result'] == item
    assert result['reason'] == scope['reason'] and result['certification_evidence'] is False
    rejected = [{'key':key,'path':item['path'],'reason':'SCOPED_REPORT_NOT_VERIFIED','detail_reason':'MISSING_REQUIRED_WITNESS'}]
    result = r.proof_receipt_validation(key, {}, rejected)
    assert result['status'] == 'REJECTED' and result['reason'] == 'MISSING_REQUIRED_WITNESS'
    assert result['rejected_receipts'] == rejected
    assert r.proof_receipt_validation(key, {}, [])['status'] == 'MISSING'


def test_rehearsal_breakdown_carries_receipt_validation():
    key = 'install-release-fixtures'
    validation = {'status':'SCOPE_BLOCKED','reason':'RELEVANT_OR_UNCLASSIFIED_SOURCE_CHANGED',
                  'validator_result':{'source_scope_comparison':{'blocking_paths':['installer.py']}}}
    plan = {key:{'state':'HISTORICAL_VALID_CURRENT_SCOPE_UNVERIFIED', 'blocking_paths':['installer.py']}}
    execution = {key:{'status':'RECEIPT_NOT_ADMITTED','execution_tests_passed':True,
                      'reason':validation['reason'],'receipt_validation':validation,
                      'receipt_validation_after_producer':{'status':'VALID'}}}
    entry = r.rehearsal_proof_breakdown(plan, execution, [key])['categories'][0]['proofs'][0]
    assert entry['receipt_validation'] == validation
    assert entry['receipt_validation_after_producer'] == {'status':'VALID'}
    assert entry['functional_result'] == 'PASS'


def test_preflight_drift_reaches_producer_diagnostic_and_breakdown(tmp_path, monkeypatch):
    from tools import release_diagnosis as d
    (tmp_path/'a.py').write_text('before')
    def run(step, **kwargs):
        (tmp_path/'a.py').write_text('after')
        return d.StepResult(step.name, step.command, 0, '', '', .01)
    monkeypatch.setattr(d, 'run_step', run)
    report = d.run_preflight(tmp_path, bind_source=True)
    path = d.write_release_evidence_report(tmp_path, report)
    key = 'source-preflight'
    diag = r.producer_diagnostic(tmp_path, key, set())
    assert diag['reason'] == 'SOURCE_PREFLIGHT_MANIFEST_CHANGED'
    assert diag['source_manifest_drift']['modified_paths'] == ['a.py']
    obs = r.receipt_observations(tmp_path, key, {})
    assert next(x for x in obs if x['path'] == path.relative_to(tmp_path).as_posix())['observed']['source_manifest_drift'] == diag['source_manifest_drift']
    breakdown = r.rehearsal_proof_breakdown({key:{'state':'EVIDENCE_MISSING_OR_INVALID'}}, {key:diag}, [key])
    group = breakdown['categories'][0]
    assert group['category'] == 'source_invalidated_functional_pass'
    assert group['proofs'][0]['source_manifest_drift'] == diag['source_manifest_drift']
