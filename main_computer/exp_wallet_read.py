"""Temporary read-only Wallet adapter for the existing experimental FDB ledger.
No Stable payout store, migration, or new financial mutation authority.
"""
from __future__ import annotations

import time
from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.multisession_key_signing import normalize_chain_id
from main_computer.wallet_portfolio import verify_read

BALANCES = ('available_credit_wei', 'held_credit_wei', 'spent_credit_wei',
            'earned_credit_wei', 'bridge_completed_credit_wei')


def wallet_scope(server):
    topology = server.stable_topology
    return {'ok': True, 'cluster_id': topology.cluster_id,
            'chain_id': str(topology.network['chain_id']),
            'credit_transfer_supported': False}


def read_authorized(handler, wallet):
    # Read only the existing active MSK record, not the legacy validation
    # response (which is not a proof of ownership when valid=False).
    header = handler.headers.get('Authorization', '')
    if not header.startswith('Bearer '):
        return False
    key = header[7:].strip()
    if not 8 <= len(key) <= 512:
        return False
    with handler.server.multisession_key_store_lock:
        row = handler._load_multisession_key_store_unlocked().get('keys', {}).get(key)
        return (isinstance(row, dict) and row.get('status') == 'active'
                and str(row.get('wallet_address', '')).lower() == wallet
                and normalize_chain_id(row.get('chain_id')) == wallet_scope(handler.server)['chain_id'])


def portfolio(server, wallet, limit, before):
    if type(limit) is not int or not 1 <= limit <= 100 or not isinstance(before, str) or len(before) > 200:
        raise ValueError('invalid_wallet_history_page')
    aid = wallet_account_id(wallet)
    ledger = server.credit_ledger
    # Same FDB read version for account and transaction rows; no writes.
    @ledger.fdb.transactional
    def read(tr):
        account = ledger._account_from_payload(ledger._read_dict(tr, 'account', aid), aid)
        if account.account_id != aid or (account.owner_address and account.owner_address != wallet):
            raise ValueError('wallet_account_mismatch')
        rows = [r for r in ledger._list_dicts(tr, 'transaction') if r.get('account_id') == aid]
        rows.sort(key=lambda r: (str(r.get('created_at', '')), str(r.get('transaction_id', ''))), reverse=True)
        if before:
            pos = next((i for i,r in enumerate(rows) if r.get('transaction_id') == before), None)
            if pos is None:
                raise ValueError('wallet_history_cursor_unknown')
            rows = rows[pos+1:]
        from main_computer.hub_credit_ledger import _transaction_from_dict
        txs = [{k: str(t.get(k, '')) for k in ('transaction_id','transaction_type','credit_wei','created_at','deposit_id')}
               for t in (_transaction_from_dict(r).as_dict() for r in rows[:limit])]
        return {**wallet_scope(server), 'wallet_address': wallet, 'account_id': aid,
                'balance': {k: str(getattr(account,k)) for k in BALANCES},
                'transactions': txs, 'next_cursor': txs[-1]['transaction_id'] if len(rows)>limit else '',
                'bridge_deposits': [], 'bridge_deposit_count': None,
                'bridge_deposit_coverage': 'NOT_IMPLEMENTED', 'observed_at': int(time.time())}
    return read(ledger.db)


def portfolio_request(handler, body):
    if set(body) not in ({'wallet_address','limit','before'}, {'intent','signature','limit','before'}):
        raise ValueError('invalid_wallet_portfolio_request')
    scope = wallet_scope(handler.server)
    if 'intent' in body:
        try:
            wallet = verify_read(body['intent'], body['signature'], scope['cluster_id'], scope['chain_id'])
        except (ValueError, TypeError, KeyError) as exc:
            raise PermissionError('wallet_read_authorization_required') from exc
    else:
        wallet = wallet_account_id(body['wallet_address'])
        if not read_authorized(handler, wallet):
            raise PermissionError('account_authorization_required')
    return portfolio(handler.server, wallet, body['limit'], body['before'])
