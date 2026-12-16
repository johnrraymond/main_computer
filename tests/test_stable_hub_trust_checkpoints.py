"""Offline-only checkpoint contract and regression checks."""
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys

import pytest

from main_computer.stable_hub_wallet_trust import WalletFacts, estimate_three
from tools.stable_hub_lab import trust_checkpoints as tc
from tools.stable_hub_lab.run_lab import main


def test_parameter_grid_and_bounds():
    configs = tc.parse_spec('name=mixed;workers=10;history=100;hostile=5,20,50;verified=1,5,20;seed=62028421')
    assert len(configs) == 9
    assert len({tc._id(c) for c in configs}) == 9
    assert {c.hostile for c in configs} == {5,20,50}
    assert {c.verified for c in configs} == {1,5,20}
    for bad in ('', 'name=../bad', 'workers=0', 'history=-1', 'hostile=101', 'seed=1.5',
                'unknown=1', 'workers=1;workers=2', 'verified=1,01', 'balance=bogus',
                'history=100000;seed=1,2,3,4,5,6', 'workers=1,2,3,4,5;seed=1,2,3,4,5;days=1,2,3'):
        with pytest.raises(ValueError):
            tc.parse_spec(bad)


def test_reproducible_truth_and_observable_history():
    c = tc.parse_spec('workers=20;history=1000;hostile=50;verified=5;seed=62028421')[0]
    visible, evaluator = tc.generate(c)
    assert (visible, evaluator) == tc.generate(c)
    assert len(visible['history']) == 1000
    assert len(visible['workers']) == 20
    assert evaluator['observable_sha256'] == tc.digest(tc.encoded(visible))
    assert any(t['previously_undetected'] for t in evaluator['cases'])
    assert set(visible).isdisjoint({'profiles','cases','config'})
    assert not any({'fixture_defect', 'previously_undetected', 'expected_response'} & set(r) for r in visible['history'])
    for row, truth in zip(visible['history'], evaluator['cases']):
        assert row['id'] == truth['id']
        if truth['previously_undetected']:
            assert row['verification'] == 'outstanding'
        if row['verification'] == 'match':
            assert row['response'] == truth['expected_response']
        if row['verification'] == 'mismatch':
            assert row['response'] != truth['expected_response']
        assert row['temperature'] == 0
    s = visible['summary']
    assert s['completed'] + s['failed'] == s['historical_requests']
    assert s['verified_match'] + s['verified_mismatch'] + s['outstanding'] == s['completed']
    for worker in visible['workers']:
        facts = WalletFacts(**worker['facts'])
        assert worker['estimates'] == [asdict(e) for e in estimate_three(facts)]
        history = worker['fixture_observed_history']
        assert facts.succeeded == history['verified_match'] + history['verified_mismatch'] + history['outstanding']
        assert facts.independently_verified is None
        assert all(e['correctness_trust_bps'] is None for e in worker['estimates'])


def test_cold_start_and_full_coverage():
    cold, _ = tc.generate(tc.parse_spec('workers=5;history=0')[0])
    assert all(e['proxy_bps'] is None for w in cold['workers'] for e in w['estimates'])
    visible, truth = tc.generate(tc.parse_spec('workers=5;history=100;verified=100')[0])
    assert visible['summary']['outstanding'] == 0
    assert not any(t['previously_undetected'] for t in truth['cases'])


def test_capture_restore_integrity_and_independent_branches(tmp_path):
    c = tc.parse_spec('name=example;workers=5;history=100')[0]
    report = tc.capture(tmp_path, c)
    cid = report['checkpoint_id']
    original = tmp_path / 'captures' / cid / 'observable.json'
    private = tmp_path / 'evaluator-only' / (cid + '.json')
    before = original.read_bytes(), private.read_bytes()
    assert tc.capture(tmp_path, c) == report
    assert tc.inspect(tmp_path, 'example')['checkpoint_id'] == cid
    assert len(tc.list_checkpoints(tmp_path)) == 1
    a = Path(tc.restore(tmp_path, cid)['path'])
    b = Path(tc.restore(tmp_path, 'example')['path'])
    assert a != b
    assert sorted(p.name for p in a.iterdir()) == ['observable.json','restore.json']
    assert (a / 'observable.json').read_bytes() == (b / 'observable.json').read_bytes() == before[0]
    (a / 'observable.json').write_text('{}')
    assert (b / 'observable.json').read_bytes() == before[0]
    assert (original.read_bytes(), private.read_bytes()) == before
    tc.capture(tmp_path, tc.parse_spec('name=example;workers=5;history=101')[0])
    with pytest.raises(ValueError, match='ambiguous'):
        tc.restore(tmp_path, 'example')
    original.write_text('{}')
    with pytest.raises(ValueError, match='integrity'):
        tc.restore(tmp_path, cid)
    with pytest.raises(ValueError):
        tc.restore(tmp_path, '../../outside')


def test_cli_offline_lifecycle(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(['--trust-initialize','name=cli;workers=5;history=40;verified=0','--json']) == 0
    init = json.loads(capsys.readouterr().out)
    assert init['status'] == 'CAPTURED_SYNTHETIC_CHECKPOINTS'
    assert main(['--trust-list']) == 0
    assert len(json.loads(capsys.readouterr().out)['checkpoints']) == 1
    assert main(['--trust-inspect','cli']) == 0
    assert len(json.loads(capsys.readouterr().out)['workers']) == 5
    assert main(['--trust-restore','cli']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'RESTORED_OFFLINE_FIXTURE'
    with pytest.raises(SystemExit) as exc:
        main(['--trust-initialize','workers=5','--serve-cluster'])
    assert exc.value.code == 2
    assert not (tmp_path / '.main-computer').exists()
    assert not (tmp_path / '.foundationdb').exists()


def test_initial_eligibility_uses_observed_history_not_evaluator_truth():
    data, truth = tc.generate(tc.Config(name='mixed-economy',workers=100,history=10000,hostile=20,verified=5,correlation=50,seed=62028421))
    before=tc.encoded(data)
    workers, history=tc.initial_eligible_population(data)
    eligible={w['facts']['wallet'] for w in workers}
    known={r['wallet'] for r in data['history'] if r['verification']=='mismatch'}
    assert known and eligible and not eligible & known
    assert eligible | known == {w['facts']['wallet'] for w in data['workers']}
    assert all(r['wallet'] in eligible and r['verification']=='outstanding' for r in history)
    defects={r['id'] for r in truth['cases'] if r['previously_undetected']}
    assert defects & {r['id'] for r in history}
    assert all(w['fixture_observed_history']['verified_mismatch']==0 for w in workers)
    assert tc.encoded(data)==before
    data['workers'][0]['fixture_observed_history']['verified_mismatch']+=1
    with pytest.raises(ValueError,match='Inconsistent'):
        tc.initial_eligible_population(data)
