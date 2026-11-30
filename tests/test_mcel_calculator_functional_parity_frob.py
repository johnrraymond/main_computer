"""The canonical behavioral baseline requires no retired SPA."""
from pathlib import Path
from tools import mcel_calculator_functional_parity_frob as oracle
ROOT = Path(__file__).resolve().parents[1]

def test_complete_canonical_browser_oracle():
    result = oracle.assess(ROOT)
    assert result['status'] == 'PASS_ISOLATED', result
    assert result['summary']['browserCases'] == 23
    assert result['summary']['browserMismatches'] == 0
    assert result['promotionAuthorized'] is False

def test_no_browser_cannot_certify():
    result = oracle.assess(ROOT, browser=False)
    assert result['status'] == 'INCOMPLETE'
    assert result['promotionAuthorized'] is False

def test_missing_case_cannot_certify(monkeypatch):
    monkeypatch.setattr(oracle, 'browser_comparison', lambda _repo: {'status':'PASS','cases':[]})
    result = oracle.assess(ROOT)
    assert result['status'] == 'INCOMPLETE'
    assert len(result['summary']['missingCases']) == 23

def test_duplicate_case_cannot_certify(monkeypatch):
    cases = [{'id':i,'status':'PASS'} for i in sorted(oracle.EXPECTED_CASES)]
    monkeypatch.setattr(oracle, 'browser_comparison', lambda _repo: {'status':'PASS','cases':cases+[cases[0]]})
    assert oracle.assess(ROOT)['status'] == 'INCOMPLETE'
