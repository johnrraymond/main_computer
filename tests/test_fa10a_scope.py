from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace
import subprocess
import pytest
from tools import fa06_fa08_acceptance as fa
from tools import fa10a_scope_revision as revision
from tools import mcel_worker_live_functional_acceptance as live


def manifests():
    old = {fa.RUNNER_PATH: fa.LEGACY_FA10_RUNNER_SHA,
           fa.UNRELATED_PRESENTATION_HOST: 'a'*64,
           'main_computer/requester_spend_guard.py': 'b'*64,
           'main_computer/SLH.py': 'c'*64}
    current = {k:v for k,v in old.items() if k != fa.UNRELATED_PRESENTATION_HOST}
    current[fa.RUNNER_PATH] = revision.AUDITED_RUNNER_SHA
    current[fa.SCOPE_HELPER] = 'd'*64
    return old,current


@pytest.mark.parametrize('windows',[False,True])
def test_completed_legacy_manifest_migration_is_narrow(monkeypatch,windows):
    old,current=manifests()
    monkeypatch.setattr(fa,'source_manifest',lambda root:current)
    row={'status':'PASS','source_manifest':old,
         'source_fingerprint':fa.manifest_fingerprint(old,legacy_windows=windows)}
    original=deepcopy(row)
    assert fa.source_matches(Path('.'),row)
    assert row==original
    assert not fa.source_matches(Path('.'),{**row,'status':'BLOCKED'})
    assert not fa.source_matches(Path('.'),{**row,'source_fingerprint':'f'*64})
    current['main_computer/requester_spend_guard.py']='e'*64
    assert not fa.source_matches(Path('.'),row)
    current['main_computer/requester_spend_guard.py']='b'*64
    current['main_computer/new.py']='f'*64
    assert not fa.source_matches(Path('.'),row)
    del current['main_computer/new.py']
    current[fa.RUNNER_PATH]='f'*64
    assert not fa.source_matches(Path('.'),row)


def test_scope_is_only_other_apps_host(tmp_path):
    root=Path(fa.ROOT)
    current=fa.source_manifest(root)
    assert fa.UNRELATED_PRESENTATION_HOST not in current
    assert 'main_computer/requester_spend_guard.py' in current
    assert 'main_computer/slh/organization_wallet.py' in current
    assert 'main_computer/stable_hub.py' in current
    from tools.fa11_scope_revision import AFTER, previous_manifest
    from tools.fa12_evidence_scope import TRANSITIONS
    before, after=TRANSITIONS[fa.RUNNER_PATH]
    assert before==AFTER[fa.RUNNER_PATH] and current[fa.RUNNER_PATH]==after
    current[fa.RUNNER_PATH]=before
    assert previous_manifest(current)[fa.RUNNER_PATH]==revision.AUDITED_RUNNER_SHA


@pytest.mark.parametrize('raw,expected',[
    ('MetaMask onboarding incomplete (screen=password-creation, secret=secret123)','onboarding-incomplete'),
    ('MetaMask SRP import refused: secret123','recovery-phrase-import-refused'),
    ('ERR_MODULE_NOT_FOUND secret123','node-module-not-found'),
    ('arbitrary secret123','node-exited-without-evidence'),
])
def test_onboarding_diagnostics_never_include_raw_output(raw,expected):
    assert live.wallet_preparation_category(raw)==expected


def test_onboarding_failure_reports_category_only(tmp_path,monkeypatch):
    monkeypatch.setattr(live.legacy,'WALLET_STATE',tmp_path/'wallets')
    def run(cmd,**kw):
        assert kw['stdout']==subprocess.PIPE and kw['stderr']==subprocess.PIPE
        if cmd[1].endswith('create_wallet.mjs'):
            return subprocess.CompletedProcess(cmd,0,b'',b'')
        return subprocess.CompletedProcess(cmd,1,b'secret123',b'MetaMask onboarding incomplete secret123')
    monkeypatch.setattr(live.subprocess,'run',run)
    with pytest.raises(live.WalletPreparationFailed,match='^fresh-disposable-wallet-onboarding-failed-onboarding-incomplete$'):
        live.provision_fresh_live_wallet(node='node',node_dir=tmp_path,extension_dir=tmp_path)
