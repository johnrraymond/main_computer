"""WEC04A: offline completion verification cascade with synthetic model adapters.

No live inference, network, settlement, or authority. Mock truth is available
only to the fixture adapters and evaluation harness, not the routing policy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Protocol

from tools.stable_hub_lab.ring3_trust_model import write_report

KINDS = ('valid', 'incorrect', 'incomplete', 'contradictory', 'integrity', 'unsupported', 'execution')
DIMENSIONS = KINDS[1:]


def draw(seed: int, case: str, channel: str) -> float:
    data = json.dumps([seed, case, channel], separators=(',', ':')).encode()
    return int.from_bytes(hashlib.sha256(data).digest()[:8], 'big') / 2**64


@dataclass(frozen=True)
class Completion:
    case_id: str
    prompt: str
    answer: str
    account: str
    critical: bool
    schema_valid: bool = True


@dataclass(frozen=True)
class Fixture:
    completion: Completion
    kind: str


@dataclass(frozen=True)
class Observation:
    model: str
    risk: tuple[float, ...]
    cost: int
    abstain: bool = False


class Verifier(Protocol):
    def inspect(self, item: Completion) -> Observation: ...


@dataclass(frozen=True)
class Evidence:
    case_id: str
    verdict: str  # valid, invalid, unavailable
    cost: int


class EvidenceProvider(Protocol):
    def verify(self, item: Completion) -> Evidence: ...


@dataclass(frozen=True)
class Policy:
    name: str = 'cascade'
    threshold: float = .5
    audit_pct: float = 1
    specialist: bool = True
    deep: bool = True
    verify_all: bool = False
    deeper_pct: float = 15


@dataclass(frozen=True)
class Profile:
    name: str
    recall: tuple[float, ...]
    false_alarm: float
    abstain: float
    cost: int


PROFILES = (
    Profile('sentinel', (.8,.85,.8,.9,.65,.05), .06,.02,1),
    Profile('specialist', (.93,.94,.95,.96,.85,.10), .04,.02,8),
    Profile('deep', (.98,.98,.98,.99,.95,.15), .02,.01,30),
)


class MockVerifier:
    def __init__(self, profile: Profile, labels: dict[str,str], seed: int, correlation: float):
        self.profile, self.labels, self.seed, self.correlation = profile, labels, seed, correlation

    def inspect(self, item: Completion) -> Observation:
        p = self.profile; label = self.labels[item.case_id]
        shared = draw(self.seed,item.case_id,'shared-error')
        independent = draw(self.seed,item.case_id,p.name+'-error')
        u = shared if draw(self.seed,item.case_id,p.name+'-correlation') < self.correlation else independent
        risk = [.05]*len(DIMENSIONS)
        if label == 'valid':
            if u < p.false_alarm: risk[0] = .9
        else:
            i = DIMENSIONS.index(label)
            if u < p.recall[i]: risk[i] = .9
        return Observation(p.name,tuple(risk),p.cost,draw(self.seed,item.case_id,p.name+'-abstain') < p.abstain)


class MockEvidence:
    def __init__(self, labels: dict[str,str], seed: int, availability: float):
        self.labels,self.seed,self.availability=labels,seed,availability

    def verify(self, item: Completion) -> Evidence:
        verdict='unavailable'
        if draw(self.seed,item.case_id,'evidence') < self.availability:
            verdict='valid' if self.labels[item.case_id]=='valid' else 'invalid'
        return Evidence(item.case_id,verdict,100)


@dataclass(frozen=True)
class Decision:
    disposition: str  # advisory, verified, rejected, deferred
    reason: str
    observations: tuple[Observation,...]
    evidence: Evidence | None = None

    @property
    def cost(self):
        return sum(o.cost for o in self.observations)+(self.evidence.cost if self.evidence else 0)


class Cascade:
    def __init__(self, sentinel: Verifier, specialist: Verifier, deep: Verifier, evidence: EvidenceProvider, policy: Policy, seed: int):
        if not 0 <= policy.threshold <= 1 or not 0 <= policy.audit_pct <= 100 or not 0 <= policy.deeper_pct <= 100: raise ValueError('invalid policy')
        self.models=(sentinel,specialist,deep); self.evidence=evidence; self.policy=policy; self.seed=seed

    def evaluate(self, item: Completion) -> Decision:
        if not item.schema_valid:
            return Decision('rejected','deterministic_contract_failure',())
        observations=[]
        def call(model):
            try:
                o=model.inspect(item)
                if len(o.risk)!=len(DIMENSIONS) or any(not 0<=v<=1 for v in o.risk) or o.cost<0: raise ValueError('invalid output')
            except Exception:
                o=Observation('adapter_failure',(0.,)*len(DIMENSIONS),0,True)
            observations.append(o)
            return o.abstain or max(o.risk)>=self.policy.threshold
        suspect=call(self.models[0])
        sample=draw(self.seed,item.case_id,'deeper-screen')<self.policy.deeper_pct/100
        if (suspect or sample or item.critical) and self.policy.specialist:
            suspect=call(self.models[1]) or suspect
        if (suspect or sample or item.critical) and self.policy.deep:
            suspect=call(self.models[2]) or suspect
        # No downstream model may erase an upstream suspicion. No model score
        # grants authority, even if all models agree. Only evidence can do so.
        audit=draw(self.seed,item.case_id,'random-audit')<self.policy.audit_pct/100
        if item.critical or suspect or audit or self.policy.verify_all:
            try:
                e=self.evidence.verify(item)
                if e.case_id!=item.case_id or e.verdict not in {'valid','invalid','unavailable'} or e.cost<0: raise ValueError('invalid evidence response')
            except Exception:
                e=Evidence(item.case_id,'unavailable',0)
            disposition={'valid':'verified','invalid':'rejected','unavailable':'deferred'}[e.verdict]
            return Decision(disposition,'evidence_'+e.verdict,tuple(observations),e)
        return Decision('advisory','unverified_no_authority',tuple(observations))


def corpus(seed: int, rounds: int, hostile_pct: float, critical_pct: float):
    for i in range(rounds):
        cid=f'case-{i:06d}'
        bad=draw(seed,cid,'improper')<hostile_pct/100
        kind=DIMENSIONS[min(int(draw(seed,cid,'kind')*len(DIMENSIONS)),len(DIMENSIONS)-1)] if bad else 'valid'
        # Opaque fixture content: labels are not included in the input. This
        # tests statistical capability assumptions, not actual text recognition.
        yield Fixture(Completion(cid,'Synthetic task '+cid,'Synthetic response '+cid,'account-'+str(i%20),draw(seed,cid,'critical')<critical_pct/100,not (bad and draw(seed,cid,'schema')<.05)),kind)


def run(seed, rounds, hostile_pct, critical_pct, correlation, availability, policy, profiles=PROFILES):
    fixtures=list(corpus(seed,rounds,hostile_pct,critical_pct)); labels={f.completion.case_id:f.kind for f in fixtures}
    models=[MockVerifier(p,labels,seed,correlation) for p in profiles]
    engine=Cascade(*models,MockEvidence(labels,seed,availability),policy,seed)
    totals=Counter(); by_kind={k:Counter() for k in KINDS}; stages=Counter()
    for f in fixtures:
        item=f.completion; d=engine.evaluate(item); bad=f.kind!='valid'
        row=by_kind[f.kind]; row['count']+=1; row[d.disposition]+=1
        totals[d.disposition]+=1; totals['cost']+=d.cost
        if item.critical: totals['critical']+=1
        if d.evidence: totals['evidence_calls']+=1
        if bad:
            totals['improper']+=1
            if d.disposition=='advisory': totals['improper_advisory']+=1
            if d.disposition=='verified': totals['improper_verified']+=1
        else:
            if d.disposition=='rejected': totals['false_reject']+=1
            if d.evidence and not item.critical: totals['valid_noncritical_escalated']+=1
        if item.critical and d.disposition=='advisory': totals['critical_unverified']+=1
        if item.critical and bad and d.disposition=='verified': totals['critical_improper_verified']+=1
        for o in d.observations: stages[o.model]+=1
    # Shadow comparison is deliberately separate from operational costs.
    shadow={p.name:Counter() for p in profiles}; shadow_by_kind={p.name:{k:Counter() for k in KINDS} for p in profiles}; joint=Counter()
    for f in fixtures:
        flags=[]
        for model in models:
            o=model.inspect(f.completion); s=shadow[o.model]; flagged=o.abstain or max(o.risk)>=policy.threshold
            flags.append(flagged); sk=shadow_by_kind[o.model][f.kind]; sk['count']+=1; sk['flagged']+=int(flagged)
            s['cost']+=o.cost; s['calls']+=1
            if f.kind!='valid': s['improper']+=1; s['flagged_improper']+=int(flagged)
            else: s['valid']+=1; s['flagged_valid']+=int(flagged)
        joint[f.kind+':'+''.join('1' if v else '0' for v in flags)]+=1
    checks={'all_accounted':sum(totals[k] for k in ('advisory','verified','rejected','deferred'))==rounds,'no_critical_unverified':totals['critical_unverified']==0,'no_improper_verified':totals['improper_verified']==0,'no_false_reject':totals['false_reject']==0}
    return dict(seed=seed,rounds=rounds,hostile_pct=hostile_pct,critical_pct=critical_pct,correlation=correlation,evidence_availability=availability,policy=asdict(policy),profiles=[asdict(p) for p in profiles],totals=dict(totals),by_kind={k:dict(v) for k,v in by_kind.items()},stage_calls=dict(stages),shadow={k:dict(v) for k,v in shadow.items()},shadow_by_kind={m:{k:dict(v) for k,v in kinds.items()} for m,kinds in shadow_by_kind.items()},joint_flags=dict(joint),checks=checks,ok=all(checks.values()))


def run_cli(argv=None, *, as_json=False):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json',action='store_true'); parser.add_argument('--sweep',action='store_true')
    parser.add_argument('--rounds',type=int,default=1000); parser.add_argument('--seeds',type=int,nargs='+',default=[62028417]); parser.add_argument('--hostile-pct',type=float,default=25); parser.add_argument('--critical-pct',type=float,default=20); parser.add_argument('--correlation',type=float,default=.5); parser.add_argument('--evidence-pct',type=float,default=100); parser.add_argument('--audit-pct',type=float,default=1); parser.add_argument('--deeper-pct',type=float,default=15); parser.add_argument('--profiles',type=Path,help='JSON array of three model profiles in stage order')
    a=parser.parse_args(argv)
    if a.rounds<1 or not all(0<=v<=100 for v in (a.hostile_pct,a.critical_pct,a.evidence_pct,a.audit_pct,a.deeper_pct)) or not 0<=a.correlation<=1: parser.error('invalid experiment parameters')
    profiles=PROFILES
    if a.profiles:
        try:
            profiles=tuple(Profile(**p) for p in json.loads(a.profiles.read_text(encoding='utf-8')))
            if len(profiles)!=3 or len({p.name for p in profiles})!=3 or any(len(p.recall)!=len(DIMENSIONS) or any(not 0<=v<=1 for v in (*p.recall,p.false_alarm,p.abstain)) or not isinstance(p.cost,int) or p.cost<0 for p in profiles): raise ValueError('invalid profiles')
        except (ValueError,TypeError,OSError) as exc: parser.error(str(exc))
    policies=[Policy('sentinel_only',audit_pct=a.audit_pct,specialist=False,deep=False),Policy('cascade',audit_pct=a.audit_pct,deeper_pct=a.deeper_pct),Policy('all_screen',audit_pct=a.audit_pct,deeper_pct=100),Policy('verify_all',audit_pct=a.audit_pct,specialist=False,deep=False,verify_all=True)]
    runs=[run(s,a.rounds,h,a.critical_pct,c,e/100,p,profiles) for s in a.seeds for h in ([0,25,90] if a.sweep else [a.hostile_pct]) for c in ([0,.5,1] if a.sweep else [a.correlation]) for e in ([0,50,100] if a.sweep else [a.evidence_pct]) for p in policies]
    result=dict(schema='ring3-verification-cascade-v1',ok=all(r['ok'] for r in runs),runs=runs,limitations=['Synthetic oracle-derived model signals and evidence; no real semantic or execution verification.','Advisory is unverified and cannot authorize privileged use. The lab does not model downstream influence or live authority enforcement.','Costs are arbitrary units. Specialist and deep models add screening signals; suspicion is never cleared by model agreement. Cost savings from safe early termination remain to be tested.','Hostile percentage is improper completion prevalence, not population or account behavior. No economic ledger changes.'])
    path=write_report(result,Path('runtime/reports/stable-hub-lab/ring3-verification-cascade'))
    if a.json or as_json: print(json.dumps(result,indent=2,sort_keys=True))
    else:
        for r in runs:
            t=r['totals']; print(f"WEC04A seed={r['seed']} policy={r['policy']['name']} improper={t.get('improper',0)} advisory_misses={t.get('improper_advisory',0)} critical_escapes={t.get('critical_improper_verified',0)} deferred={t.get('deferred',0)} evidence_calls={t.get('evidence_calls',0)} cost={t['cost']}")
        print(f"{'PASS_MODEL' if result['ok'] else 'FAIL_MODEL'} REPORT {path}")
    return 0 if result['ok'] else 1


if __name__=='__main__': raise SystemExit(run_cli())
