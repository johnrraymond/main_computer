"""R05 read-only intake for previously earned Mainnet claims.

This is the historical R05A evidence intake, not current live authorization.
For authenticated current claim verification or payout, use --settle-earnings.
Never open a batch or initiate a reserve payment merely to test readiness.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from pathlib import Path

from tools import mcel_worker_employment_acceptance as employment

CHAIN = 42424240
LANES = ('PASS_RESIDENT_EARNINGS_ONLY', 'PASS_CROSS_HUB_EARNINGS_ONLY')


def _require(condition, reason):
    employment.require(condition, reason, 'BLOCKED')


def _address(value):
    _require(isinstance(value, str) and bool(re.fullmatch(r'0x[0-9a-fA-F]{40}', value)),
             'INVALID_CLAIM_WALLET')
    return value.lower()


def _wei(value):
    _require(type(value) in (int, str) and bool(re.fullmatch(r'[0-9]+', str(value))),
             'INVALID_CREDIT_AMOUNT')
    return int(value)


def read_checkpoint(root: Path, run_id: str, expected_status: str) -> dict:
    _require(bool(re.fullmatch(r'[0-9a-f]{24}', run_id)), 'INVALID_SOURCE_RUN_ID')
    path = root/'runtime'/'reports'/'mcel_worker_employment_acceptance'/run_id/'report.json'
    raw = path.read_bytes()
    source = json.loads(raw)
    _require(source.get('schema') == 'mcel.worker.employment.acceptance.v1'
             and source.get('run_id') == run_id and source.get('network') == 'mainnet'
             and source.get('status') == expected_status and source.get('paid_outcome') == 'CLAIMED'
             and source.get('paid_submission_attempted') is True, 'SOURCE_ACCEPTANCE_NOT_VERIFIED')
    checks = source.get('checks') or {}
    common = ('org_wallet_and_msk', 'paid_request_accepted', 'execution_owner',
              'deterministic_paid_result', 'requester_charge_and_hold', 'idempotent_replay',
              'org_earning_claim', 'primary_seh_preserved', 'disposable_worker_revocation',
              'disposable_msk_revocation', 'worker_withdrawal')
    extra = ('resident_org_paid_execution', 'resident_marketplace_restoration') if expected_status == LANES[0] else ('cross_hub_execution',)
    _require(all(checks.get(k, {}).get('status') == 'PASS' for k in (*common, *extra)),
             'SOURCE_GATES_INCOMPLETE')
    _require(checks['deterministic_paid_result'].get('result_verified') is True
             and checks['deterministic_paid_result'].get('ai_inference_performed') is False
             and checks['deterministic_paid_result'].get('test_execution_calls') == 1,
             'SOURCE_EXECUTION_NOT_VERIFIED')
    claim = checks['org_earning_claim']
    wallet = _address(checks['org_wallet_and_msk'].get('wallet_address'))
    payer = _address(checks.get('requester_funding', {}).get('wallet_address'))
    _require(wallet != payer, 'SOURCE_PAYER_PAYEE_COLLISION')
    if expected_status == LANES[0]:
        _require(_address(checks['resident_org_paid_execution'].get('wallet_address')) == wallet
                 and checks['resident_marketplace_restoration'].get('restored') is True,
                 'SOURCE_RESIDENT_OWNERSHIP_MISMATCH')
    else:
        route = checks['cross_hub_execution']
        _require(route.get('entry_hub') == 'mainneta-hub1' and route.get('execution_hub') == 'mainnetc-hub1'
                 and route.get('handoff_verified') is True and route.get('both_hubs_accounting_verified') is True
                 and route.get('cross_hub_claim_replay_verified') is True
                 and claim.get('duplicate_claim_zero') is True and _address(claim.get('wallet_address')) == wallet,
                 'SOURCE_CROSS_HUB_OWNERSHIP_MISMATCH')
        _require(all(source.get('claimed_earning_checkpoint', {}).get(k) == claim.get(k)
                     for k in ('claim_id', 'earning_id', 'claimed_credit_wei', 'wallet_address')),
                 'SOURCE_CHECKPOINT_MISMATCH')
    amount = _wei(claim.get('claimed_credit_wei'))
    _require(amount == employment.AMOUNT and claim.get('settlement_status') == 'NOT_SETTLED',
             'SOURCE_CLAIM_NOT_PENDING_AT_CAPTURE')
    accounting = checks['requester_charge_and_hold']
    before, after = accounting.get('before', {}), accounting.get('after', {})
    _require(_wei(accounting.get('charged_credit_wei')) == amount
             and _wei(before.get('available_credit_wei')) - _wei(after.get('available_credit_wei')) == amount
             and _wei(after.get('spent_credit_wei')) - _wei(before.get('spent_credit_wei')) == amount
             and _wei(before.get('held_credit_wei')) == _wei(after.get('held_credit_wei')) == 0,
             'SOURCE_ACCOUNTING_MISMATCH')
    for field, prefix in (('claim_id', 'wclaim_'), ('earning_id', 'earn_')):
        _require(isinstance(claim.get(field), str) and bool(re.fullmatch(prefix + r'[0-9a-f]+', claim[field])),
                 'SOURCE_CLAIM_ID_INVALID')
    session = source.get('session_id')
    _require(isinstance(session, str) and session.startswith('sess_')
             and checks['paid_request_accepted'].get('session_id') == session,
             'SOURCE_SESSION_MISMATCH')
    return {'source_run_id': run_id, 'source_sha256': hashlib.sha256(raw).hexdigest(),
            'source_status': expected_status, 'wallet_address': wallet, 'requester_wallet': payer,
            'claim_id': claim['claim_id'], 'earning_id': claim['earning_id'],
            'claimed_credit_wei': str(amount), 'session_id': session,
            'settlement_status_at_capture': 'NOT_SETTLED', 'current_claim_status': 'NOT_VERIFIED'}


def chain_baseline(profile, claims, *, rpc=None):
    from main_computer.hub_credit_bridge_completion import JsonRpcClient
    _require(profile.network_key == 'mainnet' and profile.chain_id == CHAIN and bool(profile.chain_rpc_url),
             'MAINNET_RPC_NOT_CONFIGURED')
    client = rpc if rpc is not None else JsonRpcClient(profile.chain_rpc_url)
    _require(int(client.rpc('eth_chainId'), 16) == CHAIN, 'CHAIN_ID_MISMATCH')
    block = client.rpc('eth_getBlockByNumber', ['latest', False])
    _require(isinstance(block, dict) and isinstance(block.get('number'), str)
             and isinstance(block.get('hash'), str) and bool(re.fullmatch(r'0x[0-9a-fA-F]{64}', block['hash'])),
             'CHAIN_BLOCK_UNVERIFIED')
    balances = {row['wallet_address']: str(int(client.rpc('eth_getBalance', [row['wallet_address'], block['number']]), 16))
                for row in claims}
    _require(all(int(value) >= 0 for value in balances.values()), 'INVALID_NATIVE_BALANCE')
    repeated = client.rpc('eth_getBlockByNumber', [block['number'], False])
    _require(isinstance(repeated, dict) and repeated.get('hash') == block['hash'], 'CHAIN_BLOCK_CHANGED')
    return {'chain_id': CHAIN, 'block_number': int(block['number'], 16), 'block_hash': block['hash'],
            'native_balance_wei': balances, 'meaning': 'BASELINE_ONLY_NOT_SETTLEMENT_PROOF'}


def run(run_ids, *, root=None):
    root = employment.ROOT if root is None else Path(root)
    report = {'schema': 'mcel.worker.employment.acceptance.v1', 'run_id': secrets.token_hex(12),
              'scope': 'r05-mainnet-existing-claim-settlement-preflight', 'network': 'mainnet',
              'status': 'BLOCKED', 'r03_complete': False, 'paid_submission_attempted': False,
              'settlement_mutation_attempted': False, 'checks': {k: {'status': 'NOT_RUN'} for k in
                  ('r05_claim_checkpoints', 'r05_mainnet_chain_baseline', 'r05_settlement_finalizer',
                   'r05_onchain_receipt', 'r05_duplicate_onchain_payout')},
              'limitations': ['Prior reports are historical acceptance evidence, not current authenticated claim status.',
                              'Native balance snapshot is not proof of receipt or settlement.',
                              'No batch creation, payout, signing, enrollment, or ledger mutation.']}

    def intake():
        claims = [read_checkpoint(root, rid, lane) for rid, lane in zip(run_ids, LANES, strict=True)]
        for key in ('wallet_address', 'claim_id', 'earning_id', 'session_id'):
            _require(len({row[key] for row in claims}) == 2, 'SOURCE_CLAIMS_NOT_DISTINCT')
        report['existing_claims'] = claims
        return {'claim_count': 2, 'claimed_credit_wei': str(sum(int(row['claimed_credit_wei']) for row in claims))}

    def baseline():
        from main_computer.hub_networks import load_hub_network_registry, resolve_profile_runtime_defaults
        profile = resolve_profile_runtime_defaults(load_hub_network_registry().get('mainnet'), repo_root=root)
        report['chain_baseline'] = chain_baseline(profile, report['existing_claims'])
        return {'chain_id': CHAIN, 'wallet_count': 2}

    if employment.gate(report, 'r05_claim_checkpoints', intake):
        if employment.gate(report, 'r05_mainnet_chain_baseline', baseline):
            report['checks']['r05_settlement_finalizer'] = {'status':'NOT_RUN','reason':'USE_OFFICER_AUTHENTICATED_SETTLE_EARNINGS_PREFLIGHT'}
            report['status'] = 'PASS_R05_HISTORICAL_PREFLIGHT_ONLY'
        else:
            report['status'] = 'BLOCKED_R05_CHAIN_BASELINE'
    else:
        report['status'] = 'BLOCKED_R05_SOURCE_CHECKPOINTS'
    return report
