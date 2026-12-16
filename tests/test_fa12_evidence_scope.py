from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from tools import fa12_evidence_scope as scope, fa06_fa08_acceptance as fa
from tools import mcel_worker_live_functional_acceptance as live
from tools import release_acceptance as release


def test_unrelated_drift_and_exact_policy_transition(monkeypatch,tmp_path):
    old={'main_computer/requester_spend_guard.py':'a'*64,
         'main_computer/mcel_email_managed_servers.py':'b'*64,
         'main_computer/mcel_onlyoffice_application.py':'c'*64}
    old.update({p:v[0] for p,v in scope.TRANSITIONS.items()})
    current={**old,'main_computer/mcel_email_managed_servers.py':'d'*64,
             'main_computer/mcel_onlyoffice_application.py':'e'*64,
             'main_computer/mcel_email_task_lease.py':'f'*64}
    current.update({p:v[1] for p,v in scope.TRANSITIONS.items()})
    digest=fa.manifest_fingerprint(old)
    row={'status':'PASS','source_manifest':old,'source_fingerprint':digest,'source_fingerprint_after':digest}
    original=deepcopy(row)
    assert scope.receipt_matches(row,current,require_after=True)
    assert len(scope.comparison(old,current)['scope_exemptions'])==6
    monkeypatch.setattr(fa,'source_manifest',lambda root:current)
    assert fa.source_matches(tmp_path,row)
    assert row==original
    assert not scope.receipt_matches({**row,'source_fingerprint_after':'0'*64},current,require_after=True)
    assert not scope.receipt_matches({**row,'source_fingerprint':'0'*64},current)
    assert not scope.receipt_matches({**row,'status':'BLOCKED'},current)
    for path in ('main_computer/requester_spend_guard.py','main_computer/viewport_route_dispatch.py','main_computer/new.py','tools/fa10b_native_worker.py'):
        assert not scope.receipt_matches(row,{**current,path:'0'*64},require_after=True)


def test_historical_browser_does_not_grant_candidate_freshness(tmp_path,monkeypatch):
    from test_mcel_worker_live_functional_acceptance import campaign_fixture
    from tools import worker_consolidated_acceptance as consolidated
    monkeypatch.setattr(consolidated,'discover',lambda root: ({},[]))
    monkeypatch.setattr(live,'fingerprint',lambda:'b'*64)
    report=live.new_report(live.DEFAULT_URL,'run','work-cycle')
    when=datetime.now(timezone.utc)-timedelta(days=3)
    report.update(source_fingerprint='a'*64,generatedAt=when.isoformat())
    report['gates']['work-cycle']={'status':'PASS','evidence':'live-work-cycle-evidence.json','lastVerifiedStage':'workerDelivered'}
    path=tmp_path/'runtime/reports/mcel-worker-live-functional/report.json'
    live.save(report,path)
    detail=campaign_fixture();detail['verifiedAt']=(when+timedelta(minutes=1)).isoformat()
    live.save(detail,path.parent/'live-work-cycle-evidence.json')
    assert not live.verify_marketplace_campaign(detail)
    assert live.verify_marketplace_campaign(detail,historical=True)
    found,_=release.historical(tmp_path,include_release=False)
    assert found['browser-work-cycle']['matches_current_source'] is False
    assert found['browser-work-cycle']['source_fingerprint']=='a'*64
    cert_history=release.historical(tmp_path,include_release=True)[0]
    assert {'browser-work-cycle','fa05-wallet-msk','fa05-offer-registration'} <= cert_history.keys()
    assert cert_history['browser-work-cycle']['matches_current_source'] is False
    assert cert_history['browser-work-cycle']['disposition']=='HISTORICAL_SCOPED_ONLY'
    detail['proofs']['workerWithdrawn']=False
    live.save(detail,path.parent/'live-work-cycle-evidence.json')
    assert 'browser-work-cycle' not in release.historical(tmp_path,include_release=False)[0]


def test_historical_browser_still_rejects_future_and_failed_cleanup():
    from test_mcel_worker_live_functional_acceptance import campaign_fixture
    detail=campaign_fixture();detail['verifiedAt']=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
    assert not live.verify_marketplace_campaign(detail,historical=True)
    detail=campaign_fixture();detail['cleanupOk']=False
    assert not live.verify_marketplace_campaign(detail,historical=True)


def test_certification_consumer_revisions_do_not_invalidate_financial_scope():
    old = {'main_computer/requester_spend_guard.py':'a'*64,
           'main_computer/mcel_acceptance_runner.py':'b'*64,
           'main_computer/mcel_truth_audit.py':'c'*64}
    current = {**old, 'main_computer/mcel_acceptance_runner.py':'d'*64,
               'main_computer/mcel_truth_audit.py':'e'*64}
    digest = fa.manifest_fingerprint(old)
    receipt = {'status':'PASS','source_manifest':old,'source_fingerprint':digest,
               'source_fingerprint_after':digest}
    result = scope.comparison(old,current)
    assert result['equivalent']
    assert set(result['scope_exemptions'].values()) == {'UNRELATED_CERTIFICATION_CONSUMER_REVISION'}
    assert scope.receipt_matches(receipt,current,require_after=True)
    for path in ('main_computer/requester_spend_guard.py','main_computer/mcel_application_authority.py',
                 'main_computer/viewport_server.py','main_computer/worker_live_session.py'):
        assert not scope.receipt_matches(receipt,{**current,path:'f'*64},require_after=True)
    for path in scope.CERTIFICATION_ONLY_LEAVES:
        assert not scope.receipt_matches(receipt,{k:v for k,v in current.items() if k != path},require_after=True)
