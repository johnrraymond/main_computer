"""Host-side acceptance; mocked kernel results exercise gates only."""
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from tools.python3_to_bend2.proof_gate import bundle_content, coverage_result, main
from tools.python3_to_bend2.proof_seh_coverage import inventory, SPEC
from tools.python3_to_bend2.proof_stateful import SOURCE_FILES, SOURCE_SHA
from tools.python3_to_bend2.proof_system import ProofError
from tools.python3_to_bend2.native_execution import Preflight

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module')
def campaign():
    work, prov=inventory(ROOT)
    cases={}
    for name,source,expectation in work:
        book,samples,laws,files=bundle_content(source)
        assert files['PROOF.bend'].count('\nlaw ')==len(laws)
        assert files['execution.bend'].startswith(files['PROOF.bend'])
        assert all(l['nonvacuity_observed'] for l in laws)
        assert any(l['counterexamples'] for l in laws)==(expectation=='false')
        cases[name]={'name':name,'laws':laws,'status':'VERIFIED_SUBSET' if expectation=='valid' else 'VERIFIED_REJECTION',
                     'kernel':'KERNEL_VERIFIED' if expectation=='valid' else 'PROOF_REJECTED',
                     'native_execution':'VERIFIED' if expectation=='valid' else 'NOT_RUN'}
    return work,prov,cases


def test_complete_inventory_and_source_mutants(campaign):
    work,prov,cases=campaign
    assert prov['decision_families']==43
    assert prov['finite_cases']==210
    assert prov['numeric_comparison_families']==19
    assert prov['numeric_boundary_laws']==114
    assert prov['coverage_laws']==367
    assert prov['mutation_controls']==62
    assert len({x['mutation']['mutated_module_ast_sha256'] for x in prov['decisions']+prov['numeric_comparisons']})==62
    assert prov['baseline']['python_source_sha256']==dict(zip(SOURCE_FILES,SOURCE_SHA))
    assert sum(x['conditional_sites'] for x in prov['source_census'])==86
    assert sum(x['covered_conditional_sites'] for x in prov['source_census'])==38
    assert all(x['effects_and_updates']=='NOT_PROVED' for x in prov['source_census'])
    assert len(work)==70


def test_gate_requires_all_kernel_results(campaign):
    work,prov,cases=campaign
    result=coverage_result(work,prov,cases,True)
    assert result['gate']=='VERIFIED_SOURCE_SUBSET'
    assert result['verified_laws']==367 and result['kernel_killed_mutations']==62
    assert result['arbitrary_bug_detection']=='NOT_ESTABLISHED'
    assert result['full_service_proof']=='NOT_ESTABLISHED'
    assert not result['integrity_rejections_count_as_mutation_kills']
    assert coverage_result(work,prov,cases,False)['gate']=='NOT_VERIFIED'
    missing=dict(cases); missing.pop(next(iter(missing)))
    assert coverage_result(work,prov,missing,True)['gate']=='NOT_VERIFIED'


def test_integrity_or_infrastructure_failure_is_not_semantic_mutation_kill(campaign):
    work,prov,cases=campaign
    name=next(n for n in cases if n.startswith('seh_cov_mut_'))
    for status,kernel in [('SOURCE_REJECTED','NOT_RUN'),('KERNEL_INFRASTRUCTURE_FAILURE','KERNEL_INFRASTRUCTURE_FAILURE'),('VERIFIED_REJECTION','NOT_RUN')]:
        changed=dict(cases); changed[name]=dict(changed[name],status=status,kernel=kernel)
        row=coverage_result(work,prov,changed,True)
        assert row['gate']=='NOT_VERIFIED' and row['kernel_killed_mutations']==61
    changed=dict(cases); changed[name]=dict(changed[name],laws=[])
    assert coverage_result(work,prov,changed,True)['gate']=='NOT_VERIFIED'


def test_actual_source_drift_fails_closed(tmp_path):
    for relative in [*SOURCE_FILES,'main_computer/seh/proof.py',SPEC]:
        path=tmp_path/relative;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes((ROOT/relative).read_bytes())
    path=tmp_path/SOURCE_FILES[0]
    path.write_bytes(path.read_bytes().replace(b'len(raw) < 8192',b'len(raw) <= 8192',1))
    with pytest.raises(ProofError,match='source drift'):
        inventory(tmp_path)


def test_cli_reports_no_kernel_not_verified(tmp_path,monkeypatch):
    for relative in [*SOURCE_FILES,'main_computer/seh/proof.py',SPEC]:
        path=tmp_path/relative;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes((ROOT/relative).read_bytes())
    monkeypatch.chdir(tmp_path)
    with patch('tools.python3_to_bend2.proof_gate.native.preflight',return_value=Preflight(False,'NO_BEND')):
        assert main(['seh-coverage'])==2
    report=json.loads(next(tmp_path.rglob('report.json')).read_text())
    assert report['seh_coverage']['planned_laws']==367
    assert report['seh_coverage']['planned_mutations']==62
    assert report['seh_coverage']['verified_laws']==0
    assert report['seh_coverage']['kernel_killed_mutations']==0
    assert report['seh_coverage_source_integrity']=='PASS'
    assert report['seh_coverage']['gate']=='NOT_VERIFIED'
    assert report['whole_service_proof']=='NOT_ESTABLISHED'
