"""Isolated validation of the extended production-interface test drivers.

The loopback test uses synthetic credits and never creates live acceptance
receipts. Public Testnet/Mainnet acceptance is a separate operator run.
"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.slh_seh_lab import live_economy as e
from main_computer.pinky_reserve_identity import RESERVE_ENV


def test_no_live_signing_without_explicit_authorization(tmp_path, monkeypatch):
    monkeypatch.setattr(e, 'ROOT', tmp_path)
    monkeypatch.setattr(e.r03, 'reader', lambda *_: pytest.fail('live Hub contacted'))
    assert not e.run('reserve-sweep')
    assert not e.run('resident-requester')
    assert not (tmp_path / e.BASE).exists()


def test_prior_unresolved_journal_cannot_trigger_second_payment(tmp_path, monkeypatch):
    monkeypatch.setattr(e, 'ROOT', tmp_path)
    monkeypatch.setattr(e.r03, 'reader', lambda *_: pytest.fail('live Hub contacted'))
    path=tmp_path/e.BASE/'resident-requester.json'
    e.save(path, {'status':'BLOCKED','stage':'resident-paid-submission-pending'})
    before=path.read_bytes()
    assert not e.run('resident-requester', authorized=True)
    assert path.read_bytes()==before


def test_wrong_reserve_address_fails_before_network(tmp_path, monkeypatch):
    monkeypatch.setattr(e,'ROOT',tmp_path)
    monkeypatch.setattr(e.r03,'reader',lambda *_:pytest.fail('live Hub contacted'))
    assert not e.run('reserve-sweep',authorized=True,reserve='0x'+'0'*40)
    assert not (tmp_path/e.BASE/'reserve-sweep.json').exists()


def test_exact_debit_requires_charge_and_released_holds():
    before={'available_credit_wei':e.PRICE,'spent_credit_wei':0,'held_credit_wei':0}
    after={'available_credit_wei':0,'spent_credit_wei':e.PRICE,'held_credit_wei':0}
    assert e.debit(before,after,e.PRICE)
    for key,value in [('spent_credit_wei',0),('held_credit_wei',1),('available_credit_wei',1)]:
        assert not e.debit(before,{**after,key:value},e.PRICE)


def test_resident_receipt_requires_correlation_and_cleanup(monkeypatch):
    monkeypatch.setattr(e,'fingerprint',lambda root:'source')
    before={'available_credit_wei':e.PRICE,'held_credit_wei':0,'spent_credit_wei':0}
    after={'available_credit_wei':0,'held_credit_wei':0,'spent_credit_wei':e.PRICE}
    row={'schema':e.SCHEMA,'lane':'resident-requester','status':'PASS','network':'mainnet','authorized':True,
         'source_fingerprint':'source','checks':dict.fromkeys(e.CHECKS['resident-requester'],True),
         'request_id':'request','session_id':'session','replay_session_id':'session',
         'wallet_address':'0x'+'1'*40,'worker_wallet':'0x'+'2'*40,'result_hash':'hash','expected_hash':'hash',
         'before_policy':{'enabled':True,'revision':2,'reserved_ceiling_credit_wei':'0'},
         'after_policy':{'enabled':True,'revision':2,'reserved_ceiling_credit_wei':str(e.PRICE)},
         'before':before,'after':after,'after_replay':after}
    assert e.valid(Path('.'),'resident-requester',row)
    for key,value in [('network','testnet'),('replay_session_id','other'),('worker_wallet',row['wallet_address']),('after_replay',before)]:
        assert not e.valid(Path('.'),'resident-requester',{**row,key:value})
    for check in e.CHECKS['resident-requester']:
        altered=deepcopy(row); altered['checks'][check]=False
        assert not e.valid(Path('.'),'resident-requester',altered)


def test_release_evaluator_needs_new_scoped_receipts(tmp_path):
    from tools import release_acceptance as release
    for gate,sub,key in [('P0-12','reserve-sweep','fa09-reserve-sweep'),('P0-14','resident-requester','fa09-resident-requester')]:
        assert release.evaluate_functional(tmp_path,observations=({},[]))['gates'][gate]['subgates'][sub]['status']=='NOT_RUN'
        assert release.evaluate_functional(tmp_path,observations=({key:{}},[]))['gates'][gate]['subgates'][sub]['status']=='PASS'


@pytest.mark.parametrize("same_funder_and_recipient",[False,True])
def test_pinky_live_driver_against_real_loopback_service(tmp_path,monkeypatch,same_funder_and_recipient):
    from tools.slh_seh_lab.run_lab import _in_memory_hub
    from tools.slh_seh_lab.org_msk_passthrough import _wallet
    from main_computer.slh.organization_wallet import HubCreditReader
    from tools import worker_captain_reserve_siphon as funding
    from main_computer.hub_cli_live_session import identify_hub_protocol
    from main_computer.hub_credit_indexer import wallet_account_id
    captain=_wallet(); reserve_address=captain.address if same_funder_and_recipient else _wallet().address
    monkeypatch.setenv('MAIN_COMPUTER_RESERVE_WALLET_ADDRESS',reserve_address)
    hub,thread=_in_memory_hub()
    try:
        url=f'http://127.0.0.1:{hub.server_port}'; identity=identify_hub_protocol(url)
        profile=SimpleNamespace(hub_url=url,chain_id=identity['network']['chain_id'])
        hub.payout_ledger_directory.fund_account(account_id=wallet_account_id(captain.address),wallet_address=captain.address,credits='1')
        monkeypatch.setattr(funding,'_runtime',lambda root:SimpleNamespace(wallet=captain))
        monkeypatch.setattr(funding,'run',lambda **kw:pytest.fail('unexpected funding request'))
        # Scope validation is tested separately. This test deliberately runs on
        # an in-memory Hub, not a forged public Testnet profile.
        def local_quantities(view, profile, address):
            b=view['binding']; assert view['state']=='CURRENT' and b['wallet_address']==address and b['hub_url']==url and b['trust_mode']=='LAB_ONLY'
            return {k:int(view['balance'][k]) for k in ('available_credit_wei','held_credit_wei','spent_credit_wei')}
        monkeypatch.setattr(e,'quantities',local_quantities)
        state=tmp_path/'mc-slh-two-service-lab-fa09'; state.mkdir()
        row={'run_id':'0'*24,'checks':{},'reserve_wallet':reserve_address}
        e.reserve_sweep(row,state,profile,identity,HubCreditReader(url),lambda stage:None,reserve_address)
        assert set(row['checks'])==e.CHECKS['reserve-sweep'] and all(row['checks'].values())
        directory=hub.payout_ledger_directory
        assert int(directory.get_account(wallet_account_id(reserve_address))['available_credit_wei'])==(e.UNIT if same_funder_and_recipient else e.ASSESSMENT)
        assert int(directory.get_account(wallet_account_id(captain.address))['available_credit_wei'])==(e.UNIT if same_funder_and_recipient else e.UNIT-e.ASSESSMENT)
        data=directory.store.load(); rid=row['receipt']['receipt_id']; tx=data['payout_transactions']
        assert tx[rid+':credit']['account_id']==wallet_account_id(reserve_address)
        assert tx[rid+':credit']['transaction_type']=='pinky_reserve_in'
        assert tx[rid+':credit']['credit_wei']==str(e.ASSESSMENT)
        assert tx[rid+':debit']['account_id']==wallet_account_id(row['wallet_address'])
        assert tx[rid+':debit']['credit_wei']==str(e.ASSESSMENT)
        assert sum(t['transaction_type']=='pinky_reserve_in' for t in tx.values())==1
        assert row['reserve_credit_evidence']=='atomic_hub_receipt_and_payer_ledger'
        assert e.reserve_credit(row,row['receipt'])
        assert not e.valid(Path('.'),'reserve-sweep',row)  # never a public receipt
    finally:
        hub.shutdown(); hub.server_close(); thread.join(timeout=3)


def test_discovery_uses_registry_not_captain(tmp_path,monkeypatch):
    from tools import hub_topology_check as topology
    from tools import worker_captain_reserve_siphon as funding
    from main_computer import worker_earnings_settlement as native
    hub_id=e.r03.MEMBERS['testnet'][0]; addr=e.canonical_reserve(Path('.'))
    hub={'hub_id':hub_id,'cluster_id':'main-computer-testnet-hubs','network':{'chain_id':42424241}}
    profile=SimpleNamespace(hub_url='https://entry.example',chain_id=42424241,chain_rpc_url='https://rpc.example')
    direct='https://member.example'; calls=[]
    monkeypatch.setenv(RESERVE_ENV,'0x'+'a'*40)
    monkeypatch.setattr(funding,'_runtime',lambda *a:pytest.fail('Captain consulted for Reserve identity'))
    monkeypatch.setattr(e,'canonical_reserve',lambda root:addr)
    monkeypatch.setattr(native,'ReserveChain',lambda rpc,address,chain: calls.append(('contract',address,chain)))
    monkeypatch.setattr(topology,'observe_topology',lambda ctx,network,**kw:{'status':'PASS','errors':[], 'accepted_projection':{'status':'current'},'state_hubs_active':[hub_id],'observed_hubs':[{'hub_id':hub_id,'public_url':direct,'coolify_identity_verified':True}]})
    monkeypatch.setattr(e.r03,'reader',lambda url:url)
    monkeypatch.setattr(e.r03,'identity',lambda reader,profile,expected_id=None:hub)
    monkeypatch.setattr(e,'probe_reserve',lambda url,h,a:calls.append((url,h['hub_id'],a)))
    actual,result=e.discover_reserve(tmp_path,profile,hub)
    assert actual==addr and result['wallet_address']==addr and result['source']=='network-contract-registry'
    assert 'captain_wallet' not in result
    assert result['member_probes']=={hub_id:'pinky_reserve_amount_invalid'}
    assert calls==[('contract',addr,42424241),(direct,hub_id,addr),(profile.hub_url,hub_id,addr)]
    calls.clear()
    with pytest.raises(RuntimeError,match='TESTNET_RESERVE_OVERRIDE_MISMATCH'):
        e.discover_reserve(tmp_path,profile,hub,expected='0x'+'b'*40)
    assert not calls
    def missing(url,h,a):
        calls.append(url)
        raise RuntimeError('TESTNET_RESERVE_NOT_DEPLOYED')
    monkeypatch.setattr(e,'probe_reserve',missing)
    with pytest.raises(RuntimeError,match='TESTNET_RESERVE_NOT_DEPLOYED'):
        e.discover_reserve(tmp_path,profile,hub)
    assert calls==[('contract',addr,42424241),direct,profile.hub_url]
    calls.clear()
    def wrong(url,h,a):
        calls.append(url)
        raise RuntimeError('TESTNET_RESERVE_RUNTIME_MISMATCH')
    monkeypatch.setattr(e,'probe_reserve',wrong)
    with pytest.raises(RuntimeError,match='TESTNET_RESERVE_RUNTIME_MISMATCH'):
        e.discover_reserve(tmp_path,profile,hub)
    assert calls==[('contract',addr,42424241),direct,profile.hub_url]


def test_reserve_credit_requires_atomic_receipt_and_exact_payer_debit():
    before={'available_credit_wei':e.ASSESSMENT,'held_credit_wei':0,'spent_credit_wei':0}
    after={**before,'available_credit_wei':0,'spent_credit_wei':e.ASSESSMENT}
    intent={'sweep_id':'one','wallet_address':'0x'+'a'*40,'reserve_wallet_address':'0x'+'b'*40,
            'credit_wei':str(e.ASSESSMENT),'chain_id':'42424241','cluster_id':'main-computer-testnet-hubs'}
    receipt={**intent,'receipt_id':'one','ok':True,'status':'confirmed','settlement_rail':'hub_internal_credit_transfer'}
    row={'reserve_credit_evidence':'atomic_hub_receipt_and_payer_ledger','wallet_address':intent['wallet_address'],
         'reserve_wallet':intent['reserve_wallet_address'],'sweep_intent':intent,'before':before,'after':after,'after_replay':after,
         'replay_receipt':receipt,'ledger_transaction':{'transaction_id':'one:debit','transaction_type':'pinky_reserve_out','credit_wei':str(e.ASSESSMENT)}}
    assert e.reserve_credit(row,receipt)
    for field,value in [('after',before),('after_replay',before),('reserve_wallet','0x'+'c'*40),('replay_receipt',{}),('ledger_transaction',{**row['ledger_transaction'],'transaction_id':'other:debit'})]:
        assert not e.reserve_credit({**row,field:value},receipt)
    for field,value in [('reserve_wallet_address','0x'+'c'*40),('credit_wei','1'),('status','pending'),('settlement_rail','native')]:
        assert not e.reserve_credit(row,{**receipt,field:value})


def test_probe_real_handler_refuses_without_ledger_changes(monkeypatch):
    from tools.slh_seh_lab.run_lab import _in_memory_hub
    from tools.slh_seh_lab.org_msk_passthrough import _wallet
    from main_computer.hub_cli_live_session import identify_hub_protocol
    import http.client
    reserve=_wallet(); monkeypatch.setenv(RESERVE_ENV,reserve.address)
    hub,thread=_in_memory_hub()
    try:
        identity=identify_hub_protocol(f'http://127.0.0.1:{hub.server_port}')
        # Transport substitution only: run the actual Hub HTTP handler, but
        # never contact the public network from this isolated test.
        monkeypatch.setattr(e.http.client,'HTTPSConnection',lambda host,port,**kw:http.client.HTTPConnection(host,port,timeout=5))
        url=f'https://127.0.0.1:{hub.server_port}'
        before=deepcopy(hub.payout_ledger_directory.store.load())
        e.probe_reserve(url,identity,reserve.address)
        with pytest.raises(RuntimeError,match='TESTNET_RESERVE_RUNTIME_MISMATCH'):
            e.probe_reserve(url,identity,_wallet().address)
        monkeypatch.delenv(RESERVE_ENV)
        from main_computer import pinky_reserve_identity as identity_module
        monkeypatch.setattr(identity_module,'load_contract_config',lambda *a,**kw: (_ for _ in ()).throw(ValueError('missing registry')))
        with pytest.raises(RuntimeError,match='TESTNET_RESERVE_NOT_DEPLOYED'):
            e.probe_reserve(url,identity,reserve.address)
        assert hub.payout_ledger_directory.store.load()==before
    finally:
        hub.shutdown(); hub.server_close(); thread.join(timeout=3)


def test_failed_preflight_never_claims_financial_journal(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(e,'ROOT',tmp_path)
    monkeypatch.setattr(e.r03,'reader',lambda *_:object())
    monkeypatch.setattr(e.r03,'identity',lambda *_:{})
    def missing(*args,**kwargs): raise RuntimeError('TESTNET_RESERVE_NOT_DEPLOYED')
    monkeypatch.setattr(e,'discover_reserve',missing)
    monkeypatch.setattr(e,'reserve_sweep',lambda *_:pytest.fail('financial operation reached'))
    assert not e.run('reserve-sweep',authorized=True)
    assert 'TESTNET_RESERVE_NOT_DEPLOYED' in capsys.readouterr().out
    assert not (tmp_path/e.BASE/'reserve-sweep.json').exists()


def test_release_validator_accepts_distinct_funder_and_reserve_but_rejects_mismatches(monkeypatch):
    # Structural validator unit test; never written to runtime/reports or used as live evidence.
    monkeypatch.setattr(e,'fingerprint',lambda root:'fixture')
    org='0x'+'1'*40; funder='0x'+'2'*40; reserve=e.canonical_reserve(Path('.'))
    scope={'chain_id':'42424241','cluster_id':'main-computer-testnet-hubs'}
    amount=str(e.ASSESSMENT); members=sorted(e.r03.MEMBERS['testnet'])
    intent={**scope,'sweep_id':'sweep','wallet_address':org,'reserve_wallet_address':reserve,'credit_wei':amount}
    funding={**scope,'wallet_address':funder,'recipient_wallet_address':org,'credit_wei':amount,'transfer_id':'fund'}
    receipt={**intent,'ok':True,'status':'confirmed','receipt_id':'receipt','settlement_rail':'hub_internal_credit_transfer'}
    before={'available_credit_wei':e.ASSESSMENT,'held_credit_wei':0,'spent_credit_wei':0}
    after={'available_credit_wei':0,'held_credit_wei':0,'spent_credit_wei':e.ASSESSMENT}
    policy={'enabled':True,'policy_id':'local_reference_20_percent_v2','assessment_percent':20,'pricing_basis':'selected_worker_market_price','revision':1}
    row={'schema':e.SCHEMA,'lane':'reserve-sweep','status':'PASS','network':'testnet','authorized':True,
         'source_fingerprint':'fixture','checks':dict.fromkeys(e.CHECKS['reserve-sweep'],True),
         'wallet_address':org,'reserve_wallet':reserve,'reserve_preflight':{'source':'network-contract-registry','wallet_address':reserve,
         'chain_id':42424241,'hub_ids':members,'member_probes':dict.fromkeys(members,'pinky_reserve_amount_invalid'),
         'ingress_hub_id':members[0],'runtime_refusal':'pinky_reserve_amount_invalid'},
         'funding_intent':funding,'funding_receipt':{**funding,'status':'confirmed','receipt_id':'fund-receipt'},
         'assessment_wei':e.ASSESSMENT,'policy':policy,'private_request_id':'request','result_hash':'result',
         'sweep_intent':intent,'receipt':receipt,'replay_receipt':receipt,'batch':{**intent,'status':'CONFIRMED','receipt_id':'receipt'},
         'ledger_transaction':{'transaction_id':'receipt:debit','transaction_type':'pinky_reserve_out','credit_wei':amount},
         'obligation_record':{'request_id':'request','result_hash':'result','policy_id':policy['policy_id'],'policy_revision':1,
         'amount_credit_wei':amount,'reference_credit_wei':str(e.UNIT//2)},'before':before,'after':after,'after_replay':after,
         'reserve_credit_evidence':'atomic_hub_receipt_and_payer_ledger'}
    assert e.valid(Path('.'),'reserve-sweep',row)
    for key,field,value in [('reserve_preflight','wallet_address',funder),('receipt','reserve_wallet_address',funder),
                            ('batch','reserve_wallet_address',funder),('funding_receipt','wallet_address',reserve),
                            ('obligation_record','policy_revision',2),('policy','enabled',False),('ledger_transaction','credit_wei','1')]:
        altered=deepcopy(row); altered[key][field]=value
        assert not e.valid(Path('.'),'reserve-sweep',altered)
