"""FA09E admission, bounded funding, CAS and receipt regression tests.

All transports here are isolated; no public network or live funds are used.
"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import pytest
from tools.slh_seh_lab import resident_requester_live as e
from tests.test_r03_resident_paid_service import FakeMarketplace


def balance(available, spent=0, held=0):
    return dict(available_credit_wei=available, spent_credit_wei=spent, held_credit_wei=held)


@pytest.mark.parametrize('mode',['normal','already-enabled','lost-enable','lost-restore','enable-conflict','concurrent-edit','other-worker'])
def test_journaled_marketplace(mode):
    c=FakeMarketplace(mode=mode, enabled=mode=='already-enabled', other=mode=='other-worker')
    row={}; original=dict(c.cfg); checkpoints=[]
    def checkpoint(stage): checkpoints.append((stage,deepcopy(row),len(c.writes)))
    window=e.JournaledMarketplace(c,'admin',original,row,'disposable',checkpoint)
    if mode in ('lost-enable','enable-conflict','other-worker'):
        with pytest.raises(Exception): window.enable()
    else: window.enable()
    if mode=='concurrent-edit': c.cfg.update(interval_seconds=60,revision=9)
    if mode in ('enable-conflict','concurrent-edit'):
        with pytest.raises(Exception): window.restore()
        assert len(c.writes)==1
    elif mode in ('other-worker','already-enabled'):
        assert not c.writes
    else:
        assert window.restore()['restored'] is True
        assert e.transition_valid(row)
        assert c.cfg=={**original,'revision':9}
        assert [x[0] for x in checkpoints]==['resident-activation-pending','resident-restoration-pending']
        assert [x[2] for x in checkpoints]==[0,1]
        assert checkpoints[0][1]['resident_marketplace_transition']['expected_active']['revision']==8


@pytest.mark.parametrize('mode',['funded','partial','empty','unauthorized','insufficient','wrong-network','ambiguous','bad-receipt','revocation-failed'])
def test_fund_resident(mode,monkeypatch):
    from main_computer import captain_cli,hub_cli_live_session
    from main_computer.multisession_key_signing import private_key_to_address
    from main_computer.org_credit_transfer import verify_transfer_signature
    secret='0x'+'12'*32; source=private_key_to_address(secret); address='0x'+'2'*40
    profile=SimpleNamespace(network_key='testnet' if mode=='wrong-network' else 'mainnet',chain_id=42424242,hub_url='https://mainnet.invalid')
    hub={'cluster_id':'main-computer-mainnet-hubs','network':{'chain_id':str(profile.chain_id)}}
    available={'funded':e.PRICE,'partial':e.PRICE//2}.get(mode,0)
    cb=balance(0 if mode=='insufficient' else e.PRICE*2); org=balance(available)
    row={'run_id':'a'*24,'wallet_address':address,'chain_id':str(profile.chain_id),'funding_authorized':mode!='unauthorized'}
    writes=[]; revoked=[]; stages=[]
    monkeypatch.setattr(captain_cli,'resolve_captain_wallet',lambda *a,**kw:SimpleNamespace(address=source,private_key=secret))
    monkeypatch.setattr(hub_cli_live_session,'issue_cli_multisession_authorization',lambda *a,**kw:{'wallet_address':source,'multisession_key_id':'test-key'})
    monkeypatch.setattr(e.r03,'balance',lambda reader,wallet,key:dict(cb))
    def revoke(*args):
        revoked.append(True)
        if mode=='revocation-failed': raise RuntimeError('failure')
    monkeypatch.setattr(e.r03,'revoke',revoke)
    def request(method,path,body):
        assert method=='POST' and path=='/api/hub/v1/credits/org-transfers'
        intent=body['intent']; verify_transfer_signature(intent,body['signature'])
        assert stages[-1]=='resident-funding-transfer-pending'
        writes.append(intent); amount=int(intent['credit_wei']); cb['available_credit_wei']-=amount; org['available_credit_wei']+=amount
        if mode=='ambiguous': raise TimeoutError('unknown disposition')
        return {**intent,'receipt_id':'test-receipt','status':'confirmed','ok':mode!='bad-receipt','settlement_rail':'hub_internal_credit_transfer'}
    reader=SimpleNamespace(request=request)
    args=(row,profile,hub,reader,address,dict(org),lambda:dict(org),stages.append)
    if mode in ('funded','partial','empty'):
        assert e.fund_resident(*args)==balance(e.PRICE)
        assert e.funding_valid(row)
        assert len(writes)==(0 if mode=='funded' else 1)
        if writes: assert int(writes[0]['credit_wei'])==e.PRICE-available and revoked==[True]
        assert 'test-key' not in repr(row) and secret not in repr(row)
    else:
        with pytest.raises(Exception): e.fund_resident(*args)
        assert not e.funding_valid(row)
        assert len(writes)==(1 if mode in ('ambiguous','bad-receipt','revocation-failed') else 0)
        if mode in ('ambiguous','bad-receipt','revocation-failed','insufficient'): assert revoked==[True]


def test_only_definite_preflight_failure_can_retry(tmp_path,monkeypatch):
    monkeypatch.setattr(e,'ROOT',tmp_path)
    old={'schema':e.base.SCHEMA,'lane':'resident-requester','network':'mainnet','status':'BLOCKED','authorized':True,
         'stage':'start','finished_at':'done','reason':'RESIDENT_MARKETPLACE_NOT_READY','checks':{'admin_logged_out':True}}
    assert e.retryable(old)
    assert not e.retryable({**old,'stage':'resident-paid-submission-pending'})
    assert not e.retryable({**old,'funding_intent':{}})
    assert not e.retryable({**old,'resident_marketplace_transition':{}})
    path=tmp_path/e.BASE/'resident-requester.json'; e.save(path,{**old,'stage':'resident-paid-submission-pending'})
    before=path.read_bytes()
    monkeypatch.setattr(e.r03,'reader',lambda *a:pytest.fail('unexpected Hub call'))
    assert not e.run(authorized=False,funding_authorized=True)
    assert not e.run(authorized=True,funding_authorized=True)
    assert path.read_bytes()==before


def test_resident_receipt_requires_all_new_checks(monkeypatch):
    monkeypatch.setattr(e,'fingerprint',lambda root:'source')
    original={'enabled':False,'revision':7,'hub_url':'https://mainnet.invalid','interval_seconds':30}
    pre={'enabled':True,'revision':1,'max_request_credit_wei':str(e.PRICE),'budget_credit_wei':str(e.PRICE),'reserved_ceiling_credit_wei':'0'}
    row={'schema':e.SCHEMA,'lane':'resident-requester','network':'mainnet','status':'PASS','authorized':True,
         'source_fingerprint':'source','checks':dict.fromkeys(e.CHECKS,True),'wallet_address':'org','worker_wallet':'worker',
         'request_id':'rid','session_id':'sid','replay_session_id':'sid','result_hash':'hash','expected_hash':'hash',
         'before_policy':pre,'active_policy':pre,'after_policy':{**pre,'reserved_ceiling_credit_wei':str(e.PRICE)},
         'policy_change_authorized':True,'requester_policy_transition':{'original':pre,'active':pre,'expected_active':e.policy_config(pre),
          'expected_restored':e.policy_config(pre),'final':{**pre,'reserved_ceiling_credit_wei':str(e.PRICE)},'status':'ALREADY_BOUNDED'},
         'before_funding':balance(e.PRICE),'before':balance(e.PRICE),'after':balance(0,e.PRICE),'after_replay':balance(0,e.PRICE),
         'funding_status':'NOT_NEEDED','resident_marketplace_transition':{'original':original,'status':'RESTORED',
           'expected_active':{**original,'enabled':True,'revision':8},'expected_restored':{**original,'revision':9},'final':{**original,'revision':9}}}
    assert e.valid(Path('.'),row)
    for name in e.CHECKS:
        bad=deepcopy(row); bad['checks'][name]=False; assert not e.valid(Path('.'),bad)
    for key,value in [('funding_status','UNKNOWN'),('after_replay',balance(0,e.PRICE*2)),('network','testnet')]:
        assert not e.valid(Path('.'),{**row,key:value})
    bad=deepcopy(row); bad['resident_marketplace_transition']['final']['enabled']=True
    assert not e.valid(Path('.'),bad)
