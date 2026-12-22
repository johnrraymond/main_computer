"""Evidence-backed wallet exclusion for the qualified deterministic contracts.

Only Hub-owned accepted/terminal session records are evidence. The pinned-document
contract is additionally restricted to the owned local smoke topology. No public
endpoint accepts accusations, wallet IDs, evaluator labels or result receipts.
Other execution contracts need their own independently qualified comparator.
"""
from __future__ import annotations

import hashlib
import json

from main_computer import stable_hub_lab_rag_contract as rag
from main_computer.credit_units import credit_decimal_text_to_wei
from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.stable_hub_ring0 import DEFAULT_RING0_PRICE_WEI, Ring0PassError
from main_computer.stable_hub_worker_sessions import normalize_session_id

MODEL = 'lab-bounded-addition-v1'
OPERATION = 'lab.addition'


def _query(work):
    if isinstance(work,dict) and work.get('model') == rag.MODEL and work.get('operation') == rag.OPERATION:
        return rag.query(work.get('input'))
    if not isinstance(work, dict) or work.get('model') != MODEL or work.get('operation') != OPERATION:
        raise Ring0PassError('verification_contract_not_qualified')
    q = work.get('input')
    if not isinstance(q, dict) or set(q) != {'operation', 'operands'} or q['operation'] != 'add':
        raise Ring0PassError('verification_contract_not_qualified')
    a = q['operands']
    if not isinstance(a, list) or len(a) != 2 or any(type(x) is not int or not 0 <= x < 100 for x in a):
        raise Ring0PassError('verification_contract_not_qualified')
    return tuple(a)


def _answer(record):
    outer = record.get('worker_result')
    result = outer.get('result') if isinstance(outer, dict) else None
    response = result.get('response') if isinstance(result, dict) else None
    if not isinstance(response, dict):
        raise Ring0PassError('verification_result_not_qualified')
    answer = response.get('content')
    if (record.get('work') or {}).get('model') == rag.MODEL:
        if result.get('status') != 'success' or response.get('model') != rag.MODEL:
            raise Ring0PassError('verification_result_not_qualified')
        rag.parse_content(answer)
        return answer
    if (result.get('status') != 'success' or response.get('model') != MODEL
            or not isinstance(answer, str) or not answer.isascii() or not answer.isdecimal()
            or len(answer) > 3 or str(int(answer)) != answer):
        raise Ring0PassError('verification_result_not_qualified')
    return answer


def _original(work, directory, requester, requester_ring):
    target = normalize_session_id(work['verification_of'])
    original = directory.get_session(target)
    # Authorization before inspecting private result details; outsiders get a
    # single generic error rather than an original-session existence oracle.
    if (not original or original.get('cluster_id') != directory.cluster_id
            or (requester_ring != 0 and original.get('requester_account_id') != requester)
            or original.get('partition') != 'ring-3' or original.get('status') != 'succeeded'):
        raise Ring0PassError('verification_target_unavailable')
    if work.get('model') == rag.MODEL:
        rag.require_scope(directory.topology)
    if (work.get('ring') != 'ring-0' or work.get('model') != original.get('work', {}).get('model')
            or not _input_matches(work, original.get('work'))):
        raise Ring0PassError('verification_contract_not_qualified')
    _answer(original)
    wallet_account_id((original.get('payout') or {}).get('worker_account_id'))
    return original


def _digest(value):
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def _input_matches(work, original_work):
    # Durable original records keep work metadata + input hash, never the
    # input body; identity is verified by hash against the review query.
    if isinstance(original_work, dict) and 'input' in original_work:
        if isinstance(work, dict) and 'input' in work:
            return _query(work) == _query(original_work)
        return (isinstance(work, dict)
                and work.get('input_sha256') == _digest(original_work['input']))
    if isinstance(work, dict) and 'input' not in work:
        # Settlement sees summaries on both sides: hash identity only.
        return (isinstance(original_work, dict)
                and bool(work.get('input_sha256'))
                and work['input_sha256'] == original_work.get('input_sha256'))
    _query(work)  # qualified-contract validation of the review input
    return (isinstance(original_work, dict)
            and original_work.get('input_sha256') == _digest(work.get('input')))


def _expected(work):
    q = _query(work)
    return rag.content(rag.reference(q)) if work.get('model') == rag.MODEL else str(sum(q))


def preflight(work, directory, validation):
    if work.get('model') == rag.MODEL:
        rag.require_scope(directory.topology)
        _query(work)
        if work.get('ring') not in ('ring-0','ring-3') or (work.get('ring')=='ring-0') != ('verification_of' in work):
            raise Ring0PassError('verification_contract_not_qualified')
    if 'verification_of' in work:
        _original(work, directory, validation['account_id'], validation.get('assigned_ring'))


def authorize(work, directory, registry, store, validation, worker_wallet, selected_price):
    """Bind privilege, full-price authorization and original session at acceptance."""
    if 'verification_of' not in work:
        return None
    requester = wallet_account_id(validation['wallet_address'])
    worker = wallet_account_id(worker_wallet)
    def action(get, put):
        ring = registry._assignment_action(requester)(get, put)
        if ring == -1 or registry._assignment_action(worker)(get, put) != 0:
            raise Ring0PassError('verification_authority_unavailable')
        original = _original(work, directory, requester, ring)
        target = wallet_account_id(original['payout']['worker_account_id'])
        if target == worker or requester == worker:
            raise Ring0PassError('independent_reference_required')
        # Both initiators use the same proof authority. Monitoring funding is
        # separate future policy; normal credit settlement still applies.
        price = (get('policy', 'verification-price') or {}).get('price_credit_wei', str(DEFAULT_RING0_PRICE_WEI))
        paid = credit_decimal_text_to_wei(str(selected_price.get('amount', '0')))
        if selected_price.get('unit') != 'credit' or (ring != 0 and str(paid) != price):
            raise Ring0PassError('full_ring0_price_required')
        return {'original_session_id': original['session_id'], 'requester_role': 'monitor' if ring == 0 else 'requester', 'price_credit_wei': str(paid),
                # Settlement sees only the work summary (no input body), so
                # bind the expected answer by hash at acceptance time.
                'expected_sha256': hashlib.sha256(_expected(work).encode('utf-8')).hexdigest()}
    return registry.acceptance_transaction(store, action)


def settle(record, directory, registry, store):
    """Run only inside the atomic terminal/charge commit; return scoped outcome."""
    payout = record.get('payout') or {}
    authority = payout.get('verification_authority')
    if authority is None:
        return None
    if record.get('status') != 'succeeded' or record.get('partition') != 'ring-0':
        return 'unqualified'
    requester = wallet_account_id(record.get('requester_account_id'))
    verifier = wallet_account_id(payout.get('worker_account_id'))
    def action(get, put):
        ring = registry._assignment_action(requester)(get, put)
        if (registry._assignment_action(verifier)(get, put) != 0 or ring == -1
                or (authority['requester_role'] == 'monitor' and ring != 0)):
            return 'unqualified'
        try:
            original = _original(record['work'], directory, requester, 0 if authority['requester_role'] == 'monitor' else 3)
            target = wallet_account_id(original['payout']['worker_account_id'])
            expected_ok = (
                hashlib.sha256(_answer(record).encode('utf-8')).hexdigest()
                == authority['expected_sha256']
                if authority.get('expected_sha256')
                else _answer(record) == _expected(original['work']))
            if (authority['original_session_id'] != original['session_id'] or verifier in {target, requester}
                    or str(credit_decimal_text_to_wei(payout['charged_credits'])) != authority['price_credit_wei']
                    or not expected_ok):
                return 'unqualified'
            if _answer(original) == _answer(record):
                return 'match'
        except (KeyError, TypeError, ValueError, AttributeError):
            return 'unqualified'
        if get('blackball', target):
            return 'already_blackballed'
        put('blackball', target, {'schema': 'stable-hub.blackball.v1', 'original_session_id': original['session_id'],
            'verification_session_id': record['session_id'], 'contract': original['work']['model'], 'reason': 'qualified_exact_mismatch'})
        return 'blackballed'
    return registry.acceptance_transaction(store, action)
