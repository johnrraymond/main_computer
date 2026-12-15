from dataclasses import replace
import pytest
from tools.stable_hub_lab.ring3_verification_cascade import (
    Cascade, Completion, Evidence, Observation, Policy, PROFILES, run, corpus, DIMENSIONS,
)

class Model:
    def __init__(self, risk=0, abstain=False): self.risk=risk; self.abstain=abstain; self.calls=0
    def inspect(self, item):
        self.calls+=1
        return Observation('stub',(self.risk,)*len(DIMENSIONS),1,self.abstain)

class Authority:
    def __init__(self, verdict='valid'): self.verdict=verdict; self.calls=0
    def verify(self, item): self.calls+=1; return Evidence(item.case_id,self.verdict,100)

ITEM=Completion('x','prompt','answer','a',False)

def engine(risk=0, verdict='valid', policy=Policy(audit_pct=0,deeper_pct=0)):
    a=Authority(verdict); models=[Model(risk),Model(),Model()]
    return Cascade(*models,a,policy,123),a,models

def test_low_risk_is_advisory_not_authority():
    e,a,m=engine(); assert e.evaluate(ITEM).disposition=='advisory'; assert a.calls==0
    assert [x.calls for x in m]==[1,0,0]

@pytest.mark.parametrize('verdict,disposition',[('valid','verified'),('invalid','rejected'),('unavailable','deferred')])
def test_critical_never_bypasses_evidence(verdict,disposition):
    e,a,_=engine(verdict=verdict); assert e.evaluate(replace(ITEM,critical=True)).disposition==disposition; assert a.calls==1

def test_upstream_suspicion_not_cleared_by_agreement():
    e,a,m=engine(.9,'unavailable'); assert e.evaluate(ITEM).disposition=='deferred'; assert [x.calls for x in m]==[1,1,1]

def test_specialist_can_find_missed_signal():
    e,a,m=engine(policy=Policy(audit_pct=0,deeper_pct=100)); m[1].risk=.9; a.verdict='invalid'
    assert e.evaluate(ITEM).disposition=='rejected'

def test_contract_rejection_without_model():
    e,a,m=engine(); assert e.evaluate(replace(ITEM,schema_valid=False)).disposition=='rejected'; assert a.calls==0; assert sum(x.calls for x in m)==0

def test_malformed_model_escalates():
    e,a,m=engine(verdict='unavailable'); m[0].risk=float('nan'); assert e.evaluate(ITEM).disposition=='deferred'

def test_adapter_exception_escalates():
    class Broken:
        def inspect(self,item): raise RuntimeError('offline')
    e,a,m=engine(verdict='unavailable'); e.models=(Broken(),m[1],m[2]); assert e.evaluate(ITEM).disposition=='deferred'

def test_mismatched_evidence_fails_closed():
    class Broken:
        def verify(self,item): return Evidence('other','valid',100)
    e,a,m=engine(); e.evidence=Broken(); assert e.evaluate(replace(ITEM,critical=True)).disposition=='deferred'

def test_experiment_reproducible_and_misses_visible():
    args=(62028417,1000,25,20,.5,1,Policy())
    a=run(*args); assert a==run(*args); assert a['ok']; assert a['totals']['improper_advisory']>0
    assert sum(a['joint_flags'].values())==1000

def test_verify_all_control():
    a=run(62028417,1000,90,20,1,1,Policy(verify_all=True)); assert a['ok']; assert a['totals'].get('improper_advisory',0)==0

def test_outage_no_verified_completions():
    a=run(62028417,1000,90,20,1,0,Policy()); assert a['ok']; assert a['totals'].get('verified',0)==0; assert a['totals']['deferred']>0

def test_fixture_label_not_in_completion():
    f=next(corpus(1,1,100,100)); assert not hasattr(f.completion,'kind')
