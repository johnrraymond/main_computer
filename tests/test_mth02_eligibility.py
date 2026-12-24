from pathlib import Path
RUNTIME=Path('main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js')
def test_no_global_eligibility_callback():
 s=RUNTIME.read_text();assert '__mcelRefreshActionEligibility' not in s
 assert 'function effectiveArguments' in s and 'function evaluateEligibility' in s
 assert 'const input=effectiveArguments(n,controls,variant)' in s
