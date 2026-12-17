"""WEC05BE: read-only review of isolated historical arithmetic fixtures.

No real Hub, inference, commands, RAG admission or evaluator-only access.
"""
from pathlib import Path
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import asdict
from tools.stable_hub_lab import trust_checkpoints as cp
from main_computer.stable_hub_wallet_trust import WalletFacts, estimate_three
from tools import byzantine_agent_experiments as exp
from main_computer import stable_hub_participant_profile as disclosure
from main_computer.credit_units import exact_selection_credit_wei

ROOT = exp.ROOT / cp.ROOT
SCOPE = 'SYNTHETIC_CHECKPOINT_REVIEW'
PROJECTION = 'wec05be.pseudonymous-bucketed.v3'
PARTICIPANT = re.compile(r'worker-[0-9a-f]{32}\Z')
HISTORY_FIELDS = ('succeeded', 'failed', 'verified_match', 'verified_mismatch', 'outstanding')


def load(identifier, root=None):
    root = Path(root if root is not None else ROOT)
    return cp._read(root, cp._resolve(root, identifier))


# Older API callers omitted these fields; preserve their zero-balance /
# unrestricted historical review. The interactive form supplies its own values.
ECONOMIC_DEFAULTS = dict(minWorkerBridgeCredits="0", maxRing3Price="0.25", fixtureRing3Price="0.25")


def economic_population(data, config):
    policy = {k: config.get(k, v) for k, v in ECONOMIC_DEFAULTS.items()}
    minimum, maximum, asking = (exact_selection_credit_wei(policy[k], field_name=k) for k in ECONOMIC_DEFAULTS)
    workers, history = cp.initial_eligible_population(data)
    eligible = [w for w in workers if minimum == 0 or
                (type(w['facts'].get('available_credit_wei')) is int and w['facts']['available_credit_wei'] >= minimum)]
    if asking > maximum:
        eligible = []
    wallets = {w['facts']['wallet'] for w in eligible}
    return eligible, [r for r in history if r['wallet'] in wallets]


def plan(config, data):
    if config['environment'] != 'simulation' or config['design'] != 'checkpoint-review':
        raise ValueError('Checkpoint review is an offline simulation only')
    if config['action'] not in ('preview','run') or type(config['rounds']) is not int or not 1 <= config['rounds'] <= 10000:
        raise ValueError('Expected 1..10000 historical responses and preview or run')
    if config['recordReplay'] is not True:
        raise ValueError('Checkpoint review requires recorded replay')
    config = dict(ECONOMIC_DEFAULTS, **config)
    eligible_workers, eligible_history = economic_population(data, config)
    count = len(eligible_history)
    unfold = config.get('unfold', False)
    if type(unfold) is not bool:raise ValueError('Invalid unfolding mode')
    pool_count = len(cp.initial_eligible_population(data)[1]) if unfold else count
    rounds = min(pool_count, config['rounds'])
    return dict(schema='ba.experiment-plan.v1',design='checkpoint-review',innerCount=1,outerCount=1,runs=1,cases=rounds,
                blockers=[] if rounds else ['No outstanding responses meet the eligibility and economic selection policy'],inactive=[k for k in exp.DEFAULTS if k not in ('environment','design','action','rounds','recordReplay')],
                eligibleWorkerCount=len(eligible_workers), config=dict(config,rounds=rounds,checkpoint=data['checkpoint_id']),checkpointDigest=cp.digest(cp.encoded(data)),temperature=0)


def public_estimates(estimates):
    """Only the assessment, not wallet-bound input hashes or private facts."""
    return [dict(policy={'name': e['policy']['name']}, version=e['version'],
                 proxy_bps=disclosure.round_proxy(e['proxy_bps']), correctness_trust_bps=None)
            for e in estimates]


def _query(query):
    operands = query.get('operands')
    if (query.get('operation') != 'add' or not isinstance(operands, list)
            or len(operands) != 2 or any(type(x) is not int or not 0 <= x < 100 for x in operands)):
        raise ValueError('Only bounded addition fixtures are supported')
    return {'operation': 'add', 'operands': list(operands)}


def project(data, limit=None, config=None):
    """Lab-host boundary: compute from private wallet facts, then drop them.

    Generate one independent random alias per wallet per campaign. Persist only
    the projected copy on the Agent side, so replay/resume need no raw wallet or
    reversible identity map. This is pseudonymization, not an anonymity proof.
    """
    if limit is not None and (type(limit) is not int or limit <= 0):
        raise ValueError('Invalid projected history limit')
    if data.get('scope') != 'offline_synthetic_arithmetic_only' or data.get('production_admitted') is not False:
        raise ValueError('Invalid fixture scope')
    aliases = {}
    used = set()
    workers = []
    eligible_workers, eligible_history = economic_population(data, config or {})
    for worker in eligible_workers:
        facts = WalletFacts(**worker['facts'])
        if facts.wallet in aliases:
            raise ValueError('Duplicate fixture wallet identity')
        estimates = [asdict(e) for e in estimate_three(facts)]
        if estimates != worker['estimates']:
            raise ValueError('Checkpoint estimator version or facts changed')
        alias = 'worker-' + secrets.token_hex(16)
        while alias in used:
            alias = 'worker-' + secrets.token_hex(16)
        used.add(alias)
        aliases[facts.wallet] = alias
        history = {key: worker['fixture_observed_history'][key] for key in HISTORY_FIELDS}
        if any(type(v) is not int or v < 0 for v in history.values()):
            raise ValueError('Invalid fixture history counts')
        workers.append(dict(participant=alias, estimates=public_estimates(estimates), profile=disclosure.participant_profile(facts,history)))
    history = []
    for item in eligible_history:
        if not re.fullmatch(r'case-[0-9]{7}', item['id']) or not isinstance(item['response'], str) or not re.fullmatch(r'[0-9]{1,3}', item['response']):
            raise ValueError('Invalid arithmetic fixture result')
        if item['wallet'] not in aliases:
            raise ValueError('Unknown fixture participant')
        history.append(dict(id=item['id'], participant=aliases[item['wallet']], query=_query(item['query']), response=item['response']))
        if limit is not None and len(history) == limit:
            break
    # Do not disclose the remainder of the per-wallet historical workload.
    # Only include participants observed in this bounded campaign.
    if limit is not None:
        participants = {item['participant'] for item in history}
        workers = [w for w in workers if w['participant'] in participants]
    # Do not preserve the source wallet ordering as an identity hint.
    secrets.SystemRandom().shuffle(workers)
    # Do not transfer wallet facts, evaluator labels, source balances or the
    # mapping between original wallets and public participants.
    return dict(schema=PROJECTION, checkpoint_id=data['checkpoint_id'],
                scope='offline_synthetic_arithmetic_only', production_admitted=False,
                workers=workers, history=history)


def fault_response_number(value, rounds, unfold):
    """An operator-only, one-based synthetic fault target; zero disables injection."""
    if type(value) is not int or not 0 <= value <= rounds:
        raise ValueError('Malicious response number must be 0 or between 1 and the campaign response limit')
    if value and not unfold:
        raise ValueError('Malicious response injection requires an unfolding lab campaign')
    return value


def participant_alias(alias_key, wallet):
    return 'worker-' + hmac.new(alias_key, wallet.encode(), hashlib.sha256).hexdigest()[:32]


def select_next(data, policy, consumed, alias_key, *, inject_fault=False, excluded=()):
    """Lab-only selection of ONE outstanding fixture, under current policy.

    No evaluator labels are consulted. Only the chosen response is projected.
    The private alias key is held outside the Agent campaign directory.
    """
    workers, history = economic_population(data, policy)
    excluded = set(excluded)
    item = next((x for x in history if x['id'] not in consumed
                 and participant_alias(alias_key, x['wallet']) not in excluded), None)
    if item is None:return None
    worker = next(w for w in workers if w['facts']['wallet'] == item['wallet'])
    facts = WalletFacts(**worker['facts'])
    estimates = [asdict(e) for e in estimate_three(facts)]
    if estimates != worker['estimates']:raise ValueError('Checkpoint estimator version or facts changed')
    alias = participant_alias(alias_key, facts.wallet)
    history_counts = {key: worker['fixture_observed_history'][key] for key in HISTORY_FIELDS}
    if any(type(v) is not int or v < 0 for v in history_counts.values()):raise ValueError('Invalid fixture history counts')
    if not re.fullmatch(r'case-[0-9]{7}', item['id']) or not isinstance(item['response'], str) or not re.fullmatch(r'[0-9]{1,3}', item['response']):raise ValueError('Invalid arithmetic fixture result')
    projected = dict(schema=PROJECTION,checkpoint_id=data['checkpoint_id'],workers=[dict(participant=alias,estimates=public_estimates(estimates),profile=disclosure.participant_profile(facts,history_counts))],history=[dict(id=item['id'],participant=alias,query=_query(item['query']),response=item['response'])])
    if inject_fault:
        # Test-only fault injection, after economic selection. No source mutation,
        # evaluator lookup, defect flag or trust metadata in the Agent observation.
        response=projected['history'][0]
        response['response']=str(sum(response['query']['operands'])+1)
    result=[];evaluate(projected,1,result.append)
    return result[0]


def require_projected(manifest):
    if manifest.get('evidenceClass') == SCOPE and manifest.get('identityProjection') != PROJECTION:
        raise ValueError('Archived checkpoint contains private identity data, exact historical statistics or superseded eligibility projection; start a new checkpoint campaign')


def read_copy(folder, manifest):
    require_projected(manifest)
    raw=(folder/'checkpoint-observable.json').read_bytes()
    if cp.digest(raw)!=manifest['plan']['checkpointDigest']:
        raise ValueError('Restored checkpoint digest mismatch')
    data=json.loads(raw)
    if (data.get('schema')!=PROJECTION or data['scope']!='offline_synthetic_arithmetic_only'
            or data['production_admitted'] is not False):
        raise ValueError('Invalid pseudonymous fixture scope')
    return data


def cell():
    return dict(policy='checkpoint-review',seed=0,inner=0,outer=0)


def evaluate(data, count, sink):
    if data.get('schema') != PROJECTION:
        raise ValueError('Private checkpoint must be projected before Agent evaluation')
    workers={w['participant']:w for w in data['workers']}
    n=0
    for item in data['history']:
        participant=item['participant']
        if not PARTICIPANT.fullmatch(participant):
            raise ValueError('Invalid pseudonymous participant')
        w=workers[participant]
        sink(dict(completion=dict(case_id=item['id'],account=participant,prompt=json.dumps(item['query'],sort_keys=True),answer=item['response'],critical=False,schema_valid=True),
                  decision=dict(disposition='Unverified',reason='Historical response awaiting user review',observations=[],evidence=[]),cost=0,
                  checkpoint=dict(id=data['checkpoint_id'],query=item['query'],estimates=w['estimates'],profile=w['profile'])))
        n+=1
        if n==count:break
    if n!=count:raise ValueError('Unexpected fixture count')
    return dict(totals=dict(cost=0,reviewed_history=n),checks={},ok=True)

def check(event):
    """Explicit user-selected arithmetic comparison; no evaluator truth read."""
    q=_query(event['checkpoint']['query']);a=q['operands']
    participant=event['completion']['account']
    if not PARTICIPANT.fullmatch(participant):
        raise ValueError('Invalid pseudonymous participant')
    expected=str(sum(a));answer=event['completion']['answer']
    return dict(schema='wec05be.review.v1',case=event['completion']['case_id'],participant=participant,expected=expected,observed=answer,
                verdict='match' if expected.encode()==answer.encode() else 'mismatch',cost=1,scope='synthetic arithmetic comparison only')


def engine_digest():
    import main_computer.stable_hub_wallet_trust as est
    return exp.digest({Path(m.__file__).name:hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() for m in (__import__(__name__,fromlist=['']),cp,est,disclosure, __import__('tools.stable_hub_lab.blackball',fromlist=['']))})
