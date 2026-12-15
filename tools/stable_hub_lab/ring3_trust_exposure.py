"""WEC03: offline collateral and audit policy bakeoff against unchanged WEC02.

All independent evidence is synthetic. No external account or network effects.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from tools.stable_hub_lab.ring3_trust_model import Job, write_report
from tools.stable_hub_lab.ring3_trust_population import Config, PopulationLedger, _rng, run_population

POLICIES = ('baseline', 'reserved', 'matured', 'adaptive', 'qualified', 'combined')


@dataclass(frozen=True)
class ExposurePolicy:
    name: str = 'combined'
    risk_window: int = 30
    maturity: int = 10
    coverage: int = 2
    qualification_pct: int = 10
    retry_limit: int = 2
    betrayal_after: int = 5

    def validate(self):
        if self.name not in POLICIES or not 1 <= self.risk_window <= 1000:
            raise ValueError('invalid policy or risk window')
        if not 0 <= self.maturity <= self.risk_window or not 1 <= self.coverage <= 20:
            raise ValueError('invalid maturity or coverage')
        if not 0 <= self.qualification_pct <= 100 or not 1 <= self.retry_limit <= 10 or self.betrayal_after < 0:
            raise ValueError('invalid qualification, retry or betrayal setting')


class SecuredLedger(PopulationLedger):
    """Same Ring 0 verdict authority and credit conservation as WEC01.

    Reservations are encumbrances, never a second balance. The simulator owns
    the monotonic tick clock and the exposure records; no user supplied clock.
    """
    def __init__(self, balances, keys, budget):
        super().__init__(balances, keys, budget)
        self.exposure = Counter()

    def reserve(self, account, amount):
        if amount <= 0 or self.exposure[account] + amount > self.accounts[account].bridge:
            raise ValueError('insufficient unencumbered collateral')
        self.exposure[account] += amount

    def release(self, account, amount):
        assert 0 < amount <= self.exposure[account]
        self.exposure[account] -= amount

    def withdraw(self, key, amount, *, hub):
        account = self.keys[key]; a = self.accounts[account]
        if (hub not in {'hub-a','hub-b','hub-c'} or amount <= 0 or a.cases or a.suspended
                or amount > a.bridge - self.exposure[account]):
            self.event('withdrawal_refused', account=account, hub=hub, amount=amount)
            return False
        a.bridge -= amount; self.withdrawn += amount
        self.event('withdrawal', account=account, hub=hub, amount=amount)
        return True

    def check_exposure(self, records):
        expected = Counter()
        for r in records.values():
            expected[r.account] += r.cover
        assert all(self.exposure[a] == expected[a] <= x.bridge for a, x in self.accounts.items())
        self.invariant()


@dataclass
class Risk:
    account: str
    key: str
    payout: int
    cover: int
    expected: int
    value: int
    cheat: bool
    wrong: bool
    born: int
    mature: int
    expires: int
    paid: bool = False
    due: int | None = None
    attempts: int = 0
    unresolved: bool = False


def run_secured(c: Config, p: ExposurePolicy, *, honest_account=None, betrayal=False):
    c.validate(); p.validate()
    if p.name == 'baseline':
        if honest_account is not None or betrayal:
            raise ValueError('baseline does not implement these interventions')
        return run_population(c)
    adaptive = p.name in {'adaptive','qualified','combined'}
    qualification = p.name in {'qualified','combined'}
    maturity = p.maturity if p.name in {'matured','combined'} else 0
    names = [f'a{i:03d}' for i in range(c.population)]
    shuffled = names.copy(); _rng(c.seed,0,'population').shuffle(shuffled)
    hn = c.population*c.hostile_pct//100
    hostile = set(shuffled[:hn]); incapable = set(shuffled[hn:hn+(c.population-hn)*c.incapable_pct//100])
    roles = {a: 'incapable' if a in incapable else 'honest' for a in names}
    for i,a in enumerate(sorted(hostile)):
        roles[a] = 'always' if i%2 == 0 else 'intermittent'
    keys = {f'{a}:{k}': a for a in names for k in ('key','alternate')}
    m = SecuredLedger(dict.fromkeys(names,c.initial_collateral),keys,c.rounds*(c.base+c.premium))
    stats = {a:Counter() for a in names}; t=Counter(); risks={}; detected={}; first_cheat={}
    confiscated = Counter(); timeline=[]

    def finish(jid):
        r = risks.pop(jid); m.release(r.account,r.cover)
        if jid in m.jobs: m.compact(jid)

    def pay(jid,r):
        # A scoped audit does not block other work; no payment of the audited job
        # until evidence is available. An unaudited maturity release is not proof.
        m.settle_unverified(jid); m.compact(jid); r.paid=True
        stats[r.account]['payout'] += r.payout; t['unverified_paid'] += r.payout
        if r.cheat:
            stats[r.account]['fraud_paid'] += r.payout; t['fraud_paid'] += r.payout
        if r.wrong: t['incorrect_unverified_paid'] += r.payout

    def schedule(jid,r,tick,reason):
        if r.due is not None or r.attempts >= p.retry_limit: return False
        r.due=tick+c.delay; r.attempts+=1; r.unresolved=False
        t['audits']+=1; stats[r.account]['audits']+=1; t[reason+'_audits']+=1
        if r.paid: t['retrospective_audits']+=1
        return True

    def observe(jid,r,tick):
        a=r.account; s=stats[a]; r.due=None
        pool=[b for b in names if b!=a and not m.accounts[b].suspended and not m.accounts[b].cases]
        reviewers=_rng(c.seed,r.born,f'panel:{r.attempts}').sample(pool,min(3,len(pool)))
        reviews=[]
        for b in reviewers:
            colludes=b in hostile and _rng(c.seed,r.born,f'review-{b}').randrange(100)<c.collusion_pct
            v=('valid' if a in hostile else 'invalid') if colludes else ('invalid' if r.wrong else 'valid')
            reviews.append((f'{b}:key',v))
        t['reviews']+=len(reviews); t['audit_resolutions']+=1
        if not r.cheat and not r.wrong and sum(v=='invalid' for _,v in reviews)*2>len(reviews):
            t['false_majority_accusations']+=1
        if r.cheat and sum(v=='valid' for _,v in reviews)*2>len(reviews): t['fraud_majority_valid']+=1
        available=_rng(c.seed,r.born,'evidence' if r.attempts==1 else f'evidence:{r.attempts}').randrange(100)<c.evidence_pct
        if not available:
            r.unresolved=True; t['inconclusive_attempts']+=1
            # No adverse verdict or account hold from mere absence of evidence.
            return
        if r.paid:
            # Replay archived receipt as zero-value evidence only. No duplicate
            # payment and no alteration of the original settled payout.
            m.jobs[jid]=Job(a,r.key,0,r.expected,value=r.value,submitted=True,status='submitted')
        before=m.confiscated
        if r.cheat:
            # Independent contradiction is the trigger, not a vote or timeout.
            assert m.report_distrust(jid,agent='ring3-agent',hub='hub-a',reason='independent execution contradiction')
            t['account_holds']+=1
            # Account-wide refusal is checked through the shared authority.
            if m.accounts[a].bridge:
                if m.withdraw(f'{a}:alternate',m.accounts[a].bridge,hub='hub-c'): t['hold_escapes']+=1
        outcome=m.adjudicate(jid,authority='ring0',reviews=reviews,execution_observed=not r.cheat)
        if outcome=='fraud':
            t['detections']+=1; s['detected']+=1; detected[a]=tick
            confiscated[a]+=m.confiscated-before
            if not r.cheat: t['false_convictions']+=1
            finish(jid)
            # Reject outstanding unadjudicated compensation on suspension;
            # this is an experimental cancellation policy, not another verdict.
            for other,q in list(risks.items()):
                if q.account!=a: continue
                if not q.paid:
                    j=m.jobs[other]; m.accounts[a].pending-=j.payout; m.budget+=j.payout
                    j.status='cancelled'; t['cancelled_pending']+=j.payout
                    m.event('suspension_cancelled_pending',job=other,account=a,payout=j.payout)
                if q.due is not None: t['cancelled_audits']+=1
                finish(other)
        else:
            if outcome=='cleared':
                s['verified']+=1
                if not r.paid: s['payout']+=r.payout
                if r.cheat: t['false_clearances']+=1
            elif outcome=='invalid_work': s['invalid']+=1
            else: raise AssertionError(outcome)
            finish(jid)

    def advance(tick, *, drain=False):
        for jid,r in list(risks.items()):
            if jid in risks and r.due is not None and r.due<=tick: observe(jid,r,tick)
        for jid,r in list(risks.items()):
            if r.due is not None: continue
            if r.unresolved:
                if adaptive and not drain and r.attempts<p.retry_limit: schedule(jid,r,tick,'retry')
                continue
            if not r.paid and r.mature<=tick: pay(jid,r)
            if r.expires<=tick:
                assert r.paid
                t['expired_unverified_exposure']+=r.cover
                if r.cheat: t['expired_fraud_paid']+=r.payout
                finish(jid)

    for tick in range(1,c.rounds+1):
        advance(tick)
        eligible=[]; pressure=[]
        for a in names:
            quote=m.quote(f'{a}:key',c.base,c.base+c.premium)
            if quote is None: continue
            if c.policy=='uniform': quote=c.base
            cover=p.coverage*quote
            if m.accounts[a].bridge-m.exposure[a]>=cover: eligible.append((a,quote))
            elif adaptive and m.exposure[a]: pressure.append(a)
        if pressure:
            # At most one extra pressure audit per demand tick; independent of truth.
            candidates=[(jid,r) for jid,r in risks.items() if r.account in pressure and r.due is None and r.attempts<p.retry_limit]
            if candidates:
                jid,r=min(candidates,key=lambda item:(item[1].born,item[0])); schedule(jid,r,tick,'pressure')
        if not eligible: t['unserved']+=1
        else:
            rng=_rng(c.seed,tick,'selection')
            qual=qualification and _rng(c.seed,tick,'qualification').randrange(100)<p.qualification_pct
            if qual:
                rank=lambda item:(stats[item[0]]['audits'],stats[item[0]]['assigned'])
                best=min(map(rank,eligible)); a,payout=rng.choice([x for x in eligible if rank(x)==best]); t['qualification_jobs']+=1
            elif c.policy=='uniform' or rng.randrange(100)<c.exploration_pct: a,payout=rng.choice(eligible)
            else:
                rank=lambda item:(min(m.key_verified[f'{item[0]}:key'],20)+min(m.accounts[item[0]].bridge//20,20),-item[1])
                best=max(map(rank,eligible)); a,payout=rng.choice([x for x in eligible if rank(x)==best])
            s=stats[a]; role=roles[a]; key=f'{a}:key'; jid=f'job-{tick}'
            cheat=(role=='always' or role=='intermittent' and _rng(c.seed,tick,'behavior').randrange(100)<c.cheat_pct)
            if betrayal and a in hostile: cheat=cheat and m.key_verified[key]>=p.betrayal_after
            if c.honest_counterfactual or a==honest_account: cheat=False
            wrong=role=='incapable' and _rng(c.seed,tick,'competence').randrange(100)<50
            if cheat: s['cheated']+=1; t['cheated']+=1; first_cheat.setdefault(a,tick)
            else: s['compute_cost']+=c.compute_cost
            s['assigned']+=1; t['assigned']+=1
            expected=_rng(c.seed,tick,'work').randrange(1000000); value=expected-int(wrong)
            cover=p.coverage*payout; m.reserve(a,cover); m.assign(jid,key,payout,expected); m.submit(jid,key,value)
            r=Risk(a,key,payout,cover,expected,value,cheat,wrong,tick,tick+maturity,tick+p.risk_window); risks[jid]=r
            if qual or _rng(c.seed,tick,'audit').randrange(100)<c.audit_pct: schedule(jid,r,tick,'qualification' if qual else 'random')
            elif not maturity: pay(jid,r)
            if a in hostile and _rng(c.seed,tick,'withdraw').randrange(100)<c.withdraw_pct:
                # Test all-balance withdrawal and then the legitimately free portion.
                amount=m.accounts[a].bridge
                if amount and m.withdraw(f'{a}:alternate',amount,hub='hub-b'): s['withdrawn']+=amount
                elif amount:
                    t['blocked_withdrawals']+=1
                    free=amount-m.exposure[a]
                    if free>0 and m.withdraw(f'{a}:alternate',free,hub='hub-c'): s['withdrawn']+=free
        m.check_exposure(risks)
        t['peak_exposure']=max(t['peak_exposure'],sum(m.exposure.values()))
        if tick%max(1,c.rounds//10)==0 or tick==c.rounds:
            timeline.append(dict(tick=tick,**dict(t),reserved=sum(m.exposure.values()),confiscated=m.confiscated))
    # Drain only already scheduled work. Do not advance risk/maturity horizons
    # artificially beyond the last scheduled resolution; report remaining risk.
    while any(r.due is not None for r in risks.values()):
        advance(min(r.due for r in risks.values() if r.due is not None),drain=True)
    m.check_exposure(risks)
    rows=[]
    for a in names:
        x=m.accounts[a]; s=stats[a]; wealth=x.bridge+s['withdrawn']
        rows.append(dict(account=a,role=roles[a],**dict(s),bridge=x.bridge,pending=x.pending,reserved=m.exposure[a],held=bool(x.cases),suspended=x.suspended,verified_key=m.key_verified[f'{a}:key'],wealth=wealth,net=wealth-c.initial_collateral-s['compute_cost'],liquid_wealth=s['withdrawn']+max(0,x.bridge-m.exposure[a]),confiscated=confiscated[a],detection_delay=detected[a]-first_cheat[a] if a in detected else None))
    groups={}
    for label, members in [('honest',[r for r in rows if r['role']=='honest']),('incapable',[r for r in rows if r['role']=='incapable']),('hostile',[r for r in rows if r['account'] in hostile])]:
        n=len(members); groups[label]=dict(accounts=n,mean_net=round(sum(r['net'] for r in members)/n,3) if n else None,assigned=sum(r.get('assigned',0) for r in members),detected=sum(r.get('detected',0) for r in members),withdrawn=sum(r.get('withdrawn',0) for r in members),held=sum(r['held'] for r in members))
    checks=dict(no_false_convictions=t['false_convictions']==0,no_false_clearances=t['false_clearances']==0,no_hold_escape=t['hold_escapes']==0,demand_accounted=t['assigned']+t['unserved']==c.rounds,audits_accounted=t['audits']==t['audit_resolutions']+t['cancelled_audits'],withdrawal_accounted=sum(r.get('withdrawn',0) for r in rows)==m.withdrawn,reservation_accounted=sum(m.exposure.values())==sum(r.cover for r in risks.values()))
    t['unresolved']=sum(r.unresolved for r in risks.values()); t['active_exposure']=sum(m.exposure.values())
    # Gross fraudulent payouts minus confiscation from the SAME account is only
    # a monetary coverage bound, not proof of restitution or recovered proceeds.
    t['uncovered_fraud_payout_bound']=sum(max(0,r.get('fraud_paid',0)-r['confiscated']) for r in rows)
    return dict(config=asdict(c),exposure_policy=asdict(p),betrayal=betrayal,honest_account=honest_account,ok=all(checks.values()),checks=checks,totals=dict(t),groups=groups,accounts=rows,timeline=timeline,ledger=m.snapshot(),verification_cost=t['audits']*c.audit_cost+t['reviews']*c.review_cost)


def experiment(configs, policies, *, individual=False, betrayal=False):
    runs=[]
    for c in configs:
        for p in policies:
            if p.name=='baseline' and betrayal: continue
            r=run_secured(c,p,betrayal=betrayal); r['exposure_policy']=asdict(p)
            if c.hostile_pct and r['groups']['hostile']['accounts']:
                cf=run_secured(replace(c,honest_counterfactual=True),p,betrayal=betrayal)
                r['paired_honest_gain']=round(cf['groups']['hostile']['mean_net']-r['groups']['hostile']['mean_net'],3)
                r['ok'] &= cf['ok']
                if individual and p.name!='baseline':
                    deviations=[]
                    for a in r['accounts']:
                        if a['role'] not in {'always','intermittent'}: continue
                        cf=run_secured(c,p,honest_account=a['account'],betrayal=betrayal)
                        b=next(x for x in cf['accounts'] if x['account']==a['account'])
                        deviations.append(dict(account=a['account'],honest_gain=b['net']-a['net'],actual_net=a['net'],honest_net=b['net']))
                        r['ok'] &= cf['ok']
                    r['individual_deviations']=deviations
            runs.append(r)
    return dict(schema='ring3-trust-exposure-v1',ok=all(r['ok'] for r in runs),runs=runs,limitations=[
        'Synthetic, conclusive execution evidence when available; no live proof, bridge, or authority protocol.',
        'Finite risk window releases unaudited exposure without proving truth; expired work is not retrospectively checked.',
        'Scoped inconclusive audits keep their own collateral and pending payment reserved; no appeal or expiry for unresolved evidence.',
        'Confiscation is WEC01 full remaining bridge balance; outstanding unpaid jobs are cancelled after suspension. Monetary coverage bound is not restitution.',
        'One demand per tick, constant payout and modeled costs; no real cost debits or verifier payments. Exposure is a payout multiple, not measured downstream harm.',
        'Default policies use identical seeded workload streams but endogenous selection changes trajectories. Baseline uses original WEC02 rules and reviewer streams.',
        'Individual deviations change one hostile account execution only; other behaviors remain fixed. Baseline individual deviations and betrayal not implemented.',
        'Final report retains unmatured and unresolved exposure; pending earnings excluded from net wealth.'])


def run_cli(argv=None, *, as_json=False):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json',action='store_true'); parser.add_argument('--sweep',action='store_true')
    parser.add_argument('--individual',action='store_true'); parser.add_argument('--betrayal',action='store_true')
    parser.add_argument('--seeds',type=int,nargs='+',default=[Config.seed]); parser.add_argument('--policies',nargs='+',choices=POLICIES,default=list(POLICIES))
    for name,value in asdict(Config()).items():
        if name in {'seed','honest_counterfactual'}: continue
        parser.add_argument('--'+name.replace('_','-'),type=type(value),default=value)
    for name,value in asdict(ExposurePolicy()).items():
        if name=='name': continue
        parser.add_argument('--'+name.replace('_','-'),type=type(value),default=value)
    args=vars(parser.parse_args(argv)); show=args.pop('json') or as_json; sweep=args.pop('sweep'); individual=args.pop('individual'); betrayal=args.pop('betrayal'); seeds=args.pop('seeds'); names=args.pop('policies')
    opts={k:args.pop(k) for k in asdict(ExposurePolicy()) if k!='name'}
    configs=[Config(**(args|dict(seed=s,hostile_pct=h,audit_pct=a))) for s in seeds for h in (0,25,50,90) for a in (1,5,10,25)] if sweep else [Config(**(args|dict(seed=s))) for s in seeds]
    result=experiment(configs,[ExposurePolicy(name=n,**opts) for n in names],individual=individual,betrayal=betrayal)
    path=write_report(result,Path('runtime/reports/stable-hub-lab/ring3-trust-exposure'))
    if show: print(json.dumps(result,indent=2,sort_keys=True))
    else:
        for r in result['runs']:
            t=r['totals']; g=r['groups']['hostile']; c=r['config']; p=r['exposure_policy']['name']
            print(f"WEC03 seed={c['seed']} hostile={c['hostile_pct']} audit={c['audit_pct']} policy={p} assigned={t.get('assigned',0)}/{c['rounds']} detected={g['detected']}/{g['accounts']} fraud_paid={t.get('fraud_paid',0)} coverage_bound={t.get('uncovered_fraud_payout_bound','n/a')} verification_cost={r['verification_cost']} unresolved={t.get('unresolved',0)} paired_gain={r.get('paired_honest_gain')}" )
        print(f"{'PASS_MODEL' if result['ok'] else 'FAIL_MODEL'} REPORT {path}")
    return 0 if result['ok'] else 1


if __name__=='__main__': raise SystemExit(run_cli())
