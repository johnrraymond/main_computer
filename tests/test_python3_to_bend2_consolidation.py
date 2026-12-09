"""Consolidation source inventory and actual-service parser slice checks."""
import copy
from pathlib import Path
from tools.python3_to_bend2 import consolidation as inventory
from tools.python3_to_bend2 import consolidation_acceptance as gate

ROOT=Path(__file__).resolve().parents[1]

def test_final_source_gate(tmp_path):
    r=gate.run(ROOT,tmp_path,source_only=True)
    assert r['status']=='SOURCE_CORPUS_EMISSION_COMPLETE',r['fixtures']
    assert len(r['cases'])==81
    assert not r['coverage']['failures']
    assert r['summary']['objects']==81
    assert r['coverage']['corpus_emission_complete']
    assert r['coverage']['remaining_legacy_only_probes']==[]
    for name in ('23_generator_expr','31_varargs','32_unpacking','39_dynamic_setattr'):
        assert r['cases'][name]['objects']['status']=='EMITTED'
    assert r['fixtures']['consolidated_language']['status']=='EMITTED'
    assert r['fixtures']['binary64_complex']['cases']==10
    assert r['fixtures']['shared_cells_and_cursors']['cases']==9
    assert r['coverage']['baseline']['objects']==29
    assert len(r['coverage']['gains'])>=10
    assert r['native_equivalence']=='NOT_ESTABLISHED'
    assert all(row['status']=='EMITTED' and row['native_matches']==0 for row in r['fixtures'].values())
    assert sum(row['cases'] for row in r['fixtures'].values())==48+len(gate.extended.LANGUAGE_CASES)+sum(len(cases) for _,cases in gate.extended.ADDITIONAL_FIXTURES.values())
    assert r['fixtures']['seh_parser']['scope']==r['fixtures']['hub_parser']['scope']=='ORIGINAL_PARSER_SOURCE_SLICE_NOT_COMPLETE_SERVICE'
    assert r['fixtures']['seh_parser']['oracle'][1]=='OK:T[S9:127.0.0.1I8080;]'
    bad=copy.deepcopy(r)
    bad['cases']['host_argparse']['objects']['status']='REJECTED'
    assert gate.baseline_check(bad)['status']=='SOURCE_COVERAGE_REGRESSION'
    bad=copy.deepcopy(r)
    bad['cases']['1_integer_arithmetic']['legacy']['status']='REJECTED'
    assert gate.baseline_check(bad)['status']=='SOURCE_COVERAGE_REGRESSION'
    bad=copy.deepcopy(r)
    bad['cases']['host_argparse']['source_sha256']='changed'
    assert gate.baseline_check(bad)['status']=='SOURCE_COVERAGE_REGRESSION'
