from dataclasses import replace
import pytest
from tools.stable_hub_lab.ring3_verification_adaptive import (
    AdaptiveCascade, AdaptivePolicy, DEFAULT_PROFILES, EXECUTION, ScopedEvidence,
    residual_bound, run, MockScopedEvidence,
)
from tools.stable_hub_lab.ring3_verification_cascade import Completion, Observation, DIMENSIONS, PROFILES

ITEM=Completion('x','prompt','answer','a',False)

class Model:
    def __init__(self,p): self.p=p; self.risk=(0.,)*6; self.calls=0; self.abstain=False
    def inspect(self,item): self.calls+=1; return Observation(self.p.name,self.risk,self.p.cost,self.abstain)

class Proof:
    def __init__(self): self.calls=[]; self.verdicts={}; self.wrong=False
    def verify(self,item,scope):
        self.calls.append(scope)
        return ScopedEvidence(item.case_id,'other' if self.wrong else scope,self.verdicts.get(scope,'valid'),80 if scope=='semantic' else 20)

def make(policy=AdaptivePolicy(audit_pct=0),profiles=DEFAULT_PROFILES):
    models={p.name:Model(p) for p in profiles}; proof=Proof()
    return AdaptiveCascade(profiles,models,proof,policy,1),models,proof

def test_critical_direct_both_scopes():
    engine,models,proof=make(); d=engine.evaluate(replace(ITEM,critical=True))
    assert d.authority_eligible and proof.calls==['execution','semantic'] and not any(m.calls for m in models.values())

def test_semantic_only_proof_not_authority():
    engine,models,proof=make(); proof.verdicts['execution']='unavailable'; models['sentinel'].risk=(.9,0,0,0,0,0)
    d=engine.evaluate(ITEM); assert d.disposition=='deferred' and not d.authority_eligible and proof.calls==['semantic','execution']

def test_early_invalid_skips_other_proof_and_models():
    engine,models,proof=make(); proof.verdicts['execution']='invalid'; d=engine.evaluate(replace(ITEM,critical=True))
    assert d.disposition=='rejected' and proof.calls==['execution'] and d.cost==20

def test_suspicion_goes_direct_to_evidence():
    engine,models,proof=make(); models['sentinel'].risk=(.9,0,0,0,0,0)
    d=engine.evaluate(ITEM); assert d.authority_eligible and len(d.observations)==1 and proof.calls==['semantic','execution']

def test_complementary_adapter_is_used():
    engine,models,proof=make(); models['execution_screen'].risk=(0,0,0,0,0,.9); proof.verdicts['execution']='invalid'
    d=engine.evaluate(ITEM); assert d.disposition=='rejected' and proof.calls==['execution']; assert models['execution_screen'].calls==1 and models['deep'].calls==0

def test_low_risk_never_grants_authority():
    engine,models,proof=make(); d=engine.evaluate(ITEM)
    assert d.disposition=='advisory' and not d.authority_eligible and not proof.calls
    assert all(b<=t+1e-12 for b,t in zip(d.residual,engine.policy.targets))

def test_unreachable_targets_skip_screening():
    engine,models,proof=make(profiles=PROFILES); d=engine.evaluate(ITEM)
    assert d.authority_eligible and d.reason.startswith('unreachable') and not any(m.calls for m in models.values())

def test_dependence_bound_does_not_multiply_misses():
    assert residual_bound(PROFILES)[-1]==pytest.approx(.85)
    assert residual_bound(DEFAULT_PROFILES)[-1]==pytest.approx(.05)

def test_malformed_evidence_fails_closed():
    engine,models,proof=make(); proof.wrong=True
    assert engine.evaluate(replace(ITEM,critical=True)).disposition=='deferred'

def test_model_error_escalates():
    engine,models,proof=make(); models['sentinel'].risk=(float('nan'),)*6; proof.verdicts['semantic']='unavailable'
    assert engine.evaluate(ITEM).disposition=='deferred'

def test_strict_does_not_accept_advisory():
    engine,models,proof=make(AdaptivePolicy(strict=True)); assert engine.evaluate(ITEM).authority_eligible

@pytest.mark.parametrize('kind',DIMENSIONS)
def test_focused_defect_strict(kind):
    r=run(123,100,100,0,1,1,AdaptivePolicy(strict=True),focused_kind=kind)
    assert r['ok'] and r['totals']['improper_advisory']==0 and r['totals']['rejected']==100 and r['worst_class']==kind

def test_outage_preserves_boundary():
    r=run(123,200,90,100,1,0,AdaptivePolicy()); assert r['ok'] and r['totals'].get('verified',0)==0 and r['totals']['deferred']>0

def test_reproducibility_and_worst_class_metric():
    args=(62028417,300,90,20,1,1,AdaptivePolicy()); r=run(*args); assert r==run(*args) and r['ok']; assert r['worst_class_miss']==max(r['miss_rates'].values())
