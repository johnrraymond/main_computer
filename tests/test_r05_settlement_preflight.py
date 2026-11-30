import json
from types import SimpleNamespace

import pytest

from tools import worker_settlement_preflight as r05
from tools import mcel_worker_employment_acceptance as r03


def source(root, *, cross=False):
    rid = '2'*24 if cross else '1'*24
    wallet = '0x' + ('22' if cross else '11')*20
    amount = r03.AMOUNT
    checks = {k: {'status': 'PASS'} for k in (
        'org_wallet_and_msk', 'paid_request_accepted', 'execution_owner', 'deterministic_paid_result',
        'requester_charge_and_hold', 'idempotent_replay', 'org_earning_claim', 'primary_seh_preserved',
        'disposable_worker_revocation', 'disposable_msk_revocation', 'worker_withdrawal',
        'resident_org_paid_execution', 'resident_marketplace_restoration', 'cross_hub_execution')}
    checks['org_wallet_and_msk']['wallet_address'] = wallet
    checks['requester_funding'] = {'wallet_address': '0x'+'aa'*20}
    checks['deterministic_paid_result'].update(result_verified=True, ai_inference_performed=False, test_execution_calls=1)
    checks['resident_org_paid_execution']['wallet_address'] = wallet
    checks['resident_marketplace_restoration']['restored'] = True
    checks['org_earning_claim'].update(claim_id='wclaim_'+rid, earning_id='earn_'+rid,
        claimed_credit_wei=str(amount), settlement_status='NOT_SETTLED', wallet_address=wallet, duplicate_claim_zero=True)
    checks['cross_hub_execution'].update(entry_hub='mainneta-hub1', execution_hub='mainnetc-hub1',
        handoff_verified=True, both_hubs_accounting_verified=True, cross_hub_claim_replay_verified=True)
    checks['requester_charge_and_hold'].update(charged_credit_wei=str(amount),
        before={'available_credit_wei': amount*2, 'spent_credit_wei': 0, 'held_credit_wei': 0},
        after={'available_credit_wei': amount, 'spent_credit_wei': amount, 'held_credit_wei': 0})
    session = 'sess_'+rid
    checks['paid_request_accepted']['session_id'] = session
    report = dict(schema='mcel.worker.employment.acceptance.v1', run_id=rid, network='mainnet',
        status=r05.LANES[int(cross)], paid_outcome='CLAIMED', paid_submission_attempted=True,
        checks=checks, session_id=session, claimed_earning_checkpoint=dict(checks['org_earning_claim']))
    path = root/'runtime/reports/mcel_worker_employment_acceptance'/rid/'report.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(report))
    return rid, report, path


@pytest.mark.parametrize('cross', [False, True])
def test_checkpoint(tmp_path, cross):
    rid, report, _ = source(tmp_path, cross=cross)
    row = r05.read_checkpoint(tmp_path, rid, report['status'])
    assert row['current_claim_status'] == 'NOT_VERIFIED'
    assert row['claimed_credit_wei'] == str(r03.AMOUNT)
    assert row['wallet_address'] == report['checks']['org_wallet_and_msk']['wallet_address']


@pytest.mark.parametrize('kind', ['charge', 'ownership', 'checkpoint', 'not_pending'])
def test_bad_checkpoint(tmp_path, kind):
    rid, report, path = source(tmp_path, cross=True)
    if kind == 'charge':
        report['checks']['requester_charge_and_hold']['after']['held_credit_wei'] = 1
    elif kind == 'ownership':
        report['checks']['org_earning_claim']['wallet_address'] = '0x'+'33'*20
    elif kind == 'checkpoint':
        report['claimed_earning_checkpoint']['claim_id'] = 'wclaim_abc'
    else:
        report['checks']['org_earning_claim']['settlement_status'] = 'SETTLED'
    path.write_text(json.dumps(report))
    with pytest.raises(r03.GateError):
        r05.read_checkpoint(tmp_path, rid, report['status'])


class ReadOnlyRPC:
    def __init__(self, chain=r05.CHAIN, reorg=False):
        self.chain = chain
        self.reorg = reorg
        self.calls = []
    def rpc(self, method, params=None):
        self.calls.append((method, params))
        if method == 'eth_chainId':
            return hex(self.chain)
        if method == 'eth_getBlockByNumber':
            return {'number': '0x12', 'hash': '0x'+('bb' if self.reorg and params[0] != 'latest' else 'aa')*32}
        if method == 'eth_getBalance':
            assert params[1] == '0x12'
            return '0x123'
        raise AssertionError('unexpected RPC method')


@pytest.mark.parametrize('chain,reorg', [(r05.CHAIN, False), (1, False), (r05.CHAIN, True)])
def test_chain_baseline(chain, reorg):
    rpc = ReadOnlyRPC(chain, reorg)
    profile = SimpleNamespace(network_key='mainnet', chain_id=r05.CHAIN, chain_rpc_url='https://example.invalid')
    claims = [{'wallet_address': '0x'+'11'*20}]
    if chain != r05.CHAIN or reorg:
        with pytest.raises(r03.GateError):
            r05.chain_baseline(profile, claims, rpc=rpc)
    else:
        evidence = r05.chain_baseline(profile, claims, rpc=rpc)
        assert evidence['meaning'] == 'BASELINE_ONLY_NOT_SETTLEMENT_PROOF'
        assert evidence['native_balance_wei'][claims[0]['wallet_address']] == str(0x123)
    assert all(m in {'eth_chainId', 'eth_getBlockByNumber', 'eth_getBalance'} for m, _ in rpc.calls)


def test_preflight_refuses_paid_flags():
    with pytest.raises(SystemExit):
        r03.parse(['--network', 'mainnet', '--settlement-preflight', '1'*24, '2'*24, '--authorize-paid-work'])
