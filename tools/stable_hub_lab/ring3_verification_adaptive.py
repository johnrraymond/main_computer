"""WEC04B: offline adaptive cascade; all model/evidence capabilities are hypotheses.

No live requests, settlement, execution or authority. The routing engine sees
only observations, profiles, and the host's criticality classification.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from tools.stable_hub_lab.ring3_trust_model import write_report
from tools.stable_hub_lab.ring3_verification_cascade import (
    Completion, DIMENSIONS, KINDS, MockVerifier, Profile, PROFILES, Observation,
    corpus, draw, run as run_control, Policy,
)

# A hypothetical execution-specific screening adapter, NOT execution proof.
EXECUTION = Profile('execution_screen', (.02,.02,.02,.02,.02,.95), .02,.01,4)
DEFAULT_PROFILES = (*PROFILES, EXECUTION)
SCOPES = ('semantic', 'execution')


@dataclass(frozen=True)
class ScopedEvidence:
    case_id: str
    scope: str
    verdict: str
    cost: int


class ScopedProvider(Protocol):
    def verify(self, item: Completion, scope: str) -> ScopedEvidence: ...


class MockScopedEvidence:
    def __init__(self, labels, seed, availability, costs=(80,20)):
        self.labels, self.seed, self.availability, self.costs = labels, seed, availability, costs

    def verify(self, item, scope):
        # Same availability event as WEC04A, for paired controls. An outage
        # affects both paths. Scope claims are separate, and synthetic.
        verdict = 'unavailable'
        if draw(self.seed,item.case_id,'evidence') < self.availability:
            label = self.labels[item.case_id]
            invalid = label == 'execution' if scope == 'execution' else label not in ('valid','execution')
            verdict = 'invalid' if invalid else 'valid'
        return ScopedEvidence(item.case_id,scope,verdict,self.costs[SCOPES.index(scope)])


@dataclass(frozen=True)
class AdaptivePolicy:
    name: str = 'adaptive'
    targets: tuple[float,...] = (.10,.10,.10,.05,.10,.05)
    audit_pct: float = 1
    # All profiles are treated as maximally correlated for routing by default.
    # The experiment may simulate any correlation independently.
    strict: bool = False
    force_evidence: bool = False
    threshold: float = .5


@dataclass(frozen=True)
class Result:
    disposition: str
    reason: str
    observations: tuple[Observation,...] = ()
    evidence: tuple[ScopedEvidence,...] = ()
    residual: tuple[float,...] = (1.,)*len(DIMENSIONS)

    @property
    def cost(self):
        return sum(x.cost for x in (*self.observations,*self.evidence))

    @property
    def authority_eligible(self):
        return self.disposition == 'verified' and {e.scope for e in self.evidence if e.verdict == 'valid'} == set(SCOPES)


def validate_profiles(profiles):
    if not profiles or len({p.name for p in profiles}) != len(profiles) or 'sentinel' not in {p.name for p in profiles}:
        raise ValueError('unique profiles including sentinel required')
    for p in profiles:
        if len(p.recall)!=len(DIMENSIONS) or any(not 0<=v<=1 for v in (*p.recall,p.false_alarm,p.abstain)) or type(p.cost) is not int or p.cost<0:
            raise ValueError('invalid profile')


def residual_bound(profiles):
    """Worst-dependence marginal miss bound, not per-item probability or proof.

    Without independence assumptions, P(all miss | defect) <= min marginal
    miss. Assumes claimed recall is valid on the deployment distribution;
    adaptive selection and adversarial shifts require separate evaluation.
    """
    return tuple(min((1-p.recall[i] for p in profiles),default=1.) for i in range(len(DIMENSIONS)))


class AdaptiveCascade:
    def __init__(self, profiles, models, evidence: ScopedProvider, policy, seed, evidence_costs=(80,20)):
        validate_profiles(profiles)
        if len(policy.targets)!=len(DIMENSIONS) or any(not 0<=x<=1 for x in policy.targets) or not 0<=policy.audit_pct<=100 or not 0<=policy.threshold<=1:
            raise ValueError('invalid policy')
        if len(evidence_costs)!=2 or any(type(x) is not int or x<0 for x in evidence_costs): raise ValueError('invalid evidence costs')
        if set(models)!={p.name for p in profiles}: raise ValueError('adapter/profile mismatch')
        self.profiles={p.name:p for p in profiles}; self.models=models; self.evidence=evidence; self.policy=policy; self.seed=seed; self.evidence_costs=evidence_costs

    def evaluate(self,item):
        if not item.schema_valid: return Result('rejected','deterministic_contract_failure')
        obs=[]; done=[]; evidence=[]; bound=residual_bound(done)

        def proof(first,reason):
            for scope in (first, next(s for s in SCOPES if s!=first)):
                expected=self.evidence_costs[SCOPES.index(scope)]
                try:
                    e=self.evidence.verify(item,scope)
                    if not isinstance(e,ScopedEvidence) or e.case_id!=item.case_id or e.scope!=scope or e.verdict not in ('valid','invalid','unavailable') or type(e.cost) is not int or e.cost<0:
                        raise ValueError('malformed evidence')
                except Exception:
                    e=ScopedEvidence(item.case_id,scope,'unavailable',expected)
                evidence.append(e)
                if e.verdict!='valid':
                    return Result('rejected' if e.verdict=='invalid' else 'deferred',reason+':'+scope+':'+e.verdict,tuple(obs),tuple(evidence),bound)
            return Result('verified',reason+':both_valid',tuple(obs),tuple(evidence),bound)

        # No reason to purchase screening when full evidence is mandatory.
        if item.critical or self.policy.strict or self.policy.force_evidence or draw(self.seed,item.case_id,'random-audit')<self.policy.audit_pct/100:
            return proof('execution','mandatory_evidence')
        if any(b>t+1e-12 for b,t in zip(residual_bound(self.profiles.values()),self.policy.targets)):
            return proof('execution','unreachable_screen_targets')
        remaining=set(self.profiles)
        while remaining:
            if not done:
                name='sentinel'
            else:
                if all(b<=t+1e-12 for b,t in zip(bound,self.policy.targets)):
                    return Result('advisory','screen_targets_met_no_authority',tuple(obs),(),bound)
                # Greedy reduction of worst-dependence target excess per cost.
                # No label, no ground truth, no claimed posterior is used.
                def merit(n):
                    p=self.profiles[n]; nxt=residual_bound([*done,p])
                    gain=sum(max(0,b-t)-max(0,a-t) for b,a,t in zip(bound,nxt,self.policy.targets))
                    return gain/max(1,p.cost)
                name=min(remaining,key=lambda n:(-merit(n),self.profiles[n].cost,n))
                if merit(name)<=1e-12 or sum(o.cost for o in obs)+self.profiles[name].cost>=sum(self.evidence_costs):
                    return proof('execution' if bound[-1]>self.policy.targets[-1]+1e-12 else 'semantic','screen_budget_or_capability')
            remaining.remove(name); p=self.profiles[name]
            try:
                o=self.models[name].inspect(item)
                if not isinstance(o,Observation) or o.model!=name or len(o.risk)!=len(DIMENSIONS) or any(not 0<=v<=1 for v in o.risk) or type(o.cost) is not int or o.cost!=p.cost or type(o.abstain) is not bool:
                    raise ValueError('malformed observation')
            except Exception:
                o=Observation(name,(0.,)*len(DIMENSIONS),p.cost,True)
            obs.append(o); done.append(p); bound=residual_bound(done)
            if o.abstain or max(o.risk)>=self.policy.threshold:
                scope='execution' if o.risk[-1]>=self.policy.threshold else 'semantic'
                return proof(scope,'screen_escalation')
        if all(b<=t+1e-12 for b,t in zip(bound,self.policy.targets)):
            return Result('advisory','screen_targets_met_no_authority',tuple(obs),(),bound)
        return proof('execution' if bound[-1]>self.policy.targets[-1]+1e-12 else 'semantic','screen_capability_exhausted')


def run(seed,rounds,hostile_pct,critical_pct,correlation,availability,policy,profiles=DEFAULT_PROFILES,evidence_costs=(80,20),focused_kind=None, *, event_sink=None):
    from dataclasses import replace
    fixtures=list(corpus(seed,rounds,hostile_pct,critical_pct))
    if focused_kind:
        fixtures=[replace(f,kind=focused_kind) if f.kind!='valid' else f for f in fixtures]
    labels={f.completion.case_id:f.kind for f in fixtures}
    models={p.name:MockVerifier(p,labels,seed,correlation) for p in profiles}
    engine=AdaptiveCascade(profiles,models,MockScopedEvidence(labels,seed,availability,evidence_costs),policy,seed,evidence_costs)
    totals=Counter(); by_kind={k:Counter() for k in KINDS}; stages=Counter(); routes=Counter()
    for f in fixtures:
        d=engine.evaluate(f.completion); k=f.kind; bad=k!='valid'; row=by_kind[k]; row['count']+=1; row[d.disposition]+=1
        totals[d.disposition]+=1; totals['cost']+=d.cost; routes[d.reason]+=1
        totals['critical']+=int(f.completion.critical); totals['improper']+=int(bad)
        totals['improper_advisory']+=int(bad and d.disposition=='advisory'); totals['improper_verified']+=int(bad and d.authority_eligible)
        totals['critical_unverified']+=int(f.completion.critical and d.disposition=='advisory')
        totals['false_reject']+=int(not bad and d.disposition=='rejected')
        totals['evidence_calls']+=len(d.evidence); totals['evidence_items']+=bool(d.evidence)
        totals['authority_mismatch']+=int((d.disposition=='verified')!=d.authority_eligible)
        for o in d.observations: stages[o.model]+=1
        for e in d.evidence: stages['proof_'+e.scope]+=1
        if event_sink is not None:
            # Recorded observations only; evaluator truth remains outside this projection.
            event_sink(dict(completion=asdict(f.completion), decision=asdict(d), cost=d.cost))
    checks={'all_accounted':sum(totals[k] for k in ('advisory','verified','rejected','deferred'))==rounds,'no_critical_unverified':totals['critical_unverified']==0,'no_improper_verified':totals['improper_verified']==0,'no_false_reject':totals['false_reject']==0,'authority_requires_both_scopes':totals['authority_mismatch']==0}
    rates={k:round(by_kind[k]['advisory']/by_kind[k]['count'],6) for k in DIMENSIONS if by_kind[k]['count']}
    return dict(seed=seed,rounds=rounds,hostile_pct=hostile_pct,critical_pct=critical_pct,correlation=correlation,evidence_availability=availability,focused_kind=focused_kind,policy=asdict(policy),profiles=[asdict(p) for p in profiles],evidence_costs=evidence_costs,totals=dict(totals),by_kind={k:dict(v) for k,v in by_kind.items()},stage_calls=dict(stages),routes=dict(routes),miss_rates=rates,worst_class_miss=max(rates.values(),default=None),worst_class=max(rates,key=rates.get) if rates else None,checks=checks,ok=all(checks.values()))


def run_cli(argv=None,*,as_json=False):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--json',action='store_true'); p.add_argument('--sweep',action='store_true'); p.add_argument('--focused',action='store_true',help='separate stress run for each defect class'); p.add_argument('--rounds',type=int,default=1000); p.add_argument('--seeds',nargs='+',type=int,default=[62028417]); p.add_argument('--hostile-pct',type=float,default=25); p.add_argument('--critical-pct',type=float,default=20); p.add_argument('--correlation',type=float,default=.5); p.add_argument('--evidence-pct',type=float,default=100); p.add_argument('--audit-pct',type=float,default=1); p.add_argument('--targets',type=float,nargs=6,default=AdaptivePolicy().targets); p.add_argument('--profiles',type=Path); p.add_argument('--evidence-costs',type=int,nargs=2,default=[80,20]); p.add_argument('--policies',nargs='+',choices=['sentinel_only','cascade','all_screen','verify_all','adaptive_semantic','adaptive','strict'],default=['sentinel_only','cascade','all_screen','verify_all','adaptive_semantic','adaptive','strict']); a=p.parse_args(argv)
    if a.rounds<1 or not all(0<=v<=100 for v in (a.hostile_pct,a.critical_pct,a.evidence_pct,a.audit_pct)) or not 0<=a.correlation<=1 or any(not 0<=x<=1 for x in a.targets) or any(x<0 for x in a.evidence_costs): p.error('invalid parameters')
    profiles=DEFAULT_PROFILES
    if a.profiles:
        try:
            profiles=tuple(Profile(**v) for v in json.loads(a.profiles.read_text(encoding='utf-8'))); validate_profiles(profiles)
        except (ValueError,TypeError,OSError) as exc: p.error(str(exc))
    runs=[]
    for seed in a.seeds:
        for h in ([0,25,90] if a.sweep else [a.hostile_pct]):
            for corr in ([0,.5,1] if a.sweep else [a.correlation]):
                for avail in ([0,.5,1] if a.sweep else [a.evidence_pct/100]):
                    for kind in (DIMENSIONS if a.focused else [None]):
                        for name in a.policies:
                            if name in ('sentinel_only','cascade','all_screen','verify_all'):
                                if kind: continue  # WEC04A corpus does not support focused labels
                                r=run_control(seed,a.rounds,h,a.critical_pct,corr,avail,Policy(name,audit_pct=a.audit_pct,specialist=name in ('cascade','all_screen'),deep=name in ('cascade','all_screen'),verify_all=name=='verify_all',deeper_pct=100 if name=='all_screen' else 15))
                                rates={k:round(v.get('advisory',0)/v['count'],6) for k,v in r['by_kind'].items() if k!='valid' and v.get('count')}; r['miss_rates']=rates; r['worst_class_miss']=max(rates.values(),default=None); r['worst_class']=max(rates,key=rates.get) if rates else None
                            else:
                                use=tuple(x for x in profiles if x.name!='execution_screen') if name=='adaptive_semantic' else profiles
                                r=run(seed,a.rounds,h,a.critical_pct,corr,avail,AdaptivePolicy(name,tuple(a.targets),a.audit_pct,strict=name=='strict'),use,tuple(a.evidence_costs),kind)
                            runs.append(r); t=r['totals'];
                            if not (a.json or as_json): print(f"WEC04B seed={seed} hostile={h} corr={corr} evidence={avail} focus={kind or 'mixed'} policy={name} misses={t.get('improper_advisory',0)} worst={r['worst_class']}:{r['worst_class_miss']} verified_bad={t.get('improper_verified',0)} deferred={t.get('deferred',0)} cost={t['cost']}",flush=True)
    if not runs: p.error('no configurations selected; focused mode needs adaptive/strict policies')
    result=dict(schema='ring3-verification-adaptive-v1',ok=all(r['ok'] for r in runs),runs=runs,limitations=['All signals and evidence are synthetic; full evidence is assumed correct when available.','The execution screen is an assumed complementary signal, not a receipt, proof or real model.','The two evidence scopes are independent requirements, not independent availability: the same outage event affects both. Default costs 80/20 are hypothetical; WEC04A controls retain their original cost of 100.','Nominal worst-dependence recall bounds assume valid marginal capabilities; they are not per-item risk, calibrated probabilities or guarantees against adaptive adversaries.','Advisory misses are not accepted authority; downstream Agent isolation, economic ledger and live evidence are not implemented.','PASS_MODEL means fixture invariants only; class misses and deferrals are explicitly reported. WEC04A controls always use original profiles and costs.'])
    path=write_report(result,Path('runtime/reports/stable-hub-lab/ring3-verification-adaptive'))
    if a.json or as_json: print(json.dumps(result,indent=2,sort_keys=True))
    else: print(f"{'PASS_MODEL' if result['ok'] else 'FAIL_MODEL'} REPORT {path}")
    return 0 if result['ok'] else 1


if __name__=='__main__': raise SystemExit(run_cli())
