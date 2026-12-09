from tools import mcel_task_manager_functional_parity_frob as frob

def test_package_operational_acceptance():
    result = frob.browser_comparison(frob.ROOT, promoted=True)
    assert result['status'] == 'PASS', [c for c in result['cases'] if c['status'] != 'PASS']
    assert not result['pageErrors']
    assert len(result['cases']) >= 32
