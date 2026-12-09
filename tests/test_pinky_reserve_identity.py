"""Reserve identity is canonical, network-scoped and not an officer wallet."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json
import threading
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import pytest

from main_computer import pinky_reserve_identity as identity
from main_computer.contract_config import get_contract_address, load_contract_config
from main_computer.hub_networks import load_hub_network_registry
from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message
from main_computer.pinky_reserve_transfer import SWEEP_SCHEMA, canonical_sweep_intent
from main_computer.stable_hub import create_stable_hub_server
from main_computer.stable_hub_topology import load_stable_hub_topology
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore


def expected(network):
    return get_contract_address(load_contract_config(network, required=True)[1], 'xlag-bridge-reserve').lower()


@pytest.mark.parametrize('network', ['testnet', 'mainnet'])
@pytest.mark.parametrize('stale_env', [False, True])
def test_public_reserve_shared_by_hub_and_slh(monkeypatch, network, stale_env):
    monkeypatch.delenv(identity.RESERVE_ENV, raising=False)
    if stale_env:
        monkeypatch.setenv(identity.RESERVE_ENV, '0x'+'a'*40)
    p=load_hub_network_registry().networks[network]
    binding={'hub_url':p.hub_url,'chain_id':str(p.chain_id),'trust_mode':'SYSTEM_TLS'}
    hub=SimpleNamespace(topology=SimpleNamespace(network={'network_key':network,'network_kind':network,'chain_id':p.chain_id}), server_address=('127.0.0.1',0))
    assert identity.reserve_for_binding(binding)==identity.reserve_for_hub(hub)==expected(network)
    with pytest.raises(ValueError,match='reserve_network_identity_mismatch'):
        identity.reserve_for_binding({**binding,'chain_id':'1'})
    with pytest.raises(ValueError,match='reserve_network_identity_mismatch'):
        identity.reserve_for_binding({**binding,'hub_url':'https://wrong.example'})
    with pytest.raises(ValueError,match='reserve_network_identity_mismatch'):
        identity.reserve_for_binding({**binding,'trust_mode':'LAB_ONLY'})
    hub.topology.network['network_kind']='dev'
    with pytest.raises(ValueError,match='reserve_network_identity_mismatch'):
        identity.reserve_for_hub(hub)


def test_shared_chain_id_does_not_select_public_testnet(monkeypatch):
    registry=load_hub_network_registry()
    p=registry.networks['test']
    assert p.chain_id==registry.networks['testnet'].chain_id
    calls=[]
    def load(network, **kwargs):
        calls.append(network)
        raise ValueError('local test registry unavailable')
    monkeypatch.setattr(identity,'load_contract_config',load)
    with pytest.raises(ValueError,match='local test registry unavailable'):
        identity.reserve_for_binding({'hub_url':p.hub_url,'chain_id':str(p.chain_id),'trust_mode':'LAB_ONLY'})
    assert calls==['test']


@pytest.mark.parametrize('address', ['', '0x'+'0'*40, 'wrong'])
def test_bad_registry_has_no_environment_fallback(monkeypatch,address):
    monkeypatch.setenv(identity.RESERVE_ENV,'0x'+'a'*40)
    monkeypatch.setattr(identity,'load_contract_config',lambda *a,**kw:(None,{'xlag-bridge-reserve':address}))
    with pytest.raises(ValueError,match='reserve_contract_identity_invalid'):
        identity.resolve_reserve('testnet',42424241,local_dev_lab=True)


@pytest.mark.parametrize('stale_env', [False, True])
def test_real_http_transfer_uses_genesis_identity_even_with_stale_env(monkeypatch, stale_env):
    # The real handler and ledger run in process, using a public network-shaped
    # topology and synthetic credits. This is NOT a live public-network receipt.
    monkeypatch.delenv(identity.RESERVE_ENV, raising=False)
    if stale_env:
        monkeypatch.setenv(identity.RESERVE_ENV,'0x'+'a'*40)
    profile=load_hub_network_registry().networks['testnet']
    reserve=expected('testnet'); source=private_key_to_address('11'*32)
    base=load_stable_hub_topology(Path('deploy/hub-topology/dev-topology.json'))
    topology=replace(base,network={**base.network,'network_key':'testnet','network_kind':'testnet','chain_id':str(profile.chain_id),'chain_rpc_url':profile.chain_rpc_url})
    store=InMemoryStableWorkerSessionStore()
    server=create_stable_hub_server(topology=topology,hub_id='dev-hub1',bind_host='127.0.0.1',bind_port=0,worker_session_store=store,multisession_key_store=InMemoryStableMultiSessionKeyStore())
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        ledger=server.payout_ledger_directory
        ledger.fund_account(account_id=wallet_account_id(source),wallet_address=source,credits='1',replace=True)
        intent={'schema':SWEEP_SCHEMA,'sweep_id':'canonical-reserve-test','cluster_id':ledger.cluster_id,'chain_id':str(profile.chain_id),'wallet_address':source,'reserve_wallet_address':reserve,'credit_wei':str(10**17)}
        def submit(body):
            signed={'intent':body,'signature':sign_personal_message(canonical_sweep_intent(body),'11'*32)}
            req=Request(f'http://127.0.0.1:{server.server_port}/api/hub/v1/credits/pinky-reserve/sweep',data=json.dumps(signed).encode(),headers={'Content-Type':'application/json'},method='POST')
            with urlopen(req,timeout=5) as response:
                return json.loads(response.read())
        with pytest.raises(HTTPError) as exc:
            submit({**intent,'reserve_wallet_address':'0x'+'a'*40})
        assert exc.value.code==400
        assert ledger.get_account(wallet_account_id(source))['available_credit_wei']==str(10**18)
        receipt=submit(intent)
        assert submit(intent)==receipt
        assert ledger.get_account(wallet_account_id(reserve))['available_credit_wei']==str(10**17)
        assert ledger.get_account(wallet_account_id(source))['available_credit_wei']==str(9*10**17)
        assert ledger.get_account(wallet_account_id('0x'+'a'*40)) is None
        assert len(store.load()['pinky_reserve_sweeps'])==1
        tx=store.load()['payout_transactions']
        assert tx[receipt['receipt_id']+':credit']['account_id']==wallet_account_id(reserve)
        assert tx[receipt['receipt_id']+':debit']['account_id']==wallet_account_id(source)
        # Missing registry must fail closed, without changing the ledger.
        monkeypatch.setattr(identity,'load_contract_config',lambda *a,**kw: (_ for _ in ()).throw(ValueError('missing registry')))
        with pytest.raises(HTTPError) as exc:
            submit({**intent,'sweep_id':'new-sweep'})
        assert exc.value.code==503
        assert len(store.load()['pinky_reserve_sweeps'])==1
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)
