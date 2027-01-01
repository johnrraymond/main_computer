"""WEC05BC observational boundary and deterministic estimator qualification."""
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from main_computer.stable_hub_topology import load_stable_hub_topology
from main_computer.stable_hub_wallet_trust import CREDIT_WEI, POLICIES, estimate, estimate_three, observe_wallet
from main_computer.stable_hub_worker_sessions import (
    InMemoryStableWorkerSessionStore, JsonStableWorkerSessionStore,
    StableHubPayoutLedgerDirectory, StableHubAcceptedWorkSessionDirectory,
)
from tools.stable_hub_lab.wallet_trust_estimators import run

WALLET = '0x' + 'ab' * 20
OTHER = '0x' + 'cd' * 20


class ReadProbe:
    def __init__(self, store):
        self.store = store
        self.loads = 0

    def load(self):
        self.loads += 1
        return self.store.load()

    def save(self, data):
        raise AssertionError('read-only observer attempted a write')


def populate(store):
    topology = load_stable_hub_topology(Path('deploy/hub-topology/dev-topology.json'))
    ledger = StableHubPayoutLedgerDirectory(topology=topology, hub_id='dev-hub1', store=store)
    ledger.fund_account(account_id=WALLET, wallet_address=WALLET, credits='12.345678901234567891', replace=True)
    for i, (wallet, status) in enumerate(((WALLET, 'succeeded'), (WALLET, 'failed'),
                                          (WALLET, 'accepted'), (OTHER, 'succeeded'))):
        directory = StableHubAcceptedWorkSessionDirectory(topology=topology, hub_id=f'dev-hub{i % 3 + 1}', store=store)
        sid = f'sess_wallet_{i}'
        connection = f'conn-{i}'
        payout = {'worker_account_id': wallet}
        directory.record_accepted(session_id=sid, run_id=f'run_{i}', request_id=f'req_wallet_{i}',
                                  requester_msk_id='fixture-msk', requester_account_id=OTHER,
                                  requester_wallet_address=OTHER, worker_id=f'worker-{i}',
                                  worker_connection_id=connection, owner_hub_id=f'dev-hub{i % 3 + 1}',
                                  owner_hub_url='http://127.0.0.1:8871', partition='ring-3',
                                  task_queue='fixture', work={'private': 'SECRET REQUEST'},
                                  worker_acceptance={}, payout=payout)
        if status == 'succeeded':
            directory.record_succeeded(session_id=sid, worker_connection_id=connection,
                                       worker_result={'result': {'response': {'content': 'SECRET RESPONSE'}}}, payout=payout)
        elif status == 'failed':
            directory.record_failed(session_id=sid, worker_connection_id=connection,
                                    worker_failure={'error': 'fixture failure'}, payout=payout)
    return topology.cluster_id


@pytest.mark.parametrize('backend', ['memory', 'json'])
def test_existing_authorities_single_read_no_mutation(backend, tmp_path):
    store = InMemoryStableWorkerSessionStore() if backend == 'memory' else JsonStableWorkerSessionStore(tmp_path / 'store.json')
    cluster = populate(store)
    before = store.load()
    file_before = store.path.read_bytes() if backend == 'json' else None
    probe = ReadProbe(store)
    facts = observe_wallet(probe, cluster_id=cluster, wallet=WALLET.upper().replace('0X', '0x'))
    assert probe.loads == 1
    assert facts.available_credit_wei == 12345678901234567891
    assert (facts.accepted, facts.succeeded, facts.failed) == (1, 1, 1)
    assert facts.independently_verified is facts.independently_contradicted is None
    estimates = estimate_three(facts)
    assert len({e.proxy_bps for e in estimates}) == 3
    assert all(e.correctness_trust_bps is None for e in estimates)
    assert all(e.input_revision == facts.input_revision for e in estimates)
    assert 'SECRET' not in str(asdict(facts)) and 'SECRET' not in str(estimates)
    assert store.load() == before
    if backend == 'json':
        assert store.path.read_bytes() == file_before
        reopened = JsonStableWorkerSessionStore(store.path)
        assert observe_wallet(reopened, cluster_id=cluster, wallet=WALLET) == facts


def test_no_history_and_missing_balance_are_not_earned_trust():
    facts = observe_wallet(InMemoryStableWorkerSessionStore(), cluster_id='fixture', wallet=WALLET)
    assert facts.available_credit_wei is None
    assert all(e.proxy_bps is None for e in estimate_three(facts))
    rich = replace(facts, available_credit_wei=10**30, settled_earned_credit_wei=0)
    assert all(e.proxy_bps is None for e in estimate_three(rich))
    assert all(e.proxy_bps is None for e in estimate_three(replace(facts, succeeded=100)))


def test_estimators_deterministic_bounded_responsive_and_versioned():
    facts = observe_wallet(InMemoryStableWorkerSessionStore(), cluster_id='fixture', wallet=WALLET)
    facts = replace(facts, available_credit_wei=10 * CREDIT_WEI, settled_earned_credit_wei=CREDIT_WEI, succeeded=5)
    values = estimate_three(facts)
    assert values == estimate_three(facts)
    assert len({v.version for v in values}) == 1
    for policy, original in zip(POLICIES, values):
        assert 0 <= original.proxy_bps <= policy.cap_bps < 10000
        assert estimate(replace(facts, failed=10), policy).proxy_bps < original.proxy_bps
        assert estimate(replace(facts, succeeded=10), policy).proxy_bps >= original.proxy_bps
        assert estimate(replace(facts, available_credit_wei=100 * CREDIT_WEI), policy).proxy_bps > original.proxy_bps
        assert estimate(replace(facts, settled_earned_credit_wei=100 * CREDIT_WEI), policy).proxy_bps > original.proxy_bps
        assert estimate(replace(facts, succeeded=100000, available_credit_wei=10**60), policy).proxy_bps <= policy.cap_bps
        assert estimate(replace(facts, cancelled=100), policy).proxy_bps == original.proxy_bps
        assert estimate(replace(facts, cancelled=100), policy).input_revision != original.input_revision
    with pytest.raises(ValueError):
        estimate(facts, replace(POLICIES[0], cap_bps=10000))


def test_mismatched_scope_and_record_identity_fail_closed():
    store = InMemoryStableWorkerSessionStore()
    cluster = populate(store)
    with pytest.raises(ValueError, match='scope'):
        observe_wallet(store, cluster_id='other', wallet=WALLET)
    with pytest.raises(ValueError):
        observe_wallet(store, cluster_id=cluster, wallet='not-a-wallet')
    data = store.load()
    data['accepted_sessions']['sess_wallet_0']['session_id'] = 'wrong'
    with pytest.raises(ValueError, match='identity'):
        observe_wallet(InMemoryStableWorkerSessionStore(data), cluster_id=cluster, wallet=WALLET)


def test_offline_experiment_seeded_and_separates_fixture_truth():
    result = run(62028421, 10)
    assert result == run(62028421, 10)
    assert not result['production_admitted']
    assert len(result['observations']) == 10
    assert len(result['metrics']) == 3
    for obs in result['observations']:
        assert all(e['correctness_trust_bps'] is None for e in obs['estimates'])
        assert len({e['input_revision'] for e in obs['estimates']}) == 1

def test_verification_history_populates_fields():
    from main_computer.stable_hub_wallet_trust import observe_wallet, wallet_account_id
    wallet = "0x" + "ab" * 20
    acct = wallet_account_id(wallet)
    class Store:
        def load(self):
            return {"payout_accounts": {}, "accepted_sessions": {},
                    "verification_history": {acct: {"independently_verified": 7,
                                                    "independently_contradicted": 1}}}
    facts = observe_wallet(Store(), cluster_id="c1", wallet=wallet)
    assert facts.independently_verified == 7
    assert facts.independently_contradicted == 1

def test_record_confirmation_counts_only_confirmed():
    from main_computer.stable_hub_wallet_trust import record_confirmation, observe_wallet
    wallet = "0x" + "cd" * 20
    data = {"payout_accounts": {}, "accepted_sessions": {}}
    record_confirmation(data, wallet=wallet, outcome="verified")
    record_confirmation(data, wallet=wallet, outcome="contradicted")
    class Store:
        def load(self): return data
    facts = observe_wallet(Store(), cluster_id="c1", wallet=wallet)
    assert (facts.independently_verified, facts.independently_contradicted) == (1, 1)
    try:
        record_confirmation(data, wallet=wallet, outcome="screen_positive")
        raise AssertionError("screen outcome accepted")
    except ValueError:
        pass

def test_persist_store_round_trip(tmp_path):
    import json
    from main_computer.stable_hub_wallet_trust import persist_store, record_confirmation
    data = {}
    record_confirmation(data, wallet="0x" + "12" * 20, outcome="verified")
    out = tmp_path / "store.json"
    persist_store(data, out)
    assert json.loads(out.read_text(encoding="utf-8")) == data
