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
    assert get(out,'PACKAGE/clean-install')['reason']=='SUBSTANTIVE_CERTIFICATION_VALIDATOR_REQUIRED'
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
    assert 'FUNCTIONAL_ACCEPTANCE' in capsys.readouterr().out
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
def test_unimplemented_certificate_validators_fail_closed(case,ident):
    record(case,ident)
    assert get(run(case),ident)['reason']=='SUBSTANTIVE_CERTIFICATION_VALIDATOR_REQUIRED'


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
    assert r.main(['--version', r.VERSION, '--certify']) == 1
    output = capsys.readouterr().out
    assert 'WRITE REPORT BEGIN' in output and 'WRITE REPORT END' in output
    assert r.obj(root/r.BASE/'report.json')['status'] == 'NO_GO'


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
