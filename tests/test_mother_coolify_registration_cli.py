"""Controller-only enrollment exercises the real Mother private-state writer."""
from pathlib import Path
import json
import subprocess
import sys

import pytest

from tools import mother_state
from tools.mother.common.models import OperationIdentity
from tools.mother.common.private_state import (
    prepare_private_state_bootstrap, install_verified_private_state, read_private_state,
)
from tools.mother.common.paths import MotherPaths
from main_computer.website_coolify_harness import registered_controller

TOKEN = '1|synthetic-test-token-0123456789'
URL = 'https://coolify.example.invalid'
OP = OperationIdentity(operation_id='controller-test', request_id='controller-test', network='testnet', operation_kind='MOTHER-OP-IDENTITY-ROTATION')


def paths(root):
    return MotherPaths(runtime_state_root=root).resolve_private_state_paths()


def read(root):
    return read_private_state(paths(root), operation=OP)


def document(root):
    return json.loads(read(root).canonical_object_bytes)


def install(root, networks):
    target = paths(root)
    closure = prepare_private_state_bootstrap(target, {'schema_version': 1, 'kind': 'main_computer.mother.private_state.v1', 'networks': networks}, updated_at='2026-12-11T00:00:00Z', updated_by_action_id=OP.operation_id, operation=OP)
    install_verified_private_state(target, closure, None, operation=OP)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / 'source'
    install(root, {'testnet': {'wallets': {'deployer': {'private_key': '0x' + '11'*32}}, 'coolify': {'mutation_authority': 'observe-only', 'controllers': {
        'coolify-b': {'url': URL, 'api_token': TOKEN, 'server_uuid': 'server-0123456', 'project_uuid': 'project-0123456', 'public_ip': '192.0.2.10'},
        'coolify-other': {'url': URL, 'api_token': TOKEN + '-other'},
    }}}})
    return root


def args(root, source):
    return ['register-coolify', '--runtime-state-root', str(root), '--network', 'testnet', '--controller', 'coolify-b', '--from-runtime-state-root', str(source), '--environment-uuid', 'environment-0123456']


def invoke(root, source, *extra):
    return subprocess.run([sys.executable, '-m', 'tools.mother_state', *args(root, source), *extra], text=True, capture_output=True)


def test_dry_run_has_no_writes_or_secrets(tmp_path, source):
    root = tmp_path/'target'
    before = read(source).binding
    result = invoke(root, source)
    assert result.returncode == 0, result.stderr
    assert 'dry-run' in result.stdout
    assert TOKEN not in result.stdout + result.stderr
    assert not root.exists()
    assert read(source).binding == before


def test_bootstrap_and_actual_website_resolution(tmp_path, source):
    root = tmp_path/'target'
    before = read(source).binding
    result = invoke(root, source, '--write')
    assert result.returncode == 0, result.stderr
    assert 'MOTHER_COOLIFY_REGISTERED' in result.stdout
    assert TOKEN not in result.stdout + result.stderr
    net = document(root)['networks']['testnet']
    assert set(net) == {'coolify'}
    assert set(net['coolify']['controllers']) == {'coolify-b'}
    assert 'public_ip' not in net['coolify']['controllers']['coolify-b']
    url, token, hints, generation, network = registered_controller(root, 'testnet', 'coolify-b', 'test')
    assert (url, token, generation, network) == (URL, TOKEN, 1, 'testnet')
    assert hints['environment_uuid'] == 'environment-0123456'
    assert read(source).binding == before
    same = invoke(root, source, '--write')
    assert same.returncode == 0 and 'already registered' in same.stdout
    assert read(root).binding.generation == 1


def test_existing_network_preserved_and_successor_recoverable(tmp_path, source):
    root = tmp_path/'target'
    prior = {'testnet': {'wallets': {'deployer': {'private_key': '0x'+'22'*32}}}, 'mainnet': {'nodes': {'a': {'label': 'existing'}}}}
    install(root, prior)
    result = invoke(root, source, '--write')
    assert result.returncode == 0, result.stderr
    state = read(root)
    assert state.binding.generation == 2 and state.recovery_objects
    networks = document(root)['networks']
    assert networks['mainnet'] == prior['mainnet']
    assert networks['testnet']['wallets'] == prior['testnet']['wallets']


def test_conflicting_registration_is_refused(tmp_path, source):
    root = tmp_path/'target'
    assert invoke(root, source, '--write').returncode == 0
    before = read(root).binding
    result = invoke(root, source, '--environment-uuid', 'other-environment-0123', '--write')
    assert result.returncode != 0 and 'refusing replacement' in result.stderr
    assert read(root).binding == before


def test_partial_target_is_refused(tmp_path, source):
    root = tmp_path/'target'
    target = paths(root)
    target.root.mkdir(parents=True)
    target.identity_file.write_text('partial')
    result = invoke(root, source, '--write')
    assert result.returncode != 0 and 'incomplete' in result.stderr
    assert target.identity_file.read_text() == 'partial'
    assert not target.recovery_manifest.exists()


def test_direct_enrollment_uses_hidden_prompt(tmp_path, monkeypatch, capsys):
    root = tmp_path/'target'
    monkeypatch.setattr(mother_state.getpass, 'getpass', lambda _: TOKEN)
    command = ['register-coolify', '--runtime-state-root', str(root), '--network', 'testnet', '--controller', 'coolify-b', '--url', URL, '--write']
    assert mother_state.main(command) == 0
    assert document(root)['networks']['testnet']['coolify']['controllers']['coolify-b']['api_token'] == TOKEN
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err


def test_direct_enrollment_rejects_credential_in_origin(tmp_path, monkeypatch, capsys):
    root = tmp_path/'target'
    monkeypatch.setattr(mother_state.getpass, 'getpass', lambda _: TOKEN)
    command = ['register-coolify', '--runtime-state-root', str(root), '--network', 'testnet', '--controller', 'coolify-b', '--url', 'https://user:secret@example.invalid', '--write']
    assert mother_state.main(command) != 0
    assert not root.exists()
    captured = capsys.readouterr()
    assert 'secret@example' not in captured.out + captured.err


def test_repo_import_resolves_verified_registry(tmp_path, source):
    repo = tmp_path / 'source checkout'
    state = repo / 'runtime' / 'state'
    install(state, document(source)['networks'])
    before = read(state).binding
    root = tmp_path / 'target'
    command = ['register-coolify', '--runtime-state-root', str(root), '--network', 'testnet', '--controller', 'coolify-b', '--repo', str(repo)]
    dry = subprocess.run([sys.executable, '-m', 'tools.mother_state', *command], text=True, capture_output=True)
    assert dry.returncode == 0 and 'dry-run' in dry.stdout, dry.stderr
    assert not root.exists()
    result = subprocess.run([sys.executable, '-m', 'tools.mother_state', *command, '--write'], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert TOKEN not in result.stdout + result.stderr
    net = document(root)['networks']['testnet']
    assert set(net) == {'coolify'}
    assert set(net['coolify']['controllers']) == {'coolify-b'}
    url, token, hints, _, _ = registered_controller(root, 'testnet', 'coolify-b', 'repo-test')
    assert (url, token) == (URL, TOKEN)
    assert hints['server_uuid'] == 'server-0123456'
    assert read(state).binding == before


def test_repo_missing_registry_is_refused(tmp_path, capsys):
    root = tmp_path / 'target'
    repo = tmp_path / 'missing repo'
    command = ['register-coolify', '--runtime-state-root', str(root), '--network', 'testnet', '--controller', 'coolify-b', '--repo', str(repo), '--write']
    assert mother_state.main(command) != 0
    assert not root.exists()
    assert 'verified Mother state' in capsys.readouterr().err


def test_repo_origin_is_mutually_exclusive(tmp_path):
    with pytest.raises(SystemExit) as failure:
        mother_state.main(['register-coolify', '--network', 'testnet', '--controller', 'coolify-b', '--repo', str(tmp_path), '--url', URL])
    assert failure.value.code == 2
