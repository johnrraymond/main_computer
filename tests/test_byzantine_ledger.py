import pytest

from main_computer.byzantine_ledger import (ConflictError, ContractError,
                                            LedgerStore, make_event,
                                            reconcile_observations,
                                            validate_amount)


def ev(eid="e1", worker="w1"):
    return make_event(event_id=eid, kind="TURN_GENERATED", owner_scope="u",
                      subject="t1", payload={"worker_id": worker}, tick=1)


def test_amount_bigint_never_float():
    assert validate_amount("1000") == 1000
    assert validate_amount(2**256 - 1) == 2**256 - 1
    for bad in (1.5, True, -1, 2**256, "1.5"):
        with pytest.raises(ContractError):
            validate_amount(bad)


def test_store_dedup_conflict_and_backup(tmp_path):
    store = LedgerStore(tmp_path / "l.db")
    store.append([ev()])
    store.append([ev()])  # idempotent
    assert store.revision() == 1
    with pytest.raises(ConflictError):
        store.append([ev(worker="wX")])
    assert store.revision() == 1  # no partial transition
    backup = tmp_path / "b.db"
    store.backup(backup)
    assert LedgerStore(backup).events() == store.events()


def test_reconcile_conflict_retains_suspect_not_misconduct():
    rec = reconcile_observations([
        {"receipt_id": "R101", "source": "worker", "result_digest": "ABC"},
        {"receipt_id": "R101", "source": "hub", "result_digest": "ABC"},
        {"receipt_id": "R101", "source": "monitor", "result_digest": "XYZ"}])
    assert rec["R101"]["status"] == "conflict"
    assert rec["R101"]["suspect_retained"] is True
    assert rec["R101"]["worker_misconduct_established"] is False


def test_float_in_event_rejected():
    with pytest.raises(ContractError):
        make_event(event_id="x", kind="TURN_GENERATED", owner_scope="u",
                   subject="t", payload={"score": 0.5}, tick=1)
