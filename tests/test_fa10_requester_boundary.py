"""Exercise the real guard/route; only transport response is a fixture."""
import pytest
from main_computer.credit_units import CREDIT_WEI_PER_CREDIT as W
from main_computer.remote_overflow import RemoteHubExecutionGateway
from main_computer.requester_spend_guard import RequesterSpendLedger
from tests.test_requester_spend_enforcement import StubViewport


def test_positive_guard_correlates_hold_and_charge(tmp_path,monkeypatch):
    view=StubViewport(tmp_path)
    seen=[]
    def response(gateway,body,assessment):
        # A fixture payment tests the actual handler's reconciliation branch.
        # No public Hub is contacted and this is not a live Testnet proof.
        held=view._chat_console_requester_ledger().remaining(limit_wei=W)[1]
        assert held>0
        charge=held//2
        assert charge>0
        seen.append((held,charge))
        return {'ok':True,'status':'completed','simulated':True,
                'remote_overflow_result':{'simulated':True,'payment':{'charge_id':'fixture-charge','charged_credit_wei':str(charge)}}}
    monkeypatch.setattr(RemoteHubExecutionGateway,'run',response)
    grant=view.approve()['spend_authorization_token']
    assert view.submit(spend_authorization_token=grant)['status']=='completed'
    assert len(seen)==1
    assert RequesterSpendLedger(view.server.debug_root/'runtime/requester_spend.sqlite3').remaining(limit_wei=W)[1]==seen[0][1]
    assert view.submit(spend_authorization_token=grant)['reason_code']=='duplicate_remote_request'
    assert len(seen)==1


@pytest.mark.parametrize('network',['testnet','mainnet'])
def test_guarded_chat_console_public_route_refuses_without_payment(tmp_path,monkeypatch,network):
    view=StubViewport(tmp_path)
    view.settings.update(selectedNetwork=network,workerAutoConnectNetwork=network)
    monkeypatch.setattr(RemoteHubExecutionGateway,'run',lambda *a,**kw:pytest.fail('unexpected public Hub execution'))
    result=view.submit()
    assert result['status']=='unsupported'
    assert result['reason_code']=='unsupported_selected_hub_protocol'
    assert view._chat_console_requester_ledger().remaining(limit_wei=W)[1]==0
