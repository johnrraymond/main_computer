from dataclasses import replace

import pytest

from tools.stable_hub_lab.ring3_trust_population import Config, run_population, run_experiment


def test_seeded_reproducibility_and_accounting():
    c = Config(rounds=200, seed=27)
    r = run_population(c)
    assert r == run_population(c)
    assert r['ok'] and all(r['checks'].values())
    assert r['ledger']['initial_credits'] == (r['ledger']['budget'] + r['ledger']['withdrawn'] + r['ledger']['confiscated'] + sum(a['bridge'] + a['pending'] for a in r['ledger']['accounts'].values()))
    assert r != run_population(replace(c, seed=28))


@pytest.mark.parametrize('share', [0, 25, 67, 90, 100])
def test_full_audit_never_pays_execution_fraud(share):
    r = run_population(Config(rounds=300, hostile_pct=share, audit_pct=100, policy='uniform'))
    assert r['ok']
    assert r['totals'].get('fraud_paid', 0) == 0
    assert r['totals'].get('false_convictions', 0) == 0
    assert r['totals'].get('hold_escapes', 0) == 0
    assert r['totals'].get('audits', 0) == r['totals'].get('assigned', 0)
    assert r['groups']['hostile']['detected'] == sum(a.get('cheated',0)>0 for a in r['accounts'])


def test_no_audit_negative_control():
    r = run_population(Config(rounds=200, hostile_pct=90, audit_pct=0, policy='uniform', withdraw_pct=100))
    assert r['totals']['fraud_paid'] > 0
    assert r['ledger']['confiscated'] == 0
    assert r['groups']['hostile']['withdrawn'] > 0
    assert sum(a['verified_key'] for a in r['accounts']) == 0
    assert r['ok']  # a bad economic outcome is not a failed simulator


def test_unavailable_evidence_abstains_and_locks():
    r = run_population(Config(rounds=100, population=6, hostile_pct=67, audit_pct=100, evidence_pct=0))
    assert r['totals']['assigned'] == 6
    assert r['totals']['unserved'] == 94
    assert r['totals']['unresolved'] == 6
    assert r['ledger']['confiscated'] == 0
    assert all(a['held'] and a['pending'] > 0 for a in r['accounts'])
    assert r['ok']


def test_colluding_majority_not_authority():
    r = run_population(Config(rounds=300, hostile_pct=90, audit_pct=100, policy='uniform'))
    assert r['totals']['fraud_majority_valid'] > 0
    assert r['totals']['false_majority_accusations'] > 0
    assert r['groups']['hostile']['detected'] > 0
    assert not r['totals'].get('false_convictions',0)


def test_paired_counterfactual_is_measured():
    c = Config(rounds=100, hostile_pct=50, audit_pct=100)
    r = run_experiment([c])['runs'][0]
    p = r['paired_honest_counterfactual']
    assert p['ok']
    assert p['honest_gain'] == round(p['mean_net'] - p['actual_mean_net'],3)
    assert run_population(replace(c,honest_counterfactual=True))['totals'].get('cheated',0)==0


def test_invalid_parameters_rejected():
    with pytest.raises(ValueError): run_population(Config(audit_pct=101))
    with pytest.raises(ValueError): run_population(Config(rounds=0))
