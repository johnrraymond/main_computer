import json
from tools.great_library_runtime_live_preflight import historical

def test_historical_reports_are_not_same_funds_evidence(tmp_path):
    root=tmp_path/'runtime/reports/mcel_worker_employment_acceptance'/'a'; root.mkdir(parents=True)
    report={'schema':'mcel.worker.employment.acceptance.v1','network':'mainnet','run_id':'a','status':'PASS_R05_NATIVE_EARNINGS_SETTLED','checks':{k:{'status':'PASS'} for k in ('r05_live_claim_status','r05_resident_payout','r05_cross_hub_payout')}}
    (root/'report.json').write_text(json.dumps(report))
    assert historical(tmp_path,'mainnet')=={'reports':[{'run_id':'a','kind':'historical_native_payout_not_hub_balance'}],'certifies_same_funds':False}
    assert historical(tmp_path,'testnet')['reports']==[]
