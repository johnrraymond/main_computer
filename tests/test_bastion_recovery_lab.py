import json
import sqlite3
import subprocess
import sys

import pytest

from tools.stable_hub_lab import bastion_recovery as lab


def test_all_checkpoints_restart_and_rollback(tmp_path):
    report = lab.qualify(tmp_path)
    assert report['ok']
    assert report['preserved'] == ['A', 'C', 'E']
    assert report['rebuilt'] == ['B', 'D', 'F']
    assert report['final']['work']['F']['value'] == 28
    assert report['final']['requests'] == 9
    assert report['final']['verifications'] == 7
    assert len(report['checks']) == len(report['final']['checkpoints']) == 24
    assert all(x['restart'] and x['rollback'] for x in report['checks'])
    assert json.loads(open(report['report'], encoding='utf-8').read())['ok']


def test_rollback_preserves_ban_findings_and_original_records(tmp_path):
    path = tmp_path / 'state.sqlite3'
    lab.initialize(path)
    final = lab.finish(path)
    with lab.open_run(path) as db:
        original = list(db.execute('SELECT * FROM checkpoints ORDER BY id'))
        findings = list(db.execute('SELECT * FROM findings'))
        bans = list(db.execute('SELECT * FROM bans'))
        assert len(bans) == 1
        lab.Bastion(db).rollback(7)
        assert list(db.execute('SELECT * FROM findings')) == findings
        assert list(db.execute('SELECT * FROM bans')) == bans
        assert list(db.execute('SELECT * FROM checkpoints ORDER BY id'))[:len(original)] == original
    rolled = lab.finish(path)
    assert lab.verify_final(rolled)
    # The original wrong answer is retained as audit evidence, not deleted.
    with lab.open_run(path) as db:
        assert lab.Bastion(db).read(7)[1]['work']['F']['value'] == 29
        assert list(db.execute('SELECT * FROM bans')) == bans
    assert 'fixture-worker' not in json.dumps(rolled)
    assert final['work']['C']['transaction'] == rolled['work']['C']['transaction']


def test_process_death_mid_transaction(tmp_path):
    path = tmp_path / 'state.sqlite3'
    lab.initialize(path)
    before = lab.inspect(path)
    # Force process exit after dispatch and checkpoint insertion, before commit.
    code = '''import os,sys
from tools.stable_hub_lab import bastion_recovery as lab
with lab.open_run(sys.argv[1]) as db:
    lab.BastionedAgent(lab.Bastion(db), lab.FixtureHub(db)).step()
    os._exit(73)
'''
    child = subprocess.run([sys.executable, '-c', code, str(path)], timeout=15)
    assert child.returncode == 73
    assert lab.inspect(path) == before
    assert lab.verify_final(lab.finish(path))


def test_checkpoint_integrity_and_ancestor_validation(tmp_path):
    path = tmp_path / 'state.sqlite3'
    lab.initialize(path)
    lab.step(path)
    with lab.open_run(path) as db:
        b = lab.Bastion(db)
        b.rollback(1)
        with pytest.raises(ValueError, match='ancestor'):
            b.rollback(2)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE checkpoints SET payload='{}' WHERE id=1")
    with lab.open_run(path) as db:
        with pytest.raises(ValueError, match='integrity'):
            lab.Bastion(db).read(1)


def test_initialization_never_overwrites(tmp_path):
    path = tmp_path / 'state.sqlite3'
    lab.initialize(path)
    lab.step(path)
    before = lab.inspect(path)
    with pytest.raises(FileExistsError):
        lab.initialize(path)
    assert lab.inspect(path) == before
