"""Record a manually submitted, fixed documentation review from Requester exports.

No dispatch, network access, payment, retries, source access or source edits.
Receipt data is operator-supplied; this module does not authenticate Hub receipts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from tools import lra04c_review_lifecycle as reviews

TASK = 'pagination-requester-integration'
BRIEF = 'Review the fixed pagination documentation example via a manually submitted Requester task.'
MODEL = 'qwen4:35b-a3b-q4_K_M'
PROMPT = ('Review this documentation example against the implementation.\n'
          'def page_count(items, page_size):\n'
          '    return (items + page_size - 1) // page_size\n\n'
          'Documentation example: page_count(21, 10) == 2\n'
          'Correct the documentation example without changing the function. '
          'Return only the corrected assertion expression, with no code fences.')
EXPECTED = f'page_count(21, 10) == {(21 + 10 - 1) // 10}'
MAX_RECEIPT = 256 * 1024


def db_path(root: Path) -> Path:
    return root / 'runtime/reports/agents/LRA04C/reviews.sqlite3'


def _pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate receipt key')
        obj[key] = value
    return obj


def _load(path: Path):
    with path.open('rb') as f:
        raw = f.read(MAX_RECEIPT + 1)
    if len(raw) > MAX_RECEIPT:
        raise ValueError('Receipt exceeds size limit')
    obj = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_pairs)
    if not isinstance(obj, dict):
        raise ValueError('Expected receipt object')
    return obj, hashlib.sha256(raw).hexdigest()


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', value):
        raise ValueError('Invalid receipt identifier')
    return value


def begin(root: Path):
    return reviews.begin(db_path(root), TASK, BRIEF)


def record(root: Path, accepted_path: Path, result_path: Path, *, confirmed: bool):
    if not confirmed:
        raise ValueError('Operator must confirm the fixed prompt was submitted')
    state = reviews.status(db_path(root), TASK)
    if state['brief'] != BRIEF:
        raise ValueError('Unexpected task definition')
    accepted, accepted_hash = _load(accepted_path)
    result, result_hash = _load(result_path)
    request_id = _identifier(accepted.get('request_id'))
    session_id = _identifier(accepted.get('session_id'))
    if accepted.get('status') != 'accepted' or result.get('status') != 'succeeded':
        raise ValueError('Expected accepted request and succeeded result')
    if result.get('request_id') != request_id or result.get('session_id') != session_id:
        raise ValueError('Receipt identities differ')
    payload = result.get('result')
    response = payload.get('response') if isinstance(payload, dict) else None
    if not isinstance(response, dict) or response.get('model') != MODEL:
        raise ValueError('Expected Qwen response')
    content = response.get('content')
    if not isinstance(content, str) or content.strip() != EXPECTED:
        raise ValueError('Fixed arithmetic correction failed verification')
    # Store only selected non-secret fields and hashes, not entire receipts.
    evidence = {'request_id': request_id, 'session_id': session_id,
                'model': MODEL, 'correction': EXPECTED,
                'accepted_sha256': accepted_hash, 'result_sha256': result_hash,
                'verification': 'fixed_pagination_arithmetic',
                'provenance': 'operator_supplied_exports',
                'prompt_confirmed_by_operator': True,
                'hub_authenticated_by_tool': False, 'settlement_verified': False}
    return reviews.record(db_path(root), TASK, json.dumps(evidence, sort_keys=True))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    sub.add_parser('begin')
    sub.add_parser('status')
    cmd = sub.add_parser('record')
    cmd.add_argument('accepted', type=Path)
    cmd.add_argument('result', type=Path)
    cmd.add_argument('--confirm-fixed-prompt', action='store_true')
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        if args.action == 'begin':
            state = begin(root)
            print(json.dumps({'model': MODEL, 'prompt': PROMPT, 'task': state}, indent=2))
        elif args.action == 'status':
            print(json.dumps(reviews.status(db_path(root), TASK), indent=2))
        else:
            print(json.dumps(record(root, args.accepted, args.result,
                                    confirmed=args.confirm_fixed_prompt), indent=2))
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print('FAIL:', exc)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
