"""Internal participant disclosure policy, independent of estimation and accounting.

Pure projection only; not a live endpoint or anonymity guarantee. Exact inputs
stay with the authorized caller. Output is deliberately coarse and versioned.
"""
from dataclasses import dataclass
from main_computer.stable_hub_wallet_trust import CREDIT_WEI, WalletFacts


@dataclass(frozen=True)
class DisclosurePolicy:
    completed: tuple[int, ...] = (1, 10, 100, 1000, 10000)
    verified: tuple[int, ...] = (1, 10, 50, 100, 1000)
    outstanding: tuple[int, ...] = (1, 10, 100, 1000)
    credits: tuple[int, ...] = (1, 100, 1000, 10000)
    rate: tuple[int, ...] = (50, 75, 90, 95, 100)
    score_step_bps: int = 500
    minimum_rate_samples: int = 10


POLICY = DisclosurePolicy()
VERSION = 'participant-disclosure-v2'


def _edges(edges):
    if not edges or any(type(x) is not int or x <= 0 for x in edges) or tuple(sorted(set(edges))) != edges:
        raise ValueError('Invalid disclosure boundaries')


def bucket(value, edges):
    _edges(edges)
    if value is None:
        return 'Unknown'
    if type(value) is not int or value < 0:
        raise ValueError('Invalid disclosure count')
    if value == 0:
        return '0'
    lo = 1
    for edge in edges:
        if value < edge:
            return f'{lo:,}–{edge-1:,}' if lo != edge-1 else str(lo)
        lo = edge
    return f'{lo:,}+'


def rate_bucket(matches, total, policy=POLICY):
    if not 0 <= matches <= total:
        raise ValueError('Invalid verification counts')
    if total < policy.minimum_rate_samples:
        return 'Insufficient sample'
    _edges(policy.rate)
    if policy.rate[-1] != 100:
        raise ValueError('Rate boundaries must end at 100')
    rate = 100 * matches // total
    lo = 0
    for upper in policy.rate:
        if rate < upper:
            return f'{lo}–{upper-1}%'
        lo = upper
    return '100%'


def round_proxy(value, policy=POLICY):
    step = policy.score_step_bps
    if type(step) is not int or step < 500 or 10000 % step:
        raise ValueError('Disclosure precision must be at least five percentage points')
    if value is None:
        return None
    if type(value) is not int or not 0 <= value < 10000:
        raise ValueError('Invalid experimental proxy')
    # Never publish 100% for an unverified proxy, even if near that bound.
    return min(10000-step, ((value+step//2)//step)*step)


def participant_profile(facts: WalletFacts, history, policy=POLICY):
    """Bucket authorized observations; fixture check counts are not real evidence."""
    good, bad = history['verified_match'], history['verified_mismatch']
    if type(bad) is not int or bad != 0:
        raise ValueError('Active profile requires no established fixture trust violation')
    balance = facts.available_credit_wei
    balance_range = ('Under 1' if balance is not None and 0 < balance < CREDIT_WEI
                     else bucket(None if balance is None else balance//CREDIT_WEI, policy.credits))
    return [
        dict(id='completed', label='Completed requests', value=bucket(history['succeeded'],policy.completed)),
        dict(id='outstanding', label='Unverified responses', value=bucket(history['outstanding'],policy.outstanding)),
        dict(id='balance', label='Credit balance', value=balance_range),
        dict(id='failed', label='Execution failures', value=bucket(history['failed'],policy.completed)),
        dict(id='truncated', label='Truncated responses', value='Unknown'),
        dict(id='timeouts', label='Timeouts', value='Unknown'),
        dict(id='matches', label='Verified matches', value=bucket(good,policy.verified)),
        dict(id='eligibility', label='Hub eligibility', value='Eligible (fixture)'),
        dict(id='age', label='Participant age', value='Unknown'),
        dict(id='recency', label='Last verification', value='Unknown'),
    ]
