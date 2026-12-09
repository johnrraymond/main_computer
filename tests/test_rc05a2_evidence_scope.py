"""Exact source transitions, never blanket Web Studio exemptions."""
from copy import deepcopy
import pytest
from tools import fa12_evidence_scope as scope
from tools import fa06_fa08_acceptance as fa

# Pin the audit inputs independently of the implementation's constants.
REVIEWED = {'main_computer/mcel_web_studio_application.py': ('d446e2aca21ad817bb50d1f9794bc09de877d55934a77a38f0b68756fddc88b9', '186f64e445daae4354eb31fc5470a2fc57bd48a52ebbe517220e1e916f579fce'), 'main_computer/web_studio_publishing.py': ('7542c424dc2659c52f42a8dbfca7e5d7d95b22201b2eecddf6a01a9623cc12a2', 'cb231728168fbab7f7fa828bc6b1a214040574772d87f645b5d1329a62454f6f'), 'main_computer/web_studio_remote_release.py': ('7d914c5c00a9019c37fce1f44004bb92e5cc6ca9237cb74e27186802d002ecde', '3565bb2e532c351b356f771fcc7ffda79175c159faf250713890c3e7c4ebe5d2'), 'main_computer/web_studio_coolify.py': (None, '3fa95b9ea8d406b7d3a0f224e2a58d3319b10b7751bec61cec7af82519121909')}


def manifests():
    old={'main_computer/requester_spend_guard.py':'a'*64,
         'main_computer/viewport_route_dispatch.py':'b'*64,
         'main_computer/mcel_email_coolify.py':'c'*64}
    old.update({p:a for p,(a,b) in REVIEWED.items() if a is not None})
    current={**old, **{p:b for p,(a,b) in REVIEWED.items()}}
    return old,current


def test_exact_reviewed_transition_preserves_original_receipt(monkeypatch,tmp_path):
    old,current=manifests()
    digest=fa.manifest_fingerprint(old)
    row={'status':'PASS','source_manifest':old,'source_fingerprint':digest,'source_fingerprint_after':digest}
    original=deepcopy(row)
    result=scope.comparison(old,current)
    assert result['equivalent'] and result['blocking_paths']==[]
    assert result['scope_exemptions']==dict.fromkeys(REVIEWED,'EXACT_REVIEWED_APPLICATION_REVISION')
    assert scope.receipt_matches(row,current,require_after=True)
    monkeypatch.setattr(fa,'source_manifest',lambda root:current)
    assert fa.source_matches(tmp_path,row)
    assert row==original
    assert not scope.receipt_matches({**row,'source_fingerprint_after':'0'*64},current,require_after=True)
    assert not scope.receipt_matches({**row,'changed_paths_during_run':['x']},current)
    assert not scope.receipt_matches({**row,'source_fingerprint':'0'*64},current)
    assert not scope.receipt_matches({**row,'status':'BLOCKED'},current)


@pytest.mark.parametrize('path',REVIEWED)
def test_future_and_unknown_predecessor_and_deletion_fail_closed(path):
    old,current=manifests()
    assert scope.comparison(old,{**current,path:'0'*64})['blocking_paths']==[path]
    assert scope.comparison({**old,path:'0'*64},current)['blocking_paths']==[path]
    # Reverse transition and removal of the reviewed new leaf are not admitted.
    removed=dict(current);removed.pop(path)
    assert scope.comparison(current,removed)['blocking_paths']==[path]
    assert scope.comparison(current,old)['blocking_paths']==sorted(REVIEWED)


@pytest.mark.parametrize('path',[
    'main_computer/requester_spend_guard.py',
    'main_computer/viewport_route_dispatch.py',
    'main_computer/mcel_email_coolify.py',
    'main_computer/mcel_email_rfc.py',
    'main_computer/deployment_controllers.py',
    'main_computer/auth_bootstrap.py',
    'main_computer/slh/organization_signer.py',
    'main_computer/stable_hub_worker_sessions.py',
    'main_computer/web_studio_new.py',
    'tools/fa06_fa08_acceptance.py',
])
def test_unreviewed_or_shared_changes_invalidate(path):
    old,current=manifests()
    assert scope.comparison(old,{**current,path:'0'*64})['blocking_paths']==[path]
