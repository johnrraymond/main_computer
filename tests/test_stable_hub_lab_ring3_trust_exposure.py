from dataclasses import replace

import pytest

from tools.stable_hub_lab.ring3_trust_exposure import (
    Config, ExposurePolicy, SecuredLedger, experiment, run_secured,
)
from tools.stable_hub_lab.ring3_trust_population import run_population


def test_baseline_is_unchanged():
    c=Config(rounds=120)
    assert run_secured(c,ExposurePolicy(name='baseline')) == run_population(c)


def test_reservation_shared_across_keys_and_hubs():
    m=SecuredLedger({'a':100},{'k':'a','k2':'a'},100)
    m.reserve('a',60)
    with pytest.raises(ValueError): m.reserve('a',41)
    assert not m.withdraw('k2',41,hub='hub-c')
    assert m.withdraw('k',40,hub='hub-b')
    m.release('a',60)
    assert m.withdraw('k2',60,hub='hub-c')
    m.invariant()


@pytest.mark.parametrize('name',['reserved','matured','adaptive','qualified','combined'])
def test_conservation_and_reproducibility(name):
    c=Config(rounds=150,hostile_pct=90)
    p=ExposurePolicy(name=name)
    r=run_secured(c,p)
    assert r['ok'] and r==run_secured(c,p)
    ledger=r['ledger']
    assert ledger['initial_credits']==ledger['budget']+ledger['withdrawn']+ledger['confiscated']+sum(x['bridge']+x['pending'] for x in ledger['accounts'].values())
    assert all(0<=a['reserved']<=a['bridge'] for a in r['accounts'])


@pytest.mark.parametrize('share',[0,25,90,100])
def test_full_audit_no_fraud_payout(share):
    r=run_secured(Config(rounds=200,hostile_pct=share,audit_pct=100),ExposurePolicy())
    assert r['ok'] and not r['totals'].get('fraud_paid',0)
    assert r['totals']['unresolved']==0


def test_no_evidence_is_scoped_not_conviction():
    c=Config(rounds=200,audit_pct=100,evidence_pct=0)
    r=run_secured(c,ExposurePolicy())
    assert r['ok'] and r['totals']['assigned']>c.population
    assert r['totals']['assigned']<c.rounds
    assert r['totals']['unresolved']>0 and r['ledger']['confiscated']==0
    assert not any(a['held'] or a['suspended'] for a in r['accounts'])
    assert all(a['pending']==0 or a['reserved']>0 for a in r['accounts'])


def test_no_collateral_refuses_exposure():
    r=run_secured(Config(rounds=50,initial_collateral=0),ExposurePolicy())
    assert r['ok'] and r['totals']['unserved']==50


def test_no_audit_risk_expiry_not_verification():
    r=run_secured(Config(rounds=100,hostile_pct=90,audit_pct=0),ExposurePolicy(name='reserved',risk_window=5,maturity=0))
    assert r['ok'] and r['totals']['expired_unverified_exposure']>0
    assert r['totals']['fraud_paid']>0 and r['ledger']['confiscated']==0
    assert all(a['verified_key']==0 for a in r['accounts'])


def test_retrospective_verification_does_not_pay_twice():
    c=Config(rounds=100,initial_collateral=20,hostile_pct=0,audit_pct=0,incapable_pct=0)
    r=run_secured(c,ExposurePolicy(name='adaptive',risk_window=100,coverage=2))
    assert r['ok'] and r['totals']['retrospective_audits']>0
    assert r['ledger']['budget']==c.rounds*(c.base+c.premium)-sum(a.get('payout',0) for a in r['accounts'])-sum(a['pending'] for a in r['accounts'])


def test_individual_counterfactual_and_betrayal():
    c=Config(rounds=100,hostile_pct=25,audit_pct=50)
    p=ExposurePolicy(betrayal_after=1)
    r=experiment([c],[p],individual=True,betrayal=True)['runs'][0]
    assert r['ok'] and len(r['individual_deviations'])==5
    assert all(d['honest_gain']==d['honest_net']-d['actual_net'] for d in r['individual_deviations'])
    assert run_secured(replace(c,honest_counterfactual=True),p,betrayal=True)['totals'].get('cheated',0)==0


def test_invalid_params():
    with pytest.raises(ValueError): run_secured(Config(),ExposurePolicy(coverage=0))
    with pytest.raises(ValueError): run_secured(Config(),ExposurePolicy(risk_window=3,maturity=4))
