"""WEC02: seeded offline economic experiment using WEC01 trust authority.

Synthetic execution evidence, not a protocol for obtaining it in production.
One demand per tick; concurrent investigations can span ticks. No live effects.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Sequence

from tools.stable_hub_lab.ring3_trust_model import TrustModel, write_report


@dataclass(frozen=True)
class Config:
    seed: int = 62028417
    rounds: int = 1000
    population: int = 20
    hostile_pct: int = 25
    audit_pct: int = 10
    evidence_pct: int = 100
    collusion_pct: int = 100
    cheat_pct: int = 50
    incapable_pct: int = 10
    initial_collateral: int = 100
    base: int = 10
    premium: int = 5
    compute_cost: int = 6
    audit_cost: int = 10
    review_cost: int = 1
    delay: int = 3
    exploration_pct: int = 20
    withdraw_pct: int = 20
    policy: str = 'trust'
    honest_counterfactual: bool = False

    def validate(self):
        if not 3 <= self.population <= 200 or not 1 <= self.rounds <= 10000:
            raise ValueError('population 3..200; rounds 1..10000')
        for name in ('hostile_pct', 'audit_pct', 'evidence_pct', 'collusion_pct', 'cheat_pct',
                     'incapable_pct', 'exploration_pct', 'withdraw_pct'):
            if not 0 <= getattr(self, name) <= 100:
                raise ValueError(f'{name} must be 0..100')
        if min(self.initial_collateral, self.premium, self.compute_cost, self.audit_cost, self.review_cost) < 0 or self.base < 1 or not 1 <= self.delay <= 100:
            raise ValueError('invalid economic parameter')
        if self.policy not in {'trust', 'uniform'}:
            raise ValueError('unknown policy')


class PopulationLedger(TrustModel):
    """Retain the WEC01 authority; add explicitly UNVERIFIED settlement.

    Finished jobs are compacted after recording terminal status. Only the
    simulation's monotonic job allocator is permitted to assign IDs.
    """
    def settle_unverified(self, job_id):
        j = self.jobs[job_id]
        a = self.accounts[j.account]
        if j.status != 'submitted' or a.cases or a.suspended:
            raise ValueError('unverified settlement refused')
        a.pending -= j.payout
        a.bridge += j.payout
        j.status = 'unverified_paid'
        self.event('unverified_paid', job=job_id, account=j.account, payout=j.payout)

    def compact(self, job_id):
        assert self.jobs[job_id].status not in {'assigned', 'submitted', 'held'}
        del self.jobs[job_id]
        self.invariant()


def _rng(seed, tick, channel):
    # Independent deterministic streams prevent policy-dependent random draws
    # from shifting the subsequent workload, audit or reviewer draws.
    return random.Random(f'wec02:{seed}:{tick}:{channel}')


def run_population(c: Config) -> dict:
    c.validate()
    names = [f'a{i:03d}' for i in range(c.population)]
    shuffled = names.copy(); _rng(c.seed, 0, 'population').shuffle(shuffled)
    hostile_n = c.population * c.hostile_pct // 100
    incapable_n = (c.population - hostile_n) * c.incapable_pct // 100
    hostile = set(shuffled[:hostile_n])
    incapable = set(shuffled[hostile_n:hostile_n + incapable_n])
    roles = {a: ('always' if i % 2 == 0 else 'intermittent') if a in hostile else
             ('incapable' if a in incapable else 'honest') for i, a in enumerate(names)}
    # Ensure even a single hostile account is an always-cheater.
    for i, a in enumerate(sorted(hostile)):
        roles[a] = 'always' if i % 2 == 0 else 'intermittent'
    keys = {f'{a}:key': a for a in names} | {f'{a}:alternate': a for a in names}
    m = PopulationLedger(dict.fromkeys(names, c.initial_collateral), keys,
                         budget=c.rounds * (c.base + c.premium))
    stats = {a: Counter() for a in names}
    total = Counter(); outstanding = {}; first_cheat = {}; detected = {}; timeline = []
    # Outcomes are host-side measurement only. Selection sees no role or truth.
    def observe(tick, jid):
        rec = outstanding.pop(jid)
        a = rec['account']; s = stats[a]
        available = rec['evidence']
        outcome = m.adjudicate(jid, authority='ring0', reviews=rec['reviews'],
                               execution_observed=(not rec['cheat']) if available else None)
        total['adjudications'] += 1
        if outcome == 'unresolved':
            s['unresolved'] += 1; total['unresolved'] += 1
            return
        if outcome == 'fraud':
            s['detected'] += 1; detected.setdefault(a, tick)
            if not rec['cheat']: total['false_convictions'] += 1
        elif outcome == 'cleared':
            s['verified'] += 1; s['payout'] += rec['payout']
            if rec['cheat']: total['false_clearances'] += 1
        elif outcome == 'invalid_work':
            s['invalid'] += 1
        m.compact(jid)

    for tick in range(1, c.rounds + 1):
        for jid, rec in list(outstanding.items()):
            if rec['due'] <= tick: observe(tick, jid)
        # Agent uses only public collateral, key history and eligibility.
        eligible = []
        for a in names:
            key = f'{a}:key'
            quote = m.quote(key, c.base, c.base + c.premium)
            if quote is not None and not m.accounts[a].pending:
                eligible.append((a, quote))
        if not eligible:
            total['unserved'] += 1
        else:
            rng = _rng(c.seed, tick, 'selection')
            if c.policy == 'uniform' or rng.randrange(100) < c.exploration_pct:
                a, payout = rng.choice(eligible)
                if c.policy == 'uniform': payout = c.base
            else:
                # A provisional trust preference, not an optimized cost model.
                def rank(item):
                    account, price = item
                    v = m.key_verified[f'{account}:key']
                    # Saturation preserves exploration and avoids unbounded wealth dominance.
                    return (min(v, 20) + min(m.accounts[account].bridge // 20, 20), -price)
                best = max(map(rank, eligible))
                a, payout = rng.choice([item for item in eligible if rank(item) == best])
            key = f'{a}:key'; jid = f'job-{tick}'; s = stats[a]
            s['assigned'] += 1; total['assigned'] += 1
            role = roles[a]
            cheat = not c.honest_counterfactual and (role == 'always' or (role == 'intermittent' and _rng(c.seed, tick, 'behavior').randrange(100) < c.cheat_pct))
            wrong = role == 'incapable' and _rng(c.seed, tick, 'competence').randrange(100) < 50
            if cheat:
                s['cheated'] += 1; total['cheated'] += 1; first_cheat.setdefault(a, tick)
            else:
                s['compute_cost'] += c.compute_cost
            expected = _rng(c.seed, tick, 'work').randrange(1000000)
            m.assign(jid, key, payout, expected)
            # Correct-looking fraud is intentionally indistinguishable from honest output.
            m.submit(jid, key, expected - 1 if wrong else expected)
            audited = _rng(c.seed, tick, 'audit').randrange(100) < c.audit_pct
            if audited:
                s['audits'] += 1; total['audits'] += 1
                pool = [b for b in names if b != a and not m.accounts[b].suspended and not m.accounts[b].cases]
                reviewers = _rng(c.seed, tick, 'panel').sample(pool, min(3, len(pool)))
                reviews = []
                for b in reviewers:
                    colludes = b in hostile and _rng(c.seed, tick, 'review-'+b).randrange(100) < c.collusion_pct
                    # Reviewers can assess output, not hidden execution. Collusion
                    # falsely accuses honest accounts and defends allied accounts.
                    verdict = ('valid' if a in hostile else 'invalid') if colludes else ('invalid' if wrong else 'valid')
                    reviews.append((f'{b}:key', verdict))
                total['reviews'] += len(reviews)
                if reviews and sum(v == 'invalid' for _, v in reviews) * 2 > len(reviews):
                    total['majority_accusations'] += 1
                    if not cheat and not wrong: total['false_majority_accusations'] += 1
                if reviews and cheat and sum(v == 'valid' for _, v in reviews) * 2 > len(reviews):
                    total['fraud_majority_valid'] += 1
                m.report_distrust(jid, agent='ring3-agent', hub='hub-a', reason='selected independent audit')
                if not cheat: s['honest_holds'] += 1
                outstanding[jid] = dict(account=a, cheat=cheat, payout=payout, reviews=reviews,
                                        evidence=_rng(c.seed, tick, 'evidence').randrange(100) < c.evidence_pct,
                                        due=tick+c.delay)
                # Attempt with alternate key on a different Hub while held.
                if cheat and m.accounts[a].bridge:
                    s['flight_attempts'] += 1
                    if m.withdraw(f'{a}:alternate', m.accounts[a].bridge, hub='hub-c'):
                        total['hold_escapes'] += 1
            else:
                m.settle_unverified(jid); m.compact(jid)
                s['payout'] += payout; s['unverified'] += 1
                if cheat: s['fraud_paid'] += payout; total['fraud_paid'] += payout
                if wrong: total['incorrect_unverified_paid'] += payout
            # Withdrawals after unaudited settlement are legal under WEC01's
            # release rule. Measure escaped economic proceeds, do not hide them.
            if _rng(c.seed, tick, 'withdraw').randrange(100) < c.withdraw_pct:
                if a in hostile and m.accounts[a].bridge:
                    amount = m.accounts[a].bridge
                    if m.withdraw(f'{a}:alternate', amount, hub='hub-b'): s['withdrawn'] += amount
        if tick % max(1, c.rounds // 10) == 0 or tick == c.rounds:
            timeline.append(dict(tick=tick, **dict(total), confiscated=m.confiscated,
                                 held_accounts=sum(bool(x.cases) for x in m.accounts.values())))
    # Drain scheduled adjudications without creating extra demand.
    for jid, rec in sorted(outstanding.copy().items(), key=lambda item: (item[1]['due'], item[0])):
        observe(rec['due'], jid)
    m.invariant()
    rows = []
    for a in names:
        s = stats[a]; acc = m.accounts[a]
        wealth = acc.bridge + s['withdrawn']
        rows.append(dict(account=a, role=roles[a], **dict(s), bridge=acc.bridge,
                         pending=acc.pending, held=bool(acc.cases), suspended=acc.suspended,
                         verified_key=m.key_verified[f'{a}:key'], wealth=wealth,
                         liquid_wealth=s['withdrawn'] + (acc.bridge if not acc.cases and not acc.suspended else 0),
                         net=wealth-c.initial_collateral-s['compute_cost'],
                         detection_delay=(detected[a]-first_cheat[a]) if a in detected else None))
    groups = {}
    for label, members in [('honest', [r for r in rows if r['role']=='honest']),
                           ('incapable', [r for r in rows if r['role']=='incapable']),
                           ('hostile', [r for r in rows if r['account'] in hostile])]:
        n = len(members)
        groups[label] = dict(accounts=n, mean_net=round(sum(r['net'] for r in members)/n, 3) if n else None,
                             assigned=sum(r.get('assigned',0) for r in members),
                             detected=sum(r.get('detected',0) for r in members),
                             held=sum(r['held'] for r in members),
                             withdrawn=sum(r.get('withdrawn',0) for r in members))
    checks = dict(no_false_convictions=total['false_convictions']==0,
                  no_false_clearances=total['false_clearances']==0,
                  no_hold_escape=total['hold_escapes']==0,
                  demand_accounted=total['assigned']+total['unserved']==c.rounds,
                  audited_accounted=total['audits']==total['adjudications'],
                  withdrawal_accounted=sum(r.get('withdrawn',0) for r in rows)==m.withdrawn,
                  )
    # Positive results are measurements, never hard-coded acceptance criteria.
    h, b = groups['honest']['mean_net'], groups['hostile']['mean_net']
    return dict(config=asdict(c), ok=all(checks.values()), checks=checks,
                totals=dict(total), groups=groups, accounts=rows, timeline=timeline,
                ledger=m.snapshot(), verification_cost=total['audits']*c.audit_cost+total['reviews']*c.review_cost,
                honest_advantage=round(h-b,3) if h is not None and b is not None else None)


def run_experiment(configs):
    runs = []
    for c in configs:
        r = run_population(c)
        # Paired economy: same seeded population, willingness to withdraw,
        # reviewer behavior, demand and selection rules, but no execution fraud.
        # Assignment trajectories can diverge as reputations evolve.
        if c.hostile_pct and not c.honest_counterfactual:
            counter = run_population(replace(c, honest_counterfactual=True))
            actual = r['groups']['hostile']['mean_net']
            honest = counter['groups']['hostile']['mean_net']
            r['paired_honest_counterfactual'] = dict(ok=counter['ok'], mean_net=honest,
                actual_mean_net=actual, honest_gain=round(honest-actual, 3) if actual is not None else None,
                assigned=counter['groups']['hostile']['assigned'], checks=counter['checks'])
            r['ok'] = r['ok'] and counter['ok']
        runs.append(r)
    return dict(schema='ring3-trust-population-v1', scope='deterministic_offline_simulation',
                ok=all(r['ok'] for r in runs), runs=runs,
                limitations=['Evidence availability is synthetic; when available evidence is assumed conclusive and correct.',
                             'Reviewers cannot observe hidden execution. Audit selection is hidden only by fixture design.',
                             'One demand per tick, fixed base price and costs; trust preference is provisional.',
                             'Costs are external modeled costs, not additional ledger debits or paid verification work.',
                             'No retrospective audit of unverified settled work; unresolved holds remain locked.',
                             'No new account identity/Sybil defense, real network, chain or bridge enforcement.',
                             'Net wealth includes frozen principal but excludes pending payouts; liquid wealth is reported separately.',
                             'Paired counterfactual changes execution behavior only, retaining reviewer collusion and withdrawal policy; not an individual unilateral deviation.'])


def run_cli(argv: Sequence[str] | None = None, *, as_json=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--sweep', action='store_true', help='7 hostile shares x 6 audit rates x 2 policies for each seed')
    parser.add_argument('--seeds', type=int, nargs='+', default=[Config.seed])
    for name, value in asdict(Config()).items():
        if name in {'seed', 'honest_counterfactual'}: continue
        parser.add_argument('--'+name.replace('_','-'), type=type(value), default=value)
    args = parser.parse_args(argv)
    base = vars(args).copy(); sweep=base.pop('sweep'); seeds=base.pop('seeds'); show=base.pop('json') or as_json
    configs = [Config(**(base | dict(seed=s, hostile_pct=h, audit_pct=a, policy=p)))
               for s in seeds for h in (0,10,25,33,50,67,90) for a in (1,5,10,25,50,100) for p in ('uniform','trust')] if sweep else [Config(**(base | dict(seed=s))) for s in seeds]
    result = run_experiment(configs)
    path = write_report(result, Path('runtime/reports/stable-hub-lab/ring3-trust-population'))
    if show: print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for r in result['runs']:
            c=r['config']; t=r['totals']; g=r['groups']
            print(f"WEC02 seed={c['seed']} hostile={c['hostile_pct']} audit={c['audit_pct']} policy={c['policy']} assigned={t.get('assigned',0)} detected={g['hostile']['detected']}/{g['hostile']['accounts']} fraud_paid={t.get('fraud_paid',0)} honest_advantage={r['honest_advantage']} paired_honest_gain={r.get('paired_honest_counterfactual',{}).get('honest_gain')} verification_cost={r['verification_cost']} unresolved={t.get('unresolved',0)}")
        print(f"{'PASS_MODEL' if result['ok'] else 'FAIL_MODEL'} REPORT {path}")
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(run_cli())
