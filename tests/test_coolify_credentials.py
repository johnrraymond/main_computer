"""Synthetic credential references only; no network or live state."""
from tools.coolify_credentials import CoolifyTokenResolutionError, resolve_token
from tools.fdb_control.common.errors import FdbControlError
from tools.fdb_control.common.privates import _resolve_token
from tools.seh_control.identity import SEHIdentityError, _materialize_controller

import pytest


@pytest.mark.parametrize('resolver', [resolve_token, _resolve_token])
def test_reference_precedence_and_provenance(resolver, tmp_path, monkeypatch):
    monkeypatch.setenv('MC_TEST_TOKEN', ' env-value ')
    (tmp_path / 'token.txt').write_text(' file-value ', encoding='utf-8')
    references = {'api_token': '<placeholder>', 'token': ' direct-value ',
                  'api_token_env': 'MC_TEST_TOKEN', 'api_token_file': 'token.txt'}
    assert resolver(references, 'fixture', base_dir=tmp_path) == (
        'direct-value', 'private-state:fixture.token')
    del references['token']
    assert resolver(references, 'fixture', base_dir=tmp_path) == (
        'env-value', 'private-state:fixture.api_token_env->env:MC_TEST_TOKEN')
    del references['api_token_env']
    assert resolver(references, 'fixture', base_dir=tmp_path) == (
        'file-value', f'private-state:fixture.api_token_file->file:{tmp_path / "token.txt"}')
    del references['api_token_file']
    assert resolver(references, 'fixture', base_dir=tmp_path) == ('', '')


@pytest.mark.parametrize('references,code', [
    ({'token_env': 'MC_TEST_MISSING'}, 'TOKEN_ENV_EMPTY'),
    ({'token_file': 'absent.txt'}, 'TOKEN_FILE_UNREADABLE'),
    ({'token_file': 'empty.txt'}, 'TOKEN_FILE_EMPTY'),
])
def test_failure_contracts(references, code, tmp_path, monkeypatch):
    monkeypatch.delenv('MC_TEST_MISSING', raising=False)
    (tmp_path / 'empty.txt').write_text('  ', encoding='utf-8')
    # A selected but invalid reference must not fall back to a lower-priority one.
    if 'token_env' in references:
        references = dict(references, token_file='empty.txt')
    with pytest.raises(CoolifyTokenResolutionError) as shared:
        resolve_token(references, 'fixture', base_dir=tmp_path)
    with pytest.raises(FdbControlError) as fdb:
        _resolve_token(references, 'fixture', base_dir=tmp_path)
    assert shared.value.code == code
    assert fdb.value.code == 'FDB_PRIVATE_' + code
    assert fdb.value.module_id == 'FDB-OFM-PRIV-002'
    assert fdb.value.envelope.message == str(shared.value)
    assert type(fdb.value.__cause__) is type(shared.value.__cause__)
    with pytest.raises(SEHIdentityError, match='^Source Coolify token could not be resolved$'):
        _materialize_controller(references, tmp_path)
