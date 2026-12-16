from __future__ import annotations

import json
from pathlib import Path

import pytest

import hub_mutate_harness as harness
from tools.hub_control import ring0_passes as passes

WALLET = '0x' + 'ab' * 20
FLAGS = ['--execute-mutations', '--yes-i-know-this-mutates-hub']


def invoke(capsys, *args):
    result = harness.main(list(args))
    out = capsys.readouterr()
    return result, json.loads(out.out) if out.out else None, out.err


@pytest.fixture
def generated(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    rc, data, err = invoke(capsys, 'create-ring0-pass', '--network', 'mainnet', '--wallet', WALLET.upper())
    assert rc == 0, err
    path = Path(data['path'])
    return path, json.loads(path.read_text()), data


def test_creation_is_local_and_wallet_bound(generated, tmp_path):
    path, record, output = generated
    assert path.name == f"ring0-pass-{WALLET}-{record['slug']}.json"
    assert record['wallet_address'] == WALLET
    assert record['network'] == 'mainnet'
    assert record['ring'] == 0
    assert passes.ID_RE.fullmatch(record['pass_id'])
    assert len(record['credential']) == 64
    assert record['credential'] not in json.dumps(output)
    assert output['status'] == 'CREATED_LOCALLY_NOT_REGISTERED'
    assert list(tmp_path.iterdir()) == [path]
    assert passes.read_pass(path, network='mainnet') == record


def test_create_again_preserves_existing_file(generated, capsys):
    path, record, _ = generated
    before = path.read_bytes()
    rc, output, err = invoke(capsys, 'create-ring0-pass', '--wallet', WALLET)
    assert rc == 0, err
    assert Path(output['path']) != path
    assert output['pass_id'] != record['pass_id']
    assert path.read_bytes() == before


def test_collision_never_overwrites(generated, monkeypatch, capsys):
    path, record, _ = generated
    before = path.read_bytes()
    chars = iter(record['slug'] * 32)
    monkeypatch.setattr(passes.secrets, 'choice', lambda _: next(chars))
    rc, out, err = invoke(capsys, 'create-ring0-pass', '--wallet', WALLET)
    assert rc == 2 and out is None and 'unique' in err
    assert path.read_bytes() == before


@pytest.mark.parametrize('args', [[], ['--wallet', 'bad'], ['--wallet', '0x+'+'1'*39], ['--wallet', WALLET, '--network', 'unknown'], ['--wallet', WALLET, *FLAGS], ['--wallet', WALLET, '--hub', 'mainneta-hub1']])
def test_invalid_creation_has_no_effect(tmp_path, monkeypatch, capsys, args):
    monkeypatch.chdir(tmp_path)
    rc, data, err = invoke(capsys, 'create-ring0-pass', *args)
    assert rc == 2 and data is None and err
    assert list(tmp_path.iterdir()) == []


def test_register_and_revoke_plans(generated, capsys):
    path, record, _ = generated
    for operation, ref, kind in [('register-ring0-pass', str(path), 'file'), ('revoke-ring0-pass', str(path), 'file'), ('revoke-ring0-pass', record['pass_id'], 'pass_id'), ('revoke-ring0-pass', record['slug'], 'slug')]:
        rc, output, err = invoke(capsys, operation, '--network', 'mainnet', ref)
        assert rc == 0, err
        assert output['reference_kind'] == kind
        assert output['registry_verified'] is False
        assert output['status'] == 'PLAN_ONLY_REGISTRY_NOT_IMPLEMENTED'
        assert record['credential'] not in json.dumps(output)
        if kind != 'slug':
            assert output['pass_id'] == record['pass_id']
        else:
            assert output['slug'] == record['slug']


@pytest.mark.parametrize('operation', ['register-ring0-pass','revoke-ring0-pass'])
def test_live_mutations_fail_closed(generated, capsys, operation):
    path, record, _ = generated
    before = path.read_bytes()
    rc, output, err = invoke(capsys, operation, '--network', 'mainnet', str(path), *FLAGS)
    assert rc == 2 and output is None and 'remote pass registry transport not implemented' in err
    assert record['credential'] not in err
    rc, output, err = invoke(capsys, operation, str(path), FLAGS[0])
    assert rc == 2 and output is None and 'both' in err
    assert path.read_bytes() == before


def test_reject_changed_wallet_network_and_malformed_json(generated, capsys):
    path, record, _ = generated
    rc, _, err = invoke(capsys, 'register-ring0-pass', '--network', 'testnet', str(path))
    assert rc == 2 and 'network' in err
    record['wallet_address'] = '0x' + 'cd'*20
    path.write_text(json.dumps(record))
    rc, _, err = invoke(capsys, 'register-ring0-pass', str(path))
    assert rc == 2 and 'commitment' in err
    path.write_text('{"credential":"secret-marker","credential":"another"}')
    rc, _, err = invoke(capsys, 'register-ring0-pass', str(path))
    assert rc == 2 and 'duplicate' in err and 'secret-marker' not in err


def test_reference_errors_and_ambiguity(generated, capsys):
    path, record, _ = generated
    rc, _, err = invoke(capsys, 'revoke-ring0-pass', './missing.json')
    assert rc == 2 and 'file not found' in err
    rc, _, err = invoke(capsys, 'revoke-ring0-pass', 'not-an-id')
    assert rc == 2 and 'expected' in err
    other = path.parent / record['slug']
    other.write_bytes(path.read_bytes())
    rc, _, err = invoke(capsys, 'revoke-ring0-pass', record['slug'])
    assert rc == 2 and 'ambiguous' in err
    rc, out, err = invoke(capsys, 'revoke-ring0-pass', './' + record['slug'])
    assert rc == 0 and out['pass_id'] == record['pass_id'], err


def test_legacy_operation_refuses_pass_options(capsys):
    rc, _, err = invoke(capsys, 'inspect', '--wallet', WALLET)
    assert rc == 2 and 'only' in err
