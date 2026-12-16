"""Retained review is not adoption; ordinary build path is unchanged."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest
from main_computer.revision_service import native_fingerprint_review as r
from main_computer.revision_service import native_preparation as p
from main_computer.revision_service import RevisionError
from test_native_distribution_bin03a import env, manual, write

H='a'*64
J='b'*64


def make_row(path, role, original=False, late=False):
    return {'path':path,'role':role,'current_sha256':H,'original_pin_status':'MATCH' if original else 'UNRECORDED',
            'lineage_pin_status':'MATCH' if late else 'UNRECORDED',
            'original_pins':[{'sha256':H,'receipt_field':'law'}] if original else [],
            'lineage_pins':[{'sha256':H,'receipt_field':'F'}] if late else [],
            'historical_emitted_input':original,'current_emitted_input':original}


def fixture_rows():
    rows=[make_row('main_computer/stable_hub.py','SLH_EMITTED_SOURCE_INPUT',original=True),
          make_row(r.audit.COMPILER+'elf07f_correlated.py','SELECTED_LINEAGE_CODE_PIN',late=True),
          make_row(r.audit.COMPILER+'elf07g_independent.py','SUBSEQUENT_UNSELECTED_RESEARCH'),
          make_row(r.audit.COMPILER+'elf03b_campaign.py','SELECTED_LINEAGE_COMPILATION_TOOL_UNRESOLVED_PIN'),
          make_row('tests/fixtures/python3_to_bend2/http_wire.c','PROOF_OR_FIXTURE_INPUT_REVIEW'),
          make_row('deploy/py2bend/Dockerfile','DEPLOYMENT_OR_RUNTIME_CONFIGURATION_REVIEW'),
          make_row('main_computer/config/dev_contracts.json','DEPLOYMENT_OR_RUNTIME_CONFIGURATION_REVIEW'),
          make_row('deploy/seh/Dockerfile','SEH_DISCOVERED_DEPLOYMENT_INPUT'),
          make_row('tools/__init__.py','SHARED_CAMPAIGN_INPUT_ROLE_UNRESOLVED')]
    return {'rows':rows},{x['path']:{'sha256':H} for x in rows},{rows[0]['path']:H},{rows[1]['path']:rows[1]['lineage_pins']}


def test_dispositions_preserve_coverage():
    args=fixture_rows();out=r.classify(*args)
    assert [x['disposition'] for x in out]==['ORIGINAL_PIN_MATCH','SELECTED_LINEAGE_PIN_MATCH','NONSELECTED_RESEARCH_REVIEWED',
        'HISTORICAL_COMPILER_PIN_UNRECORDED','QUALIFICATION_COVERAGE_REVIEW_REQUIRED','CERTIFIED_CONTEXT_BOUND_NOT_ORIGINAL_PIN',
        'RUNTIME_CONFIGURATION_REVIEW_REQUIRED','SEH_DEPLOYMENT_REVIEW_REQUIRED','SHARED_INPUT_REVIEW_REQUIRED']
    assert out[1]['original_pin_status']=='UNRECORDED' and len(args[2])==1


@pytest.mark.parametrize('idx',[0,1,2,4])
def test_changed_bytes_block_even_research(idx):
    report,inputs,coverage,lineage=fixture_rows();inputs[report['rows'][idx]['path']]['sha256']=J
    with pytest.raises(RevisionError,match='Current input differs'):r.classify(report,inputs,coverage,lineage)


def test_missing_or_new_input_requires_review_not_exemption():
    report,inputs,coverage,lineage=fixture_rows();inputs[r.audit.COMPILER+'elf99.py']={'sha256':H}
    with pytest.raises(RevisionError,match='membership'):r.classify(report,inputs,coverage,lineage)
    del inputs[r.audit.COMPILER+'elf99.py'];report['rows'].append(deepcopy(report['rows'][0]))
    with pytest.raises(RevisionError,match='membership'):r.classify(report,inputs,coverage,lineage)


def test_unrecorded_emitted_input_never_exempt():
    report,inputs,coverage,lineage=fixture_rows();report['rows'][2]['current_emitted_input']=True
    with pytest.raises(RevisionError,match='Unpinned emitted'):r.classify(report,inputs,coverage,lineage)


def test_lineage_conflict_refused():
    report,inputs,coverage,lineage=fixture_rows();lineage[report['rows'][1]['path']].append({'sha256':J,'receipt_field':'other'})
    with pytest.raises(RevisionError,match='Lineage pin records differ'):r.classify(report,inputs,coverage,lineage)


def test_report_tampering_fails_before_historical_validation(tmp_path,monkeypatch):
    monkeypatch.setattr(r.audit,'read_report',lambda *args:({'status':'PASS'},H))
    original=Mock(side_effect=AssertionError('must not reach original'));monkeypatch.setattr(r.audit,'original_pins',original)
    with pytest.raises(RevisionError,match='differs from reviewed content'):r.review(tmp_path,{}, {}, {})
    original.assert_not_called()


def test_historical_reports_do_not_select_or_block(env,monkeypatch):
    root,s,calls=env;manual(s);write(root/r.audit.F/'report.json',{'fixture':True})
    review=Mock(side_effect=AssertionError('historical reports must not select a release'))
    monkeypatch.setattr(r,'review',review)
    assert s.inventory()['planned_campaigns']==['seh','stable-hub']
    with pytest.raises(RevisionError,match='No-build preparation refused'):s.prepare(no_build=True)
    assert not calls and not s.repo.exists()
    assert s.prepare()['status']=='PREPARED_NOT_PUBLISHED'
    assert calls==['seh','stable-hub'];review.assert_not_called()


def test_unselected_checkout_unchanged(env):
    root,s,calls=env
    assert s.inventory()['planned_campaigns']==['seh','stable-hub']


@pytest.fixture
def review_env(tmp_path,monkeypatch):
    report,inputs,coverage,lineage=fixture_rows()
    snapshot={'source_revision':'c'*40,'input_count':len(inputs),'input_sha256':H}
    toolchain={'image_id':r.audit.IMAGE,'context_sha256':J}
    sourcepins={report['rows'][0]['path']:H}
    original={'bend_sha256':J};selected={'status':'SELECTED_RECEIPT_AND_PAIR_IDENTITIES_MATCH'}
    evidence={'fixture':True};compare={'status':'BYTE_IDENTICAL','current_sha256':J,'retained_sha256':J}
    parts={'status':'RETAINED_RECIPES_AND_BYTES_MATCH','parts_checked':61}
    report.update(schema='mc.native-distribution.fingerprint-audit.v1',status='BIN06B1_AUDIT_COMPLETE_WITH_FINDINGS',
                  admission='NOT_ATTEMPTED',blockers=[],pin_discrepancies=[],inventory_snapshot_matches=True,
                  current_snapshot=snapshot,inventory_sha256=H,original_receipts=original,selected_receipts=selected,
                  incumbent_original_validation={'status':'INCUMBENT_LAW_AND_DOCKER_VALIDATED','coverage':coverage,
                      'evidence':evidence,'docker_sha256':J},current_emission={'source_sha256':sourcepins},
                  emitted_source_comparison=compare,retained_component_recipes=parts)
    for k in ('native_compilation_executed','link_executed','proof_gates_executed','production_promotion','publication','verifier_modified'):
        report[k]=False
    inv={'toolchain':toolchain,'artifacts':{'slh':p.target_snapshot(snapshot,inputs)}}
    monkeypatch.setattr(r,'AUDIT_CONTENT_SHA256',r.content_digest(report))
    monkeypatch.setattr(r.audit,'read_report',lambda root,path:(report if path==r.AUDIT_REPORT else inv,H))
    monkeypatch.setattr(r.audit,'original_pins',lambda root:({x['path']:x['original_pins'] for x in report['rows'] if x['original_pins']},set(sourcepins),tmp_path/'old',tmp_path/'native',{},original))
    monkeypatch.setattr(r.audit,'selected_pins',lambda root:(lineage,selected))
    def law(root,native,path,image,*,coverage):
        coverage.update(report['incumbent_original_validation']['coverage']);return tmp_path/'baseline',evidence
    monkeypatch.setattr(p,'law_artifact',law)
    monkeypatch.setattr(p,'legacy_docker_receipt',lambda *args:J)
    monkeypatch.setattr(r,'fingerprint',lambda path:r.audit.BASELINE)
    monkeypatch.setattr(r.retained,'compare_emission',lambda *args:compare)
    monkeypatch.setattr(r.retained,'check_stable_hub_components',lambda *args:parts)
    monkeypatch.setattr(p,'source_snapshot',lambda *args,**kwargs:(snapshot,{'stable-hub':inputs}))
    monkeypatch.setattr(p,'certified_toolchain',lambda *args:toolchain)
    return tmp_path,snapshot,inputs,toolchain


def test_review_integrated_evidence_path(review_env):
    result=r.review(*review_env)
    assert result['status']=='BIN06B2_COVERAGE_REVIEWED_NOT_ADMITTED'
    assert result['source_correspondence']=='BYTE_IDENTICAL_BEND_AND_RETAINED_RECIPES'
    assert result['admission']=='NOT_ATTEMPTED' and result['unrecorded_original_count']==8


def test_review_changed_snapshot_refused(review_env):
    root,snapshot,inputs,toolchain=review_env
    with pytest.raises(RevisionError,match='Native input snapshot changed'):
        r.review(root,{**snapshot,'input_sha256':J},inputs,toolchain)


def test_review_moving_snapshot_refused(review_env,monkeypatch):
    root,snapshot,inputs,toolchain=review_env
    monkeypatch.setattr(p,'source_snapshot',lambda *args,**kwargs:({**snapshot,'source_revision':'d'*40},{'stable-hub':inputs}))
    with pytest.raises(RevisionError,match='changed during review'):r.review(*review_env)


def test_review_recipe_drift_refused(review_env,monkeypatch):
    monkeypatch.setattr(r.retained,'check_stable_hub_components',lambda *args:{'status':'RETAINED_RECIPES_AND_BYTES_MATCH','parts_checked':60})
    with pytest.raises(RevisionError,match='recipe verification differs'):r.review(*review_env)
