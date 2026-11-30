import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from tools import worker_consolidated_acceptance as r06
from tools import worker_settlement_preflight as intake
from tools import mcel_worker_live_functional_acceptance as live
from test_r05_settlement_preflight import source


def args(**kw):
    return SimpleNamespace(**({'run_missing':False,'authorize_testnet_work':False,
                               'authorize_mainnet_work':False,'authorize_mainnet_settlement':False}|kw))


def put(path,row):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(row),encoding='utf-8')
    return path


def managed(root):
    rid='a'*24
    checks={n:{'status':'PASS'} for n in r06.COMMON}
    amount=r06.employment.AMOUNT
    checks.update(local_model_available={'status':'PASS'},actual_model_result={'status':'PASS','inference_calls':1,'result_verified':True})
    checks['requester_charge_and_hold'].update(charged_credit_wei=str(amount),before={'available_credit_wei':amount,'spent_credit_wei':0,'held_credit_wei':0},after={'available_credit_wei':0,'spent_credit_wei':amount,'held_credit_wei':0})
    checks['org_wallet_and_msk']['wallet_address']='0x'+'11'*20
    checks['requester_funding']['wallet_address']='0x'+'aa'*20
    checks['org_earning_claim'].update(claim_id='wclaim_abc',earning_id='earn_abc',claimed_credit_wei=str(amount))
    checks['paid_request_accepted']['session_id']='sess_a'
    return put(root/r06.EMP/rid/'report.json',dict(schema='mcel.worker.employment.acceptance.v1',run_id=rid,scope=r06.SCOPES['R03A'],status=r06.EXPECTED['R03A'],network='testnet',paid_submission_attempted=True,paid_outcome='CLAIMED',session_id='sess_a',checks=checks))


def browser(root):
    path=root/r06.BROWSER
    when=datetime.now(timezone.utc)-timedelta(days=7)
    row=live.new_report(live.DEFAULT_URL,'run','work-cycle')
    row.update(generatedAt=when.isoformat(),status='PASS_LIVE_GATE')
    row['gates']['work-cycle']={'status':'PASS','lastVerifiedStage':'workerDelivered','evidence':'live-work-cycle-evidence.json'}
    put(path,row)
    detail=dict(schema='mcel.worker.native-live-evidence.v1',gate='work-cycle',surface='native-mcel',network='testnet',stage='workerDelivered',ok=True,cleanupOk=True,gatewayAuthenticated=True,gatewaySessionRevoked=True,verifiedAt=(when+timedelta(minutes=1)).isoformat(),canonicalRoute={'url':live.DEFAULT_URL,'childUrl':live.DEFAULT_URL+'?mcel-shell-child=1','phase':'promoted','mounted':True},proofs={k:True for k in ('realExtension','testnetChain','hubMskVerified','hubOfferAccepted','hubSessionLive','captainCompleted','workerDelivered')})
    return put(path.parent/'live-work-cycle-evidence.json',detail)


def earnings(root,cross=False):
    rid,row,path=source(root,cross=cross)
    lane='R04' if cross else 'R03C'
    row['scope']=r06.SCOPES[lane]
    for name in r06.COMMON: row['checks'].setdefault(name,{'status':'PASS'})
    row['checks']['requester_funding']['status']='PASS'
    if cross:
        row['checks']['execution_owner']['hub_id']='mainnetc-hub1'
        row['checks']['paid_request_accepted']['entry_hub']='mainneta-hub1'
        row['checks']['idempotent_replay'].update(execution_count=1,same_session_on_both_hubs=True)
    else:
        for name in ('resident_marketplace_activation','resident_test_session_revoked','worker_transport_closed'): row['checks'][name]={'status':'PASS'}
    put(path,row)
    return rid,path


def settlement(root,ids):
    claims=[intake.read_checkpoint(root,rid,status) for rid,status in zip(ids,intake.LANES)]
    reserve='0x'+'00'*18+'c0de'
    checks={'r05_live_claim_status':{'status':'PASS','both_hubs_agree':True,'claim_count':2},'r05_reserve_governance':{'status':'PASS','captain_office_verified':True,'beta_office_verified':True,'reserve':reserve}}
    proofs={}
    for i,(name,c) in enumerate(zip(('r05_resident_payout','r05_cross_hub_payout'),claims),1):
        amount=c['claimed_credit_wei']
        payout={'native_wei':amount,'wallet_address':c['wallet_address'],'chain_id':intake.CHAIN,'reserve':reserve,'proposal_id':i,'block_number':100+i,'transaction_hash':'0x'+str(i)*64,'block_hash':'0x'+'a'*64}
        proof={k:c[k] for k in ('claim_id','earning_id','wallet_address')}
        proof.update(payout=payout,balance_before_wei='0',balance_after_wei=amount,balance_delta_wei=amount,balance_delta_exact=True,both_hubs_agree=True,finalization_replay_verified=True,single_proposal_executed=True)
        proofs[c['claim_id']]=proof; checks[name]={'status':'PASS',**proof}
    rid='5'*24
    return put(root/r06.EMP/rid/'report.json',dict(schema='mcel.worker.employment.acceptance.v1',run_id=rid,network='mainnet',scope=r06.SCOPES['R05'],status=r06.EXPECTED['R05'],paid_submission_attempted=False,settlement_mutation_attempted=True,source_claims=claims,payout_evidence=proofs,checks=checks))


def all_reports(root):
    managed(root); browser(root)
    ids=[earnings(root,cross)[0] for cross in (False,True)]
    return ids,settlement(root,ids)


def no_mutation(*a,**kw): pytest.fail('unexpected live operation')


def test_complete_reuses_all_even_with_authorizations(tmp_path,monkeypatch):
    all_reports(tmp_path)
    monkeypatch.setattr(r06,'run_lane',no_mutation)
    a=args(run_missing=True,authorize_testnet_work=True,authorize_mainnet_work=True,authorize_mainnet_settlement=True)
    for _ in range(2):
        result=r06.run(a,root=tmp_path)
        assert result['status']=='PASS_R06_HISTORICAL_ACCEPTANCE'
        assert result['settlement_summary']['native_wei_total']==str(2*r06.employment.AMOUNT)
        assert all(r['disposition']=='REUSED_HISTORICAL_REPORT' for r in result['checks'].values())
    assert (tmp_path/r06.REPORT).is_file()


@pytest.mark.parametrize('damage',['missing_gate','wrong_network','wrong_receipt_wallet','duplicate_proposal','source_hash','missing_browser_detail','browser_cleanup','browser_time'])
def test_reject_incomplete_or_inconsistent_evidence(tmp_path,monkeypatch,damage):
    ids,path=all_reports(tmp_path)
    monkeypatch.setattr(r06,'run_lane',no_mutation)
    if damage in ('missing_gate','wrong_network','source_hash'):
        target=tmp_path/r06.EMP/ids[0]/'report.json'; row,_=r06.read(target)
        if damage=='missing_gate': row['checks']['worker_withdrawal']['status']='NOT_RUN'
        elif damage=='wrong_network': row['network']='testnet'
        else: row['changed']=True
    elif damage.startswith('browser') or damage=='missing_browser_detail':
        target=tmp_path/r06.BROWSER.parent/'live-work-cycle-evidence.json'; row,_=r06.read(target)
        if damage=='missing_browser_detail': target.unlink(); target=None
        elif damage=='browser_cleanup': row['cleanupOk']=False
        else: row['verifiedAt']=datetime.now(timezone.utc).isoformat()
    else:
        target=path; row,_=r06.read(target); proofs=list(row['payout_evidence'].values())
        if damage=='wrong_receipt_wallet': proofs[0]['payout']['wallet_address']='0x'+'cc'*20
        else: proofs[1]['payout']['proposal_id']=proofs[0]['payout']['proposal_id']
        row['checks']['r05_resident_payout']={'status':'PASS',**proofs[0]}
        row['checks']['r05_cross_hub_payout']={'status':'PASS',**proofs[1]}
    if target: put(target,row)
    result=r06.run(args(),root=tmp_path)
    assert result['status']!='PASS_R06_HISTORICAL_ACCEPTANCE'


def test_settled_pair_preferred_over_newer_earning(tmp_path):
    ids,_=all_reports(tmp_path)
    old=tmp_path/r06.EMP/ids[0]/'report.json'; row,_=r06.read(old)
    rid='b'*24; row['run_id']=rid
    put(tmp_path/r06.EMP/rid/'report.json',row)
    result=r06.run(args(),root=tmp_path)
    assert result['status']=='PASS_R06_HISTORICAL_ACCEPTANCE'
    assert result['checks']['R03C']['evidence']['run_id']==ids[0]


def test_missing_without_authorization_is_nonspending(tmp_path,monkeypatch):
    monkeypatch.setattr(r06,'run_lane',no_mutation)
    result=r06.run(args(run_missing=True),root=tmp_path)
    assert result['status']=='INCOMPLETE'
    assert all(r['status']=='BLOCKED' for r in result['checks'].values())


def test_only_missing_settlement_runs_and_reuses_existing_claims(tmp_path,monkeypatch):
    ids,path=all_reports(tmp_path); path.unlink()
    called=[]
    def execute(lane,found):
        called.append(lane)
        assert [found[l]['run_id'] for l in ('R03C','R04')]==ids
        settlement(tmp_path,ids); return 0
    monkeypatch.setattr(r06,'run_lane',execute)
    result=r06.run(args(run_missing=True,authorize_mainnet_settlement=True),root=tmp_path)
    assert called==['R05'] and result['status']=='PASS_R06_HISTORICAL_ACCEPTANCE'
    assert result['checks']['R05']['disposition']=='EXECUTED_AND_VALIDATED'


def test_interrupted_paid_lane_not_repeated(tmp_path,monkeypatch):
    def fail(*a): raise KeyboardInterrupt
    monkeypatch.setattr(r06,'run_lane',fail)
    a=args(run_missing=True,authorize_testnet_work=True)
    with pytest.raises(KeyboardInterrupt): r06.run(a,root=tmp_path)
    monkeypatch.setattr(r06,'run_lane',no_mutation)
    report=r06.run(a,root=tmp_path)
    assert report['checks']['R03A']['reason']=='PRIOR_WORK_REQUIRES_RECONCILIATION'


def test_partial_settlement_resumes_exact_same_pair(tmp_path,monkeypatch):
    ids,path=all_reports(tmp_path)
    row,_=r06.read(path); row['status']='BLOCKED_R05_RECONCILE_EXISTING_SETTLEMENT'; put(path,row)
    a=args(run_missing=True,authorize_mainnet_settlement=True)
    def fail(lane,found): assert lane=='R05'; raise KeyboardInterrupt
    monkeypatch.setattr(r06,'run_lane',fail)
    with pytest.raises(KeyboardInterrupt): r06.run(a,root=tmp_path)
    def resume(lane,found):
        assert lane=='R05' and [found[l]['run_id'] for l in ('R03C','R04')]==ids
        settlement(tmp_path,ids); return 0
    monkeypatch.setattr(r06,'run_lane',resume)
    assert r06.run(a,root=tmp_path)['status']=='PASS_R06_HISTORICAL_ACCEPTANCE'


def test_unverified_activation_blocks_missing_resident(tmp_path,monkeypatch):
    rid,path=earnings(tmp_path); row,_=r06.read(path)
    row.update(status='BLOCKED',paid_submission_attempted=False,paid_outcome='NOT_ATTEMPTED',resident_marketplace_transition={'status':'ACTIVATION_PENDING'})
    put(path,row)
    monkeypatch.setattr(r06,'run_lane',no_mutation)
    report=r06.run(args(run_missing=True,authorize_mainnet_work=True),root=tmp_path)
    assert report['checks']['R03C']['reason']=='PRIOR_WORK_REQUIRES_RECONCILIATION'


def test_lost_claim_source_does_not_generate_new_paid_work(tmp_path,monkeypatch):
    ids,_=all_reports(tmp_path)
    (tmp_path/r06.EMP/ids[0]/'report.json').unlink()
    monkeypatch.setattr(r06,'run_lane',no_mutation)
    report=r06.run(args(run_missing=True,authorize_mainnet_work=True,authorize_mainnet_settlement=True),root=tmp_path)
    assert report['checks']['R03C']['reason']=='PRIOR_WORK_REQUIRES_RECONCILIATION'


def test_empty_authorized_run_delegates_each_lane_once(tmp_path,monkeypatch):
    called=[]
    def execute(lane,found):
        called.append(lane)
        if lane=='R03A': managed(tmp_path)
        elif lane=='R03B': browser(tmp_path)
        elif lane=='R03C': earnings(tmp_path)
        elif lane=='R04': earnings(tmp_path,cross=True)
        else: settlement(tmp_path,[found[l]['run_id'] for l in ('R03C','R04')])
        return 0
    monkeypatch.setattr(r06,'run_lane',execute)
    a=args(run_missing=True,authorize_testnet_work=True,authorize_mainnet_work=True,authorize_mainnet_settlement=True)
    result=r06.run(a,root=tmp_path)
    assert result['status']=='PASS_R06_HISTORICAL_ACCEPTANCE' and called==list(r06.LANES)
    assert all(r['disposition']=='EXECUTED_AND_VALIDATED' for r in result['checks'].values())
    r06.run(a,root=tmp_path)
    assert called==list(r06.LANES)
