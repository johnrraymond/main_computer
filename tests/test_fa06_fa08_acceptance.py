from pathlib import Path
from types import SimpleNamespace
import threading

import pytest

from tools import fa06_fa08_acceptance as fa


def test_uncertain_hold_reconciles_after_reopen(tmp_path):
    from main_computer.requester_spend_guard import RequesterSpendLedger, RequesterSpendDenied, requester_policy
    from main_computer.credit_units import CREDIT_WEI_PER_CREDIT as W
    path = tmp_path/'ledger.sqlite'
    policy = requester_policy({'remoteEnabled':True,'remoteMode':'auto-when-busy',
                                'remoteAskBeforeSpend':False,'remoteDailyLimit':1})
    ledger = RequesterSpendLedger(path)
    ledger.reserve(request_id='uncertain', digest='digest', policy=policy, required_wei=W*3//4, local_busy=True)
    reopened = RequesterSpendLedger(path)
    assert reopened.remaining(limit_wei=W)[1] == W*3//4
    with pytest.raises(RequesterSpendDenied, match='daily_remote_limit_exceeded'):
        reopened.reserve(request_id='other',digest='other',policy=policy,required_wei=W//2,local_busy=True)
    # Reconcile only a known terminal charge; no inferred release on timeout.
    reopened.settle('uncertain', charged_wei=W//4)
    assert RequesterSpendLedger(path).remaining(limit_wei=W)[1] == W//4
    with pytest.raises(RequesterSpendDenied,match='reservation_not_active'):
        reopened.settle('uncertain', charged_wei=W//4)
    with pytest.raises(RequesterSpendDenied,match='duplicate_remote_request'):
        reopened.reserve(request_id='uncertain',digest='digest',policy=policy,required_wei=W//4,local_busy=True)


def test_public_completion_does_not_assess_private_obligation(monkeypatch):
    # Isolated accounting boundary: real PrivateRequests and PublicRequests
    # share the ORG state directory, but the public transport is a fixture.
    from tests.test_slh_private_requests import TestPrivateRequests
    from tests.test_slh_public_request_gateway import Reader, BINDING, ORG, request, enable, CREDIT
    from main_computer.slh.public_requests import PublicRequests
    from main_computer.slh.marketplace_auto import update_settings, save_authorization
    fixture=TestPrivateRequests('test_real_private_worker_success_and_metadata_only_durable_replay')
    fixture.setUp()
    try:
        state=fixture.root/'state'
        update_settings(state, {'hub_url':BINDING['hub_url'],'enabled':True},0)
        save_authorization(state, {'kind':'multisession_key','multisession_key_id':'private-msk'})
        reader=Reader()
        monkeypatch.setattr(PublicRequests,'_binding',lambda self,**kw:(BINDING,{'available_credit_wei':str(10*CREDIT)}))
        monkeypatch.setattr(PublicRequests,'_reader',staticmethod(lambda binding:reader))
        gateway=PublicRequests(state,SimpleNamespace(_lock=threading.RLock(),wallet_service=fixture.wallet))
        enable(gateway)
        before=fixture.private.obligations()
        first=gateway.submit(ORG,request())
        assert gateway.get(ORG,'r1')['status']=='succeeded'
        assert gateway.submit(ORG,request())['session_id']==first['session_id']
        assert fixture.private.obligations()==before and before['count']==0
        # Non-success private execution, including cancellation-shaped output,
        # must not create a liability. There is no private cancel HTTP endpoint.
        token=fixture.enroll('req-cancel','requester')
        fixture.worker(executor=lambda offer:{'status':'cancelled'})
        result=fixture.submit(token,fixture.req('cancelled'))[1]
        assert result['status']!='SUCCEEDED'
        assert fixture.private.obligations()['count']==0
    finally:
        fixture.doCleanups()


def test_invalid_isolated_receipt_does_not_pass():
    assert not fa.cases_valid({'targets':list(fa.SUITES['requester']),'returncode':0,'cases':[]},'requester','nt')
    assert not fa.valid_isolated(Path('.'),'requester',{'status':'PASS'})


def test_readiness_requires_all_cleanup_and_real_testnet(monkeypatch):
    monkeypatch.setattr(fa,'fingerprint',lambda root:'fingerprint')
    row={'schema':fa.SCHEMA,'lane':'testnet-readiness','scope':'separate-testnet-financial-controller','status':'PASS',
         'source_fingerprint':'fingerprint','network':'testnet','chain_id':'42424241','cluster_id':'main-computer-testnet-hubs',
         'checks':dict.fromkeys(('fresh_signer','auto_ready','same_wallet_restart','same_msk_restart',
                               'hub_balance_verified','employment_disabled','no_payment','revocation_verified','resident_untouched'),True)}
    assert fa.valid_readiness(Path('.'),row)
    row['checks']['revocation_verified']=False
    assert not fa.valid_readiness(Path('.'),row)
    row['checks']['revocation_verified']=True
    row['chain_id']='42424240'
    assert not fa.valid_readiness(Path('.'),row)


def test_release_requires_both_requester_proofs(tmp_path):
    from tools import release_acceptance as r
    def status(found):
        return r.evaluate_functional(tmp_path,observations=(found,[]))['gates']['P0-11']['subgates']['enforcement']['status']
    assert status({'browser-requester-enforcement':{}})=='NOT_RUN'
    assert status({'fa06-requester-isolated':{}})=='NOT_RUN'
    assert status({'browser-requester-enforcement':{},'fa06-requester-isolated':{}})=='NOT_RUN'
    assert status({'fa11-native-requester':{},'fa06-requester-isolated':{}})=='PASS'


@pytest.mark.parametrize('platform', ['nt', 'posix'])
def test_maintenance_platform_skips_are_exact(platform):
    signer_module = 'tests.test_slh_organization_signer'
    cases = [{'module': signer_module, 'name': n, 'outcome': 'passed'}
             for n in sorted(fa.WITNESSES['maintenance'])]
    cases.append({'module':'tests.test_slh_financial_readiness', 'name':'readiness', 'outcome':'passed'})
    skips = fa.POSIX_ONLY if platform == 'nt' else {fa.WINDOWS_ONLY}
    for n in fa.POSIX_ONLY | {fa.WINDOWS_ONLY}:
        cases.append({'module': signer_module, 'name':n, 'outcome':'skipped' if n in skips else 'passed'})
    result = {'targets':list(fa.SUITES['maintenance']), 'returncode':0, 'cases':cases}
    assert fa.cases_valid(result,'maintenance',platform)
    cases[0]['outcome']='skipped'
    assert not fa.cases_valid(result,'maintenance',platform)
    cases[0]['outcome']='passed'
    cases[:] = [c for c in cases if c['name'] not in skips]
    assert not fa.cases_valid(result,'maintenance',platform)



def test_readiness_generation_never_replays_uncertain_state(tmp_path):
    old, new = 'a'*64, 'b'*64
    row = {'schema':fa.SCHEMA,'lane':'testnet-readiness','scope':'separate-testnet-financial-controller',
           'status':'PASS','source_fingerprint':old,'network':'testnet','chain_id':'42424241',
           'cluster_id':'main-computer-testnet-hubs',
           'checks':dict.fromkeys(('fresh_signer','auto_ready','same_wallet_restart','same_msk_restart',
                                  'hub_balance_verified','employment_disabled','no_payment',
                                  'revocation_verified','resident_untouched'),True)}
    original = tmp_path / fa.STATE
    assert fa.readiness_state(tmp_path,None,new) == original
    assert fa.readiness_state(tmp_path,row,new) == original.with_name(original.name+'-'+new)
    assert fa.readiness_state(tmp_path,row,old) is None
    row['checks']['revocation_verified'] = False
    assert fa.readiness_state(tmp_path,row,new) is None
