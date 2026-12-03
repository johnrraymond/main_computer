from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from tools import fa10_receipts, fa10_acceptance, fa06_fa08_acceptance as campaign
from tools.slh_seh_lab import live_economy as e
from tools.slh_seh_lab import resident_requester_live as resident


def origin(row):
    now=datetime.now(timezone.utc).isoformat(); run='a'*24
    return {**row,'status':'PASS','authorized':True,'source_fingerprint':'a'*64,
            'started_at':now,'finished_at':now,'run_id':run,
            'state_dir':'runtime/state/mc-slh-two-service-lab-fa09-'+run}


def reserve_row():
    reserve='0x'+'0'*36+'c0de'; org='0x'+'1'*40; source='0x'+'2'*40
    amount=str(e.ASSESSMENT); hub=e.r03.MEMBERS['testnet'][0]
    chain={'chain_id':'42424241','cluster_id':'main-computer-testnet-hubs'}
    intent={**chain,'wallet_address':org,'reserve_wallet_address':reserve,'credit_wei':amount,'sweep_id':'sweep'}
    receipt={**intent,'ok':True,'status':'confirmed','settlement_rail':'hub_internal_credit_transfer','receipt_id':'receipt'}
    fi={**chain,'wallet_address':source,'recipient_wallet_address':org,'credit_wei':amount,'transfer_id':'fund'}
    before={'available_credit_wei':e.ASSESSMENT,'spent_credit_wei':0,'held_credit_wei':0}
    after={'available_credit_wei':0,'spent_credit_wei':e.ASSESSMENT,'held_credit_wei':0}
    return origin({'schema':e.SCHEMA,'lane':'reserve-sweep','network':'testnet','checks':dict.fromkeys(e.CHECKS['reserve-sweep'],True),
      'reserve_wallet':reserve,'wallet_address':org,'reserve_preflight':{'source':'network-contract-registry','wallet_address':reserve,
       'chain_id':42424241,'member_probes':dict.fromkeys(sorted(e.r03.MEMBERS['testnet']),'pinky_reserve_amount_invalid'),
       'hub_ids':sorted(e.r03.MEMBERS['testnet']),'ingress_hub_id':hub,'runtime_refusal':'pinky_reserve_amount_invalid'},
      'funding_intent':fi,'funding_receipt':{**fi,'status':'confirmed','receipt_id':'fundreceipt'},
      'assessment_wei':e.ASSESSMENT,'policy':{'enabled':True,'policy_id':'local_reference_20_percent_v2','assessment_percent':20,'pricing_basis':'selected_worker_market_price','revision':1},
      'private_request_id':'private','result_hash':'result','sweep_intent':intent,'receipt':receipt,'replay_receipt':dict(receipt),
      'batch':{**intent,'receipt_id':'receipt','status':'CONFIRMED'},
      'ledger_transaction':{'transaction_id':'receipt:debit','transaction_type':'pinky_reserve_out','credit_wei':amount},
      'obligation_record':{'request_id':'private','result_hash':'result','policy_id':'local_reference_20_percent_v2','policy_revision':1,'amount_credit_wei':amount,'reference_credit_wei':str(e.UNIT//2)},
      'before':before,'after':after,'after_replay':dict(after),'reserve_credit_evidence':'atomic_hub_receipt_and_payer_ledger'})


def test_historical_reserve_still_requires_every_financial_check(tmp_path,monkeypatch):
    row=reserve_row()
    monkeypatch.setattr(e,'fingerprint',lambda root:'b'*64)
    monkeypatch.setattr(e,'canonical_reserve',lambda root:row['reserve_wallet'])
    assert not e.valid(tmp_path,'reserve-sweep',row)
    assert e.valid(tmp_path,'reserve-sweep',row,historical=True)
    for key in row['checks']:
        bad=deepcopy(row); bad['checks'][key]=False
        assert not e.valid(tmp_path,'reserve-sweep',bad,historical=True)
    for key,val in [('source_fingerprint','invalid'),('status','BLOCKED'),('network','mainnet'),('finished_at','2000-01-01T00:00:00Z'),('state_dir','elsewhere')]:
        assert not e.valid(tmp_path,'reserve-sweep',{**row,key:val},historical=True)
    for sub,key,val in [('after_replay','spent_credit_wei',2*e.ASSESSMENT),('ledger_transaction','credit_wei','1'),('receipt','reserve_wallet_address',row['wallet_address']),('funding_receipt','credit_wei','1')]:
        bad=deepcopy(row); bad[sub][key]=val
        assert not e.valid(tmp_path,'reserve-sweep',bad,historical=True)
    path=tmp_path/e.BASE/'reserve-sweep.json'; e.save(path,row); before=path.read_bytes()
    monkeypatch.setattr(e,'ROOT',tmp_path)
    monkeypatch.setattr(e.r03,'reader',lambda *_: (_ for _ in ()).throw(AssertionError('network call')))
    assert e._run('reserve-sweep',authorized=True)
    assert path.read_bytes()==before


def test_original_provenance_is_not_current_source():
    row=origin({}); assert fa10_receipts.original_run_valid(row)
    assert not fa10_receipts.original_run_valid({**row,'cleanup_errors':{'x':'failed'}})


def test_refresh_does_not_invoke_financial_lanes(monkeypatch):
    calls=[]
    monkeypatch.setattr(campaign,'run_isolated',lambda lane:calls.append(lane) or True)
    monkeypatch.setattr(campaign,'run_readiness',lambda:calls.append('readiness') or True)
    monkeypatch.setattr(fa10_acceptance.native_worker,'run',lambda:calls.append('native') or True)
    monkeypatch.setattr(fa10_acceptance.native_requester,'run',lambda:calls.append('boundary') or True)
    monkeypatch.setattr(e,'run',lambda *a,**kw: (_ for _ in ()).throw(AssertionError('reserve run')))
    monkeypatch.setattr(resident,'run',lambda *a,**kw: (_ for _ in ()).throw(AssertionError('resident run')))
    assert fa10_acceptance.refresh(authorize_testnet_org_signing=True)
    assert calls==['requester','pinky','maintenance','native','boundary','readiness']


def test_source_diagnostic_legacy_aggregate(monkeypatch):
    monkeypatch.setattr(campaign,'fingerprint',lambda root:'b'*64)
    row=campaign.source_diagnostic(Path('.'),{'source_fingerprint':'a'*64})
    assert row['detail_reason']=='SOURCE_FINGERPRINT_CHANGED'
    assert row['source_comparison']=='LEGACY_AGGREGATE_ONLY_NO_PATH_LEVEL_COMPARISON'


def test_public_requester_scope():
    scope=fa10_acceptance.requester_scope()
    assert scope['dev']['legacy_overflow_supported'] and scope['test']['legacy_overflow_supported']
    assert not scope['testnet']['legacy_overflow_supported'] and not scope['mainnet']['legacy_overflow_supported']
