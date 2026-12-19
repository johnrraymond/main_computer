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


def test_creation_prints_full_pass_file_path(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    rc, output, err = invoke(capsys, 'create-ring0-pass', '--network', 'dev', '--wallet', WALLET)
    assert rc == 0, err
    path = Path(output['path'])
    assert path.is_absolute() and path.suffix == '.json' and path.is_file()
    # Stdout stays pure JSON (invoke already parsed it); the plain,
    # copyable full path is printed as its own line on stderr.
    expected_next = (
        "python .\\hub_mutate_harness.py register-ring0-pass --network dev "
        f'"{output["path"]}" --ring0-topology deploy/hub-topology/smoke-topology.json '
        "--execute-mutations --yes-i-know-this-mutates-hub")
    assert output['next_command'] == expected_next
    assert err == (f"Ring 0 pass file: {output['path']}\n"
                   "This pass is not registered on the Hub yet. "
                   "To set it on the dev Hub, run:\n"
                   f"  {expected_next}\n")
    record = json.loads(path.read_text())
    assert record['credential'] not in err
    assert record['credential'] not in json.dumps(output)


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
        assert output['status'] == 'PLAN_ONLY_REMOTE_REGISTRY'
        assert output['hub_url'] == 'https://mainnet-hub.greatlibrary.io'
        assert output['transport'] == 'captain-signed-hub-admin'
        assert record['credential'] not in json.dumps(output)
        if kind != 'slug':
            assert output['pass_id'] == record['pass_id']
        else:
            assert output['slug'] == record['slug']


CAPTAIN_KEY = '0x' + '00' * 31 + '01'


def fake_remote_hub(monkeypatch, *, admin_status=200):
    """In-process deployed Hub: real admin handler over a shared registry."""
    from types import SimpleNamespace
    from main_computer.multisession_key_signing import private_key_to_address
    from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
    from main_computer.stable_hub_ring0 import Ring0Registry
    from main_computer.stable_hub_ring0_admin import handle as admin_handle
    captain = private_key_to_address(CAPTAIN_KEY)
    topology = SimpleNamespace(
        cluster_id='main-computer-mainnet-hubs',
        network={'network_key': 'mainnet', 'network_kind': 'mainnet', 'chain_id': '42424240'})
    registry = Ring0Registry(topology, InMemoryStableMultiSessionKeyStore())
    chain = SimpleNamespace(chain_id=42424240, office=lambda _index: captain)
    calls = []

    def http_json(method, url, body=None):
        calls.append((method, url, body))
        if url.endswith('/api/hub/v1/hub-identity'):
            return 200, {'ok': True, 'service': 'main_computer.stable_hub',
                         'hub_id': 'mainnetc-hub1', 'cluster_id': topology.cluster_id,
                         'network': {'network_key': 'mainnet', 'network_kind': 'mainnet',
                                     'chain_id': '42424240'}}
        assert url == 'https://mainnet-hub.greatlibrary.io/api/hub/v1/ring0/admin'
        if admin_status != 200:
            return admin_status, {'ok': False, 'error': 'not_found'}
        try:
            result = admin_handle(body['intent'], body['signature'], registry=registry,
                                  chain=chain, pass_record=body.get('ring0_pass'))
        except ValueError as exc:
            return 400, {'ok': False, 'error': str(exc)}
        return 200, {'ok': True, 'result': result, 'hub_id': 'mainnetc-hub1',
                     'cluster_id': topology.cluster_id, 'network': 'mainnet',
                     'chain_id': '42424240'}

    monkeypatch.setattr(passes, '_http_json', http_json)
    monkeypatch.setattr(passes, '_captain_wallet',
                        lambda network: SimpleNamespace(address=captain, private_key=CAPTAIN_KEY))
    return registry, calls


def test_remote_register_sets_pass_on_hub_then_revoke(generated, monkeypatch, capsys):
    path, record, _ = generated
    registry, calls = fake_remote_hub(monkeypatch)
    rc, output, err = invoke(capsys, 'register-ring0-pass', '--network', 'mainnet', str(path), *FLAGS)
    assert rc == 0, err
    assert output['status'] == 'REGISTERED_IN_HUB'
    assert output['registry_verified'] is True
    assert output['cluster_id'] == 'main-computer-mainnet-hubs'
    assert output['hub_id'] == 'mainnetc-hub1'
    assert record['credential'] not in json.dumps(output)
    # The pass is in the Hub's shared registry: redemption now succeeds.
    assert registry.redeem(record, authenticated_wallet=WALLET) == 0
    assert registry.assigned_ring(WALLET) == 0
    rc, output, err = invoke(capsys, 'revoke-ring0-pass', '--network', 'mainnet', record['slug'], *FLAGS)
    assert rc == 0, err
    assert output['status'] == 'revoked' and output['registry_verified'] is True
    assert registry.assigned_ring(WALLET) == 3
    assert [call[0] for call in calls] == ['GET', 'POST', 'GET', 'POST']


def test_remote_register_requires_redeployed_hub(generated, monkeypatch, capsys):
    path, record, _ = generated
    fake_remote_hub(monkeypatch, admin_status=404)
    rc, output, err = invoke(capsys, 'register-ring0-pass', '--network', 'mainnet', str(path), *FLAGS)
    assert rc == 2 and output is None
    assert 'does not expose the Ring 0 admin endpoint yet' in err
    assert 'redeploy' in err and record['credential'] not in err


def test_remote_mutation_still_requires_both_flags(generated, capsys):
    path, record, _ = generated
    rc, output, err = invoke(capsys, 'register-ring0-pass', str(path), FLAGS[0])
    assert rc == 2 and output is None and 'both' in err
    assert record['credential'] not in err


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


@pytest.mark.parametrize('price', ['', '0', '-1', 'NaN', 'Infinity', '1e2', '0.0000000000000000001', '10000000000'])
def test_invalid_ring0_prices(capsys, price):
    rc, result, err = invoke(capsys, 'set-ring0-price', '--price', price)
    assert rc == 2 and result is None and 'price' in err.lower()


def test_ring0_price_plan_and_authorization(monkeypatch, capsys):
    rc, plan, err = invoke(capsys, 'set-ring0-price', '--price', '10.000000000000000001')
    assert rc == 0, err
    assert plan['price_credit_wei'] == '10000000000000000001'
    assert plan['status'] == 'PLAN_ONLY' and not plan['registry_verified']
    assert plan['transport'] == 'captain-signed-hub-admin'
    for args in [('set-ring0-price', '--price', '5', FLAGS[0]), ('get-ring0-price', *FLAGS),
                 ('get-ring0-price', '--price', '5'), ('inspect', '--price', '5'),
                 ('create-ring0-pass', '--wallet', WALLET, '--price', '5')]:
        rc, result, err = invoke(capsys, *args)
        assert rc == 2 and result is None and err


    fake_remote_hub(monkeypatch)
    rc, result, err = invoke(capsys, 'set-ring0-price', '--price', '7', *FLAGS)
    assert rc == 0, err
    assert result['status'] == 'configured' and result['price_credits'] == '7'
    assert result['registry_verified'] is True
    rc, result, err = invoke(capsys, 'get-ring0-price')
    assert rc == 0, err
    assert result['status'] == 'read' and result['price_credits'] == '7'

def test_ring0_price_shared_storage_read_write(tmp_path, monkeypatch, capsys):
    from main_computer import stable_hub_msk as msk
    from main_computer.stable_hub_ring0 import Ring0Registry
    from main_computer.stable_hub_topology import load_stable_hub_topology
    from dataclasses import replace
    from tools import stable_hub_ring0_smoke as smoke
    from test_stable_hub_fdb_atomic_accounting import _FakeDatabase, _FakeFdb
    path = smoke._write_topology(tmp_path, 'price-test', tmp_path/'local.cluster', [18870,18871],18872)
    database, fdb = _FakeDatabase(), _FakeFdb()
    def store_for(topology):
        store = msk.FoundationDbStableMultiSessionKeyStore(cluster_file=str(tmp_path/'local.cluster'), namespace=topology.storage['namespace'])
        store._opened, store._fdb, store._db = True, fdb, database
        return store
    monkeypatch.setattr(msk, 'stable_multisession_store_from_topology', store_for)
    common = ['--network','dev','--ring0-topology',str(path)]
    rc, result, err = invoke(capsys, 'get-ring0-price', *common)
    assert rc == 0, err
    assert result['price_credits'] == '10' and result['source'] == 'default'
    rc, result, err = invoke(capsys, 'set-ring0-price', '--price', '2.000000000000000001', *common, *FLAGS)
    assert rc == 0, err
    assert result['price_credit_wei'] == '2000000000000000001' and result['registry_verified']
    rc, result, err = invoke(capsys, 'get-ring0-price', *common)
    assert rc == 0, err
    assert result['price_credits'] == '2.000000000000000001' and result['source'] == 'configured'
    topology = load_stable_hub_topology(path)
    assert Ring0Registry(topology,store_for(topology)).get_price()['price_credits'] == result['price_credits']
    other = replace(topology, cluster_id='other-price-scope')
    assert Ring0Registry(other,store_for(other)).get_price()['price_credits'] == '10'
    # A dry run must not overwrite the configured value.
    assert invoke(capsys, 'set-ring0-price', '--price', '8', *common)[1]['status'] == 'PLAN_ONLY'
    assert invoke(capsys, 'get-ring0-price', *common)[1]['price_credits'] == result['price_credits']
